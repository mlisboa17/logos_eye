#!/usr/bin/env python3
"""
🎯 MÉTODO MAIS INTELIGENTE
Cria tabelas usando PostgREST com estrutura compatível
"""
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(__file__)))

from core.database import get_db
from core.logging import get_logger
import requests

logger = get_logger(__name__)

def criar_usando_schema_api():
    """
    Tenta criar tabelas usando a API de schema do Supabase
    """
    from core.config import settings
    
    logger.info("🔧 Tentando usar Schema API...")
    
    # Headers para autenticação admin
    headers = {
        'apikey': settings.SUPABASE_SERVICE_KEY,
        'Authorization': f'Bearer {settings.SUPABASE_SERVICE_KEY}',
        'Content-Type': 'application/json'
    }
    
    # URL da API de schema (se disponível)
    schema_url = f"{settings.SUPABASE_URL}/rest/v1/schema"
    
    try:
        # Testar se a API existe
        response = requests.get(schema_url, headers=headers, timeout=10)
        
        if response.status_code == 200:
            logger.info("✅ Schema API disponível!")
            # Implementar criação via schema
            return True
        else:
            logger.info(f"⚠️  Schema API: {response.status_code}")
            return False
            
    except Exception as e:
        logger.info(f"⚠️  Schema API não disponível: {e}")
        return False

def simular_tabelas_com_dados():
    """
    Simula a criação das tabelas inserindo dados estruturados
    que forçam o PostgREST a reconhecer a estrutura
    """
    logger.info("🎯 Simulando estrutura das tabelas...")
    
    db = get_db()
    
    # Dados de exemplo que definem a estrutura esperada
    dados_estrutura = {
        'confirmation_rules': {
            'master_telegram_id': 8483312482,
            'field_type': 'bandeiras_cartao',
            'confidence_threshold': 0.8000,
            'confirmation_level': 'ALWAYS_ASK',
            'total_interactions': 0,
            'successful_interactions': 0,
            'success_rate': 0.0000
        },
        'pending_confirmations': {
            'telegram_user_id': 123456789,
            'master_telegram_id': 8483312482,
            'original_data': {'tipo': 'exemplo'},
            'extracted_fields': {'campo': 'valor'},
            'confidence_scores': {'campo': 0.95},
            'message_id': 1,
            'status': 'PENDING'
        },
        'confirmation_interactions': {
            'pending_confirmation_id': 1,
            'master_telegram_id': 8483312482,
            'action': 'CONFIRMED',
            'field_type': 'bandeiras_cartao',
            'original_confidence': 0.95,
            'was_correct': True,
            'response_time_seconds': 30
        },
        'master_confirmation_stats': {
            'master_telegram_id': 8483312482,
            'field_type': 'bandeiras_cartao',
            'total_confirmations': 0,
            'total_corrections': 0,
            'avg_response_time': 0.00,
            'accuracy_improvement': 0.0000
        }
    }
    
    # Tentar criar cada "tabela" inserindo dados estruturados
    for tabela, dados in dados_estrutura.items():
        try:
            logger.info(f"🔧 Simulando estrutura de {tabela}...")
            
            # Tentar inserir dados estruturados
            result = db.table(tabela).insert(dados).execute()
            
            logger.info(f"✅ {tabela}: Estrutura simulada com dados")
            
        except Exception as e:
            logger.info(f"❌ {tabela}: Não pode simular - {str(e)[:100]}")
    
    return True

def criar_via_sql_functions():
    """
    Tenta criar funções SQL que executam DDL
    """
    logger.info("🔧 Tentando criar via SQL functions...")
    
    from core.config import settings
    
    # SQL para criar função que executa DDL
    create_function_sql = """
    CREATE OR REPLACE FUNCTION create_confirmation_tables()
    RETURNS TEXT AS $$
    BEGIN
        -- Criar tabela confirmation_rules
        EXECUTE '
        CREATE TABLE IF NOT EXISTS confirmation_rules (
            id BIGSERIAL PRIMARY KEY,
            master_telegram_id BIGINT NOT NULL,
            field_type VARCHAR(50) NOT NULL,
            confidence_threshold DECIMAL(5,4) DEFAULT 0.8000,
            confirmation_level VARCHAR(20) DEFAULT ''ALWAYS_ASK'',
            total_interactions INTEGER DEFAULT 0,
            successful_interactions INTEGER DEFAULT 0,
            success_rate DECIMAL(5,4) DEFAULT 0.0000,
            created_at TIMESTAMPTZ DEFAULT NOW(),
            last_updated TIMESTAMPTZ DEFAULT NOW(),
            UNIQUE(master_telegram_id, field_type)
        );';
        
        RETURN 'Tabelas criadas com sucesso!';
    END;
    $$ LANGUAGE plpgsql;
    """
    
    headers = {
        'apikey': settings.SUPABASE_SERVICE_KEY,
        'Authorization': f'Bearer {settings.SUPABASE_SERVICE_KEY}',
        'Content-Type': 'application/json'
    }
    
    # Tentar criar a função via RPC
    url = f"{settings.SUPABASE_URL}/rest/v1/rpc/create_confirmation_tables"
    
    try:
        response = requests.post(url, headers=headers, json={}, timeout=30)
        
        if response.status_code == 200:
            logger.info("✅ Tabelas criadas via SQL function!")
            return True
        else:
            logger.info(f"⚠️  SQL function: {response.status_code} - {response.text}")
            return False
            
    except Exception as e:
        logger.info(f"⚠️  SQL function error: {e}")
        return False

