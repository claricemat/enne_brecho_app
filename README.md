# ENNE Brechó — Sistema de administração

## Rodando localmente

1. Instale as dependências:
   ```
   pip install -r requirements.txt
   ```

2. Copie o arquivo de exemplo de segredos e preencha com a connection string do Supabase:
   ```
   cp .streamlit/secrets.toml.example .streamlit/secrets.toml
   ```
   Pegue a connection string em Supabase → Project Settings → Database →
   Connection string (URI), e troque `[SUA-SENHA]` pela senha real do banco.

3. Rode o app:
   ```
   streamlit run app.py
   ```

## Estrutura

- `app.py` — porta de entrada: login, menu lateral, abas abertas e a sub-janela ativa
- `menu.py` — lista das janelas e sub-janelas do sistema. **Para criar, renomear ou mudar uma sub-janela de lugar, mexa aqui**
- `navegacao.py` — barra principal, faixa de sub-janelas e abas no topo (cada aba aberta continua montada, por isso trocar de aba não perde o que foi digitado)
- `estilo.py` — cores e aparência (rosa, creme e o verde do gatinho)
- `telas/` — uma função por sub-janela. Nas telas use `return`, nunca `st.stop()`, que interromperia também as outras abas
- `telas/inicio.py` — janela App ("Olá, nome!"); o conteúdo está em `painel.py`
- `painel.py` — dashboard: filtro de período, 10 cartões (estoque, vendas, margem, resultado, despesas e fornecedoras a pagar/pagas) e um gráfico por vez, escolhido nos botões (a pagar por dia, vendas por dia, tipos e tamanhos mais vendidos)
- `db.py` — conexão com o Postgres (Supabase) e função auxiliar `run_query`
- `telas/fornecedoras.py` — lista e cadastro de fornecedoras
- `telas/compras.py` — compras, avaliações e pagamentos às fornecedoras
- `telas/vendas.py` — registrar venda (com a sacola), histórico de vendas, cliente fiel (fiado), entregas online e devoluções
- `exportacao_vendas.py` — exporta o histórico de vendas filtrado em xlsx (abas "Vendas" e "Peças vendidas")
- `telas/estoque.py` — peças em estoque e gerador de etiquetas
- `telas/cadastros.py` — tipos de peça, tipos de compra, contas/caixa e plano de contas (Grupo › Subgrupo › Analítico)
- `telas/financeiro.py` — conciliação bancária, extrato, importação OFX, caixa, balancete, saldos e configurações
- `telas/relatorio.py` — relatório, aberto pelo Financeiro
- `etiquetas.py` — PDF das etiquetas 4 × 4 cm (uma por página ou grade em A4)
- `plano.py` — funções do plano de contas (grupos, subgrupos, rótulos)
- `ofx_parser.py` — leitor de arquivos OFX (versões 1 e 2)
- `financeiro.py` — importação do extrato, conciliação automática com os movimentos do sistema (view `movimento_financeiro`), lançamentos manuais, saldos e balancete
- `contas_ui.py` — campo "em qual conta/caixa entrou o dinheiro" usado em Vendas
- `pagamento_parcial.py` — pagar só uma parte de uma despesa ou de uma parcela de compra (o restante continua em aberto, com o mesmo vencimento ou outro, se escolhido)
- `parcelas.py` — parcelamento (divisão em parcelas e o bloco de tela usado em Compras e Despesas)
- `compras_parcelas.py` — parcelas de uma compra (consulta e reparcelamento), excluir/desfazer compra e excluir avaliação
- `cobrancas.py` — cobranças das fornecedoras e o alerta de quem está cobrando (com parcela em aberto)
- `controle_vendas.py` — formas de pagamento da venda (até duas por venda), fiado (cliente fiel: quem deve e pagamentos recebidos) e entregas das vendas online
- `devolucoes.py` — devolução de peças vendidas (volta ao estoque e desconta da receita)
- `telas/despesas.py` — nova despesa, pagar, pagamento parcial, histórico e excluir (à vista ou parceladas, numa conta analítica do plano de contas)
- `controle_pagamentos.py` — sub-janelas "Pagar fornecedoras" (baixa com desconto e formas de pagamento combinadas; junto com a alteração de vencimentos) e "Controle de pagamentos (peças)" (cartões, tabela filtrável, cobranças) da página de Compras
- `editar_compra.py` — editar uma compra já registrada (preço de venda das peças que estão no estoque)
- `exportacao_compras.py` — exporta a tabela de compras em Excel e PDF
- `pdf_avaliacao.py` — PDF com as duas propostas (A curto prazo / B longo prazo) enviado à fornecedora
- `prazos_proposta.py` — condições das propostas da avaliação (à vista em até 10 dias; parcelada com nº de parcelas, 1ª em dias úteis e intervalo)
- `formatacao.py` — valores e datas no padrão brasileiro
- `rascunhos.py` — salvamento automático do que está sendo digitado (compra, avaliação nova ou em edição, sacola da venda, despesa) na tabela `rascunho`; se a internet cair e a página recarregar, o formulário volta preenchido
- `db.py` — conexão com o banco; cada consulta usa o horário de Brasília (vendas depois das 21h ficam no dia certo)
- `migracao_*.sql` — rodar no SQL Editor do Supabase, na ordem em que foram criadas. **Sempre rode o `.sql` novo antes de subir o código novo.** O mais recente é `migracao_telegram.sql` (tabelas do robô do Telegram)

## Deploy no Streamlit Community Cloud

1. Suba este projeto num repositório do GitHub (o `.gitignore` impede o
   `secrets.toml` real de subir junto — só o `.example` vai)
2. Em share.streamlit.io, conecte o repositório
3. Em Settings → Secrets do app, cole o conteúdo do seu `secrets.toml` real
   (com a senha verdadeira)

## Robô do Telegram (despesas pagas e pagamento de fornecedoras)

`supabase/functions/robo-telegram/index.ts` é uma Edge Function do Supabase, separada do app do
Streamlit. Ela lê as mensagens do grupo, mostra o que entendeu e só grava depois do botão Confirmar.
As regras de baixa repetem as de `controle_pagamentos.py` e `pagamento_parcial.py`: **se mudar a
regra lá, mude aqui também**. Cada pagamento lido fica em `telegram_lancamento`, com quem enviou e
quem confirmou.

1. Rode `migracao_telegram.sql` no SQL Editor.
2. Publique a função com o nome `robo-telegram` e a verificação de JWT desligada (pela linha de
   comando, o `supabase/config.toml` já cuida disso: `supabase functions deploy robo-telegram`).
3. Em Edge Functions → Secrets, cadastre `TELEGRAM_BOT_TOKEN`, `ANTHROPIC_API_KEY`,
   `TELEGRAM_GRUPO_ID` e `TELEGRAM_USUARIOS` (`id:nome,id:nome`). O comando `/id` no grupo mostra os
   ids. `ANTHROPIC_MODEL` é opcional: o padrão é o `claude-haiku-5-5`, o mais barato. **Nunca coloque essas chaves no código: o repositório é público.**
4. Abra o endereço da função no navegador: ela se liga ao Telegram e mostra se falta algum secret.
