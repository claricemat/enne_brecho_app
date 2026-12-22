"""Espelho do extrato bancário: o extrato importado (OFX) de cada conta, com saldo
anterior, saldo corrente e a classificação de cada lançamento — na tela, em
Excel e em PDF."""

from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from formatacao import brl, fmt_data

ROSA = colors.HexColor("#D6577A")
ROSA_CLARO = colors.HexColor("#FBE4E6")
ZERO = Decimal("0")


def classificacao(lancamento, rotulo_plano):
    """Texto de 'conciliado com' do lançamento. rotulo_plano: {plano_conta_id: rótulo}."""
    if lancamento["vinculos"]:
        return lancamento["vinculos"]
    if lancamento["plano_conta_id"]:
        return rotulo_plano.get(lancamento["plano_conta_id"], "(conta do plano removida)")
    if lancamento["conciliado_em"]:
        return "Conciliado"
    return "Pendente de conciliação"


def totais(espelho):
    entradas = sum((Decimal(l["valor"]) for l in espelho["lancamentos"] if l["valor"] > 0), ZERO)
    saidas = sum((Decimal(l["valor"]) for l in espelho["lancamentos"] if l["valor"] < 0), ZERO)
    return {
        "saldo_anterior": espelho["saldo_anterior"],
        "entradas": entradas,
        "saidas": saidas,
        "saldo_final": espelho["saldo_anterior"] + entradas + saidas,
        "pendentes": sum(1 for l in espelho["lancamentos"] if not l["conciliado_em"]),
    }


def linhas(espelho, inicio, rotulo_plano):
    """Linhas do espelho, começando pelo saldo anterior. Valores em Decimal (ou None)."""
    resultado = [{
        "Data": inicio, "Descrição": "SALDO ANTERIOR", "Entrada": None, "Saída": None,
        "Saldo": espelho["saldo_anterior"], "Conciliado com": "",
    }]
    for l in espelho["lancamentos"]:
        valor = Decimal(l["valor"])
        resultado.append({
            "Data": l["data"],
            "Descrição": l["descricao"] or "",
            "Entrada": valor if valor > 0 else None,
            "Saída": -valor if valor < 0 else None,
            "Saldo": l["saldo"],
            "Conciliado com": classificacao(l, rotulo_plano),
        })
    return resultado


def _nome_aba(nome, usados):
    """Nome de aba válido no Excel (até 31 caracteres, sem []:*?/\\ e sem repetir)."""
    base = "".join("-" if c in "[]:*?/\\" else c for c in nome)[:31] or "Conta"
    nome_aba, n = base, 2
    while nome_aba in usados:
        sufixo = f" ({n})"
        nome_aba, n = base[: 31 - len(sufixo)] + sufixo, n + 1
    usados.add(nome_aba)
    return nome_aba


def gerar_excel(espelhos, inicio, fim, rotulo_plano):
    """Uma aba por conta, mais uma aba de resumo."""
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        resumo = []
        for e in espelhos:
            t = totais(e)
            resumo.append({
                "Conta": e["conta"]["nome"],
                "Saldo anterior": float(t["saldo_anterior"]),
                "Entradas": float(t["entradas"]),
                "Saídas": float(-t["saidas"]),
                "Saldo final": float(t["saldo_final"]),
                "Lançamentos": len(e["lancamentos"]),
                "Pendentes de conciliação": t["pendentes"],
            })
        pd.DataFrame(resumo).to_excel(writer, sheet_name="Resumo", index=False)
        usados = {"Resumo"}
        for e in espelhos:
            df = pd.DataFrame(linhas(e, inicio, rotulo_plano))
            for col in ("Entrada", "Saída", "Saldo"):
                df[col] = df[col].map(lambda v: None if v is None else float(v))
            t = totais(e)
            df.loc[len(df)] = [fim, "SALDO FINAL", float(t["entradas"]), float(-t["saidas"]),
                               float(t["saldo_final"]), ""]
            df["Data"] = df["Data"].map(fmt_data)
            aba = _nome_aba(e["conta"]["nome"], usados)
            df.to_excel(writer, sheet_name=aba, index=False)
            planilha = writer.sheets[aba]
            for letra, largura in zip("ABCDEF", (12, 50, 14, 14, 14, 60)):
                planilha.column_dimensions[letra].width = largura
            for coluna in ("C", "D", "E"):
                for celula in planilha[coluna][1:]:
                    celula.number_format = "#,##0.00"
    buffer.seek(0)
    return buffer.getvalue()


