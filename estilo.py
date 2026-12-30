"""Visual do app: cores da marca e ajustes de CSS.

As cores básicas (botões, campos, barra lateral) ficam em .streamlit/config.toml;
aqui fica só o que o tema do Streamlit não alcança. O verde é o do gatinho da
marca (orelhas, patas e rabo).
"""

import streamlit as st

ROSA = "#D6577A"
ROSA_CLARO = "#FBE9EC"
VERDE = "#1F5C45"
VERDE_CLARO = "#E3EDE8"

LARGURA_BARRA = 200
LARGURA_FAIXA = 236

_CSS = f"""
<style>
:root {{
    --enne-rosa: {ROSA};
    --enne-rosa-claro: {ROSA_CLARO};
    --enne-verde: {VERDE};
    --enne-verde-claro: {VERDE_CLARO};
}}

/* ---------- página: aproveita melhor a altura ---------- */
[data-testid="stHeader"] {{ height: 2.6rem; min-height: 2.6rem; background: transparent; }}
[data-testid="stMainBlockContainer"] {{ padding: 2.6rem 2rem 2rem; max-width: 1500px; }}
/* peça invisível que conversa com o navegador (sessao.py): não ocupa espaço */
[data-testid="stLayoutWrapper"]:has(> [class*="st-key-sessao_"]) {{ position: absolute; height: 0; overflow: hidden; }}

/* ---------- barra principal ---------- */
[data-testid="stSidebarContent"] {{ position: relative; overflow: hidden; padding: 0; }}
[data-testid="stSidebarHeader"] {{ width: {LARGURA_BARRA}px; padding: .75rem .75rem .25rem; height: auto; }}
[data-testid="stSidebarHeader"] img {{ height: 1.9rem; max-width: 130px; object-fit: contain; }}
[data-testid="stSidebarUserContent"] {{ padding: .5rem 0 0; margin: 0; width: 100%; }}
[data-testid="stSidebarResizeHandle"], [data-testid="stSidebar"] > div:nth-child(2) {{ display: none; }}
.st-key-nav_barra {{
    width: {LARGURA_BARRA}px; padding: .25rem .6rem 1rem; height: calc(100vh - 4.5rem); overflow-y: auto;
}}
.st-key-nav_barra button {{
    justify-content: flex-start; padding: .55rem .7rem; border-radius: 10px; color: #fff;
    transition: background .15s;
}}
.st-key-nav_barra button > div {{ justify-content: flex-start; }}
.st-key-nav_barra button:hover {{ background: rgba(255, 255, 255, .12); color: #fff; }}
.st-key-nav_usuario {{
    margin-top: .8rem; padding-top: .8rem; border-top: 1px solid rgba(255, 255, 255, .25);
}}
.st-key-nav_usuario p {{ color: #fff; padding-left: .7rem; }}
.st-key-nav_usuario button p {{ padding-left: 0; }}

/* ---------- faixa das sub-janelas ---------- */
.st-key-nav_faixa {{
    position: absolute; left: {LARGURA_BARRA}px; top: 0; width: {LARGURA_FAIXA}px; height: 100vh;
    overflow-y: auto; padding: .9rem .6rem 1.2rem; background: {ROSA_CLARO};
    border-right: 1px solid #F1CFD6; animation: enne-abre .18s ease-out;
}}
@keyframes enne-abre {{ from {{ opacity: 0; transform: translateX(-14px); }} to {{ opacity: 1; transform: none; }} }}
.st-key-nav_faixa_topo {{ justify-content: space-between; padding: 0 0 .3rem .7rem; }}
.st-key-nav_faixa_topo p {{ color: {VERDE}; font-size: 1.05rem; }}
.st-key-nav_faixa [data-testid="stCaptionContainer"] p {{
    color: #A93358; font-weight: 700; font-size: .72rem; text-transform: uppercase; letter-spacing: .04em;
    margin: 0; padding: .75rem 0 .2rem .7rem;
}}
.st-key-nav_faixa [data-testid="stCaptionContainer"] {{ margin: 0; opacity: 1; }}
.st-key-nav_faixa button {{ color: #2B2320; border-radius: 10px; transition: background .15s; }}
.st-key-nav_faixa [class*="st-key-sub_"] button {{ justify-content: flex-start; padding: .42rem .7rem; }}
.st-key-nav_faixa [class*="st-key-sub_"] button > div {{ justify-content: flex-start; text-align: left; }}
.st-key-nav_faixa [class*="st-key-sub_"] button:hover {{ background: #F6D3DA; color: #2B2320; }}

/* ---------- abas no topo, como num navegador ---------- */
[data-testid="stLayoutWrapper"]:has(> .st-key-nav_abas) {{ position: sticky; top: 2.6rem; z-index: 50; }}
.st-key-nav_abas {{
    background: {VERDE_CLARO}; border-radius: 12px 12px 0 0; padding: .4rem .5rem 0; gap: 3px;
    overflow-x: auto; overflow-y: hidden; border-bottom: 2px solid {VERDE}; scrollbar-width: thin;
}}
.st-key-nav_abas > * {{ flex-shrink: 0; }}
[class*="st-key-aba_"] {{
    border-radius: 9px 9px 0 0; padding: 0 .35rem 0 .8rem; background: rgba(255, 255, 255, .45);
    transition: background .15s;
}}
[class*="st-key-aba_"]:hover {{ background: rgba(255, 255, 255, .85); }}
[class*="st-key-aba_"] button {{ padding: .3rem .1rem; min-height: 2.1rem; color: #4A5A52; white-space: nowrap; }}
.st-key-aba_app {{ padding-right: .8rem; }}
[class*="st-key-fechar_"] button {{ padding: .1rem; min-height: 1.4rem; border-radius: 50%; }}
[class*="st-key-fechar_"] button span {{ font-size: .95rem !important; }}
[class*="st-key-fechar_"] button:hover {{ background: #F6D3DA; }}

/* ---------- conteúdo ---------- */
[data-testid="stMain"] h1 {{ padding: 0; font-size: 2.1rem; }}
[data-testid="stMetric"] {{ transition: box-shadow .15s; }}
[data-testid="stMetricValue"] {{ color: {VERDE}; }}
[data-testid="stButton"] button, [data-testid="stDownloadButton"] button,
[data-testid="stFormSubmitButton"] button {{ transition: transform .08s, box-shadow .15s; }}
[data-testid="stButton"] button:active {{ transform: scale(.98); }}

@media (max-width: 640px) {{
    [data-testid="stMainBlockContainer"] {{ padding: 2.6rem .8rem 2rem; }}
}}
</style>
"""


def aplicar_estilo():
    st.html(_CSS)
