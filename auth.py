import bcrypt
import streamlit as st

import sessao

_CSS_LOGIN = """
<style>
[data-testid="stSidebar"],
[data-testid="collapsedControl"],
[data-testid="stSidebarCollapsedControl"] {
    display: none !important;
}
.stApp {
    background-color: #D6577A;
}
[data-testid="stForm"] {
    background-color: #FFFFFF;
    padding: 2rem 2.2rem 1.6rem 2.2rem;
    border-radius: 18px;
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.18);
    max-width: 360px;
    margin: 0 auto;
}
</style>
"""


def _verificar_senha(usuario: str, senha: str) -> bool:
    usuarios = st.secrets.get("auth_users", {})
    hash_armazenado = usuarios.get(usuario)
    if not hash_armazenado:
        return False
    return bcrypt.checkpw(senha.encode(), hash_armazenado.encode())


# Ao recarregar, o navegador leva um instante para dizer se já havia login. Até lá a
# tela de login fica invisível, e aparece sozinha se a resposta demorar.
_CSS_ESPERA = """
<style>
.stApp { animation: enne-espera 2.5s step-end; }
@keyframes enne-espera { from { visibility: hidden; } to { visibility: visible; } }
</style>
"""


def _tela_login(esperando=False):
    st.markdown(_CSS_LOGIN + (_CSS_ESPERA if esperando else ""), unsafe_allow_html=True)

    col_esq, col_centro, col_dir = st.columns([1, 1.2, 1])
    with col_centro:
        st.markdown("<div style='height: 8vh'></div>", unsafe_allow_html=True)

        logo_esq, logo_centro, logo_dir = st.columns([1, 1, 1])
        with logo_centro:
            st.image("assets/icone_coracao.png", width=56)

        st.markdown(
            "<h2 style='text-align:center; color:white; margin-top:-8px;'>ENNE Brechó</h2>",
            unsafe_allow_html=True,
        )

        with st.form("login"):
            st.markdown(
                "<p style='text-align:center; font-weight:600; margin-bottom:0.5rem;'>Login</p>",
                unsafe_allow_html=True,
            )
            usuario = st.text_input("Usuário")
            senha = st.text_input("Senha", type="password")
            entrar = st.form_submit_button("Entrar", width="stretch")

        if entrar:
            if _verificar_senha(usuario, senha):
                sessao.entrar(usuario)
                st.rerun()
            else:
                st.error("Usuário ou senha incorretos.")

    st.stop()


def exigir_login():
    """Mostra a tela de login (sem sidebar) e bloqueia o resto da página até
    autenticar. Chame isso logo no início de cada página, depois de aplicar_logo()."""
    if not st.session_state.get("autenticado"):
        retomou = sessao.retomar()
        if not retomou:
            _tela_login(esperando=retomou is None)
        st.rerun()
    sessao.manter()
    sessao.vigiar_conexao()


def botao_logout():
    """Mostra quem está logado e um botão de sair, no fim da barra principal (só
    aparece depois que exigir_login() já liberou a página)."""
    with st.container(key="nav_usuario", gap="small"):
        st.caption(f"Conectado como **{st.session_state.get('usuario', '')}**")
        if st.button("Sair", icon=":material/logout:", key="nav_sair", type="tertiary"):
            sessao.sair()
            st.rerun()
