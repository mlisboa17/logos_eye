#!/usr/bin/env python3
"""
Criador de tabelas Supabase usando migrations
Abordagem mais robusta e compatível
"""
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(__file__)))

from core.database import get_db
from core.logging import get_logger

logger = get_logger(__name__)

def executar_migration_004():
    """
    Executa a migration 004 usando operações nativas do Supabase
    """
    db = get_db()
    
    logger.info("🚀 Executando migration 004 - Sistema de Confirmação")
    
    try:
        # ═══════════════════════════════════════════════════════════════════════════
        # 1️⃣ Verificar se já existem as tabelas
        # ═══════════════════════════════════════════════════════════════════════════
        
        logger.info("🔍 Verificando tabelas existentes...")
        
        # Testar se a tabela já existe tentando fazer uma consulta
        try:
            teste = db.table('confirmation_rules').select('count', count='exact').limit(0).execute()
            logger.info("ℹ️  Tabelas já existem! Pulando criação...")
            return True
        except:
            logger.info("✅ Tabelas não existem, prosseguindo com criação...")
        
        # ═══════════════════════════════════════════════════════════════════════════
        # 2️⃣ Criar usando inserções estruturadas (workaround inteligente)
        # ═══════════════════════════════════════════════════════════════════════════
        
        logger.info("🎯 Executando workaround: criação via estruturas de dados")
        
        # Como o Supabase não permite DDL diretamente via REST API,
        # vamos configurar as estruturas que o sistema espera
        
        logger.info("⚠️  ATENÇÃO:")
        logger.info("   O Supabase REST API não permite CREATE TABLE diretamente")
        logger.info("   Você precisa criar as tabelas via:")
        logger.info("   1. SQL Editor no Dashboard Web, OU")
        logger.info("   2. supabase CLI, OU") 
        logger.info("   3. Usar nosso script de configuração")
        
        logger.info("\n🎯 SOLUÇÃO RECOMENDADA:")
        logger.info("   Execute: python examples/configurar_sistema_completo.py")
        
        return False
        
    except Exception as e:
        logger.error(f"❌ Erro: {e}")
        return False

def verificar_sistema():
    """
    Verifica se o sistema está pronto para uso
    """
    db = get_db()
    
    logger.info("\n🔍 VERIFICANDO SISTEMA...")
    
    tabelas_necessarias = [
        'confirmation_rules',
        'pending_confirmations', 
        'confirmation_interactions',
        'master_confirmation_stats'
    ]
    
    tabelas_encontradas = []
    
    for tabela in tabelas_necessarias:
        try:
            result = db.table(tabela).select('count', count='exact').limit(0).execute()
            tabelas_encontradas.append(tabela)
            logger.info(f"✅ {tabela}: OK")
        except:
            logger.info(f"❌ {tabela}: NÃO EXISTE")
    
    if len(tabelas_encontradas) == len(tabelas_necessarias):
        logger.info("\n🎉 SISTEMA COMPLETO! Todas as tabelas existem.")
        return True
    else:
        logger.info(f"\n⚠️  SISTEMA INCOMPLETO: {len(tabelas_encontradas)}/{len(tabelas_necessarias)} tabelas")
        return False

def configuracao_inicial():
    """
    Configura regras iniciais se o sistema estiver pronto
    """
    db = get_db()
    
    logger.info("\n⚙️  CONFIGURAÇÃO INICIAL...")
    
    # Configurar regras padrão para todos os tipos de campo
    regras_padrao = [
        {
            'master_telegram_id': 8483312482,
            'field_type': 'bandeiras_cartao',
            'confidence_threshold': 0.8,
            'confirmation_level': 'ALWAYS_ASK'
        },
        {
            'master_telegram_id': 8483312482,
            'field_type': 'valores',
            'confidence_threshold': 0.85,
            'confirmation_level': 'ALWAYS_ASK'
        },
        {
            'master_telegram_id': 8483312482,
            'field_type': 'horarios',
            'confidence_threshold': 0.9,
            'confirmation_level': 'ALWAYS_ASK'
        },
        {
            'master_telegram_id': 8483312482,
            'field_type': 'caligrafia',
            'confidence_threshold': 0.7,
            'confirmation_level': 'ALWAYS_ASK'
        },
        {
            'master_telegram_id': 8483312482,
            'field_type': 'despesas',
            'confidence_threshold': 0.8,
            'confirmation_level': 'ALWAYS_ASK'
        },
        {
            'master_telegram_id': 8483312482,
            'field_type': 'categorias',
            'confidence_threshold': 0.85,
            'confirmation_level': 'ALWAYS_ASK'
        },
        {
            'master_telegram_id': 8483312482,
            'field_type': 'outros',
            'confidence_threshold': 0.75,
            'confirmation_level': 'ALWAYS_ASK'
        }
    ]
    
    try:
        logger.info(f"📝 Inserindo {len(regras_padrao)} regras padrão...")
        
        result = db.table('confirmation_rules').upsert(
            regras_padrao,
            on_conflict='master_telegram_id,field_type'
        ).execute()
        
        logger.info(f"✅ {len(result.data)} regras configuradas!")
        
        # Verificar configuração
        verificacao = db.table('confirmation_rules').select('*').eq(
            'master_telegram_id', 8483312482
        ).execute()
        
        logger.info(f"📋 Total configurado: {len(verificacao.data)} regras ativas")
        
        for regra in verificacao.data:
            logger.info(f"   🎯 {regra['field_type']}: {regra['confirmation_level']} (conf={regra['confidence_threshold']})")
        
        return True
        
    except Exception as e:
        logger.error(f"❌ Erro na configuração: {e}")
        return False

if __name__ == "__main__":
    logger.info("🎯 CONFIGURADOR AUTOMÁTICO - Sistema de Confirmação")
    logger.info("=" * 60)
    
    # Verificar estado atual
    sistema_pronto = verificar_sistema()
    
    if not sistema_pronto:
        # Tentar executar migration
        logger.info("\n🔧 Tentando criar tabelas...")
        executar_migration_004()
        
        # Verificar novamente
        sistema_pronto = verificar_sistema()
    
    if sistema_pronto:
        # Configurar regras iniciais
        configuracao_inicial()
        
        logger.info("\n🎉 SISTEMA PRONTO PARA USO!")
        logger.info("   Execute: python examples/teste_confirmation_system.py")
    else:
        logger.info("\n📋 PRÓXIMOS PASSOS:")
        logger.info("   1. Abra o Supabase Dashboard")
        logger.info("   2. Vá em SQL Editor") 
        logger.info("   3. Cole o conteúdo de: database/migrations/004_confirmation_system.sql")
        logger.info("   4. Execute o SQL")
        logger.info("   5. Execute novamente este script")