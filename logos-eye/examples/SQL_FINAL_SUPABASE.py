#!/usr/bin/env python3
"""
🎯 VERSÃO DEFINITIVA - SQL COMPACTO E OTIMIZADO
Cole este SQL no Supabase e pronto!
"""

print("""
════════════════════════════════════════════════════════════════════════════════
🚀 SISTEMA DE CONFIRMAÇÃO LOGOS EYE
════════════════════════════════════════════════════════════════════════════════

📋 INSTRUÇÕES:
1. Copie TODO o código SQL abaixo
2. Abra: https://app.supabase.com/projects
3. Selecione seu projeto
4. Clique em "SQL Editor" (lado esquerdo)
5. Clique em "+ New query" 
6. Cole o código abaixo
7. Clique "Run" ou pressione Ctrl+Enter

════════════════════════════════════════════════════════════════════════════════
📄 CÓDIGO SQL PARA COLAR:
════════════════════════════════════════════════════════════════════════════════
""")

sql_final = '''
-- 🚀 SISTEMA DE CONFIRMAÇÃO LOGOS EYE
-- Execute este código completo no SQL Editor do Supabase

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
'''

print(sql_final)

print("""
════════════════════════════════════════════════════════════════════════════════
✅ DEPOIS DE EXECUTAR O SQL:
════════════════════════════════════════════════════════════════════════════════

1. Execute o verificador:
   python examples/teste_confirmation_system.py

2. Teste o sistema completo:
   python main.py

3. Verifique no Telegram se as confirmações aparecem!

════════════════════════════════════════════════════════════════════════════════
🎯 RESUMO DO QUE FOI CRIADO:
════════════════════════════════════════════════════════════════════════════════

✅ 4 Tabelas principais:
   - confirmation_rules (regras por campo)
   - pending_confirmations (confirmações aguardando)
   - confirmation_interactions (histórico de aprendizado)  
   - master_confirmation_stats (estatísticas do master)

✅ 7 Índices para performance

✅ 7 Regras iniciais configuradas:
   - bandeiras_cartao (confiança 80%)
   - valores (confiança 85%)
   - horarios (confiança 90%) 
   - caligrafia (confiança 70%)
   - despesas (confiança 80%)
   - categorias (confiança 85%)
   - outros (confiança 75%)

✅ Sistema começa em modo "ALWAYS_ASK" e aprende progressivamente!

════════════════════════════════════════════════════════════════════════════════
💡 O sistema está configurado para:
════════════════════════════════════════════════════════════════════════════════

🔹 SEMPRE pedir confirmação inicialmente
🔹 Aprender com suas correções
🔹 Reduzir confirmações conforme ganha confiança
🔹 Evoluir de ALWAYS_ASK → SELECTIVE_ASK → AUTO_PROCESS

🎉 PRONTO PARA USO! Cole o SQL acima no Supabase! 🎉
""")