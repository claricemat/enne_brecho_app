-- ============================================================
-- ENNE Brechó — Robô do Telegram (despesas pagas e pagamento de fornecedoras)
-- Rodar no SQL Editor do Supabase, de uma vez (é tudo uma transação).
-- Rodar ANTES de publicar a função robo-telegram.
--
-- Só cria duas tabelas novas; nada do que já existe é alterado.
-- ============================================================

BEGIN;

-- Cada pagamento lido no grupo: o que foi escrito, o que o robô entendeu,
-- quem confirmou e qual registro foi criado (despesa ou baixa_compra).
CREATE TABLE telegram_lancamento (
    id              serial PRIMARY KEY,
    chat_id         bigint NOT NULL,
    bot_message_id  bigint,                        -- mensagem do robô com os botões
    texto           text NOT NULL,                 -- mensagem original + correções
    enviado_por     text NOT NULL,
    dados           jsonb NOT NULL,                -- o que será gravado
    opcoes          jsonb NOT NULL DEFAULT '[]',   -- botões da pergunta atual
    versao          integer NOT NULL DEFAULT 1,    -- botão de versão antiga não vale mais
    status          text NOT NULL DEFAULT 'aguardando'
                    CHECK (status IN ('aguardando', 'confirmado', 'cancelado')),
    despesa_id      integer REFERENCES despesa(id) ON DELETE SET NULL,
    baixa_id        integer REFERENCES baixa_compra(id) ON DELETE SET NULL,
    resolvido_por   text,
    resolvido_em    timestamptz,
    criado_em       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_telegram_lancamento_mensagem ON telegram_lancamento(chat_id, bot_message_id);

-- O Telegram pode reenviar o mesmo aviso; aqui fica o que já foi tratado.
CREATE TABLE telegram_update (
    update_id    bigint PRIMARY KEY,
    recebido_em  timestamptz NOT NULL DEFAULT now()
);

-- Fecha as duas tabelas para a API pública do Supabase. O app e o robô entram
-- direto no banco como donos das tabelas e continuam funcionando.
ALTER TABLE telegram_lancamento ENABLE ROW LEVEL SECURITY;
ALTER TABLE telegram_update ENABLE ROW LEVEL SECURITY;

COMMIT;
