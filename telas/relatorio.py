"""Financeiro › Relatório (ver menu.py)."""

from io import BytesIO

import pandas as pd
import streamlit as st

from db import run_query
from formatacao import brl, hoje_brasil
from controle_vendas import vendas_fiado_em_aberto

SECOES = ["Resumo", "Contas em aberto", "Por conta", "Últimos 6 meses", "Exportar"]


def relatorio():
    hoje = hoje_brasil()
    secao = st.segmented_control("Seção", SECOES, default=SECOES[0], required=True, key="rel_secao",
                                 label_visibility="collapsed")
    if secao == "Contas em aberto":
        _contas_em_aberto()
        return
    if secao == "Últimos 6 meses":
        _tendencia(hoje)
        return

    col1, col2 = st.columns(2)
    data_inicio = col1.date_input("De", value=hoje.replace(day=1), format="DD/MM/YYYY", key="rel_de")
    data_fim = col2.date_input("Até", value=hoje, format="DD/MM/YYYY", key="rel_ate")
    if data_inicio > data_fim:
        st.error("A data inicial não pode ser depois da data final.")
        return

    receita_resumo = run_query(
        """
        SELECT COUNT(*) AS qtd, COALESCE(SUM(valor_total), 0) AS liquida,
               COALESCE(SUM(desconto), 0) AS descontos
        FROM venda
        WHERE data_venda::date BETWEEN %s AND %s
        """,
        (data_inicio, data_fim),
    )[0]

    cpv_total = run_query(
        """
        SELECT COALESCE(SUM(p.preco_custo), 0) AS total
        FROM item_venda iv
        JOIN venda v ON v.id = iv.venda_id
        JOIN produto p ON p.id = iv.produto_id
        WHERE v.data_venda::date BETWEEN %s AND %s
        """,
        (data_inicio, data_fim),
    )[0]["total"]

    despesas_resumo = run_query(
        """
        SELECT COUNT(*) AS qtd, COALESCE(SUM(valor), 0) AS total
        FROM despesa
        WHERE data BETWEEN %s AND %s
        """,
        (data_inicio, data_fim),
    )[0]

    # devoluções entram na data da devolução: tiram receita e devolvem o custo da peça
    devolucoes_resumo = run_query(
        """
        SELECT (SELECT COUNT(*) FROM devolucao WHERE data BETWEEN %s AND %s) AS qtd,
               (SELECT COALESCE(SUM(valor_devolvido), 0) FROM devolucao WHERE data BETWEEN %s AND %s) AS valor,
               (SELECT COALESCE(SUM(p.preco_custo), 0)
                  FROM devolucao d
                  JOIN devolucao_item di ON di.devolucao_id = d.id
                  JOIN produto p ON p.id = di.produto_id
                 WHERE d.data BETWEEN %s AND %s) AS custo
        """,
        (data_inicio, data_fim, data_inicio, data_fim, data_inicio, data_fim),
    )[0]

    devolucoes_valor = float(devolucoes_resumo["valor"])
    receita_liquida = float(receita_resumo["liquida"]) - devolucoes_valor
    cpv = float(cpv_total) - float(devolucoes_resumo["custo"])
    despesas_total = float(despesas_resumo["total"])
    margem_bruta = receita_liquida - cpv
    margem_pct = (margem_bruta / receita_liquida * 100) if receita_liquida else 0.0
    resultado_liquido = margem_bruta - despesas_total

    # receita da planilha antiga (sem custo/despesa registrados)
    historico_resumo = run_query(
        """
        SELECT COUNT(*) AS qtd, COALESCE(SUM(valor), 0) AS total
        FROM venda_historica
        WHERE data_venda BETWEEN %s AND %s
        """,
        (data_inicio, data_fim),
    )[0]

    receita_historica = float(historico_resumo["total"])
    receita_total_periodo = receita_liquida + receita_historica

    if secao == "Resumo":
        col1, col2, col3, col4, col5 = st.columns(5)
        col1.metric("Receita líquida", brl(receita_liquida), f"{receita_resumo['qtd']} venda(s)", border=True, delta_color="off")
        col2.metric("Custo das peças vendidas", brl(cpv), border=True, height="stretch")
        col3.metric("Margem bruta", brl(margem_bruta), f"{margem_pct:.1f}%", border=True, delta_color="off")
        col4.metric("Despesas", brl(despesas_total), f"{despesas_resumo['qtd']} lançamento(s)", border=True, delta_color="off")
        col5.metric("Resultado líquido", brl(resultado_liquido), border=True, height="stretch")

        st.caption(
            f"Descontos concedidos no período: {brl(receita_resumo['descontos'])}. "
            f"Devoluções no período: {devolucoes_resumo['qtd']} ({brl(devolucoes_valor)} devolvidos às clientes), "
            "já descontadas da receita e do custo acima."
        )
        col1, col2 = st.columns(2)
        col1.metric(
            "Receita histórica (planilha migrada)",
            brl(receita_historica),
            f"{historico_resumo['qtd']} venda(s)",
            border=True, delta_color="off",
        )
        col2.metric("Receita total do período", brl(receita_total_periodo), border=True, height="stretch")
        st.caption(
            "A receita histórica veio da planilha antiga e não tem custo de peça nem "
            "despesa associada registrados — por isso a margem bruta e o resultado "
            "líquido acima consideram só as vendas feitas dentro do sistema."
        )
    elif secao == "Por conta":
        col1, col2 = st.columns(2)

        with col1:
            st.markdown("**Receita por tipo**")
            receita_por_tipo = run_query(
                """
                SELECT conta, SUM(total) AS total FROM (
                    SELECT COALESCE(pc.nome, 'Sem classificação') AS conta, v.valor_total AS total
                    FROM venda v
                    LEFT JOIN plano_contas pc ON pc.id = v.plano_conta_id
                    WHERE v.data_venda::date BETWEEN %s AND %s
                    UNION ALL
                    SELECT COALESCE(pc.nome, 'Sem classificação'), -d.valor_devolvido
                    FROM devolucao d
                    JOIN venda v ON v.id = d.venda_id
                    LEFT JOIN plano_contas pc ON pc.id = v.plano_conta_id
                    WHERE d.data BETWEEN %s AND %s
                ) x
                GROUP BY conta
                ORDER BY total DESC
                """,
                (data_inicio, data_fim, data_inicio, data_fim),
            )
            if receita_por_tipo or receita_historica:
                df_receita = pd.DataFrame(receita_por_tipo).set_index("conta") if receita_por_tipo else pd.DataFrame(columns=["total"])
                if not df_receita.empty:
                    df_receita["total"] = df_receita["total"].astype(float)
                if receita_historica:
                    df_receita.loc["Histórico (migrado)"] = receita_historica
                st.bar_chart(df_receita["total"], horizontal=True, color="#1F5C45", height=360)
            else:
                st.info("Sem vendas no período.")

        with col2:
            st.markdown("**Despesas por conta (plano de contas)**")
            despesas_por_conta = run_query(
                """
                SELECT pc.nome || ' (' || pc.subgrupo || ')' AS conta, COALESCE(SUM(d.valor), 0) AS total
                FROM despesa d
                JOIN plano_contas pc ON pc.id = d.plano_conta_id
                WHERE d.data BETWEEN %s AND %s
                GROUP BY conta
                ORDER BY total DESC
                """,
                (data_inicio, data_fim),
            )
            if despesas_por_conta:
                df_despesas = pd.DataFrame(despesas_por_conta).set_index("conta")
                df_despesas["total"] = df_despesas["total"].astype(float)
                st.bar_chart(df_despesas["total"], horizontal=True, color="#D6577A", height=360)
            else:
                st.info("Sem despesas no período.")
    else:
        vendas_detalhe = run_query(
            """
            SELECT v.id, v.data_venda, v.cliente, v.forma_pagamento,
                   (SELECT string_agg(vp.forma || ' ' || replace(vp.valor::text, '.', ','), ' + ' ORDER BY vp.id)
                      FROM venda_pagamento vp WHERE vp.venda_id = v.id) AS valor_por_forma,
                   CASE v.canal WHEN 'online' THEN 'Online' ELSE 'Loja' END AS canal,
                   CASE WHEN v.canal = 'online' THEN CASE WHEN v.entregue THEN 'Entregue' ELSE 'Não entregue' END END AS entrega,
                   v.desconto, v.valor_total,
                   COALESCE(pc.nome, 'Sem classificação') AS tipo_receita
            FROM venda v
            LEFT JOIN plano_contas pc ON pc.id = v.plano_conta_id
            WHERE v.data_venda::date BETWEEN %s AND %s
            ORDER BY v.data_venda
            """,
            (data_inicio, data_fim),
        )
        despesas_detalhe = run_query(
            """
            SELECT d.id, d.data, pc.nome AS categoria, d.descricao, d.valor, d.status_pagamento,
                   CASE WHEN d.parcelamento_id IS NOT NULL
                        THEN d.parcela_numero || '/' || d.parcela_total END AS parcela
            FROM despesa d
            JOIN plano_contas pc ON pc.id = d.plano_conta_id
            WHERE d.data BETWEEN %s AND %s
            ORDER BY d.data
            """,
            (data_inicio, data_fim),
        )
        compras_detalhe = run_query(
            """
            SELECT c.id, tc.nome AS tipo_compra, COALESCE(f.nome, '—') AS fornecedora,
                   c.data_aceite, c.valor_total, c.status, c.data_vencimento, c.data_pagamento
            FROM compra c
            JOIN tipo_compra tc ON tc.id = c.tipo_compra_id
            LEFT JOIN fornecedora f ON f.id = c.fornecedora_id
            WHERE c.data_aceite BETWEEN %s AND %s
            ORDER BY c.data_aceite
            """,
            (data_inicio, data_fim),
        )
        parcelas_detalhe = run_query(
            """
            SELECT p.compra_id AS compra, p.numero || '/' || t.total AS parcela,
                   COALESCE(f.nome, '—') AS fornecedora, tc.nome AS tipo_compra,
                   p.data_vencimento, p.valor, p.status, p.data_pagamento
            FROM compra_parcela p
            JOIN (SELECT compra_id, COUNT(*) AS total FROM compra_parcela GROUP BY compra_id) t ON t.compra_id = p.compra_id
            JOIN compra c ON c.id = p.compra_id
            JOIN tipo_compra tc ON tc.id = c.tipo_compra_id
            LEFT JOIN fornecedora f ON f.id = c.fornecedora_id
            WHERE p.data_vencimento BETWEEN %s AND %s
               OR p.data_pagamento BETWEEN %s AND %s
            ORDER BY p.data_vencimento, p.compra_id, p.numero
            """,
            (data_inicio, data_fim, data_inicio, data_fim),
        )
        devolucoes_detalhe = run_query(
            """
            SELECT d.id AS devolucao, d.data, d.venda_id AS venda, v.cliente,
                   string_agg('#' || di.produto_id::text, ', ' ORDER BY di.produto_id) AS pecas,
                   d.valor_devolvido, d.forma_reembolso, d.motivo
            FROM devolucao d
            JOIN venda v ON v.id = d.venda_id
            JOIN devolucao_item di ON di.devolucao_id = d.id
            WHERE d.data BETWEEN %s AND %s
            GROUP BY d.id, v.cliente
            ORDER BY d.data, d.id
            """,
            (data_inicio, data_fim),
        )
        historico_detalhe = run_query(
            """
            SELECT id, origem, data_venda, cliente, descricao, codigo, valor, forma_pagamento
            FROM venda_historica
            WHERE data_venda BETWEEN %s AND %s
            ORDER BY data_venda
            """,
            (data_inicio, data_fim),
        )

        resumo_df = pd.DataFrame(
            [
                {"indicador": "Receita líquida (sistema)", "valor": receita_liquida},
                {"indicador": "Devoluções (valor devolvido às clientes)", "valor": devolucoes_valor},
                {"indicador": "Custo das peças vendidas", "valor": cpv},
                {"indicador": "Margem bruta", "valor": margem_bruta},
                {"indicador": "Margem bruta (%)", "valor": round(margem_pct, 1)},
                {"indicador": "Despesas", "valor": despesas_total},
                {"indicador": "Resultado líquido", "valor": resultado_liquido},
                {"indicador": "Descontos concedidos", "valor": float(receita_resumo["descontos"])},
                {"indicador": "Receita histórica (planilha migrada)", "valor": receita_historica},
                {"indicador": "Receita total do período", "valor": receita_total_periodo},
            ]
        )

        buffer = BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            resumo_df.to_excel(writer, sheet_name="Resumo", index=False)

            vendas_df = pd.DataFrame(vendas_detalhe or [])
            if not vendas_df.empty and "data_venda" in vendas_df.columns:
                vendas_df["data_venda"] = pd.to_datetime(vendas_df["data_venda"]).dt.tz_localize(None)
            vendas_df.to_excel(writer, sheet_name="Vendas", index=False)

            pd.DataFrame(despesas_detalhe or []).to_excel(writer, sheet_name="Despesas", index=False)
            pd.DataFrame(compras_detalhe or []).to_excel(writer, sheet_name="Compras", index=False)
            pd.DataFrame(parcelas_detalhe or []).to_excel(writer, sheet_name="Parcelas de compras", index=False)
            pd.DataFrame(devolucoes_detalhe or []).to_excel(writer, sheet_name="Devoluções", index=False)
            pd.DataFrame(historico_detalhe or []).to_excel(writer, sheet_name="Histórico", index=False)
        buffer.seek(0)

        st.caption("O arquivo traz, em abas separadas: resumo, vendas, despesas, compras, parcelas, devoluções e "
                   "vendas da planilha antiga do período escolhido.")
        st.download_button(
            "Baixar relatório (Excel)", type="primary", key="rel_baixar", on_click="ignore",
            data=buffer,
            file_name=f"relatorio_enne_brecho_{data_inicio}_a_{data_fim}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )


def _contas_em_aberto():
    st.caption("Situação de hoje: não depende de período.")
    compras_pendentes = run_query(
        "SELECT COUNT(*) AS qtd, COALESCE(SUM(valor), 0) AS total FROM compra_parcela WHERE status = 'pendente'"
    )[0]
    despesas_pendentes = run_query(
        "SELECT COUNT(*) AS qtd, COALESCE(SUM(valor), 0) AS total FROM despesa WHERE status_pagamento = 'pendente'"
    )[0]

    em_fiado = vendas_fiado_em_aberto()
    col1, col2, col3 = st.columns(3)
    col1.metric(
        "A pagar a fornecedoras",
        brl(float(compras_pendentes['total'])),
        f"{compras_pendentes['qtd']} parcela(s)",
        border=True, delta_color="off",
    )
    col2.metric(
        "Despesas pendentes",
        brl(float(despesas_pendentes['total'])),
        f"{despesas_pendentes['qtd']} lançamento(s)",
        border=True, delta_color="off",
    )
    col3.metric(
        "A receber (cliente fiel)",
        brl(float(sum(v['saldo'] for v in em_fiado))),
        f"{len(em_fiado)} venda(s) fiado",
        border=True, delta_color="off",
        help="Vendas em Cliente fiel (fiado) que ainda não foram pagas. Controle em Vendas › Quem está devendo.",
    )


def _tendencia(hoje):
    receita_mensal = run_query(
        """
        SELECT mes, SUM(valor) AS receita FROM (
            SELECT date_trunc('month', data_venda)::date AS mes, valor_total AS valor
            FROM venda
            WHERE data_venda >= date_trunc('month', CURRENT_DATE) - INTERVAL '5 months'
            UNION ALL
            SELECT date_trunc('month', data)::date, -valor_devolvido
            FROM devolucao
            WHERE data >= date_trunc('month', CURRENT_DATE) - INTERVAL '5 months'
        ) x
        GROUP BY 1 ORDER BY 1
        """
    )
    despesas_mensal = run_query(
        """
        SELECT date_trunc('month', data)::date AS mes, COALESCE(SUM(valor), 0) AS despesas
        FROM despesa
        WHERE data >= date_trunc('month', CURRENT_DATE) - INTERVAL '5 months'
        GROUP BY 1 ORDER BY 1
        """
    )
    cpv_mensal = run_query(
        """
        SELECT mes, SUM(custo) AS cpv FROM (
            SELECT date_trunc('month', v.data_venda)::date AS mes, p.preco_custo AS custo
            FROM item_venda iv
            JOIN venda v ON v.id = iv.venda_id
            JOIN produto p ON p.id = iv.produto_id
            WHERE v.data_venda >= date_trunc('month', CURRENT_DATE) - INTERVAL '5 months'
            UNION ALL
            SELECT date_trunc('month', d.data)::date, -p.preco_custo
            FROM devolucao d
            JOIN devolucao_item di ON di.devolucao_id = d.id
            JOIN produto p ON p.id = di.produto_id
            WHERE d.data >= date_trunc('month', CURRENT_DATE) - INTERVAL '5 months'
        ) x
        GROUP BY 1 ORDER BY 1
        """
    )
    receita_historica_mensal = run_query(
        """
        SELECT date_trunc('month', data_venda)::date AS mes, COALESCE(SUM(valor), 0) AS receita_historica
        FROM venda_historica
        WHERE data_venda >= date_trunc('month', CURRENT_DATE) - INTERVAL '5 months'
        GROUP BY 1 ORDER BY 1
        """
    )

    meses_idx = pd.period_range(end=pd.Timestamp(hoje).to_period("M"), periods=6, freq="M")
    tendencia = pd.DataFrame(index=meses_idx)
    tendencia.index.name = "mes"

    for dados, coluna in [
        (receita_mensal, "receita"),
        (despesas_mensal, "despesas"),
        (cpv_mensal, "cpv"),
        (receita_historica_mensal, "receita_historica"),
    ]:
        if dados:
            serie = (
                pd.DataFrame(dados)
                .assign(mes=lambda d: pd.to_datetime(d["mes"]).dt.to_period("M"))
                .set_index("mes")[coluna]
                .astype(float)
            )
            tendencia[coluna] = serie
        else:
            tendencia[coluna] = 0.0

    tendencia = tendencia.fillna(0.0)
    tendencia["receita"] = tendencia["receita"] + tendencia["receita_historica"]
    tendencia["resultado"] = tendencia["receita"] - tendencia["cpv"] - tendencia["despesas"]
    tendencia.index = tendencia.index.strftime("%b/%Y")

    st.bar_chart(tendencia[["receita", "despesas", "resultado"]], stack=False, height=380,
                 color=["#1F5C45", "#F4A6B8", "#D6577A"])
    st.caption(
        "A receita aqui já soma o que veio da planilha migrada com o que foi "
        "registrado no sistema. Despesas e resultado de meses anteriores ao uso "
        "do sistema ficam incompletos, porque a planilha antiga não tinha esse "
        "controle."
    )
