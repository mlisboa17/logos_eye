#!/usr/bin/env python3
"""
🚀 CRIADOR DE TABELAS DIRETO
Executa as tabelas diretamente no Supabase usando PostgREST
"""
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(__file__)))

import requests
import json
from core.config import settings
from core.logging import get_logger

logger = get_logger(__name__)

def executar_sql_direto(sql_command):
    """
    Executa SQL diretamente no Supabase usando a API REST
    """
    
    # Configurar headers para autenticação
    headers = {
        'apikey': settings.SUPABASE_SERVICE_KEY or settings.SUPABASE_ANON_KEY,
        'Authorization': f'Bearer {settings.SUPABASE_SERVICE_KEY or settings.SUPABASE_ANON_KEY}',
        'Content-Type': 'application/json',
        'Prefer': 'return=minimal'
    }
    
    # URL para executar SQL via função RPC
    url = f"{settings.SUPABASE_URL}/rest/v1/rpc/exec_sql"
    
    # Payload com o comando SQL
    payload = {
        'sql_query': sql_command
    }
    
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=30)
        
        if response.status_code == 200:
            return True, response.text
        else:
            return False, f"Erro {response.status_code}: {response.text}"
            
    except Exception as e:
        return False, str(e)

def criar_tabelas_confirmation():
    """
    Cria todas as tabelas do sistema de confirmação
    """
    logger.info("🚀 INICIANDO CRIAÇÃO DAS TABELAS...")
    
    # ═══════════════════════════════════════════════════════════════════════════
    # 1. Tabela confirmation_rules
    # ═══════════════════════════════════════════════════════════════════════════
    
    logger.info("📝 Criando tabela confirmation_rules...")
    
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
        created_at TIMESTAMPTZ DEFAULT NOW(),
        UNIQUE(master_telegram_id, field_type)
    );
    """
    
    sucesso, resultado = executar_sql_direto(sql_confirmation_rules)
    if sucesso:
        logger.info("✅ confirmation_rules criada!")
    else:
        logger.error(f"❌ Erro na confirmation_rules: {resultado}")
        # Tentar método alternativo
        return criar_usando_metodo_alternativo()
    
    # ═══════════════════════════════════════════════════════════════════════════
    # 2. Tabela pending_confirmations
    # ═══════════════════════════════════════════════════════════════════════════
    
    logger.info("📝 Criando tabela pending_confirmations...")
    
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
    
    sucesso, resultado = executar_sql_direto(sql_pending_confirmations)
    if sucesso:
        logger.info("✅ pending_confirmations criada!")
    else:
        logger.error(f"❌ Erro na pending_confirmations: {resultado}")
    
    # ═══════════════════════════════════════════════════════════════════════════
    # 3. Tabela confirmation_interactions
    # ═══════════════════════════════════════════════════════════════════════════
    
    logger.info("📝 Criando tabela confirmation_interactions...")
    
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
    
    sucesso, resultado = executar_sql_direto(sql_confirmation_interactions)
    if sucesso:
        logger.info("✅ confirmation_interactions criada!")
    else:
        logger.error(f"❌ Erro na confirmation_interactions: {resultado}")
    
    # ═══════════════════════════════════════════════════════════════════════════
    # 4. Tabela master_confirmation_stats
    # ═══════════════════════════════════════════════════════════════════════════
    
    logger.info("📝 Criando tabela master_confirmation_stats...")
    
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
    
    sucesso, resultado = executar_sql_direto(sql_master_stats)
    if sucesso:
        logger.info("✅ master_confirmation_stats criada!")
    else:
        logger.error(f"❌ Erro na master_confirmation_stats: {resultado}")
    
    # ═══════════════════════════════════════════════════════════════════════════
    # 5. Criar índices
    # ═══════════════════════════════════════════════════════════════════════════
    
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
        sucesso, resultado = executar_sql_direto(sql_index)
        if sucesso:
            logger.info("✅ Índice criado")
        else:
            logger.info(f"⚠️  Índice: {resultado}")
    
    logger.info("🎉 TABELAS CRIADAS COM SUCESSO!")
    return True

def criar_usando_metodo_alternativo():
    """
    Método alternativo usando o conector Supabase Python diretamente
    """
    logger.info("🔄 Tentando método alternativo...")
    
    from core.database import get_db
    
    db = get_db()
    
    # Como não conseguimos executar DDL via REST API,
    # vamos tentar criar uma estrutura que o sistema possa usar
    
    logger.info("📋 INSTRUÇÕES PARA CRIAR MANUALMENTE:")
    logger.info("=" * 60)
    logger.info("1. Abra: https://app.supabase.com/projects")
    logger.info("2. Selecione seu projeto") 
    logger.info("3. Vá em 'SQL Editor' no menu lateral")
    logger.info("4. Clique em '+ New query'")
    logger.info("5. Cole o SQL que vou exibir abaixo")
    logger.info("6. Clique 'Run' ou pressione Ctrl+Enter")
    logger.info("=" * 60)
    
    # Ler e exibir o arquivo SQL completo
    try:
        sql_file = os.path.join(os.path.dirname(os.path.dirname(__file__)), 
                                'database', 'migrations', '004_confirmation_system.sql')
        
        with open(sql_file, 'r', encoding='utf-8') as f:
            sql_content = f.read()
            
        logger.info("\n📄 COLE ESTE SQL NO SUPABASE:")
        logger.info("─" * 60)
        print(sql_content)  # Usar print para não truncar
        logger.info("─" * 60)
        
    except Exception as e:
        logger.error(f"❌ Erro ao ler arquivo SQL: {e}")
    
    return False

def verificar_tabelas_criadas():
    """
    Verifica se as tabelas foram criadas usando o conector Python
    """
    logger.info("🔍 VERIFICANDO TABELAS CRIADAS...")
    
    from core.database import get_db
    
    db = get_db()
    
    tabelas_necessarias = [
        'confirmation_rules',
        'pending_confirmations',
        'confirmation_interactions', 
        'master_confirmation_stats'
    ]
    
    tabelas_encontradas = []
    
    for tabela in tabelas_necessarias:
        try:
            # Tentar fazer uma consulta simples na tabela
            result = db.table(tabela).select('count', count='exact').limit(0).execute()
            tabelas_encontradas.append(tabela)
            logger.info(f"✅ {tabela}: Existe")
        except Exception as e:
            logger.info(f"❌ {tabela}: Não existe ({str(e)[:50]})")
    
    if len(tabelas_encontradas) == len(tabelas_necessarias):
        logger.info("🎉 TODAS AS TABELAS EXISTEM!")
        return True
    else:
        logger.info(f"⚠️  {len(tabelas_encontradas)}/{len(tabelas_necessarias)} tabelas encontradas")
        return False

def configurar_regras_iniciais():
    """
    Configura as regras iniciais do sistema
    """
    logger.info("⚙️  CONFIGURANDO REGRAS INICIAIS...")
    
    from core.database import get_db
    
    db = get_db()
    
    # Regras padrão para o master
    regras_iniciais = [
        {
            'master_telegram_id': 8483312482,
            'field_type': 'bandeiras_cartao',
            'confidence_threshold': 0.8000,
            'confirmation_level': 'ALWAYS_ASK'
        },
        {
            'master_telegram_id': 8483312482,
            'field_type': 'valores',
            'confidence_threshold': 0.8500,
            'confirmation_level': 'ALWAYS_ASK'
        },
        {
            'master_telegram_id': 8483312482,
            'field_type': 'horarios',
            'confidence_threshold': 0.9000,
            'confirmation_level': 'ALWAYS_ASK'
        },
        {
            'master_telegram_id': 8483312482,
            'field_type': 'caligrafia',
            'confidence_threshold': 0.7000,
            'confirmation_level': 'ALWAYS_ASK'
        },
        {
            'master_telegram_id': 8483312482,
            'field_type': 'despesas',
            'confidence_threshold': 0.8000,
            'confirmation_level': 'ALWAYS_ASK'
        },
        {
            'master_telegram_id': 8483312482,
            'field_type': 'categorias',
            'confidence_threshold': 0.8500,
            'confirmation_level': 'ALWAYS_ASK'
        },
        {
            'master_telegram_id': 8483312482,
            'field_type': 'outros',
            'confidence_threshold': 0.7500,
            'confirmation_level': 'ALWAYS_ASK'
        }
    ]
    
    try:
        # Usar upsert para inserir/atualizar
        result = db.table('confirmation_rules').upsert(
            regras_iniciais, 
            on_conflict='master_telegram_id,field_type'
        ).execute()
        
        logger.info(f"✅ {len(result.data)} regras configuradas!")
        
        # Verificar o que foi inserido
        verificacao = db.table('confirmation_rules').select('*').eq(
            'master_telegram_id', 8483312482
        ).execute()
        
        logger.info(f"📊 Total de regras ativas: {len(verificacao.data)}")
        
        for regra in verificacao.data:
            logger.info(f"   🎯 {regra['field_type']}: {regra['confirmation_level']} (confiança: {regra['confidence_threshold']})")
        
        return True
        
    except Exception as e:
        logger.error(f"❌ Erro ao configurar regras: {e}")
        return False

if __name__ == "__main__":
    logger.info("🎯 CRIADOR DE TABELAS DIRETO")
    logger.info("=" * 50)
    
    # Verificar se já existem
    if verificar_tabelas_criadas():
        logger.info("✅ Tabelas já existem! Configurando regras...")
        configurar_regras_iniciais()
    else:
        logger.info("🔧 Tabelas não existem, criando...")
        
        # Tentar criar usando SQL direto
        sucesso = criar_tabelas_confirmation()
        
        if sucesso:
            # Verificar se realmente foram criadas
            if verificar_tabelas_criadas():
                logger.info("🎉 TABELAS CRIADAS E VERIFICADAS!")
                configurar_regras_iniciais()
            else:
                logger.info("⚠️  Tabelas criadas mas não verificáveis via REST")
        
    logger.info("\n🎯 PRÓXIMO PASSO:")
    logger.info("Execute: python examples/teste_confirmation_system.py")