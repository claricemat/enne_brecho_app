"""Janela Vendas: cada função é uma sub-janela (ver menu.py)."""

import re
from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

import rascunhos
from db import run_query, transacao
from controle_vendas import (
    FORMA_FIADO,
    FORMAS_RECEBIMENTO,
    FORMAS_VENDA,
    rotulo_formas,
    RecebimentoInvalidoError,
    chave_cliente,
    clientes_fiel,
    desfazer_entrega,
    distribuir_pagamento,
    excluir_recebimento,
    historico,
    marcar_entregues,
    pecas_fiado_da_cliente,
    recebido_no_periodo,
    recebimentos_recentes,
    registrar_recebimento,
    resumo_por_cliente,
    vendas_fiado_em_aberto,
    vendas_online,
)
from financeiro import FORMA_PADRAO_REEMBOLSO
from devolucoes import (
    FORMAS_REEMBOLSO,
    DevolucaoInvalidaError,
    cancelar_devolucao,
    devolucoes_recentes,
    itens_vendidos,
    ja_devolvido_por_venda,
    registrar_devolucao,
    valores_sugeridos,
)
from exportacao_vendas import gerar_excel_vendas
from contas_ui import carregar_contas_e_padroes, seletor_conta
from formatacao import brl, fmt_data, hoje_brasil
from navegacao import refazer_aba
from parcelas import dec

ALTURA_SACOLA = 350  # a tabela de peças e a sacola ficam lado a lado, da mesma altura


def _mensagem(chave):
    """Mostra (uma vez) a mensagem de sucesso guardada antes do st.rerun()."""
    texto = st.session_state.pop(chave, None)
    if texto:
        st.success(texto)


