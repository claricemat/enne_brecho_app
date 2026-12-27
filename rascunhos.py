"""Rascunhos salvos automaticamente no banco (Supabase).

Com a internet oscilando, o que estava sendo digitado num formulário longo
(compra, avaliação, sacola da venda, despesa) se perdia quando a página
recarregava. Agora cada alteração que chega ao servidor é gravada na tabela
`rascunho` (uma linha por usuária + formulário). Ao abrir a página de novo,
o rascunho volta sozinho; depois que o formulário é registrado, ele é apagado.

Uso típico numa página:

    rasc = rascunhos.restaurar("compra")        # dict ou None (só na 1ª vez da sessão)
    ...monta o formulário (usando rasc pra preencher, se vier)...
    rascunhos.salvar("compra", {...dados...})   # a cada execução; só grava se mudou
    ...
    rascunhos.apagar("compra")                  # depois de registrar

Se o banco não responder, o app continua funcionando normalmente: o
salvamento automático só fica em pausa até a próxima alteração.
"""

import hashlib
import json
from datetime import date, datetime
from decimal import Decimal

import pandas as pd
import streamlit as st

from db import run_query
from formatacao import fmt_data

_CHAVE_ESTADO = "_rascunhos"


def _usuario():
    return st.session_state.get("usuario") or "_"


def _estado():
    """Controle por sessão: o que já foi restaurado e o último conteúdo gravado."""
    return st.session_state.setdefault(_CHAVE_ESTADO, {"restaurado": set(), "hash": {}, "meta": {}, "limpo": {}})


def _json_padrao(valor):
    if isinstance(valor, (date, datetime)):
        return valor.isoformat()
    if isinstance(valor, Decimal):
        return float(valor)
    if hasattr(valor, "item"):  # numpy
        return valor.item()
    if isinstance(valor, set):
        return sorted(valor)
    return str(valor)


def _serializar(dados):
    return json.dumps(dados, default=_json_padrao, ensure_ascii=False, sort_keys=True)


def df_para_lista(df):
    """DataFrame do data_editor -> lista de dicts (NaN vira None)."""
    if df is None:
        return []
    return json.loads(df.to_json(orient="records", date_format="iso", force_ascii=False))


def lista_para_df(linhas, colunas):
    """Lista salva -> DataFrame com as mesmas colunas (e na mesma ordem) do formulário."""
    df = pd.DataFrame(linhas or [], columns=colunas)
    return df


def para_data(valor, padrao=None):
    """Texto ISO salvo no rascunho -> date."""
    if not valor:
        return padrao
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError:
        return padrao


def restaurar(chave):
    """Na primeira execução da aba (ao abrir), devolve o rascunho salvo
    (dict) se houver; nas outras, None. Assim o rascunho só preenche o
    formulário uma vez, e o que for digitado depois não é sobrescrito."""
    estado = _estado()
    if chave in estado["restaurado"]:
        return None
    estado["restaurado"].add(chave)
    try:
        linhas = run_query(
            "SELECT dados, atualizado_em FROM rascunho WHERE usuario = %s AND chave = %s",
            (_usuario(), chave),
        )
    except Exception:
        return None
    if not linhas:
        return None
    dados = linhas[0]["dados"]
    if isinstance(dados, str):
        dados = json.loads(dados)
    estado["hash"][chave] = hashlib.sha1(_serializar(dados).encode()).hexdigest()
    estado["meta"][chave] = linhas[0]["atualizado_em"]
    return dados


def reabrir(*chaves):
    """A aba do formulário foi fechada e aberta de novo: o próximo restaurar()
    volta a buscar o rascunho no banco."""
    for chave in chaves:
        _estado()["restaurado"].discard(chave)


def salvar(chave, dados, vazio=False):
    """Grava o rascunho se mudou desde a última gravação. `vazio=True` indica
    formulário em branco: nada é gravado, e o rascunho desta sessão (se havia)
    é apagado — o formulário foi registrado ou esvaziado de propósito."""
    estado = _estado()
    if vazio:
        if chave in estado["hash"]:
            apagar(chave)
        return
    texto = _serializar(dados)
    assinatura = hashlib.sha1(texto.encode()).hexdigest()
    if estado["hash"].get(chave) == assinatura:
        return
    if estado["limpo"].get(chave) == assinatura:
        return  # é exatamente o que acabou de ser registrado: não vira rascunho
    estado["limpo"].pop(chave, None)
    try:
        linhas = run_query(
            """
            INSERT INTO rascunho (usuario, chave, dados, atualizado_em)
            VALUES (%s, %s, %s::jsonb, now())
            ON CONFLICT (usuario, chave)
            DO UPDATE SET dados = EXCLUDED.dados, atualizado_em = now()
            RETURNING atualizado_em
            """,
            (_usuario(), chave, texto),
        )
    except Exception:
        return
    estado["hash"][chave] = assinatura
    estado["meta"][chave] = linhas[0]["atualizado_em"] if linhas else None


def apagar(chave):
    """Apaga o rascunho (depois de registrar ou ao descartar)."""
    estado = _estado()
    estado["hash"].pop(chave, None)
    estado["meta"].pop(chave, None)
    try:
        run_query("DELETE FROM rascunho WHERE usuario = %s AND chave = %s", (_usuario(), chave), fetch=False)
    except Exception:
        pass


def registrado(chave, dados):
    """Chame depois de gravar o formulário de verdade: apaga o rascunho e
    lembra deste conteúdo, pra ele não voltar a ser salvo como rascunho
    enquanto continuar igual na tela."""
    apagar(chave)
    _estado()["limpo"][chave] = hashlib.sha1(_serializar(dados).encode()).hexdigest()


def aviso(chave, ao_descartar=None):
    """Linha discreta dizendo quando o rascunho foi salvo + botão de descartar.
    `ao_descartar` é chamado (antes do rerun) pra limpar o formulário."""
    quando = _estado()["meta"].get(chave)
    if not quando:
        return
    hora = quando.strftime("%H:%M") if hasattr(quando, "strftime") else str(quando)
    dia = fmt_data(quando.date()) if hasattr(quando, "date") else ""
    col_txt, col_btn = st.columns([4, 1])
    col_txt.caption(f"💾 Rascunho salvo automaticamente ({dia} às {hora}). Se a internet cair, ele volta quando você abrir a página de novo.")
    if col_btn.button("Descartar rascunho", key=f"_rasc_descartar_{chave}"):
        apagar(chave)
        if ao_descartar:
            ao_descartar()
        st.rerun()
