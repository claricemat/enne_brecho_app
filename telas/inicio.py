import streamlit as st

from painel import renderizar_painel


def painel():
    usuario = str(st.session_state.get("usuario") or "")
    renderizar_painel(f"Olá, {usuario[:1].upper()}{usuario[1:]}!")