def gerar_pdf(espelhos, inicio, fim, rotulo_plano, gerado_em=None):
    """PDF em A4 deitado: uma seção por conta, como o extrato do banco."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(A4), topMargin=1.5 * cm, bottomMargin=1.5 * cm,
        leftMargin=1.5 * cm, rightMargin=1.5 * cm,
        title=f"Extrato {fmt_data(inicio)} a {fmt_data(fim)}",
    )
    estilos = getSampleStyleSheet()
    titulo = ParagraphStyle("titulo", parent=estilos["Heading1"], textColor=ROSA, spaceAfter=2)
    normal = estilos["Normal"]
    celula = ParagraphStyle("celula", parent=normal, fontSize=8, leading=10)
    celula_dir = ParagraphStyle("celula_dir", parent=celula, alignment=2)
    cab = ParagraphStyle("cab", parent=celula, textColor=colors.white, fontName="Helvetica-Bold")
    cab_dir = ParagraphStyle("cab_dir", parent=cab, alignment=2)
    negrito = ParagraphStyle("negrito", parent=celula, fontName="Helvetica-Bold")
    negrito_dir = ParagraphStyle("negrito_dir", parent=negrito, alignment=2)

    def p(texto, estilo=celula):
        return Paragraph(escape(str(texto or "")), estilo)

    def valor(v, estilo=celula_dir):
        return p("" if v is None else brl(v), estilo)

    larguras = [2.2, 8.6, 2.6, 2.6, 2.8, 8.0]  # 26.8 cm úteis
    elementos = []
    for i, e in enumerate(espelhos):
        if i:
            elementos.append(PageBreak())
        conta = e["conta"]
        t = totais(e)
        elementos += [
            Paragraph("ENNE Brechó — Extrato da conta", titulo),
            Paragraph(f"<b>Conta:</b> {escape(conta['nome'])}"
                      + (f" &nbsp;&nbsp; <b>Banco/conta:</b> {escape(str(conta['ofx_banco_id'] or '?'))} / "
                         f"{escape(str(conta['ofx_conta_id']))}" if conta["ofx_conta_id"] else ""), normal),
            Paragraph(f"<b>Período:</b> {fmt_data(inicio)} a {fmt_data(fim)}"
                      + (f" &nbsp;&nbsp; <b>Gerado em:</b> {escape(gerado_em)}" if gerado_em else ""), normal),
            Spacer(1, 8),
        ]
        dados = [[p("Data", cab), p("Descrição no extrato", cab), p("Entrada", cab_dir), p("Saída", cab_dir),
                  p("Saldo", cab_dir), p("Conciliado com", cab)]]
        for n, l in enumerate(linhas(e, inicio, rotulo_plano)):
            if n == 0:
                dados.append([p(fmt_data(l["Data"]), negrito), p("SALDO ANTERIOR", negrito), "", "",
                               valor(l["Saldo"], negrito_dir), ""])
                continue
            dados.append([p(fmt_data(l["Data"])), p(l["Descrição"]), valor(l["Entrada"]), valor(l["Saída"]),
                          valor(l["Saldo"]), p(l["Conciliado com"])])
        dados.append([p(fmt_data(fim), negrito), p("SALDO FINAL", negrito), valor(t["entradas"], negrito_dir),
                      valor(-t["saidas"], negrito_dir), valor(t["saldo_final"], negrito_dir), ""])
        tabela = Table(dados, colWidths=[w * cm for w in larguras], repeatRows=1)
        tabela.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), ROSA),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 1), (-1, -2), 0.25, colors.lightgrey),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ROSA_CLARO]),
            ("BACKGROUND", (0, 1), (-1, 1), ROSA_CLARO),
            ("BACKGROUND", (0, -1), (-1, -1), ROSA_CLARO),
            ("LINEABOVE", (0, -1), (-1, -1), 0.8, ROSA),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        elementos.append(tabela)
        elementos.append(Spacer(1, 8))
        rodape = f"{len(e['lancamentos'])} lançamento(s)"
        if t["pendentes"]:
            rodape += f", {t['pendentes']} ainda pendente(s) de conciliação"
        elementos.append(Paragraph(rodape + ".", celula))
    doc.build(elementos)
    buffer.seek(0)
    return buffer.getvalue()


def gerar_csv(espelhos, inicio, fim, rotulo_plano):
    """Um CSV só, com a coluna Conta (abre direto no Excel em português: ; e vírgula decimal)."""
    registros = []
    for e in espelhos:
        t = totais(e)
        for l in linhas(e, inicio, rotulo_plano) + [{
            "Data": fim, "Descrição": "SALDO FINAL", "Entrada": t["entradas"], "Saída": -t["saidas"],
            "Saldo": t["saldo_final"], "Conciliado com": "",
        }]:
            registros.append({"Conta": e["conta"]["nome"], **l, "Data": fmt_data(l["Data"])})
    df = pd.DataFrame(registros, columns=["Conta", "Data", "Descrição", "Entrada", "Saída", "Saldo", "Conciliado com"])
    for col in ("Entrada", "Saída", "Saldo"):
        df[col] = df[col].map(lambda v: None if v is None or pd.isna(v) else float(v))
    return df.to_csv(index=False, sep=";", decimal=",", float_format="%.2f").encode("utf-8-sig")


# ----------------------------------------------------------------
# Tela (aba Financeiro → Extrato)
# ----------------------------------------------------------------
def _mostrar_pdf(pdf_bytes):
    import base64

    import streamlit as st

    try:
        st.pdf(pdf_bytes, height=850)
    except Exception:  # Streamlit sem o visualizador de PDF instalado
        b64 = base64.b64encode(pdf_bytes).decode()
        st.markdown(
            f'<iframe src="data:application/pdf;base64,{b64}" width="100%" height="850" '
            'style="border: 1px solid #ddd;"></iframe>',
            unsafe_allow_html=True,
        )


def tela_espelho(bancos, carregar, periodo_padrao, rotulo_plano, gerado_em):
    """1º passo: escolher conta e período. 2º passo: o extrato em PDF na tela, com a
    barra de Voltar e downloads (Excel, PDF, CSV).

    bancos: contas bancárias (id, nome); carregar(conta_id, inicio, fim) -> espelho;
    periodo_padrao: (inicio, fim) sugerido; rotulo_plano: {plano_conta_id: rótulo}."""
    import streamlit as st

    gerado = st.session_state.get("esp_gerado")
    if not gerado:
        with st.container(border=True):
            st.markdown("**Extrato da conta**")
            c1, c2 = st.columns(2)
            opcoes = {"Todas as contas": None, **{c["nome"]: c["id"] for c in bancos}}
            nome = c1.selectbox("Conta", list(opcoes), key="esp_conta")
            periodo = c2.date_input("Período", value=periodo_padrao, format="DD/MM/YYYY", key="esp_periodo")
            periodo_ok = isinstance(periodo, (tuple, list)) and len(periodo) == 2
            if not periodo_ok:
                st.caption("Escolha a data inicial e a final do período.")
            if st.button("Gerar extrato", type="primary", disabled=not periodo_ok, key="esp_gerar"):
                inicio, fim = periodo
                ids = [opcoes[nome]] if opcoes[nome] else [c["id"] for c in bancos]
                with st.spinner("Gerando o extrato..."):
                    espelhos = [carregar(i, inicio, fim) for i in ids]
                    sufixo = "todas_as_contas" if len(ids) > 1 else "".join(
                        ch if ch.isalnum() else "_" for ch in nome)
                    st.session_state["esp_gerado"] = {
                        "nome": nome, "inicio": inicio, "fim": fim,
                        "arquivo": f"extrato_{sufixo}_{inicio}_a_{fim}",
                        "pdf": gerar_pdf(espelhos, inicio, fim, rotulo_plano, gerado_em=gerado_em),
                        "xlsx": gerar_excel(espelhos, inicio, fim, rotulo_plano),
                        "csv": gerar_csv(espelhos, inicio, fim, rotulo_plano),
                        "sem_saldo_inicial": [e["conta"]["nome"] for e in espelhos
                                              if not e["conta"]["saldo_inicial_data"]],
                    }
                st.rerun()
        st.caption("O extrato importado do banco (OFX), lançamento por lançamento, com o saldo corrente. "
                   "O saldo parte do saldo inicial de cada conta (Configurações).")
        return

    # ---- barra superior ----
    with st.container(border=True):
        b1, b2, b3, b4, b5 = st.columns([1, 1, 1, 1, 3], vertical_alignment="center")
        if b1.button("← Voltar", key="esp_voltar", use_container_width=True):
            del st.session_state["esp_gerado"]
            st.rerun()
        b2.download_button("Excel", data=gerado["xlsx"], file_name=gerado["arquivo"] + ".xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           on_click="ignore", icon=":material/table_view:", use_container_width=True,
                           key="esp_baixar_xlsx")
        b3.download_button("PDF", data=gerado["pdf"], file_name=gerado["arquivo"] + ".pdf",
                           mime="application/pdf", on_click="ignore", icon=":material/picture_as_pdf:",
                           use_container_width=True, key="esp_baixar_pdf")
        b4.download_button("CSV", data=gerado["csv"], file_name=gerado["arquivo"] + ".csv",
                           mime="text/csv", on_click="ignore", icon=":material/download:",
                           use_container_width=True, key="esp_baixar_csv")
        b5.markdown(f"**{gerado['nome']}** · {fmt_data(gerado['inicio'])} a {fmt_data(gerado['fim'])}")
    if gerado["sem_saldo_inicial"]:
        st.caption("Saldo inicial ainda não informado (considerado R$ 0,00) em "
                   + ", ".join(gerado["sem_saldo_inicial"]) + " — informe em Configurações para o saldo "
                   "bater com o do banco.")
    _mostrar_pdf(gerado["pdf"])
