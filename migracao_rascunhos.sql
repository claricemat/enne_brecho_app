-- Rascunhos salvos automaticamente (compra, avaliação, sacola da venda, despesa).
-- Uma linha por usuária + formulário; o app grava a cada alteração e apaga
-- depois que o formulário é registrado. Rodar no SQL Editor do Supabase
-- ANTES de subir o código novo.

CREATE TABLE IF NOT EXISTS rascunho (
    usuario       text        NOT NULL,
    chave         text        NOT NULL,
    dados         jsonb       NOT NULL,
    atualizado_em timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (usuario, chave)
);
