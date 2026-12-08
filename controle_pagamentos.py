"""Abas de pagamento das compras de peças, na página de Compras.

- "Controle de pagamentos (peças)": o que falta pagar (a pagar / em atraso /
  total pago no período), cobranças das fornecedoras e histórico.
- "Pagar fornecedoras" (formulário): dá baixa nas parcelas escolhendo a
  fornecedora, aplicando desconto e combinando até duas formas de pagamento
  (conta bancária, caixa ou crédito na loja). Uma compra à vista tem 1 parcela;
  uma parcelada, várias.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import streamlit as st

from db import transacao
from cobrancas import alertas, excluir_cobranca, historico, nivel, registrar_cobranca
from pagamento_parcial import PagamentoParcialInvalidoError, dividir_parcela_compra
from exportacao_compras import gerar_excel_compras, gerar_pdf_compras
from formatacao import brl as _brl
from formatacao import fmt_data as _fmt_data

# O servidor do Streamlit Cloud roda em UTC: à noite, date.today() já seria
# "amanhã" no Brasil e uma compra que vence hoje apareceria como em atraso.
_FUSO_BRASIL = timezone(timedelta(hours=-3))


class ComprasJaPagasError(Exception):
    """Alguma parcela selecionada já foi paga (por exemplo, pela outra sócia)."""


# ----------------------------------------------------------------
# Helpers de formatação e conversão
# ----------------------------------------------------------------
def _hoje():
    return datetime.now(_FUSO_BRASIL).date()


def _dec(valor):
    """float do number_input -> Decimal com 2 casas (evita 0.1 + 0.2 = 0.30000000000000004)."""
    return Decimal(str(round(float(valor), 2)))


# ----------------------------------------------------------------
# Leitura (tudo numa conexão só, porque as abas do Streamlit rodam a cada interação)
# ----------------------------------------------------------------
_SQL_PENDENTES = """
    SELECT p.id, p.compra_id, p.numero,
           (SELECT COUNT(*) FROM compra_parcela x WHERE x.compra_id = p.compra_id) AS total_parcelas,
           c.fornecedora_id,
           COALESCE(f.nome, '— sem fornecedora —') AS fornecedora,
           tc.nome AS tipo_compra, c.data_aceite, p.data_vencimento, p.valor, c.observacao
    FROM compra_parcela p
    JOIN compra c ON c.id = p.compra_id
    JOIN tipo_compra tc ON tc.id = c.tipo_compra_id
    LEFT JOIN fornecedora f ON f.id = c.fornecedora_id
    WHERE p.status = 'pendente'
    ORDER BY f.nome NULLS LAST, p.data_vencimento, p.compra_id, p.numero
"""

_SQL_CREDITOS = """
    SELECT fornecedora_id,
           SUM(CASE WHEN tipo = 'entrada' THEN valor ELSE -valor END) AS saldo
    FROM credito_loja_movimento
    GROUP BY fornecedora_id
