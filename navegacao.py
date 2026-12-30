"""Navegação do app: barra principal, faixa de sub-janelas e abas no topo.

Funciona como um navegador de internet: clicar num módulo abre, ao lado, a faixa
com as sub-janelas dele; clicar numa sub-janela abre uma aba no topo; as abas
ficam abertas (com o que já foi preenchido) até serem fechadas no ×.

Como isso é feito no Streamlit:
- toda aba aberta continua desenhada na página, e um CSS mostra só a ativa. Se as
  outras deixassem de ser desenhadas, o Streamlit apagaria o que foi digitado nelas;
- cada aba é um st.fragment: mexer num campo refaz só aquela aba, não as outras;
- a barra de abas também é um fragment: trocar de aba só troca o CSS (instantâneo).
Quando algo é gravado (st.rerun), todas as abas abertas são refeitas e ficam atuais.
"""

from dataclasses import dataclass
from typing import Callable

import streamlit as st
from streamlit.errors import StreamlitAPIException

import rascunhos
import sessao
from auth import botao_logout
from db import conexao_compartilhada
from estilo import LARGURA_BARRA, LARGURA_FAIXA

INICIAL = "app"


@dataclass(frozen=True)
class Tela:
    chave: str
    titulo: str
    funcao: Callable
    grupo: str | None = None     # título pequeno que separa as opções na faixa
    rascunhos: tuple = ()        # rascunhos automáticos que esta tela usa


@dataclass(frozen=True)
class Modulo:
    chave: str
    titulo: str
    icone: str
    telas: list


# ----------------------------------------------------------------
# Estado (por sessão)
# ----------------------------------------------------------------
def _estado():
    return st.session_state.setdefault("_nav", {"abertas": [INICIAL], "ativa": INICIAL, "modulo": None})


def abrir(chave):
    """Abre a sub-janela numa aba (ou vai para a aba dela, se já estiver aberta).
    Chame st.rerun() em seguida."""
    nav = _estado()
    if chave not in nav["abertas"]:
        nav["abertas"].append(chave)
        nav.setdefault("reabrir", []).append(chave)
    nav["ativa"] = chave


def refazer_aba():
    """Refaz só a aba atual (mais rápido que st.rerun(), que refaz todas as abertas)."""
    try:
        st.rerun(scope="fragment")
    except StreamlitAPIException:  # a página inteira está sendo refeita
        st.rerun()


def _ativar(chave):
    _estado()["ativa"] = chave


def _fechar(chave):
    nav = _estado()
    if chave not in nav["abertas"]:
        return
    posicao = nav["abertas"].index(chave)
    nav["abertas"].remove(chave)
    if nav["ativa"] == chave:
        nav["ativa"] = nav["abertas"][min(posicao, len(nav["abertas"]) - 1)]


def _alternar_modulo(chave):
    nav = _estado()
    nav["modulo"] = None if nav["modulo"] == chave else chave


# ----------------------------------------------------------------
# Barra principal + faixa de sub-janelas
# ----------------------------------------------------------------
@st.fragment
def _barra_lateral(modulos):
    nav = _estado()
    aberto = next((m for m in modulos if m.chave == nav["modulo"]), None)
    largura = LARGURA_BARRA + (LARGURA_FAIXA if aberto else 0)
    marcado = f".st-key-mod_{aberto.chave} button" if aberto else ".nenhum"
    st.html(
        f"""<style>
        [data-testid="stSidebar"]:not([data-collapsed="true"]):not([aria-expanded="false"]) {{
            width: {largura}px !important; min-width: {largura}px !important; max-width: {largura}px !important;
        }}
        {marcado} {{ background: rgba(255,255,255,.16) !important; }}
        </style>"""
    )

    with st.container(key="nav_barra", gap=None):
        for m in modulos:
            if m.chave == INICIAL:
                if st.button(m.titulo, icon=m.icone, key=f"mod_{m.chave}", type="tertiary", width="stretch"):
                    nav["modulo"] = None
                    _ativar(INICIAL)
                    st.rerun()
            else:
                st.button(m.titulo, icon=m.icone, key=f"mod_{m.chave}", type="tertiary", width="stretch",
                          on_click=_alternar_modulo, args=(m.chave,))
        botao_logout()

    if aberto:
        with st.container(key="nav_faixa", gap=None):
            with st.container(key="nav_faixa_topo", horizontal=True, vertical_alignment="center"):
                st.markdown(f"**{aberto.titulo}**")
                st.button("", icon=":material/close:", key="nav_faixa_fechar", type="tertiary",
                          help="Recolher", on_click=_alternar_modulo, args=(aberto.chave,))
            grupo = None
            for t in aberto.telas:
                if t.grupo and t.grupo != grupo:
                    st.caption(t.grupo)
                grupo = t.grupo
                if st.button(t.titulo, key=f"sub_{t.chave}", type="tertiary", width="stretch"):
                    abrir(t.chave)
                    st.rerun()


