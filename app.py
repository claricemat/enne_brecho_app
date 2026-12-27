import streamlit as st

from auth import exigir_login
from branding import aplicar_logo
from estilo import aplicar_estilo


def _inicio():
    aplicar_estilo()
    exigir_login()
    aplicar_logo()

    # importados só depois do login: a tela de login abre mais rápido
    import navegacao
    from menu import MODULOS

    navegacao.renderizar(MODULOS)


st.set_page_config(
    page_title="ENNE Brechó", page_icon="assets/icone_coracao.png", layout="wide",
    initial_sidebar_state="expanded",
)
# uma página só para o Streamlit: quem abre e troca de janela é o navegacao.py
st.navigation([st.Page(_inicio, title="ENNE Brechó", default=True)], position="hidden").run()