# ----------------------------------------------------------------
# Registrar venda
# ----------------------------------------------------------------
def registrar_venda():
    _mensagem("venda_sucesso")
    st.session_state.setdefault("venda_version", 0)
    produtos = run_query(
        """
        SELECT p.id, p.descricao, p.marca, tp.nome AS tipo_peca, p.tamanho, p.preco_venda
        FROM produto p
        LEFT JOIN tipo_peca tp ON tp.id = p.tipo_peca_id
        WHERE p.status = 'em_estoque'
        ORDER BY p.descricao
        """
    )

    if not produtos:
        st.info("Não há peças em estoque no momento.")
        return

    # ---- sacola da venda: peças marcadas, guardadas entre uma pesquisa e outra ----
    # {código da peça: preço vendido}. Pesquisar outra coisa não tira nada daqui.
    sacola = st.session_state.setdefault("venda_sacola", {})
    versao_sacola = st.session_state.setdefault("venda_sacola_versao", 0)
    # sacola salva automaticamente: se a internet cair e a página recarregar, ela volta
    rasc_sacola = rascunhos.restaurar("venda_sacola")
    if rasc_sacola and not sacola:
        for pid, preco in (rasc_sacola.get("sacola") or {}).items():
            sacola[int(pid)] = float(preco)
    produto_por_id = {p["id"]: p for p in produtos}

    # peça que saiu do estoque enquanto estava na sacola (ex.: a outra pessoa vendeu)
    fora_do_estoque = [pid for pid in sacola if pid not in produto_por_id]
    if fora_do_estoque:
        for pid in fora_do_estoque:
            sacola.pop(pid)
        st.warning(
            "Saíram da sacola por não estarem mais no estoque: "
            + ", ".join(f"#{pid}" for pid in fora_do_estoque) + "."
        )

    def _preco(valor, padrao):
        valor = pd.to_numeric(valor, errors="coerce")
        return float(padrao if pd.isna(valor) else valor)

    df_estoque = pd.DataFrame(produtos)
    # o banco devolve Decimal; a tabela e o desconto trabalham com número comum (float)
    df_estoque["preco_venda"] = pd.to_numeric(df_estoque["preco_venda"], errors="coerce").fillna(0.0).astype(float)
    df_estoque.insert(0, "vender", df_estoque["id"].isin(sacola))

    col_pecas, col_sacola = st.columns([3, 2], gap="medium")
    with col_pecas:
        _escolher_pecas(df_estoque, sacola, versao_sacola, _preco)
    with col_sacola:
        _mostrar_sacola(sacola, produto_por_id, versao_sacola)

    rascunhos.salvar(
        "venda_sacola", {"sacola": {str(pid): preco for pid, preco in sacola.items()}}, vazio=not sacola
    )

    def _esvaziar_sacola():
        st.session_state["venda_sacola"] = {}
        st.session_state["venda_sacola_versao"] = versao_sacola + 1

    rascunhos.aviso("venda_sacola", ao_descartar=_esvaziar_sacola)

    selecionados = pd.DataFrame(
        [{"id": pid, "preco_vendido": preco} for pid, preco in sacola.items()],
        columns=["id", "preco_vendido"],
    )

    v = st.session_state.venda_version
    hoje = hoje_brasil()
    col_data, col3, col4, col_canal = st.columns(4)
    data_venda = col_data.date_input(
        "Data da venda", value=hoje, max_value=hoje, format="DD/MM/YYYY", key=f"venda_data_{v}",
        help="Já vem com a data de hoje. Para lançar uma venda de outro dia, escolha uma data anterior.",
    )
    venda_retroativa = data_venda < hoje
    if venda_retroativa:
        col_data.caption(f"Venda de um dia anterior: vai ser registrada em {fmt_data(data_venda)}.")

    # ---- valores ----
    tipos_receita = run_query("SELECT id, nome FROM plano_contas WHERE tipo = 'receita' ORDER BY nome")
    opcoes_receita = {r["nome"]: r["id"] for r in tipos_receita} if tipos_receita else {}
    nomes_receita = list(opcoes_receita.keys())
    indice_padrao = nomes_receita.index("Venda de peças") if "Venda de peças" in nomes_receita else 0

    desconto = dec(col3.number_input("Desconto (R$)", min_value=0.0, step=0.01, value=0.0, format="%.2f",
                                     key=f"venda_desconto_{v}"))
    if nomes_receita:
        nome_receita = col4.selectbox("Tipo de receita", options=nomes_receita, index=indice_padrao,
                                      key=f"venda_receita_{v}")
        plano_conta_id = opcoes_receita[nome_receita]
    else:
        plano_conta_id = None

    subtotal = dec(sum(dec(p) for p in selecionados["preco_vendido"]))
    valor_total = max(subtotal - desconto, dec(0))
    # ---- pagamento (uma forma, ou dividido em duas), com a conta/caixa onde o dinheiro entrou ----
    erro_pagamento = None
    contas_fin, padroes_fin = carregar_contas_e_padroes()
    dividir = st.checkbox(
        "Dividir em duas formas de pagamento", key=f"venda_dividir_{v}",
        disabled=valor_total < dec("0.02"),
        help="Ex.: a cliente paga uma parte no Pix e o resto em dinheiro.",
    )
    ajuda_forma = (f"\"{FORMA_FIADO}\" é a venda fiado: a cliente paga depois. "
                   "Acompanhe em Vendas › Quem está devendo e registre os pagamentos em Receber pagamento.")
    col_f1, col_f2, col_cliente = st.columns(3)
    if dividir and valor_total >= dec("0.02"):
        forma1 = col_f1.selectbox("Forma 1", FORMAS_VENDA, key=f"venda_forma_{v}", help=ajuda_forma)
        valor1 = dec(col_f1.number_input(
            "Valor na forma 1 (R$)", min_value=0.01, max_value=float(valor_total - dec("0.01")),
            value=float((valor_total / 2).quantize(dec("0.01"))), step=0.01, format="%.2f",
            key=f"venda_valor1_{v}_{valor_total}",
        ))
        forma2 = col_f2.selectbox("Forma 2", FORMAS_VENDA, index=0 if forma1 != FORMAS_VENDA[0] else 1,
                                  key=f"venda_forma2_{v}")
        valor2 = valor_total - valor1
        col_f2.metric("Valor na forma 2 (restante)", brl(valor2))
        conta1, erro1 = seletor_conta(forma1, contas_fin, padroes_fin, f"venda_conta1_{v}", coluna=col_f1)
        conta2, erro2 = seletor_conta(forma2, contas_fin, padroes_fin, f"venda_conta2_{v}", coluna=col_f2)
        pagamentos = [(forma1, valor1), (forma2, valor2)]
        contas_pagamento = [conta1, conta2]
        if forma1 == forma2:
            erro_pagamento = "Escolha duas formas de pagamento diferentes."
        else:
            erro_pagamento = erro1 or erro2
    else:
        forma1 = col_f1.selectbox("Forma de pagamento", FORMAS_VENDA, key=f"venda_forma_{v}", help=ajuda_forma)
        conta1, erro_pagamento = seletor_conta(forma1, contas_fin, padroes_fin, f"venda_conta1_{v}", coluna=col_f2)
        pagamentos = [(forma1, valor_total)]
        contas_pagamento = [conta1]
    forma_pagamento = rotulo_formas(pagamentos)

    # ---- canal e cliente ----
    canal_rotulo = col_canal.radio("Onde foi a venda", ["Na loja", "Online"], horizontal=True, key=f"venda_canal_{v}")
    canal = "online" if canal_rotulo == "Online" else "loja"
    entregue = None
    if canal == "online":
        entregue = col_canal.checkbox(
            "Já foi entregue", value=False, key=f"venda_entregue_{v}",
            help="Se ainda não foi, a venda fica em Entregas pendentes até ser marcada como entregue.",
        )

    fiado = any(forma == FORMA_FIADO for forma, _ in pagamentos)
    if fiado:
        NOVA_CLIENTE = "+ Nova cliente…"
        conhecidas = clientes_fiel()
        escolha_cliente = col_cliente.selectbox(
            "Cliente (obrigatório no fiado)", conhecidas + [NOVA_CLIENTE],
            index=None if conhecidas else 0, placeholder="Escolha a cliente",
            key=f"venda_cliente_fiel_{v}",
        )
        if escolha_cliente == NOVA_CLIENTE:
            cliente = col_cliente.text_input("Nome da nova cliente", key=f"venda_cliente_nova_{v}")
        else:
            cliente = escolha_cliente or ""
    else:
        cliente = col_cliente.text_input("Cliente (opcional)", key=f"venda_cliente_{v}")
    cliente = " ".join(str(cliente or "").split())

    if erro_pagamento:
        st.error(erro_pagamento)
    if fiado and not cliente:
        st.info("Informe a cliente para registrar uma venda em Cliente fiel.")
    col_total, col_botao = st.columns([3, 1], vertical_alignment="center")
    if not selecionados.empty:
        col_total.markdown(
            f"### Total da venda: {brl(valor_total)}"
            + (f"  \n:gray[já com desconto de {brl(desconto)}]" if desconto else "")
        )
    if col_botao.button("Registrar venda", type="primary", key="venda_registrar", width="stretch",
                 disabled=selecionados.empty or (fiado and not cliente) or bool(erro_pagamento)):
        if venda_retroativa:
            # meio-dia no horário de Brasília: a venda nunca "escorrega" para outro dia
            momento_venda = datetime(data_venda.year, data_venda.month, data_venda.day, 12, 0,
                                     tzinfo=timezone(timedelta(hours=-3)))
        else:
            momento_venda = datetime.now(timezone.utc)

        try:
            # tudo numa transação: ou a venda inteira é gravada, ou nada
            with transacao() as executar:
                venda_id = executar(
                    "INSERT INTO venda (data_venda, forma_pagamento, valor_total, cliente, desconto, "
                    "plano_conta_id, canal, entregue, data_entrega) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                    (momento_venda, forma_pagamento, valor_total, cliente or None, desconto,
                     plano_conta_id, canal, entregue, data_venda if entregue else None),
                    fetch=True,
                )[0]["id"]
                for (forma, valor), conta_id in zip(pagamentos, contas_pagamento):
                    executar(
                        "INSERT INTO venda_pagamento (venda_id, forma, valor, conta_financeira_id) "
                        "VALUES (%s, %s, %s, %s)",
                        (venda_id, forma, valor, conta_id),
                    )

                for _, item in selecionados.iterrows():
                    produto_id = int(item["id"])
                    # só vende se a peça ainda estiver no estoque (a outra pessoa pode ter vendido)
                    ainda_em_estoque = executar(
                        "UPDATE produto SET status = 'vendido' WHERE id = %s AND status = 'em_estoque' RETURNING id",
                        (produto_id,),
                        fetch=True,
                    )
                    if not ainda_em_estoque:
                        raise ValueError(
                            f"A peça #{produto_id} não está mais no estoque (talvez tenha sido vendida "
                            "pela outra pessoa). Nada foi gravado — atualize a página."
                        )
                    executar(
                        "INSERT INTO item_venda (venda_id, produto_id, preco_vendido) VALUES (%s, %s, %s)",
                        (venda_id, produto_id, item["preco_vendido"]),
                    )
                    executar(
                        "INSERT INTO movimentacao_estoque (produto_id, tipo, observacao) "
                        "VALUES (%s, 'saida', %s)",
                        (produto_id, f"Saída via venda #{venda_id}"),
                    )
        except ValueError as e:
            st.error(str(e))
            return
        except Exception as e:
            st.error(f"Não foi possível registrar a venda. Nada foi gravado. Erro: {e}")
            return

        extras = []
        if canal == "online":
            extras.append("online, já entregue" if entregue else "online, aguardando entrega")
        if len(pagamentos) > 1:
            extras.append(" + ".join(f"{forma} {brl(valor)}" for forma, valor in pagamentos))
        if fiado:
            extras.append(f"fiado para {cliente}")
        st.session_state["venda_sucesso"] = (
            f"Venda #{venda_id} registrada"
            + (f" com data de {fmt_data(data_venda)}" if venda_retroativa else "")
            + f" — {len(selecionados)} peça(s), "
            f"total {brl(valor_total)} (desconto de {brl(desconto)})"
            + (f" — {'; '.join(extras)}." if extras else ".")
        )
        st.session_state.venda_version += 1
        st.session_state["venda_sacola"] = {}
        rascunhos.apagar("venda_sacola")
        st.rerun()