"""

_SQL_CONTAS = "SELECT id, nome, tipo FROM conta_financeira ORDER BY tipo, nome"


def _carregar_para_pagar():
    """Só o que o formulário de pagamento precisa (parcelas em aberto, créditos, contas)."""
    with transacao() as q:
        pendentes = q(_SQL_PENDENTES, fetch=True)
        creditos = q(_SQL_CREDITOS, fetch=True)
        contas = q(_SQL_CONTAS, fetch=True)
    return {
        "pendentes": pendentes,
        "creditos": {c["fornecedora_id"]: c["saldo"] for c in creditos},
        "contas": contas,
    }


def _carregar_dados(hoje, inicio, fim):
    with transacao() as q:
        resumo = q(
            """
            SELECT
                (SELECT COALESCE(SUM(valor), 0) FROM compra_parcela
                  WHERE status = 'pendente' AND data_vencimento BETWEEN %s AND %s
                    AND data_vencimento >= %s) AS a_pagar,
                (SELECT COALESCE(SUM(valor), 0) FROM compra_parcela
                  WHERE status = 'pendente' AND data_vencimento BETWEEN %s AND %s
                    AND data_vencimento < %s) AS em_atraso,
                (SELECT COALESCE(SUM(valor), 0) FROM compra_parcela
                  WHERE status = 'pendente' AND data_vencimento < %s
                    AND data_vencimento NOT BETWEEN %s AND %s) AS atraso_fora_periodo,
                (SELECT COALESCE(SUM(valor_pago), 0) FROM baixa_compra
                  WHERE data_pagamento BETWEEN %s AND %s)
                + (SELECT COALESCE(SUM(valor), 0) FROM compra_parcela
                    WHERE status = 'pago' AND baixa_id IS NULL
                      AND data_pagamento BETWEEN %s AND %s) AS total_pago,
                (SELECT COALESCE(SUM(desconto), 0) FROM baixa_compra
                  WHERE data_pagamento BETWEEN %s AND %s) AS descontos
            """,
            (
                inicio, fim, hoje,
                inicio, fim, hoje,
                hoje, inicio, fim,
                inicio, fim,
                inicio, fim,
                inicio, fim,
            ),
            fetch=True,
        )[0]

        pendentes = q(_SQL_PENDENTES, fetch=True)
        creditos = q(_SQL_CREDITOS, fetch=True)
        contas = q(_SQL_CONTAS, fetch=True)

        compras_periodo = q(
            """
            SELECT c.id, p.numero,
                   (SELECT COUNT(*) FROM compra_parcela x WHERE x.compra_id = p.compra_id) AS total_parcelas,
                   COALESCE(f.nome, '—') AS fornecedora, tc.nome AS tipo_compra,
                   c.data_aceite, p.data_vencimento, p.status, p.data_pagamento, p.valor,
                   -- pagas com desconto: rateia o desconto da baixa entre as parcelas dela
                   CASE WHEN p.baixa_id IS NULL THEN p.valor
                        WHEN b.valor_bruto = 0 THEN 0
                        ELSE p.valor * b.valor_pago / b.valor_bruto END AS valor_liquido
            FROM compra_parcela p
            JOIN compra c ON c.id = p.compra_id
            JOIN tipo_compra tc ON tc.id = c.tipo_compra_id
            LEFT JOIN fornecedora f ON f.id = c.fornecedora_id
            LEFT JOIN baixa_compra b ON b.id = p.baixa_id
            WHERE (p.status = 'pendente' AND p.data_vencimento BETWEEN %s AND %s)
               OR (p.status = 'pago' AND p.data_pagamento BETWEEN %s AND %s)
            """,
            (inicio, fim, inicio, fim),
            fetch=True,
        )

        historico = q(
            """
            SELECT b.id, b.data_pagamento, COALESCE(f.nome, '—') AS fornecedora,
                   (SELECT string_agg(
                               '#' || p.compra_id
                               || CASE WHEN t.total > 1 THEN ' (' || p.numero || '/' || t.total || ')' ELSE '' END,
                               ', ' ORDER BY p.compra_id, p.numero)
                      FROM compra_parcela p
                      JOIN (SELECT compra_id, COUNT(*) AS total FROM compra_parcela GROUP BY compra_id) t
                        ON t.compra_id = p.compra_id
                     WHERE p.baixa_id = b.id) AS compras,
                   b.valor_bruto, b.desconto, b.valor_pago,
                   (SELECT string_agg(
                               COALESCE(cf.nome, 'Crédito na loja') || ' R$ ' || bf.valor::text,
                               ' + ' ORDER BY bf.id)
                      FROM baixa_compra_forma bf
                      LEFT JOIN conta_financeira cf ON cf.id = bf.conta_financeira_id
                     WHERE bf.baixa_id = b.id) AS formas,
                   b.criado_por
            FROM baixa_compra b
            LEFT JOIN fornecedora f ON f.id = b.fornecedora_id
            WHERE b.data_pagamento BETWEEN %s AND %s
            ORDER BY b.data_pagamento DESC, b.id DESC
            """,
            (inicio, fim),
            fetch=True,
        )

    return {
        "resumo": resumo,
        "pendentes": pendentes,
        "creditos": {c["fornecedora_id"]: c["saldo"] for c in creditos},
        "contas": contas,
        "historico": historico,
        "compras_periodo": compras_periodo,
    }


# ----------------------------------------------------------------
# Escrita (transação única: ou grava tudo, ou nada)
# ----------------------------------------------------------------
def _rotulo_parcela(p):
    """'#12' para compra à vista; '#12 (2/3)' para parcela de compra parcelada."""
    if p["total_parcelas"] > 1:
        return f"#{p['compra_id']} ({p['numero']}/{p['total_parcelas']})"
    return f"#{p['compra_id']}"


def _registrar_pagamento(fornecedora_id, ids_parcelas, data_pagamento, valor_bruto,
                         desconto, formas, observacao, usuario, descricao_parcelas, parcial=None):
    """parcial: None, ou dict(parcela_id, valor_original, vencimento_restante) quando só uma
    parte da parcela é paga (o restante vira uma parcela nova em aberto)."""
    with transacao() as executar:
        # trava as parcelas e confere que ninguém pagou enquanto esta tela estava aberta
        travadas = executar(
            "SELECT id FROM compra_parcela WHERE id = ANY(%s) AND status = 'pendente' FOR UPDATE",
            (ids_parcelas,),
            fetch=True,
        )
        if len(travadas) != len(ids_parcelas):
            raise ComprasJaPagasError(
                "Alguma das parcelas selecionadas já foi paga ou alterada (talvez pela outra pessoa). "
                "Atualize a página e confira antes de pagar de novo."
            )

        if parcial:
            dividir_parcela_compra(
                executar, parcial["parcela_id"], parcial["valor_original"], valor_bruto,
                parcial["vencimento_restante"],
            )

        baixa = executar(
            """
            INSERT INTO baixa_compra
                (fornecedora_id, data_pagamento, valor_bruto, desconto, observacao, criado_por)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (fornecedora_id, data_pagamento, valor_bruto, desconto, observacao or None, usuario),
            fetch=True,
        )
        baixa_id = baixa[0]["id"]

        for forma, conta_id, valor in formas:
            executar(
                "INSERT INTO baixa_compra_forma (baixa_id, forma, conta_financeira_id, valor) "
                "VALUES (%s, %s, %s, %s)",
                (baixa_id, forma, conta_id, valor),
            )
            if forma == "credito_loja":
                executar(
                    """
                    INSERT INTO credito_loja_movimento
                        (fornecedora_id, tipo, valor, data, baixa_id, observacao)
                    VALUES (%s, 'entrada', %s, %s, %s, %s)
                    """,
                    (fornecedora_id, valor, data_pagamento, baixa_id,
                     f"Pagamento das compras {descricao_parcelas}"),
                )

        # a situação da compra (paga / em aberto) é atualizada pelo banco a partir das parcelas
        executar(
            "UPDATE compra_parcela SET status = 'pago', data_pagamento = %s, baixa_id = %s "
            "WHERE id = ANY(%s)",
            (data_pagamento, baixa_id, ids_parcelas),
        )
    return baixa_id


