-- database/migrations/004_confirmation_system.sql
-- Migration para sistema de confirmação obrigatória e aprendizado progressivo
-- Execute este script no SQL Editor do Supabase

-- Tabela de regras de confirmação por frentista e tipo de campo
CREATE TABLE IF NOT EXISTS confirmation_rules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    frentista_id BIGINT NOT NULL,
    field_type TEXT NOT NULL,
    confirmation_level TEXT NOT NULL DEFAULT 'always_ask',
    confidence_threshold DECIMAL(3,2) NOT NULL DEFAULT 0.8,
    total_predictions INTEGER NOT NULL DEFAULT 0,
    correct_predictions INTEGER NOT NULL DEFAULT 0,
    accuracy_rate DECIMAL(5,4) NOT NULL DEFAULT 0.0,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    last_updated TIMESTAMPTZ DEFAULT NOW(),
    
    CONSTRAINT unique_frentista_field UNIQUE (frentista_id, field_type),
    CONSTRAINT valid_confidence_threshold CHECK (confidence_threshold >= 0.0 AND confidence_threshold <= 1.0),
    CONSTRAINT valid_accuracy_rate CHECK (accuracy_rate >= 0.0 AND accuracy_rate <= 1.0),
    CONSTRAINT valid_confirmation_level CHECK (confirmation_level IN ('always_ask', 'selective_ask', 'auto_process'))
);

-- Tabela de confirmações pendentes
CREATE TABLE IF NOT EXISTS pending_confirmations (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    frentista_id INTEGER NOT NULL,
    frentista_name TEXT NOT NULL,
    extracted_data JSONB NOT NULL,
    confidence_scores JSONB NOT NULL,
    is_confirmed BOOLEAN NOT NULL DEFAULT FALSE,
    confirmed_at TIMESTAMP WITH TIME ZONE,
    confirmed_by INTEGER,
    corrections JSONB DEFAULT '{}',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    telegram_message_id INTEGER
);

-- Tabela de interações de confirmação para aprendizado
CREATE TABLE IF NOT EXISTS confirmation_interactions (
    id TEXT PRIMARY KEY,
    confirmation_id TEXT NOT NULL REFERENCES pending_confirmations(id),
    frentista_id INTEGER NOT NULL,
    field_type TEXT NOT NULL,
    predicted_value TEXT NOT NULL,
    confidence_score REAL NOT NULL,
    was_correct BOOLEAN NOT NULL,
    corrected_value TEXT,
    correction_type TEXT,
    response_time_seconds REAL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Tabela de estatísticas do master
CREATE TABLE IF NOT EXISTS master_confirmation_stats (
    id SERIAL PRIMARY KEY,
    total_confirmations INTEGER NOT NULL DEFAULT 0,
    total_corrections INTEGER NOT NULL DEFAULT 0,
    accuracy_by_field JSONB DEFAULT '{}',
    accuracy_by_frentista JSONB DEFAULT '{}',
    daily_stats JSONB DEFAULT '{}',
    last_updated TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Índices para performance
CREATE INDEX IF NOT EXISTS idx_confirmation_rules_frentista ON confirmation_rules(frentista_id);
CREATE INDEX IF NOT EXISTS idx_confirmation_rules_field_type ON confirmation_rules(field_type);
CREATE INDEX IF NOT EXISTS idx_pending_confirmations_frentista ON pending_confirmations(frentista_id);
CREATE INDEX IF NOT EXISTS idx_pending_confirmations_session ON pending_confirmations(session_id);
CREATE INDEX IF NOT EXISTS idx_pending_confirmations_confirmed ON pending_confirmations(is_confirmed);
CREATE INDEX IF NOT EXISTS idx_confirmation_interactions_frentista ON confirmation_interactions(frentista_id);
CREATE INDEX IF NOT EXISTS idx_confirmation_interactions_field_type ON confirmation_interactions(field_type);
CREATE INDEX IF NOT EXISTS idx_confirmation_interactions_created_at ON confirmation_interactions(created_at);

-- Comentários das tabelas
COMMENT ON TABLE confirmation_rules IS 'Regras de confirmação por frentista e tipo de campo';
COMMENT ON TABLE pending_confirmations IS 'Confirmações aguardando validação do master';
COMMENT ON TABLE confirmation_interactions IS 'Histórico de interações para aprendizado do sistema';
COMMENT ON TABLE master_confirmation_stats IS 'Estatísticas consolidadas para o usuário master';

-- Comentários das colunas principais
COMMENT ON COLUMN confirmation_rules.confirmation_level IS 'Nível: always_ask, selective_ask, auto_process';
COMMENT ON COLUMN confirmation_rules.confidence_threshold IS 'Confiança mínima para processamento automático';
COMMENT ON COLUMN confirmation_rules.accuracy_rate IS 'Taxa de acerto calculada automaticamente';

COMMENT ON COLUMN pending_confirmations.extracted_data IS 'JSON com dados extraídos das imagens';
COMMENT ON COLUMN pending_confirmations.confidence_scores IS 'JSON com pontuações de confiança por campo';
COMMENT ON COLUMN pending_confirmations.corrections IS 'JSON com correções aplicadas pelo master';

COMMENT ON COLUMN confirmation_interactions.was_correct IS 'Se a predição inicial estava correta';
COMMENT ON COLUMN confirmation_interactions.correction_type IS 'Tipo de correção: confirm, reject, correct';

-- Triggers para atualização automática de timestamps
CREATE OR REPLACE FUNCTION update_modified_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.last_updated = NOW();
    RETURN NEW;
END;
$$ language 'plpgsql';

CREATE TRIGGER update_confirmation_rules_modtime 
    BEFORE UPDATE ON confirmation_rules 
    FOR EACH ROW EXECUTE FUNCTION update_modified_column();

CREATE TRIGGER update_master_stats_modtime 
    BEFORE UPDATE ON master_confirmation_stats 
    FOR EACH ROW EXECUTE FUNCTION update_modified_column();