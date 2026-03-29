#!/usr/bin/env python3
"""
Exemplo de como usar o conector Supabase diretamente do Python
para criar as tabelas do sistema de confirmação automaticamente.
"""
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(__file__)))

from core.database import get_db
from core.logging import get_logger

logger = get_logger(__name__)

def criar_tabelas_confirmacao():
    """
    Cria todas as tabelas do sistema de confirmação usando o conector Supabase.
    Muito mais fácil que executar SQL manualmente!
    """
    db = get_db()
    
    try:
        # 1. Tabela de regras de confirmação
        logger.info("🔧 Criando tabela confirmation_rules...")
        
        # Usando RPC (Remote Procedure Call) para executar SQL diretamente
        sql_confirmation_rules = """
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
            last_updated TIMESTAMPTZ DEFAULT NOW(),
            created_at TIMESTAMPTZ DEFAULT NOW()
        );
        """
        
        result = db.rpc('exec_sql', {'sql_query': sql_confirmation_rules}).execute()
        logger.info("✅ Tabela confirmation_rules criada!")
        
        # 2. Tabela de confirmações pendentes  
        logger.info("🔧 Criando tabela pending_confirmations...")
        
        sql_pending_confirmations = """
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
        """
        
        result = db.rpc('exec_sql', {'sql_query': sql_pending_confirmations}).execute()
        logger.info("✅ Tabela pending_confirmations criada!")
        
        # 3. Tabela de interações de confirmação
        logger.info("🔧 Criando tabela confirmation_interactions...")
        
        sql_confirmation_interactions = """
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
        """
        
        result = db.rpc('exec_sql', {'sql_query': sql_confirmation_interactions}).execute()
        logger.info("✅ Tabela confirmation_interactions criada!")
        
        # 4. Tabela de estatísticas do master
        logger.info("🔧 Criando tabela master_confirmation_stats...")
        
        sql_master_stats = """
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
        """
        
        result = db.rpc('exec_sql', {'sql_query': sql_master_stats}).execute()
        logger.info("✅ Tabela master_confirmation_stats criada!")
        
        # 5. Criar índices para performance
        logger.info("🔧 Criando índices...")
        
        indices = [
            "CREATE INDEX IF NOT EXISTS idx_confirmation_rules_master_field ON confirmation_rules(master_telegram_id, field_type);",
            "CREATE INDEX IF NOT EXISTS idx_pending_confirmations_master ON pending_confirmations(master_telegram_id);", 
            "CREATE INDEX IF NOT EXISTS idx_pending_confirmations_status ON pending_confirmations(status);",
            "CREATE INDEX IF NOT EXISTS idx_pending_confirmations_expires ON pending_confirmations(expires_at);",
            "CREATE INDEX IF NOT EXISTS idx_confirmation_interactions_master ON confirmation_interactions(master_telegram_id);",
            "CREATE INDEX IF NOT EXISTS idx_confirmation_interactions_field ON confirmation_interactions(field_type);",
            "CREATE INDEX IF NOT EXISTS idx_master_stats_master_field ON master_confirmation_stats(master_telegram_id, field_type);"
        ]
        
        for sql_index in indices:
            result = db.rpc('exec_sql', {'sql_query': sql_index}).execute()
            
        logger.info("✅ Todos os índices criados!")
        
        # 6. Verificar se as tabelas foram criadas
        logger.info("🔍 Verificando tabelas criadas...")
        
        # Lista todas as tabelas
        tables_result = db.rpc('exec_sql', {
            'sql_query': """
            SELECT table_name 
            FROM information_schema.tables 
            WHERE table_schema = 'public' 
            AND table_name LIKE '%confirmation%'
            ORDER BY table_name;
            """
        }).execute()
        
        logger.info(f"📋 Tabelas encontradas: {tables_result.data}")
        
        return True
        
    except Exception as e:
        logger.error(f"❌ Erro ao criar tabelas: {e}")
        return False

def testar_insercao():
    """
    Testa inserção de dados usando o conector Supabase
    (muito mais fácil que SQL manual!)
    """
    db = get_db()
    
    try:
        logger.info("🧪 Testando inserção de regra de confirmação...")
        
        # Inserir usando o método .table().insert() do Supabase
        result = db.table('confirmation_rules').insert({
            'master_telegram_id': 8483312482,
            'field_type': 'bandeiras_cartao',
            'confidence_threshold': 0.8000,
            'confirmation_level': 'ALWAYS_ASK'
        }).execute()
        
        logger.info(f"✅ Regra inserida: {result.data}")
        
        # Consultar os dados inseridos
        logger.info("🔍 Consultando dados inseridos...")
        
        consulta = db.table('confirmation_rules').select('*').eq(
            'master_telegram_id', 8483312482
        ).execute()
        
        logger.info(f"📋 Dados encontrados: {consulta.data}")
        
        return True
        
    except Exception as e:
        logger.error(f"❌ Erro no teste: {e}")
        return False

if __name__ == "__main__":
    logger.info("🚀 Iniciando criação de tabelas com conector Supabase...")
    
    # Criar as tabelas
    sucesso_criacao = criar_tabelas_confirmacao()
    
    if sucesso_criacao:
        logger.info("🎉 Tabelas criadas com sucesso!")
        
        # Testar inserção
        sucesso_teste = testar_insercao()
        
        if sucesso_teste:
            logger.info("🎯 Sistema de confirmação pronto para uso!")
        else:
            logger.error("⚠️  Erro nos testes, mas tabelas foram criadas")
    else:
        logger.error("💥 Falha na criação das tabelas")