# ----------------------------------------------------------------
# Tela
# ----------------------------------------------------------------
def renderizar_controle_pagamentos():
    hoje = _hoje()
    st.caption(
        "Acompanhe o que falta pagar e o que já foi pago das compras de peças. "
        "Para pagar uma fornecedora ou mudar vencimentos, use a aba Pagar fornecedoras."
    )

    # ---- período ----
    primeiro_dia = hoje.replace(day=1)
    ultimo_dia = (primeiro_dia + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    periodo = st.date_input(
        "Período", value=(primeiro_dia, ultimo_dia), format="DD/MM/YYYY", key="pag_periodo",
        help="Vale para os cartões, a tabela e o histórico: contas a pagar/em atraso pelo "
             "vencimento, valores pagos pela data do pagamento.",
    )
    if not isinstance(periodo, (tuple, list)) or len(periodo) != 2:
        st.info("Selecione a data inicial e a final do período.")
        return
    inicio, fim = periodo

    dados = _carregar_dados(hoje, inicio, fim)
    resumo = dados["resumo"]

    # ---- cartões (o botão de cada um filtra a tabela logo abaixo) ----
    col1, col2, col3 = st.columns(3)
    with col1.container(border=True):
        st.metric("A pagar (em aberto)", _brl(resumo["a_pagar"]),
                  help="Parcelas em aberto com vencimento no período que ainda não venceram.")
        _botao_visao("aberto")
    with col2.container(border=True):
        st.metric("Em atraso", _brl(resumo["em_atraso"]),
                  help="Parcelas em aberto com vencimento no período que já venceram.")
        _botao_visao("atraso")
    with col3.container(border=True):
        st.metric("Total pago", _brl(resumo["total_pago"]),
                  help="Já com desconto, incluindo compras à vista (bazar etc.).")
        if resumo["descontos"] > 0:
            st.caption(f"Descontos obtidos: {_brl(resumo['descontos'])}")
        _botao_visao("pago")

    if resumo["atraso_fora_periodo"] > 0:
        st.warning(
            f"Há {_brl(resumo['atraso_fora_periodo'])} em atraso com vencimento "
            "fora do período selecionado."
        )

    # ---- cobranças das fornecedoras (alerta de quem está cobrando) ----
    dados["alertas"] = {a["fornecedora_id"]: a for a in alertas(hoje)}
    st.divider()
    _secao_cobrancas(dados, hoje)

    # ---- tabela de compras do período ----
    st.divider()
    _tabela_compras(dados["compras_periodo"], hoje, inicio, fim)

    # ---- histórico ----
    st.divider()
    st.subheader("Pagamentos do período")
    if dados["historico"]:
        st.dataframe(dados["historico"], use_container_width=True, hide_index=True)
    else:
        st.info("Nenhum pagamento registrado por aqui nesse período.")


def renderizar_pagar_fornecedora():
    """Formulário de pagamento das parcelas em aberto (todas, de qualquer período)."""
    hoje = _hoje()
    st.subheader("Pagar fornecedora")
    st.caption(
        "Dê baixa nas parcelas em aberto, com desconto e até duas formas de pagamento. "
        "Compra à vista = 1 parcela. Dá para pagar só uma parte de uma parcela."
    )
    mensagem = st.session_state.pop("pag_sucesso", None)
    if mensagem:
        st.success(mensagem)

    dados = _carregar_para_pagar()
    if not dados["pendentes"]:
        st.success("Nenhuma parcela em aberto. Tudo pago!")
        return
    dados["alertas"] = {a["fornecedora_id"]: a for a in alertas(hoje)}
    _formulario_pagamento(dados, hoje)


# ----------------------------------------------------------------
# Tabela de compras (conversa com o período e com os cartões)
# ----------------------------------------------------------------
_VISOES = {
    "aberto": ("A pagar", "A pagar (em aberto)"),
    "atraso": ("Em atraso", "Em atraso"),
    "pago": ("Pago", "Pagas"),
}


def _alternar_visao(chave):
    """Clicar no botão do cartão filtra a tabela; clicar de novo limpa o filtro."""
    atual = st.session_state.get("pag_visao")
    st.session_state["pag_visao"] = None if atual == chave else chave


def _botao_visao(chave):
    ativo = st.session_state.get("pag_visao") == chave
    st.button(
        "Filtrando a tabela — limpar" if ativo else "Ver compras",
        key=f"pag_ver_{chave}",
        type="primary" if ativo else "secondary",
        use_container_width=True,
        on_click=_alternar_visao,
        args=(chave,),
    )


def _situacao(compra, hoje):
    if compra["status"] == "pago":
        return "Pago"
    if compra["data_vencimento"] and compra["data_vencimento"] < hoje:
        return "Em atraso"
    return "A pagar"


def _linhas_tabela(compras_periodo, hoje, visao):
    """Monta as linhas da tabela, filtradas pelo cartão escolhido e ordenadas
    do maior para o menor valor."""
    linhas = []
    for c in compras_periodo:
        situacao = _situacao(c, hoje)
        if visao and _VISOES[visao][0] != situacao:
            continue
        valor = c["valor_liquido"]
        linhas.append({
            "id": c["id"],
            "parcela": f"{c['numero']}/{c['total_parcelas']}",
            "fornecedora": c["fornecedora"],
            "tipo_compra": c["tipo_compra"],
            "data_aceite": c["data_aceite"],
            "data_vencimento": c["data_vencimento"],
            "situacao": situacao,
            "data_pagamento": c["data_pagamento"] if situacao == "Pago" else None,
            "valor": valor,
            "desconto": (c["valor"] - valor) if situacao == "Pago" else Decimal("0"),
        })
    linhas.sort(key=lambda l: (l["valor"], l["id"], l["parcela"]), reverse=True)
    return linhas


def _tabela_compras(compras_periodo, hoje, inicio, fim):
    visao = st.session_state.get("pag_visao")
    rotulo_visao = _VISOES[visao][1] if visao else "Todas as situações"

    st.subheader("Compras do período")
    st.caption(
        f"{_fmt_data(inicio)} a {_fmt_data(fim)} — {rotulo_visao}. "
        "Uma linha por parcela (compra à vista = 1/1). "
        "Use o botão \"Ver compras\" de um cartão para filtrar; ordenadas do maior para o menor valor."
    )

    linhas = _linhas_tabela(compras_periodo, hoje, visao)
    if not linhas:
        st.info("Nenhuma compra nesse filtro e período.")
        return

    exibicao = [
        {
            "Compra": f"#{l['id']}",
            "Parcela": l["parcela"],
            "Fornecedora": l["fornecedora"],
            "Tipo de compra": l["tipo_compra"],
            "Data da compra": _fmt_data(l["data_aceite"]),
            "Vencimento": _fmt_data(l["data_vencimento"]),
            "Situação": l["situacao"],
            "Pago em": _fmt_data(l["data_pagamento"]),
            "Valor": _brl(l["valor"]),
            "Desconto": _brl(l["desconto"]) if l["desconto"] > 0 else "—",
        }
        for l in linhas
    ]
    st.dataframe(exibicao, use_container_width=True, hide_index=True)

    # totais por situação (bate com o cartão quando há filtro)
    totais = []
    for situacao in ("A pagar", "Em atraso", "Pago"):
        subtotal = sum((l["valor"] for l in linhas if l["situacao"] == situacao), Decimal("0"))
        if any(l["situacao"] == situacao for l in linhas):
            totais.append((situacao, subtotal))
    st.caption(f"{len(linhas)} parcela(s) — " + " · ".join(f"{s}: {_brl(t)}" for s, t in totais))

    periodo_txt = f"{_fmt_data(inicio)} a {_fmt_data(fim)}"
    nome_base = f"compras_{visao or 'todas'}_{inicio.isoformat()}_{fim.isoformat()}"
    with st.popover("Exportar"):
        st.download_button(
            "Baixar em Excel (.xlsx)",
            data=gerar_excel_compras(linhas, periodo_txt, rotulo_visao, totais),
            file_name=f"{nome_base}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
        st.download_button(
            "Baixar em PDF",
            data=gerar_pdf_compras(linhas, periodo_txt, rotulo_visao, totais),
            file_name=f"{nome_base}.pdf",
            mime="application/pdf",
            use_container_width=True,
        )


# ----------------------------------------------------------------
# Cobranças das fornecedoras
# ----------------------------------------------------------------
def _secao_cobrancas(dados, hoje):
    st.subheader("Cobranças das fornecedoras")
    mensagem = st.session_state.pop("cobranca_sucesso", None)
    if mensagem:
        st.success(mensagem)
    versao = st.session_state.setdefault("cobranca_versao", 0)

    lista = list(dados["alertas"].values())
    if lista:
        com_atraso = [a for a in lista if a["em_atraso"] > 0]
        texto = f"{len(lista)} fornecedora(s) cobrando pagamento"
        if com_atraso:
            texto += f" — {len(com_atraso)} com parcela em atraso ({_brl(sum(a['em_atraso'] for a in com_atraso))})"
        (st.error if com_atraso else st.warning)(texto + ". Quem cobrou mais vezes aparece primeiro.")
        st.dataframe(
            [
                {
                    "Alerta": nivel(a["cobrancas"]),
                    "Fornecedora": a["fornecedora"],
                    "Contato": a["contato"] or "",
                    "Cobranças": a["cobrancas"],
                    "Última cobrança": _fmt_data(a["ultima"]),
                    "Em atraso": _brl(a["em_atraso"]) if a["em_atraso"] else "—",
                    "Em aberto": _brl(a["em_aberto"]),
                    "Próximo vencimento": _fmt_data(a["proximo_vencimento"]),
                }
                for a in lista
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.caption("Nenhuma fornecedora cobrando no momento.")

    with st.expander("Registrar cobrança"):
        st.caption(
            "Sempre que uma fornecedora cobrar, registre aqui. O alerta conta as cobranças feitas "
            "depois do último pagamento a ela e some quando ela é paga."
        )
        devendo = {}
        for c in dados["pendentes"]:
            if c["fornecedora_id"] is not None:
                devendo.setdefault(c["fornecedora_id"], c["fornecedora"])
        if not devendo:
            st.info("Nenhuma fornecedora com parcela em aberto.")
        else:
            nomes = {nome: fid for fid, nome in sorted(devendo.items(), key=lambda x: x[1].casefold())}
            col1, col2 = st.columns(2)
            escolha = col1.selectbox("Fornecedora", list(nomes), index=None, placeholder="Quem cobrou?",
                                     key=f"cobranca_forn_{versao}")
            data = col2.date_input("Data da cobrança", value=hoje, max_value=hoje, format="DD/MM/YYYY",
                                   key=f"cobranca_data_{versao}")
            obs = st.text_input("Observação (opcional)", placeholder="ex: mandou mensagem no WhatsApp",
                                key=f"cobranca_obs_{versao}")
            if st.button("Registrar cobrança", disabled=escolha is None, key=f"cobranca_btn_{versao}"):
                registrar_cobranca(nomes[escolha], data, obs.strip(), st.session_state.get("usuario"))
                st.session_state["cobranca_sucesso"] = f"Cobrança de {escolha} registrada em {_fmt_data(data)}."
                st.session_state["cobranca_versao"] = versao + 1
                st.rerun()

    registros = historico()
    if registros:
        with st.expander("Histórico de cobranças"):
            st.dataframe(
                [
                    {
                        "Data": _fmt_data(r["data"]),
                        "Fornecedora": r["fornecedora"],
                        "Observação": r["observacao"] or "",
                        "Registrada por": r["criado_por"] or "",
                    }
                    for r in registros
                ],
                use_container_width=True,
                hide_index=True,
            )
            opcoes = {f"{_fmt_data(r['data'])} — {r['fornecedora']}" + (f" — {r['observacao']}" if r["observacao"] else ""): r["id"]
                      for r in registros}
            escolha_exc = st.selectbox("Excluir uma cobrança registrada por engano", list(opcoes),
                                       key="cobranca_excluir_sel")
            if st.button("Excluir cobrança", key="cobranca_excluir_btn"):
                excluir_cobranca(opcoes[escolha_exc])
                st.session_state["cobranca_sucesso"] = "Cobrança excluída."
                st.rerun()


def _formulario_pagamento(dados, hoje):
    versao = st.session_state.setdefault("pag_versao", 0)

    # agrupa as parcelas em aberto por fornecedora (mantém a ordem da consulta)
    por_fornecedora = {}
    for c in dados["pendentes"]:
        por_fornecedora.setdefault(c["fornecedora_id"], []).append(c)

    alertas_forn = dados.get("alertas", {})
    ordem = sorted(
        por_fornecedora,
        key=lambda fid: -(alertas_forn[fid]["cobrancas"] if fid in alertas_forn else 0),
    )
    opcoes_fornecedora = {}
    for forn_id in ordem:
        compras = por_fornecedora[forn_id]
        em_aberto = sum((c["valor"] for c in compras), Decimal("0"))
        em_atraso = sum(
            (c["valor"] for c in compras if c["data_vencimento"] and c["data_vencimento"] < hoje),
            Decimal("0"),
        )
        rotulo = f"{compras[0]['fornecedora']} — {_brl(em_aberto)} em aberto"
        if em_atraso > 0:
            rotulo += f" ({_brl(em_atraso)} em atraso)"
        if forn_id in alertas_forn:
            rotulo = "⚠ " + rotulo + f" — {nivel(alertas_forn[forn_id]['cobrancas'])}"
        opcoes_fornecedora[rotulo] = forn_id

    escolha = st.selectbox("Fornecedora", list(opcoes_fornecedora), key=f"pag_forn_{versao}")
    fornecedora_id = opcoes_fornecedora[escolha]
    compras_forn = por_fornecedora[fornecedora_id]

    if fornecedora_id in alertas_forn:
        a = alertas_forn[fornecedora_id]
        st.warning(
            f"{a['fornecedora']} já cobrou {a['cobrancas']} vez(es) desde o último pagamento "
            f"(última cobrança em {_fmt_data(a['ultima'])})."
        )

    credito = dados["creditos"].get(fornecedora_id)
    if fornecedora_id is not None and credito and credito > 0:
        st.caption(f"Crédito na loja já concedido a ela: {_brl(credito)}")

    # ---- parcelas a pagar ----
    opcoes_compra = {}
    for c in compras_forn:
        parcela_txt = f" — parcela {c['numero']}/{c['total_parcelas']}" if c["total_parcelas"] > 1 else ""
        obs_txt = f" ({c['observacao']})" if c.get("observacao") else ""
        rotulo = (
            f"Compra #{c['compra_id']}{obs_txt}{parcela_txt} — {c['tipo_compra']} — "
            f"venc. {_fmt_data(c['data_vencimento'])} — {_brl(c['valor'])}"
        )
        if c["data_vencimento"] and c["data_vencimento"] < hoje:
            rotulo += " (em atraso)"
        opcoes_compra[rotulo] = c["id"]

    selecionadas = st.multiselect(
        "Parcelas a pagar",
        options=list(opcoes_compra),
        default=list(opcoes_compra) if len(opcoes_compra) == 1 else [],
        key=f"pag_compras_{versao}_{fornecedora_id}",
    )
    if not selecionadas:
        st.info("Selecione ao menos uma parcela para dar baixa.")
        return

    ids = [opcoes_compra[r] for r in selecionadas]
    parcelas_escolhidas = [c for c in compras_forn if c["id"] in ids]
    valor_bruto = sum((c["valor"] for c in parcelas_escolhidas), Decimal("0"))
    chave = f"{versao}_{fornecedora_id}_{'-'.join(map(str, ids))}"

    # ---- pagamento parcial (só quando uma parcela é escolhida) ----
    parcial = None
    if len(parcelas_escolhidas) == 1 and valor_bruto >= Decimal("0.02"):
        unica = parcelas_escolhidas[0]
        if st.checkbox("Pagar só uma parte desta parcela", key=f"pag_parcial_{chave}",
                       help="O restante continua em aberto como uma parcela nova, com o vencimento que você escolher."):
            valor_parcial = _dec(st.number_input(
                "Valor pago agora (R$)", min_value=0.01, max_value=float(valor_bruto - Decimal("0.01")),
                value=float((valor_bruto / 2).quantize(Decimal("0.01"))), step=0.01, format="%.2f",
                key=f"pag_parcial_valor_{chave}",
            ))
            venc_restante = None
            if st.checkbox("Mudar o vencimento do restante", key=f"pag_parcial_mudar_{chave}"):
                venc_restante = st.date_input(
                    "O restante vence em", value=unica["data_vencimento"], format="DD/MM/YYYY",
                    key=f"pag_parcial_venc_{chave}",
                )
            venc_txt = (
                f"vencendo em {_fmt_data(venc_restante)}" if venc_restante
                else f"com o mesmo vencimento ({_fmt_data(unica['data_vencimento'])})"
            )
            st.caption(
                f"Fica: {_brl(valor_parcial)} pago agora e {_brl(valor_bruto - valor_parcial)} "
                f"em aberto, {venc_txt}."
            )
            parcial = {"parcela_id": unica["id"], "valor_original": valor_bruto,
                       "vencimento_restante": venc_restante, "texto": venc_txt}
            valor_bruto = valor_parcial
            chave = f"{chave}_parcial"

    # ---- data e desconto ----
    col_data, col_desc = st.columns(2)
    data_pagamento = col_data.date_input(
        "Data do pagamento", value=hoje, max_value=hoje, format="DD/MM/YYYY", key=f"pag_data_{chave}"
    )
    desconto = _dec(
        col_desc.number_input(
            "Desconto (R$)", min_value=0.0, max_value=float(valor_bruto), value=0.0,
            step=0.01, format="%.2f", key=f"pag_desc_{chave}",
        )
    )
    valor_a_pagar = valor_bruto - desconto

    m1, m2, m3 = st.columns(3)
    m1.metric("Total das parcelas", _brl(valor_bruto))
    m2.metric("Desconto", _brl(desconto))
    m3.metric("Total a pagar", _brl(valor_a_pagar))

    # ---- formas de pagamento ----
    formas_disponiveis = {}
    for conta in dados["contas"]:
        sufixo = "caixa" if conta["tipo"] == "caixa" else "conta bancária"
        formas_disponiveis[f"{conta['nome']} ({sufixo})"] = ("conta", conta["id"])
    if fornecedora_id is not None:
        formas_disponiveis["Crédito na loja"] = ("credito_loja", None)
    rotulos_forma = list(formas_disponiveis)

    if not any(c["tipo"] == "banco" for c in dados["contas"]):
        st.caption("Nenhuma conta bancária cadastrada ainda — cadastre em Cadastros → Contas e caixa.")

    formas_escolhidas = []
    erro = None
    chave_valor = f"{chave}_{desconto}"

    if valor_a_pagar == 0:
        st.info("Com esse desconto o pagamento fica zerado — nenhuma forma de pagamento necessária.")
    else:
        dividir = st.checkbox(
            "Dividir em duas formas de pagamento",
            key=f"pag_dividir_{chave_valor}",
            disabled=valor_a_pagar < Decimal("0.02"),
        )
        if not dividir:
            r1 = st.selectbox("Forma de pagamento", rotulos_forma, key=f"pag_forma1_{chave_valor}")
            formas_escolhidas = [(*formas_disponiveis[r1], valor_a_pagar)]
        else:
            col_a, col_b = st.columns(2)
            r1 = col_a.selectbox("Forma 1", rotulos_forma, key=f"pag_forma1_{chave_valor}")
            valor1 = _dec(
                col_a.number_input(
                    "Valor na forma 1 (R$)",
                    min_value=0.01,
                    max_value=float(valor_a_pagar - Decimal("0.01")),
                    value=float((valor_a_pagar / 2).quantize(Decimal("0.01"))),
                    step=0.01, format="%.2f", key=f"pag_valor1_{chave_valor}",
                )
            )
            r2 = col_b.selectbox(
                "Forma 2", rotulos_forma, index=min(1, len(rotulos_forma) - 1),
                key=f"pag_forma2_{chave_valor}",
            )
            valor2 = valor_a_pagar - valor1
            col_b.metric("Valor na forma 2 (restante)", _brl(valor2))
            if formas_disponiveis[r1] == formas_disponiveis[r2]:
                erro = "Escolha duas formas de pagamento diferentes."
            formas_escolhidas = [
                (*formas_disponiveis[r1], valor1),
                (*formas_disponiveis[r2], valor2),
            ]

        if any(f[0] == "credito_loja" for f in formas_escolhidas):
            st.caption(
                "Pagar em crédito na loja não movimenta dinheiro: o valor vira crédito "
                "da fornecedora para usar em compras na loja."
            )

    observacao = st.text_input("Observação (opcional)", key=f"pag_obs_{chave}")

    if erro:
        st.error(erro)

    if st.button("Confirmar pagamento", type="primary", disabled=bool(erro), key=f"pag_confirmar_{chave_valor}"):
        try:
            _registrar_pagamento(
                fornecedora_id, ids, data_pagamento, valor_bruto, desconto,
                formas_escolhidas, observacao.strip(), st.session_state.get("usuario"),
                ", ".join(_rotulo_parcela(c) for c in parcelas_escolhidas),
                parcial,
            )
        except (ComprasJaPagasError, PagamentoParcialInvalidoError) as e:
            st.error(str(e))
            return
        except Exception as e:
            st.error(f"Não foi possível registrar o pagamento. Nada foi gravado. Erro: {e}")
            return

        st.session_state["pag_sucesso"] = (
            f"Pagamento registrado: {len(ids)} parcela(s), {_brl(valor_a_pagar)} pagos"
            + (f" (desconto de {_brl(desconto)})" if desconto > 0 else "")
            + (f"; restam {_brl(parcial['valor_original'] - valor_bruto)} em aberto, "
               f"{parcial['texto']}" if parcial else "")
            + "."
        )
        st.session_state["pag_versao"] = versao + 1
        st.rerun()
