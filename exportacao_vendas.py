"""Exporta o histórico de vendas (já filtrado) em Excel: uma aba com as vendas e
outra com as peças de cada venda."""

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

VERDE = "1F5C45"
_REAIS = "#,##0.00"
_DATA = "DD/MM/YYYY"


def _aba(planilha, titulos, linhas, larguras, formatos):
    """formatos: {posição da coluna (1, 2...): formato do Excel}."""
    planilha.append(titulos)
    for celula in planilha[1]:
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor=VERDE)
        celula.alignment = Alignment(vertical="center")
    for linha in linhas:
        planilha.append(linha)
        for celula in planilha[planilha.max_row]:
            if celula.data_type == "f":  # texto digitado que começa com "=" não é fórmula
                celula.data_type = "s"
    for coluna, formato in formatos.items():
        for (celula,) in planilha.iter_rows(min_row=2, min_col=coluna, max_col=coluna):
            celula.number_format = formato
    for i, largura in enumerate(larguras, start=1):
        planilha.column_dimensions[get_column_letter(i)].width = largura
    planilha.freeze_panes = "A2"
    planilha.auto_filter.ref = planilha.dimensions


def gerar_excel_vendas(vendas, itens):
    """vendas: linhas do histórico (dicts, ver telas/vendas.py); itens: peças dessas vendas."""
    livro = Workbook()
    aba = livro.active
    aba.title = "Vendas"
    linhas = [
        [v["id"], v["data"], v["cliente"] or "", v["pecas"] or "", v["forma"], v["canal"], v["entrega"],
         float(v["desconto"] or 0), float(v["valor_total"] or 0), float(v["devolvido"] or 0),
         float((v["valor_total"] or 0) - (v["devolvido"] or 0)), v["tipo_receita"]]
        for v in vendas
    ]
    _aba(
        aba,
        ["Venda", "Data", "Cliente", "Peças", "Forma de pagamento", "Canal", "Entrega", "Desconto (R$)",
         "Valor total (R$)", "Devolvido (R$)", "Valor líquido (R$)", "Tipo de receita"],
        linhas,
        [9, 12, 24, 48, 34, 10, 14, 14, 16, 15, 17, 20],
        {2: _DATA, 8: _REAIS, 9: _REAIS, 10: _REAIS, 11: _REAIS},
    )
    if linhas:
        total = aba.max_row + 2  # uma linha em branco separa o total da área filtrável
        aba.cell(total, 1, "TOTAL").font = Font(bold=True)
        for coluna in (8, 9, 10, 11):
            letra = get_column_letter(coluna)
            celula = aba.cell(total, coluna, f"=SUBTOTAL(9,{letra}2:{letra}{total - 2})")
            celula.font = Font(bold=True)
            celula.number_format = _REAIS

    _aba(
        livro.create_sheet("Peças vendidas"),
        ["Venda", "Data", "Cliente", "Código", "Peça", "Marca", "Tipo de peça", "Tamanho", "Preço vendido (R$)",
         "Devolvida"],
        [
            [i["venda_id"], i["data"], i["cliente"] or "", i["produto_id"], i["descricao"] or "",
             i["marca"] or "", i["tipo_peca"] or "", i["tamanho"] or "", float(i["preco_vendido"] or 0),
             "Sim" if i["devolvida"] else "Não"]
            for i in itens
        ],
        [9, 12, 24, 9, 34, 18, 20, 10, 18, 11],
        {2: _DATA, 9: _REAIS},
    )
    buffer = BytesIO()
    livro.save(buffer)
    return buffer.getvalue()