def _escolher_pecas(df_estoque, sacola, versao_sacola, preco):
    """Pesquisa e tabela das peças em estoque; marcar uma peça a coloca na sacola."""
    busca = st.text_input(
        "Buscar peça (por código/ID, descrição ou marca)",
        placeholder="ex: 42, camisa azul, Farm",
        help="O código é o número que está na etiqueta. Dá para digitar vários de uma vez: 12, 15, 20. "
             "As peças marcadas continuam na sacola quando você pesquisa outra coisa.",
        key=f"venda_busca_{st.session_state.venda_version}",
    )
    # cada pesquisa nova abre a tabela "limpa", preenchida a partir da sacola
    if st.session_state.get("venda_ultima_busca") != busca:
        st.session_state["venda_ultima_busca"] = busca
        st.session_state["venda_busca_n"] = st.session_state.get("venda_busca_n", 0) + 1

    if busca:
        termo = busca.strip()
        mascara = (
            df_estoque["descricao"].str.contains(termo, case=False, na=False, regex=False)
            | df_estoque["marca"].str.contains(termo, case=False, na=False, regex=False)
        )
        # números (com ou sem #, separados por vírgula/espaço) filtram pelo código da peça
        codigos = [t.lstrip("#") for t in re.split(r"[\s,;]+", termo) if t]
        if codigos and all(c.isdigit() for c in codigos):
            mascara |= df_estoque["id"].isin({int(c) for c in codigos})
        df_estoque = df_estoque[mascara].reset_index(drop=True)

    if df_estoque.empty:
        st.warning("Nenhuma peça em estoque bate com essa busca.")
        return
    editado = st.data_editor(
        df_estoque,
        width="stretch",
        height=ALTURA_SACOLA - 86,
        hide_index=True,
        disabled=["id", "descricao", "marca", "tipo_peca", "tamanho", "preco_venda"],
        key=(
            f"editor_venda_{st.session_state.venda_version}_{versao_sacola}_"
            f"{st.session_state.get('venda_busca_n', 0)}"
        ),
        column_order=["vender", "id", "descricao", "marca", "tamanho", "preco_venda", "tipo_peca"],
        column_config={
            "vender": st.column_config.CheckboxColumn("Vender?", width="small"),
            "id": st.column_config.NumberColumn("Código", format="%d", width="small"),
            "descricao": st.column_config.TextColumn("Descrição"),
            "marca": st.column_config.TextColumn("Marca", width="small"),
            "tamanho": st.column_config.TextColumn("Tam.", width="small"),
            "preco_venda": st.column_config.NumberColumn("Preço (R$)", format="%.2f", width="small"),
            "tipo_peca": st.column_config.TextColumn("Tipo"),
        },
    )
    # atualiza a sacola só com as peças que estão na tela; as outras ficam como estão
    for _, linha in editado.iterrows():
        pid = int(linha["id"])
        if not bool(linha["vender"]):
            sacola.pop(pid, None)
        elif pid not in sacola:
            sacola[pid] = preco(linha["preco_venda"], 0)


