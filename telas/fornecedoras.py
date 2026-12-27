"""Janela Fornecedoras: cada função é uma sub-janela (ver menu.py)."""

import streamlit as st

from db import run_query


def cadastrar():
    mensagem = st.session_state.pop("forn_sucesso", None)
    if mensagem:
        st.success(mensagem)
    with st.form("nova_fornecedora", clear_on_submit=True):
        col1, col2 = st.columns(2)
        nome = col1.text_input("Nome*")
        contato = col2.text_input("Contato (telefone, Instagram etc.)")
        enviado = st.form_submit_button("Cadastrar", type="primary")

    if enviado:
        if not nome.strip():
            st.error("O nome é obrigatório.")
        else:
            run_query(
                "INSERT INTO fornecedora (nome, contato) VALUES (%s, %s)",
                (nome.strip(), contato.strip() or None),
                fetch=False,
            )
            st.session_state["forn_sucesso"] = f"Fornecedora '{nome.strip()}' cadastrada."
            st.rerun()


def lista():
    mensagem = st.session_state.pop("forn_excluida", None)
    if mensagem:
        st.success(mensagem)
    fornecedoras = run_query("SELECT id, nome, contato, criado_em FROM fornecedora ORDER BY nome")
    if not fornecedoras:
        st.info("Nenhuma fornecedora cadastrada ainda.")
        return

    busca = st.text_input("Buscar", placeholder="nome ou contato", key="forn_busca").strip().casefold()
    visiveis = [f for f in fornecedoras if busca in f"{f['nome']} {f['contato'] or ''}".casefold()]
    st.dataframe(
        [{"Código": f["id"], "Nome": f["nome"], "Contato": f["contato"] or "", "Cadastrada em": f["criado_em"]}
         for f in visiveis],
        width="stretch",
        hide_index=True,
        column_config={
            "Código": st.column_config.NumberColumn(format="%d", width="small"),
            "Cadastrada em": st.column_config.DateColumn(format="DD/MM/YYYY"),
        },
    )
    with st.expander("Excluir fornecedora"):
        st.caption("Só é possível excluir fornecedoras que ainda não têm nenhuma compra registrada.")
        opcoes = {f"{f['nome']} (id {f['id']})": f["id"] for f in fornecedoras}
        escolha = st.selectbox("Fornecedora", options=list(opcoes), index=None, placeholder="Escolha",
                               key="forn_excluir_sel")
        if st.button("Excluir", key="forn_excluir_btn", disabled=escolha is None):
            try:
                run_query("DELETE FROM fornecedora WHERE id = %s", (opcoes[escolha],), fetch=False)
            except Exception as e:
                st.error(
                    "Não foi possível excluir — essa fornecedora provavelmente já tem "
                    "compras registradas. Erro original: " + str(e)
                )
            else:
                st.session_state["forn_excluida"] = "Fornecedora excluída."
                st.rerun()