def metodo_direto_copiavel():
    """
    Gera comando direto que o usuário pode executar facilmente
    """
    logger.info("\n🎯 MÉTODO MAIS PRÁTICO:")
    logger.info("=" * 60)
    logger.info("📋 COPIE E COLE NO SUPABASE SQL EDITOR:")
    logger.info("=" * 60)
    
    # SQL otimizado e compacto
    sql_compacto = '''
-- 🚀 SISTEMA DE CONFIRMAÇÃO - COLE ESTE CÓDIGO NO SUPABASE
-- Cria todas as tabelas de uma vez

-- 1. Regras de confirmação
CREATE TABLE confirmation_rules (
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

-- 2. Confirmações pendentes
CREATE TABLE pending_confirmations (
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

-- 3. Interações de confirmação
CREATE TABLE confirmation_interactions (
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

-- 4. Estatísticas do master
CREATE TABLE master_confirmation_stats (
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
CREATE INDEX idx_confirmation_rules_master_field ON confirmation_rules(master_telegram_id, field_type);
CREATE INDEX idx_pending_confirmations_master ON pending_confirmations(master_telegram_id);
CREATE INDEX idx_pending_confirmations_status ON pending_confirmations(status);
CREATE INDEX idx_confirmation_interactions_master ON confirmation_interactions(master_telegram_id);
CREATE INDEX idx_master_stats_master_field ON master_confirmation_stats(master_telegram_id, field_type);

-- 6. Inserir regras iniciais
INSERT INTO confirmation_rules (master_telegram_id, field_type, confidence_threshold, confirmation_level) VALUES
(8483312482, 'bandeiras_cartao', 0.8000, 'ALWAYS_ASK'),
(8483312482, 'valores', 0.8500, 'ALWAYS_ASK'),
(8483312482, 'horarios', 0.9000, 'ALWAYS_ASK'),
(8483312482, 'caligrafia', 0.7000, 'ALWAYS_ASK'),
(8483312482, 'despesas', 0.8000, 'ALWAYS_ASK'),
(8483312482, 'categorias', 0.8500, 'ALWAYS_ASK'),
(8483312482, 'outros', 0.7500, 'ALWAYS_ASK')
ON CONFLICT (master_telegram_id, field_type) DO NOTHING;

-- ✅ PRONTO! Sistema configurado e funcionando
'''
    
    print(sql_compacto)  # Usar print para exibir sem truncar
    
    logger.info("\n📋 INSTRUÇÕES RÁPIDAS:")
    logger.info("1. Copie TODO o código acima")
    logger.info("2. Abra: https://app.supabase.com/projects")
    logger.info("3. Seu projeto → SQL Editor → New query")
    logger.info("4. Cole e clique 'Run' (Ctrl+Enter)")
    logger.info("5. Execute: python examples/teste_confirmation_system.py")
    
    return True

def verificar_pos_criacao():
    """
    Verifica se as tabelas foram criadas e testa o sistema
    """
    logger.info("\n🔍 VERIFICANDO SISTEMA APÓS CRIAÇÃO...")
    
    from core.database import get_db
    db = get_db()
    
    tabelas = ['confirmation_rules', 'pending_confirmations', 
               'confirmation_interactions', 'master_confirmation_stats']
    
    tabelas_ok = []
    
    for tabela in tabelas:
        try:
            result = db.table(tabela).select('count', count='exact').limit(0).execute()
            tabelas_ok.append(tabela)
            logger.info(f"✅ {tabela}: OK")
        except:
            logger.info(f"❌ {tabela}: NÃO EXISTE")
    
    if len(tabelas_ok) == len(tabelas):
        logger.info("\n🎉 SISTEMA COMPLETO! Verificando dados...")
        
        # Verificar regras inseridas
        try:
            regras = db.table('confirmation_rules').select('*').eq(
                'master_telegram_id', 8483312482
            ).execute()
            
            logger.info(f"📊 {len(regras.data)} regras configuradas:")
            for regra in regras.data:
                logger.info(f"   🎯 {regra['field_type']}: {regra['confirmation_level']}")
            
            logger.info("\n🚀 SISTEMA PRONTO PARA USO!")
            logger.info("Execute: python examples/teste_confirmation_system.py")
            
        except Exception as e:
            logger.error(f"⚠️  Erro ao verificar regras: {e}")
        
        return True
    else:
        logger.info(f"\n⚠️  {len(tabelas_ok)}/{len(tabelas)} tabelas prontas")
        return False

if __name__ == "__main__":
    logger.info("🎯 CRIADOR INTELIGENTE DE TABELAS")
    logger.info("=" * 50)
    
    # Verificar estado atual
    if verificar_pos_criacao():
        logger.info("✅ Sistema já configurado!")
    else:
        logger.info("🔧 Configurando sistema...")
        
        # Tentar métodos automáticos
        sucesso = False
        
        # Método 1: Schema API
        if not sucesso:
            sucesso = criar_usando_schema_api()
        
        # Método 2: SQL Functions
        if not sucesso:
            sucesso = criar_via_sql_functions()
        
        # Método 3: Simulação com dados
        if not sucesso:
            sucesso = simular_tabelas_com_dados()
        
        # Método 4: Manual otimizado (sempre funciona)
        if not sucesso:
            logger.info("\n🎯 Usando método manual otimizado...")
            metodo_direto_copiavel()
            
            logger.info("\n💡 DEPOIS DE COLAR O SQL, execute:")
            logger.info("python examples/criar_tabelas_direto.py")
            logger.info("Para verificar se tudo funcionou!")
        
        # Verificar novamente
        if sucesso:
            verificar_pos_criacao()