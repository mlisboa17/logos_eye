-- ============================================================
-- Migration 003 — Protocolo de Contingência + Sugestão Preditiva
-- Logos Eye Alfa — Grupo Lisboa
-- ============================================================

-- ─── Tabela de Auditorias (Escalonamento Master) ───────────────────────────
CREATE TABLE IF NOT EXISTS auditoria_items (
    id                  TEXT        PRIMARY KEY,
    session_id          TEXT        NOT NULL,
    company_id          TEXT        NOT NULL,
    transaction_id      TEXT,
    frentista_tg_id     BIGINT      NOT NULL,
    frentista_nome      TEXT,
    motivo              TEXT        NOT NULL,
    campos_suspeitos    JSONB       DEFAULT '[]',
    mensagem_master     TEXT,
    status              TEXT        NOT NULL DEFAULT 'PENDENTE_AUDITORIA',
    resolucao_master    JSONB,
    criado_em           TIMESTAMPTZ DEFAULT NOW(),
    resolvido_em        TIMESTAMPTZ,

    CONSTRAINT fk_session FOREIGN KEY (session_id)
        REFERENCES closing_sessions(id) ON DELETE CASCADE
);

CREATE INDEX idx_auditoria_company   ON auditoria_items(company_id);
CREATE INDEX idx_auditoria_status    ON auditoria_items(status);
CREATE INDEX idx_auditoria_session   ON auditoria_items(session_id);

-- ─── Tabela de Post-its Digitais ──────────────────────────────────────────
CREATE TABLE IF NOT EXISTS postits_digitais (
    id                  TEXT        PRIMARY KEY,
    session_id          TEXT        NOT NULL,
    company_id          TEXT        NOT NULL,
    transaction_id      TEXT,
    campo               TEXT        NOT NULL,
    imagem_recorte_path TEXT,
    ocr_tentativas      INT         DEFAULT 1,
    motivo              TEXT        DEFAULT 'LEITURA_ILEGIVEL',
    resolvido           BOOLEAN     DEFAULT FALSE,
    resolucao           TEXT,
    criado_em           TIMESTAMPTZ DEFAULT NOW(),
    resolvido_em        TIMESTAMPTZ
);

CREATE INDEX idx_postit_session   ON postits_digitais(session_id);
CREATE INDEX idx_postit_company   ON postits_digitais(company_id);
CREATE INDEX idx_postit_resolvido ON postits_digitais(resolvido);

-- ─── Tabela de Histórico Preditivo ────────────────────────────────────────
-- Alimentada pelo LearningService após cada confirmação.
-- A ContingencyService usa para sugestão (valor + horário → colaborador).
CREATE TABLE IF NOT EXISTS historico_preditivo (
    id              BIGSERIAL   PRIMARY KEY,
    company_id      TEXT        NOT NULL,
    nome_colaborador TEXT       NOT NULL,
    codigo_conta    TEXT        NOT NULL,
    valor_brl       NUMERIC(10,2) NOT NULL,
    hora_min        INT,           -- HH*60 + MM (NULL se horário não disponível)
    dia_semana      INT,           -- 0=seg, 6=dom
    session_id      TEXT,
    confirmado_por  BIGINT,        -- telegram_id de quem confirmou
    criado_em       TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_hist_company_colaborador ON historico_preditivo(company_id, nome_colaborador);
CREATE INDEX idx_hist_valor               ON historico_preditivo(valor_brl);

-- ─── Tabela de Solicitações de Close-up ───────────────────────────────────
CREATE TABLE IF NOT EXISTS closeup_requests (
    id              TEXT        PRIMARY KEY DEFAULT gen_random_uuid()::TEXT,
    session_id      TEXT        NOT NULL,
    company_id      TEXT        NOT NULL,
    transaction_id  TEXT,
    campo           TEXT        NOT NULL,
    confianca_antes NUMERIC(4,3),
    confianca_depois NUMERIC(4,3),
    imagem_closeup_path TEXT,
    status          TEXT        DEFAULT 'PENDENTE',   -- PENDENTE | RECEBIDO | RESOLVIDO
    criado_em       TIMESTAMPTZ DEFAULT NOW()
);

-- ─── View: Pendências por sessão (útil para /pendencias command) ──────────
CREATE OR REPLACE VIEW v_pendencias_sessao AS
SELECT
    s.id AS session_id,
    s.company_id,
    COUNT(DISTINCT a.id)  FILTER (WHERE a.status = 'PENDENTE_AUDITORIA') AS auditorias_pendentes,
    COUNT(DISTINCT p.id)  FILTER (WHERE p.resolvido = FALSE)             AS postits_pendentes,
    COUNT(DISTINCT c.id)  FILTER (WHERE c.status = 'PENDENTE')           AS closeups_pendentes
FROM closing_sessions s
LEFT JOIN auditoria_items  a ON a.session_id = s.id
LEFT JOIN postits_digitais p ON p.session_id = s.id
LEFT JOIN closeup_requests c ON c.session_id = s.id
GROUP BY s.id, s.company_id;

-- ─── RLS (Row Level Security) multi-tenant ────────────────────────────────
ALTER TABLE auditoria_items     ENABLE ROW LEVEL SECURITY;
ALTER TABLE postits_digitais    ENABLE ROW LEVEL SECURITY;
ALTER TABLE historico_preditivo ENABLE ROW LEVEL SECURITY;
ALTER TABLE closeup_requests    ENABLE ROW LEVEL SECURITY;

-- Política: só vê dados da própria empresa
CREATE POLICY tenant_isolation_auditoria ON auditoria_items
    USING (company_id = current_setting('app.company_id', TRUE));

CREATE POLICY tenant_isolation_postit ON postits_digitais
    USING (company_id = current_setting('app.company_id', TRUE));

CREATE POLICY tenant_isolation_hist ON historico_preditivo
    USING (company_id = current_setting('app.company_id', TRUE));

CREATE POLICY tenant_isolation_closeup ON closeup_requests
    USING (company_id = current_setting('app.company_id', TRUE));