def _mostrar_sacola(sacola, produto_por_id, versao_sacola):
    """Peças escolhidas: ajuste do preço vendido de cada uma e botão de tirar."""
    nova = dict(sacola)
    with st.container(border=True, height=ALTURA_SACOLA, key="venda_sacola_caixa"):
        topo, limpar = st.columns([3, 2], vertical_alignment="center")
        topo.markdown(f"**Sacola — {len(sacola)} peça(s)**")
        if not sacola:
            st.caption("Marque as peças vendidas na tabela ao lado. Elas ficam aqui mesmo quando você "
                       "pesquisa outra peça, e dá para ajustar o preço de cada uma.")
            return
        if limpar.button("Esvaziar", icon=":material/delete:", type="tertiary", key="venda_esvaziar"):
            nova = {}
        for pid, valor in sacola.items():
            peca = produto_por_id[pid]
            c_nome, c_preco, c_tirar = st.columns([5, 4, 1], vertical_alignment="center")
            detalhes = " · ".join(str(x) for x in (peca["marca"], peca["tamanho"]) if x)
            c_nome.markdown(f"**#{pid}** {peca['descricao']}" + (f"  \n:gray[{detalhes}]" if detalhes else ""))
            # a chave leva o preço: se ele mudar por outro caminho, o campo acompanha
            digitado = c_preco.number_input(
                "Preço vendido (R$)", min_value=0.0, step=0.01, format="%.2f", value=float(valor),
                key=f"sacola_preco_{st.session_state.venda_version}_{pid}_{valor}", label_visibility="collapsed",
            )
            if c_tirar.button("", icon=":material/close:", type="tertiary", key=f"sacola_tirar_{pid}",
                              help="Tirar da sacola"):
                nova.pop(pid, None)
            elif pid in nova:
                nova[pid] = float(digitado)
    if nova != sacola:
        # mudou pela sacola: refaz a tela para a tabela das peças mostrar o mesmo
        st.session_state["venda_sacola"] = nova
        st.session_state["venda_sacola_versao"] = versao_sacola + 1
        refazer_aba()


# ----------------------------------------------------------------
# Histórico de vendas (com filtros e exportação)
# ----------------------------------------------------------------
def _filtrar_vendas(vendas, itens, busca, formas, canais, entregas):
    """Aplica os filtros da tela. Número busca pelo nº da venda ou código da peça;
    texto, pela cliente, peça ou marca."""
    termo = busca.strip()
    if termo:
        numeros = [t.lstrip("#") for t in re.split(r"[\s,;]+", termo) if t]
        if numeros and all(n.isdigit() for n in numeros):
            alvo = {int(n) for n in numeros}
            achadas = alvo | {i["venda_id"] for i in itens if i["produto_id"] in alvo}
        else:
            t = termo.casefold()
            achadas = {v["id"] for v in vendas if t in v["cliente"].casefold()} | {
                i["venda_id"] for i in itens
                if t in (i["descricao"] or "").casefold() or t in (i["marca"] or "").casefold()
            }
        vendas = [v for v in vendas if v["id"] in achadas]
    if formas:
        vendas = [v for v in vendas if set(v["lista_formas"]) & set(formas)]
    if canais:
        vendas = [v for v in vendas if v["canal"] in canais]
    if entregas:
        vendas = [v for v in vendas if v["entrega"] in entregas]
    return vendas


