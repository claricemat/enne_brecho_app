import threading
from contextlib import contextmanager

import streamlit as st
import psycopg2
from psycopg2.extras import RealDictCursor

# O banco (Supabase) e o servidor do Streamlit rodam em UTC. Sem isto, uma venda
# feita depois das 21h (horário de Brasília) cairia no dia seguinte nas contas
# por dia (painel, relatório, devoluções...). SET LOCAL vale só para a transação
# atual, então funciona também com o pooler do Supabase.
FUSO_HORARIO = "America/Sao_Paulo"


def _usar_fuso_brasil(cur):
    cur.execute("SET LOCAL TIME ZONE %s", (FUSO_HORARIO,))


def _sanitize(value):
    """Converte tipos do numpy/pandas (numpy.float64, numpy.int64...) que vêm
    do data_editor para tipos nativos do Python, que o psycopg2 sabe serializar.
    """
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            return value.item()
        except Exception:
            return value
    return value


# conexão aproveitada por várias consultas da mesma execução (ver conexao_compartilhada)
_local = threading.local()


@contextmanager
def conexao_compartilhada():
    """Dentro deste bloco, os run_query usam uma conexão só, aberta na primeira
    consulta e fechada no fim. Abrir conexão é a parte lenta de cada consulta;
    assim, uma tela com várias consultas abre bem mais rápido. Cada run_query
    continua sendo uma transação separada."""
    if getattr(_local, "ativa", False):  # já está dentro de um bloco
        yield
        return
    _local.ativa, _local.conn = True, None
    try:
        yield
    finally:
        conn, _local.conn, _local.ativa = _local.conn, None, False
        if conn is not None:
            conn.close()


def _conectar():
    """Retorna (conexão, se deve ser fechada depois da consulta)."""
    if not getattr(_local, "ativa", False):
        return psycopg2.connect(st.secrets["DATABASE_URL"]), True
    if _local.conn is None or _local.conn.closed:
        _local.conn = psycopg2.connect(st.secrets["DATABASE_URL"])
    return _local.conn, False


def run_query(sql, params=None, fetch=True):
    """Executa uma query parametrizada.

    Usa conexões curtas: uma por chamada, ou uma por tela quando está dentro de
    conexao_compartilhada(). Nunca fica presa à sessão inteira do navegador, o
    que evita acumular conexões penduradas no pooler do Supabase.

    fetch=True  -> retorna as linhas (SELECT, ou INSERT ... RETURNING)
    fetch=False -> não retorna nada (INSERT/UPDATE/DELETE simples)
    """
    params = tuple(_sanitize(p) for p in params) if params else params
    conn, fechar = _conectar()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _usar_fuso_brasil(cur)
            cur.execute(sql, params or ())
            rows = cur.fetchall() if fetch else None
        conn.commit()
        return rows
    except Exception:
        if not conn.closed:
            conn.rollback()
        raise
    finally:
        if fechar:
            conn.close()


@contextmanager
def transacao():
    """Abre UMA conexão e roda vários comandos na mesma transação: ou tudo é
    gravado, ou (se der erro no meio) nada é.

    Uso:
        with transacao() as executar:
            linhas = executar("INSERT ... RETURNING id", (a, b), fetch=True)
            executar("UPDATE ...", (c,))

    Serve também pra ler várias consultas numa conexão só (mais rápido que
    abrir uma conexão por consulta).
    """
    conn = psycopg2.connect(st.secrets["DATABASE_URL"])
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _usar_fuso_brasil(cur)

            def executar(sql, params=None, fetch=False):
                params = tuple(_sanitize(p) for p in params) if params else params
                cur.execute(sql, params or ())
                return cur.fetchall() if fetch else None

            yield executar
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