# ----------------------------------------------------------------
# Abas no topo
# ----------------------------------------------------------------
@st.fragment
def _barra_abas(telas):
    nav = _estado()
    ativa = nav["ativa"]
    # só a aba ativa aparece; a aba e a opção da faixa correspondentes ficam marcadas
    st.html(
        f"""<style>
        [data-testid="stLayoutWrapper"]:has(> [class*="st-key-tela_"]:not(.st-key-tela_{ativa})),
        [class*="st-key-tela_"]:not(.st-key-tela_{ativa}) {{ display: none !important; }}
        .st-key-aba_{ativa} {{ background: #fff !important; box-shadow: inset 0 3px 0 var(--enne-verde) !important; }}
        .st-key-aba_{ativa} button p {{ color: var(--enne-verde) !important; font-weight: 700 !important; }}
        .st-key-sub_{ativa} button {{ background: var(--enne-verde) !important; }}
        .st-key-sub_{ativa} button p {{ color: #fff !important; font-weight: 600 !important; }}
        </style>"""
    )
    with st.container(key="nav_abas", horizontal=True, wrap=False, gap=None, vertical_alignment="bottom"):
        for chave in nav["abertas"]:
            with st.container(key=f"aba_{chave}", horizontal=True, wrap=False, gap=None, width="content",
                              vertical_alignment="center"):
                st.button(telas[chave].titulo, key=f"ir_{chave}", type="tertiary",
                          on_click=_ativar, args=(chave,))
                if chave != INICIAL:
                    st.button("", icon=":material/close:", key=f"fechar_{chave}", type="tertiary",
                              on_click=_fechar, args=(chave,))
        if st.button("", icon=":material/refresh:", key="nav_atualizar", type="tertiary",
                     help="Buscar os dados de novo em todas as abas abertas"):
            st.rerun()


# ----------------------------------------------------------------
# Conteúdo das abas
# ----------------------------------------------------------------
@st.fragment
def _conteudo(tela):
    with conexao_compartilhada():
        tela.funcao()


def renderizar(modulos):
    telas = {t.chave: t for m in modulos for t in m.telas}
    nav = _estado()
    # depois de uma atualização do app, uma aba guardada pode não existir mais
    nav["abertas"] = [c for c in nav["abertas"] if c in telas] or [INICIAL]
    if nav["ativa"] not in nav["abertas"]:
        nav["ativa"] = INICIAL
    sessao.guardar_abas(nav)
    # aba aberta de novo: o rascunho salvo volta a preencher o formulário
    for chave in nav.pop("reabrir", []):
        rascunhos.reabrir(*telas[chave].rascunhos)

    with st.sidebar:
        _barra_lateral(modulos)
    _barra_abas(telas)

    lugares = {chave: st.container(key=f"tela_{chave}") for chave in nav["abertas"]}
    # a aba que está na frente é feita primeiro: aparece sem esperar as outras
    ativa = nav["ativa"]
    for chave in sorted(lugares, key=lambda c: c != ativa):
        with lugares[chave]:
            _conteudo(telas[chave])
