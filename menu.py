"""O que existe em cada janela do app: a barra principal (módulos) e a faixa ao
lado dela (sub-janelas). Para criar uma sub-janela nova, escreva a função em
telas/ e acrescente uma linha aqui."""

from navegacao import Modulo, Tela
from telas import cadastros, compras, despesas, estoque, financeiro, fornecedoras, inicio, relatorio, vendas

MODULOS = [
    Modulo("app", "App", ":material/home:", [Tela("app", "App", inicio.painel)]),
    Modulo("fornecedoras", "Fornecedoras", ":material/group:", [
        Tela("forn_lista", "Lista de fornecedoras", fornecedoras.lista),
        Tela("forn_nova", "Cadastrar fornecedora", fornecedoras.cadastrar),
    ]),
    Modulo("compras", "Compras", ":material/shopping_bag:", [
        Tela("compra_nova", "Registrar compra", compras.registrar_compra, grupo="Compras", rascunhos=("compra",)),
        Tela("compra_historico", "Histórico de compras", compras.historico_compras, grupo="Compras"),
        Tela("compra_editar", "Editar compra", compras.editar_compra, grupo="Compras"),
        Tela("compra_excluir", "Excluir ou desfazer compra", compras.excluir_compra, grupo="Compras"),
        Tela("aval_nova", "Avaliar peças", compras.avaliar_pecas, grupo="Avaliações",
             rascunhos=("avaliacao", "avaliacao_edicao")),
        Tela("aval_historico", "Avaliações feitas", compras.avaliacoes_feitas, grupo="Avaliações"),
        Tela("pag_pagar", "Pagar fornecedoras", compras.pagar_fornecedoras, grupo="Pagamentos"),
        Tela("pag_vencimentos", "Alterar vencimentos", compras.alterar_vencimentos, grupo="Pagamentos"),
        Tela("pag_controle", "Controle de pagamentos", compras.controle_pagamentos, grupo="Pagamentos"),
        Tela("pag_feitos", "Pagamentos feitos", compras.pagamentos_feitos, grupo="Pagamentos"),
        Tela("pag_cobrancas", "Cobranças", compras.cobrancas, grupo="Pagamentos"),
    ]),
    Modulo("vendas", "Vendas", ":material/sell:", [
        Tela("venda_nova", "Registrar venda", vendas.registrar_venda, grupo="Vendas", rascunhos=("venda_sacola",)),
        Tela("venda_historico", "Histórico de vendas", vendas.historico_vendas, grupo="Vendas"),
        Tela("fiado_aberto", "Quem está devendo", vendas.fiado_em_aberto, grupo="Cliente fiel (fiado)"),
        Tela("fiado_receber", "Receber pagamento", vendas.fiado_receber, grupo="Cliente fiel (fiado)"),
        Tela("fiado_recebidos", "Pagamentos recebidos", vendas.fiado_recebidos, grupo="Cliente fiel (fiado)"),
        Tela("fiado_pecas", "Peças no fiado", vendas.fiado_pecas, grupo="Cliente fiel (fiado)"),
        Tela("entrega_pendentes", "Entregas pendentes", vendas.entregas_pendentes, grupo="Entregas online"),
        Tela("entrega_feitas", "Entregas feitas", vendas.entregas_feitas, grupo="Entregas online"),
        Tela("dev_nova", "Registrar devolução", vendas.registrar_devolucao_tela, grupo="Devoluções"),
        Tela("dev_historico", "Devoluções feitas", vendas.devolucoes_feitas, grupo="Devoluções"),
    ]),
    Modulo("despesas", "Despesas", ":material/receipt_long:", [
        Tela("desp_nova", "Registrar despesa", despesas.registrar, rascunhos=("despesa",)),
        Tela("desp_pagar", "Marcar como paga", despesas.marcar_paga),
        Tela("desp_parcial", "Pagar uma parte", despesas.pagar_parte),
        Tela("desp_historico", "Despesas registradas", despesas.registradas),
        Tela("desp_excluir", "Excluir despesa", despesas.excluir),
    ]),
    Modulo("estoque", "Estoque", ":material/checkroom:", [
        Tela("est_pecas", "Peças", estoque.pecas),
        Tela("est_etiquetas", "Gerador de etiquetas", estoque.etiquetas),
    ]),
    Modulo("cadastros", "Cadastros", ":material/folder_open:", [
        Tela("cad_pecas", "Tipos de peça", cadastros.tipos_de_peca),
        Tela("cad_compras", "Tipos de compra", cadastros.tipos_de_compra),
        Tela("cad_contas", "Contas e caixa", cadastros.contas_e_caixa),
        Tela("cad_plano", "Plano de contas", cadastros.plano_de_contas, grupo="Plano de contas"),
        Tela("cad_plano_nova", "Nova conta do plano", cadastros.nova_conta_plano, grupo="Plano de contas"),
        Tela("cad_plano_editar", "Editar ou excluir conta", cadastros.editar_conta_plano, grupo="Plano de contas"),
    ]),
    Modulo("financeiro", "Financeiro", ":material/account_balance:", [
        Tela("fin_conciliacao", "Conciliação bancária", financeiro.conciliacao, grupo="Banco"),
        Tela("fin_sem_extrato", "Fora do extrato", financeiro.fora_do_extrato, grupo="Banco"),
        Tela("fin_espelho", "Extrato (espelho)", financeiro.extrato, grupo="Banco"),
        Tela("fin_importar", "Importar extrato (OFX)", financeiro.importar, grupo="Banco"),
        Tela("fin_lancamento", "Novo lançamento", financeiro.novo_lancamento, grupo="Caixa"),
        Tela("fin_movimentos", "Movimentos da conta", financeiro.movimentos, grupo="Caixa"),
        Tela("fin_relatorio", "Relatório", relatorio.relatorio, grupo="Resultados"),
        Tela("fin_balancete", "Balancete", financeiro.balancete_tela, grupo="Resultados"),
        Tela("fin_saldos", "Saldos das contas", financeiro.saldos_tela, grupo="Resultados"),
        Tela("fin_cfg_contas", "Contas padrão", financeiro.config_contas, grupo="Configurações"),
        Tela("fin_cfg_saldos", "Saldo inicial", financeiro.config_saldos, grupo="Configurações"),
        Tela("fin_cfg_sem_conta", "Lançamentos sem conta", financeiro.lancamentos_sem_conta_tela,
             grupo="Configurações"),
    ]),
]