def historico_vendas():
    hoje = hoje_brasil()
    c1, c2, c3, c4, c5 = st.columns([3, 3, 2, 2, 2])
    periodo = c1.date_input("Período", value=(hoje - timedelta(days=90), hoje), format="DD/MM/YYYY",
                            key="hist_periodo")
    busca = c2.text_input("Buscar", placeholder="cliente, peça, marca ou nº", key="hist_busca",
                          help="Nome da cliente, descrição ou marca da peça, nº da venda ou código da peça.")
    formas = c3.multiselect("Pagamento", FORMAS_VENDA, key="hist_formas", placeholder="Todos")
    canais = c4.multiselect("Canal", ["Loja", "Online"], key="hist_canais", placeholder="Todos")
    entregas = c5.multiselect("Entrega", ["Entregue", "Não entregue"], key="hist_entregas", placeholder="Todas",
                              help="Só as vendas online têm entrega.")
    if len(periodo) != 2:
        st.info("Selecione a data inicial e a final do período.")
        return
    inicio, fim = periodo

    vendas, itens = historico(inicio, fim)
    vendas = _filtrar_vendas(vendas, itens, busca, formas, canais, entregas)
    if not vendas:
        st.info("Nenhuma venda com esses filtros.")
        return
    ids = {v["id"] for v in vendas}
    itens = [i for i in itens if i["venda_id"] in ids]
    total = sum((v["valor_total"] for v in vendas), dec(0))
    devolvido = sum((v["devolvido"] for v in vendas), dec(0))

    resumo, baixar = st.columns([4, 1], vertical_alignment="center")
    resumo.markdown(
        f"**{len(vendas)}** venda(s) · **{len(itens)}** peça(s) · total **{brl(total)}**"
        + (f" · devolvido **{brl(devolvido)}**" if devolvido else "")
    )
    baixar.download_button(
        "Exportar xlsx", data=gerar_excel_vendas(vendas, itens), icon=":material/download:",
        file_name=f"vendas_{inicio}_a_{fim}.xlsx", key="hist_exportar", on_click="ignore", width="stretch",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    tabela = pd.DataFrame(
        [
            {
                "Venda": v["id"],
                "Data": v["data"],
                "Cliente": v["cliente"],
                "Peças": v["pecas"],
                "Forma de pagamento": v["forma"],
                "Canal": v["canal"],
                "Entrega": v["entrega"],
                "Desconto": float(v["desconto"]),
                "Valor total": float(v["valor_total"]),
                "Devolvido": float(v["devolvido"]),
                "Tipo de receita": v["tipo_receita"],
            }
            for v in vendas
        ]
    )
    # valores continuam números (a tabela ordena certo), só o texto mostrado é em reais
    st.dataframe(
        tabela.style.format({"Desconto": brl, "Valor total": brl, "Devolvido": lambda x: brl(x) if x else "—"}),
        width="stretch",
        height=460,
        hide_index=True,
        column_config={
            "Venda": st.column_config.NumberColumn(format="#%d", width="small"),
            "Data": st.column_config.DateColumn(format="DD/MM/YYYY", width="small"),
            "Peças": st.column_config.TextColumn(width="medium"),
        },
    )


# ----------------------------------------------------------------
# Devolução de peças
# ----------------------------------------------------------------
def registrar_devolucao_tela():
    st.caption(
        "Encontre a venda, marque as peças devolvidas e o valor "
        "devolvido a ela. As peças voltam para o estoque e o valor sai da receita na data da devolução."
    )
    _mensagem("devolucao_sucesso")
    versao = st.session_state.setdefault("devolucao_versao", 0)
    hoje = hoje_brasil()

    col_busca, col_periodo = st.columns([2, 1])
    busca = col_busca.text_input(
        "Buscar venda (nº da venda, código da peça ou nome da cliente)",
        placeholder="ex: 35, Maria",
        key=f"dev_busca_{versao}",
    )
    periodo = col_periodo.date_input(
        "Vendas feitas entre", value=(hoje - timedelta(days=90), hoje), format="DD/MM/YYYY",
        key=f"dev_periodo_{versao}",
    )
    if not isinstance(periodo, (tuple, list)) or len(periodo) != 2:
        st.info("Selecione a data inicial e a final.")
        return
    inicio, fim = periodo

    itens = itens_vendidos(inicio, fim)
    termo = busca.strip()
    if termo:
        numeros = [t.lstrip("#") for t in re.split(r"[\s,;]+", termo) if t]
        if numeros and all(n.isdigit() for n in numeros):
            alvo = {int(n) for n in numeros}
            vendas_ok = {i["venda_id"] for i in itens if i["venda_id"] in alvo or i["produto_id"] in alvo}
        else:
            t = termo.casefold()
            vendas_ok = {
                i["venda_id"] for i in itens
                if t in (i["cliente"] or "").casefold()
                or t in (i["descricao"] or "").casefold()
                or t in (i["marca"] or "").casefold()
            }
        itens = [i for i in itens if i["venda_id"] in vendas_ok]

    por_venda = {}
    for i in itens:
        por_venda.setdefault(i["venda_id"], []).append(i)
    # só vendas que ainda têm peça para devolver
    por_venda = {v: its for v, its in por_venda.items() if any(not i["devolucao_id"] for i in its)}
    if not por_venda:
        st.info("Nenhuma venda com peças para devolver nesse filtro.")
    else:
        opcoes = {}
        for venda_id, its in por_venda.items():
            primeiro = its[0]
            rotulo = (
                f"Venda #{venda_id} — {fmt_data(primeiro['data_venda'])} — "
                f"{primeiro['cliente'] or 'cliente não informada'} — {len(its)} peça(s) — {brl(primeiro['valor_total'])}"
            )
            if any(i["devolucao_id"] for i in its):
                rotulo += " — já tem devolução"
            opcoes[rotulo] = venda_id
        escolha = st.selectbox("Venda", list(opcoes), key=f"dev_venda_{versao}_{termo}_{inicio}_{fim}")
        venda_id = opcoes[escolha]
        _formulario_devolucao(venda_id, por_venda[venda_id], versao, hoje)


def _formulario_devolucao(venda_id, itens_venda, versao, hoje):
    venda = itens_venda[0]
    sugeridos = valores_sugeridos(itens_venda, venda["valor_total"])
    disponiveis = [i for i in itens_venda if not i["devolucao_id"]]
    devolvidas = [i for i in itens_venda if i["devolucao_id"]]

    if venda["desconto"]:
        st.caption(
            f"Esta venda teve desconto de {brl(venda['desconto'])}: o valor sugerido de cada peça "
            "já desconta a parte dela no desconto. Dá para ajustar."
        )
    editado = st.data_editor(
        pd.DataFrame(
            [
                {
                    "item_venda_id": i["item_venda_id"],
                    "devolver": len(disponiveis) == 1,
                    "codigo": i["produto_id"],
                    "descricao": i["descricao"],
                    "marca": i["marca"] or "",
                    "tamanho": i["tamanho"] or "",
                    "preco_vendido": float(i["preco_vendido"] or 0),
                    "valor_devolver": float(sugeridos[i["item_venda_id"]]),
                }
                for i in disponiveis
            ]
        ),
        hide_index=True,
        width="stretch",
        disabled=["codigo", "descricao", "marca", "tamanho", "preco_vendido"],
        key=f"dev_itens_{versao}_{venda_id}",
        column_order=["devolver", "codigo", "descricao", "marca", "tamanho", "preco_vendido", "valor_devolver"],
        column_config={
            "item_venda_id": None,
            "devolver": st.column_config.CheckboxColumn("Devolver?"),
            "codigo": st.column_config.NumberColumn("Código", format="%d"),
            "descricao": st.column_config.TextColumn("Descrição"),
            "marca": st.column_config.TextColumn("Marca"),
            "tamanho": st.column_config.TextColumn("Tamanho"),
            "preco_vendido": st.column_config.NumberColumn("Preço vendido (R$)", format="%.2f"),
            "valor_devolver": st.column_config.NumberColumn(
                "Valor devolvido (R$)", min_value=0.0, step=0.01, format="%.2f",
                help="Quanto volta para a cliente por esta peça (0 se for troca sem reembolso).",
            ),
        },
    )
    if devolvidas:
        st.caption("Já devolvidas antes: " + ", ".join(f"#{i['produto_id']} {i['descricao']}" for i in devolvidas))

    marcadas = editado[editado["devolver"] == True]  # noqa: E712
    col1, col2 = st.columns(2)
    data_devolucao = col1.date_input(
        "Data da devolução", value=hoje, min_value=venda["data_venda"], max_value=hoje,
        format="DD/MM/YYYY", key=f"dev_data_{versao}_{venda_id}",
    )
    forma = col2.selectbox("Como o valor foi devolvido", FORMAS_REEMBOLSO, key=f"dev_forma_{versao}_{venda_id}")
    conta_reembolso, erro_conta = None, None
    if forma in FORMA_PADRAO_REEMBOLSO:
        contas_fin, padroes_fin = carregar_contas_e_padroes()
        conta_reembolso, erro_conta = seletor_conta(
            FORMA_PADRAO_REEMBOLSO[forma], contas_fin, padroes_fin, f"dev_conta_{versao}_{venda_id}",
            rotulo="Saiu de", coluna=col2,
        )
    motivo = st.text_input("Motivo (opcional)", placeholder="ex: não serviu, defeito", key=f"dev_motivo_{versao}_{venda_id}")

    total = sum((dec(v) for v in marcadas["valor_devolver"].fillna(0)), dec(0))
    ja_devolvido = dec(ja_devolvido_por_venda([venda_id]).get(venda_id, 0))
    limite = dec(venda["valor_total"]) - ja_devolvido
    m1, m2 = st.columns(2)
    m1.metric("Peças devolvidas", len(marcadas))
    m2.metric("Valor devolvido à cliente", brl(total))

    erro = None
    if marcadas["valor_devolver"].isna().any():
        erro = "Informe o valor devolvido de cada peça marcada (pode ser 0)."
    elif total > limite:
        erro = f"O valor devolvido ({brl(total)}) passa do que ainda pode ser devolvido desta venda ({brl(limite)})."
    elif erro_conta and total > 0:
        erro = erro_conta.replace("entrou o pagamento em", "saiu o reembolso em")
    if erro:
        st.error(erro)

    if st.button(
        "Registrar devolução", type="primary", disabled=marcadas.empty or bool(erro),
        key=f"dev_registrar_{versao}_{venda_id}",
    ):
        try:
            devolucao_id = registrar_devolucao(
                venda_id,
                [(int(r["item_venda_id"]), dec(r["valor_devolver"])) for _, r in marcadas.iterrows()],
                data_devolucao, forma, motivo.strip(), st.session_state.get("usuario"),
                conta_financeira_id=conta_reembolso if total > 0 else None,
            )
        except DevolucaoInvalidaError as e:
            st.error(str(e))
        except Exception as e:
            st.error(f"Não foi possível registrar a devolução. Nada foi gravado. Erro: {e}")
        else:
            st.session_state["devolucao_sucesso"] = (
                f"Devolução #{devolucao_id} registrada: {len(marcadas)} peça(s) de volta ao estoque "
                f"({', '.join('#' + str(int(c)) for c in marcadas['codigo'])}), {brl(total)} devolvidos."
            )
            st.session_state["devolucao_versao"] = versao + 1
            st.rerun()


def devolucoes_feitas():
    _mensagem("devolucao_sucesso")
    recentes = devolucoes_recentes()
    if not recentes:
        st.info("Nenhuma devolução registrada ainda.")
        return
    st.dataframe(
        [
            {
                "Devolução": f"#{d['id']}",
                "Data": fmt_data(d["data"]),
                "Venda": f"#{d['venda_id']}",
                "Cliente": d["cliente"] or "",
                "Peças (código)": d["pecas"],
                "Valor devolvido": brl(d["valor_devolvido"]),
                "Forma": d["forma_reembolso"],
                "Motivo": d["motivo"] or "",
                "Registrada por": d["criado_por"] or "",
            }
            for d in recentes
        ],
        width="stretch",
        hide_index=True,
    )
    canceláveis = {
        f"Devolução #{d['id']} — venda #{d['venda_id']} — peças {d['pecas']} — {brl(d['valor_devolvido'])}": d["id"]
        for d in recentes if d["pode_cancelar"]
    }
    if canceláveis:
        with st.expander("Cancelar uma devolução registrada por engano"):
            st.caption("As peças voltam a constar como vendidas. Não dá para cancelar se alguma já foi vendida de novo.")
            escolha = st.selectbox("Devolução", list(canceláveis), key="dev_cancelar_sel")
            if st.button("Cancelar devolução", key="dev_cancelar_btn"):
                try:
                    cancelar_devolucao(canceláveis[escolha])
                except DevolucaoInvalidaError as e:
                    st.error(str(e))
                else:
                    st.session_state["devolucao_sucesso"] = "Devolução cancelada; as peças voltaram a constar como vendidas."
                    st.rerun()


def _tabela_pecas_fiado(itens):
    st.dataframe(
        [
            {
                "Venda": f"#{i['venda_id']}" + (" (parte em fiado)" if i["fiado_parcial"] else ""),
                "Data": fmt_data(i["data"]),
                "Código": i["produto_id"],
                "Peça": i["descricao"],
                "Marca": i["marca"] or "",
                "Tamanho": i["tamanho"] or "",
                "Preço": brl(i["preco_vendido"] or 0),
                "Situação": "Devolvida" if i["devolvida"] else ("Em aberto" if i["em_aberto"] else "Quitada"),
            }
            for i in itens
        ],
        width="stretch",
        hide_index=True,
        column_config={"Código": st.column_config.NumberColumn("Código", format="%d")},
    )


# ----------------------------------------------------------------
# Cliente fiel (fiado)
# ----------------------------------------------------------------
def fiado_em_aberto():
    hoje = hoje_brasil()
    em_aberto = vendas_fiado_em_aberto()
    por_cliente = resumo_por_cliente(em_aberto)
    total = sum((v["saldo"] for v in em_aberto), dec(0))
    c1, c2, c3 = st.columns(3)
    with c1.container(border=True):
        st.metric("Total a receber", brl(total))
    with c2.container(border=True):
        st.metric("Clientes devendo", len(por_cliente), help=f"{len(em_aberto)} venda(s) em aberto")
    with c3.container(border=True):
        st.metric("Recebido este mês", brl(recebido_no_periodo(hoje.replace(day=1), hoje)))

    if not em_aberto:
        st.success("Nenhuma venda fiado em aberto.")
    else:
        st.dataframe(
            [
                {
                    "Cliente": g["cliente"],
                    "Vendas em aberto": g["vendas"],
                    "Deve": brl(g["saldo"]),
                    "Compra mais antiga": fmt_data(g["mais_antiga"]),
                    "Dias em aberto": (hoje - g["mais_antiga"]).days,
                }
                for g in por_cliente
            ],
            width="stretch",
            hide_index=True,
        )


def fiado_receber():
    st.caption("Quando a cliente pagar (tudo ou uma parte), registre aqui: o valor abate primeiro as compras "
               "mais antigas dela.")
    _mensagem("fiado_sucesso")
    versao = st.session_state.setdefault("fiado_versao", 0)
    hoje = hoje_brasil()

    em_aberto = vendas_fiado_em_aberto()
    por_cliente = resumo_por_cliente(em_aberto)
    if not em_aberto:
        st.success("Nenhuma venda fiado em aberto.")
    else:
        opcoes = {f"{g['cliente']} — deve {brl(g['saldo'])}": g for g in por_cliente}
        escolha = st.selectbox("Cliente", list(opcoes), key=f"fiado_cliente_{versao}")
        g = opcoes[escolha]
        vendas_cliente = [v for v in em_aberto if chave_cliente(v["cliente"]) == chave_cliente(g["cliente"])]
        col1, col2, col3 = st.columns(3)
        valor = col1.number_input(
            "Valor pago (R$)", min_value=0.0, max_value=float(g["saldo"]), value=float(g["saldo"]),
            step=0.01, format="%.2f", key=f"fiado_valor_{versao}_{escolha}",
        )
        data_pagto = col2.date_input("Data do pagamento", value=hoje, max_value=hoje, format="DD/MM/YYYY",
                                     key=f"fiado_data_{versao}")
        forma = col3.selectbox("Forma", FORMAS_RECEBIMENTO, key=f"fiado_forma_{versao}")
        contas_fin, padroes_fin = carregar_contas_e_padroes()
        col_conta, col_obs = st.columns(2)
        conta_receb, erro_conta = seletor_conta(forma, contas_fin, padroes_fin, f"fiado_conta_{versao}", coluna=col_conta)
        obs = col_obs.text_input("Observação (opcional)", key=f"fiado_obs_{versao}")

        partes = distribuir_pagamento(vendas_cliente, valor) if valor > 0 else []
        saldo_por_venda = {v["id"]: v["saldo"] for v in vendas_cliente}
        abatido = dict(partes)
        st.dataframe(
            [
                {
                    "Venda": f"#{v['id']}",
                    "Data": fmt_data(v["data"]),
                    "Valor da venda": brl(v["valor_total"]),
                    "Em fiado": brl(v["valor_fiado"]),
                    "Já pago / devolvido": brl(dec(v["recebido"]) + dec(v["devolvido"])),
                    "Devia": brl(saldo_por_venda[v["id"]]),
                    "Este pagamento": brl(abatido.get(v["id"], 0)) if abatido.get(v["id"]) else "—",
                    "Fica devendo": brl(saldo_por_venda[v["id"]] - abatido.get(v["id"], dec(0))),
                }
                for v in vendas_cliente
            ],
            width="stretch",
            hide_index=True,
        )
        pecas_abertas = [i for i in pecas_fiado_da_cliente(g["cliente"]) if i["em_aberto"]]
        if pecas_abertas:
            with st.popover(f"Ver as {len(pecas_abertas)} peça(s) dessas vendas"):
                _tabela_pecas_fiado(pecas_abertas)

        if erro_conta and valor > 0:
            st.info(erro_conta)
        if st.button("Registrar pagamento", type="primary", disabled=valor <= 0 or bool(erro_conta),
                     key=f"fiado_registrar_{versao}"):
            try:
                feitas = registrar_recebimento(
                    g["cliente"], valor, data_pagto, forma, obs.strip(), st.session_state.get("usuario"),
                    conta_financeira_id=conta_receb,
                )
            except RecebimentoInvalidoError as e:
                st.error(str(e))
            else:
                restante = g["saldo"] - dec(valor)
                st.session_state["fiado_sucesso"] = (
                    f"Pagamento de {brl(valor)} de {g['cliente']} registrado "
                    f"(vendas {', '.join('#' + str(vid) for vid, _ in feitas)}). "
                    + (f"Ainda deve {brl(restante)}." if restante > 0 else "Tudo quitado!")
                )
                st.session_state["fiado_versao"] = versao + 1
                st.rerun()


def fiado_pecas():
    todas_clientes = clientes_fiel()
    if not todas_clientes:
        st.info("Nenhuma venda no fiado ainda.")
    else:
        st.caption("Todas as peças que a cliente levou no fiado, das vendas em aberto e das já quitadas.")
        cliente_hist = st.selectbox("Cliente", todas_clientes, index=None, placeholder="Escolha a cliente",
                                    key="fiado_hist_cliente")
        if cliente_hist:
            itens_hist = pecas_fiado_da_cliente(cliente_hist)
            if not itens_hist:
                st.info("Nenhuma peça encontrada.")
            else:
                ativas = [i for i in itens_hist if not i["devolvida"]]
                st.caption(
                    f"{len(ativas)} peça(s), {brl(sum(dec(i['preco_vendido'] or 0) for i in ativas))} "
                    f"em {len({i['venda_id'] for i in itens_hist})} venda(s)"
                    + (f"; {len(itens_hist) - len(ativas)} devolvida(s)." if len(ativas) < len(itens_hist) else ".")
                )
                _tabela_pecas_fiado(itens_hist)


def fiado_recebidos():
    _mensagem("fiado_sucesso")
    recentes = recebimentos_recentes()
    if not recentes:
        st.info("Nenhum pagamento de fiado registrado ainda.")
    else:
        st.dataframe(
            [
                {
                    "Data": fmt_data(r["data"]),
                    "Cliente": r["cliente"],
                    "Valor": brl(r["valor"]),
                    "Forma": r["forma"],
                    "Vendas": r["vendas"],
                    "Observação": r["observacao"] or "",
                    "Registrado por": r["criado_por"] or "",
                }
                for r in recentes
            ],
            width="stretch",
            hide_index=True,
        )
        with st.expander("Excluir um pagamento registrado por engano"):
            st.caption("O valor volta a constar como devido pela cliente.")
            opcoes_rec = {
                f"{fmt_data(r['data'])} — {r['cliente']} — {brl(r['valor'])} ({r['vendas']})": r["lote"]
                for r in recentes
            }
            escolha_rec = st.selectbox("Pagamento", list(opcoes_rec), key="fiado_excluir_sel")
            if st.button("Excluir pagamento", key="fiado_excluir_btn"):
                excluir_recebimento(opcoes_rec[escolha_rec])
                st.session_state["fiado_sucesso"] = "Pagamento excluído."
                st.rerun()


# ----------------------------------------------------------------
# Entregas das vendas online
# ----------------------------------------------------------------
def entregas_pendentes():
    _mensagem("entrega_sucesso")
    versao = st.session_state.setdefault("entrega_versao", 0)
    hoje = hoje_brasil()

    pendentes = vendas_online(entregue=False)
    if not pendentes:
        st.success("Nenhuma venda online aguardando entrega.")
    else:
        st.metric("Aguardando entrega", len(pendentes), help=f"Somando {brl(sum(dec(v['valor_total']) for v in pendentes))}")
        editado = st.data_editor(
            pd.DataFrame(
                [
                    {
                        "id": v["id"],
                        "entregar": False,
                        "venda": f"#{v['id']}",
                        "data": fmt_data(v["data"]),
                        "dias": (hoje - v["data"]).days,
                        "cliente": v["cliente"] or "",
                        "pecas": v["pecas"] or "",
                        "valor": float(v["valor_total"]),
                    }
                    for v in pendentes
                ]
            ),
            hide_index=True,
            width="stretch",
            num_rows="fixed",
            disabled=["venda", "data", "dias", "cliente", "pecas", "valor"],
            key=f"entregas_{versao}",
            column_config={
                "id": None,
                "entregar": st.column_config.CheckboxColumn("Entregue?"),
                "venda": st.column_config.TextColumn("Venda"),
                "data": st.column_config.TextColumn("Data da venda"),
                "dias": st.column_config.NumberColumn("Dias esperando", format="%d"),
                "cliente": st.column_config.TextColumn("Cliente"),
                "pecas": st.column_config.TextColumn("Peças", width="large"),
                "valor": st.column_config.NumberColumn("Valor (R$)", format="%.2f"),
            },
        )
        marcadas = [int(i) for i in editado.loc[editado["entregar"] == True, "id"]]  # noqa: E712
        data_entrega = st.date_input("Data da entrega", value=hoje, max_value=hoje, format="DD/MM/YYYY",
                                     key=f"entrega_data_{versao}")
        if st.button(
            f"Marcar {len(marcadas)} como entregue(s)" if marcadas else "Marcar como entregue",
            type="primary", disabled=not marcadas, key=f"entrega_btn_{versao}",
        ):
            feitas = marcar_entregues(marcadas, data_entrega)
            st.session_state["entrega_sucesso"] = f"{feitas} venda(s) marcada(s) como entregue(s)."
            st.session_state["entrega_versao"] = versao + 1
            st.rerun()


def entregas_feitas():
    _mensagem("entrega_sucesso")
    entregues = vendas_online(entregue=True, limite=30)
    if not entregues:
        st.info("Nenhuma venda online entregue ainda.")
    else:
        st.dataframe(
            [
                {
                    "Venda": f"#{v['id']}",
                    "Data da venda": fmt_data(v["data"]),
                    "Entregue em": fmt_data(v["data_entrega"]),
                    "Cliente": v["cliente"] or "",
                    "Peças": v["pecas"] or "",
                    "Valor": brl(v["valor_total"]),
                }
                for v in entregues
            ],
            width="stretch",
            hide_index=True,
        )
        with st.expander("Marcou como entregue por engano?"):
            opcoes = {f"Venda #{v['id']} — {v['cliente'] or 'sem cliente'} — entregue em {fmt_data(v['data_entrega'])}": v["id"] for v in entregues}
            escolha = st.selectbox("Venda", list(opcoes), key="entrega_desfazer_sel")
            if st.button("Voltar para não entregue", key="entrega_desfazer_btn"):
                desfazer_entrega(opcoes[escolha])
                st.session_state["entrega_sucesso"] = "A venda voltou para a lista de entregas pendentes."
                st.rerun()
