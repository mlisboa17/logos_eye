-- 🚀 SISTEMA DE CONFIRMAÇÃO LOGOS EYE
-- Cole este SQL no Supabase SQL Editor

-- 1. Tabela de regras de confirmação
CREATE TABLE IF NOT EXISTS confirmation_rules (
    id BIGSERIAL PRIMARY KEY,
    master_telegram_id BIGINT NOT NULL,
    field_type VARCHAR(50) NOT NULL,
    confidence_threshold DECIMAL(5,4) DEFAULT 0.8000,
    confirmation_level VARCHAR(20) DEFAULT 'ALWAYS_ASK' 
        CHECK (confirmation_level IN ('ALWAYS_ASK', 'SELECTIVE_ASK', 'AUTO_PROCESS')),
    total_interactions INTEGER DEFAULT 0,
    successful_interactions INTEGER DEFAULT 0,
    success_rate DECIMAL(5,4) DEFAULT 0.0000,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    last_updated TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(master_telegram_id, field_type)
);

-- 2. Tabela de confirmações pendentes
CREATE TABLE IF NOT EXISTS pending_confirmations (
    id BIGSERIAL PRIMARY KEY,
    telegram_user_id BIGINT NOT NULL,
    master_telegram_id BIGINT NOT NULL,
    original_data JSONB NOT NULL,
    extracted_fields JSONB NOT NULL,
    confidence_scores JSONB,
    message_id INTEGER,
    expires_at TIMESTAMPTZ DEFAULT NOW() + INTERVAL '1 hour',
    status VARCHAR(20) DEFAULT 'PENDING' 
        CHECK (status IN ('PENDING', 'CONFIRMED', 'REJECTED', 'EXPIRED', 'CORRECTED')),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 3. Tabela de interações de confirmação
CREATE TABLE IF NOT EXISTS confirmation_interactions (
    id BIGSERIAL PRIMARY KEY,
    pending_confirmation_id BIGINT REFERENCES pending_confirmations(id) ON DELETE CASCADE,
    master_telegram_id BIGINT NOT NULL,
    action VARCHAR(20) NOT NULL CHECK (action IN ('CONFIRMED', 'REJECTED', 'CORRECTED')),
    corrected_data JSONB,
    field_type VARCHAR(50) NOT NULL,
    original_confidence DECIMAL(5,4),
    was_correct BOOLEAN,
    feedback_quality DECIMAL(5,4),
    response_time_seconds INTEGER,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 4. Tabela de estatísticas do master
CREATE TABLE IF NOT EXISTS master_confirmation_stats (
    id BIGSERIAL PRIMARY KEY,
    master_telegram_id BIGINT NOT NULL,
    field_type VARCHAR(50) NOT NULL,
    total_confirmations INTEGER DEFAULT 0,
    total_corrections INTEGER DEFAULT 0,
    avg_response_time DECIMAL(8,2) DEFAULT 0.00,
    accuracy_improvement DECIMAL(5,4) DEFAULT 0.0000,
    last_interaction TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(master_telegram_id, field_type)
);

-- 5. Índices para performance
CREATE INDEX IF NOT EXISTS idx_confirmation_rules_master_field ON confirmation_rules(master_telegram_id, field_type);
CREATE INDEX IF NOT EXISTS idx_pending_confirmations_master ON pending_confirmations(master_telegram_id);
CREATE INDEX IF NOT EXISTS idx_pending_confirmations_status ON pending_confirmations(status);
CREATE INDEX IF NOT EXISTS idx_pending_confirmations_expires ON pending_confirmations(expires_at);
CREATE INDEX IF NOT EXISTS idx_confirmation_interactions_master ON confirmation_interactions(master_telegram_id);
CREATE INDEX IF NOT EXISTS idx_confirmation_interactions_field ON confirmation_interactions(field_type);
CREATE INDEX IF NOT EXISTS idx_master_stats_master_field ON master_confirmation_stats(master_telegram_id, field_type);

-- 6. Inserir regras iniciais para o master
INSERT INTO confirmation_rules (master_telegram_id, field_type, confidence_threshold, confirmation_level) VALUES
(8483312482, 'bandeiras_cartao', 0.8000, 'ALWAYS_ASK'),
(8483312482, 'valores', 0.8500, 'ALWAYS_ASK'),
(8483312482, 'horarios', 0.9000, 'ALWAYS_ASK'),
(8483312482, 'caligrafia', 0.7000, 'ALWAYS_ASK'),
(8483312482, 'despesas', 0.8000, 'ALWAYS_ASK'),
(8483312482, 'categorias', 0.8500, 'ALWAYS_ASK'),
(8483312482, 'outros', 0.7500, 'ALWAYS_ASK')
ON CONFLICT (master_telegram_id, field_type) DO NOTHING;

-- ✅ Sistema configurado! Todas as tabelas e dados iniciais criados.