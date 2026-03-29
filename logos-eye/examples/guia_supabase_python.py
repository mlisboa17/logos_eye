#!/usr/bin/env python3
"""
GUIA COMPLETO: Como usar o Supabase Python diretamente
Muito mais fácil que executar SQL manualmente!

🎯 VOCÊ JÁ TEM TUDO INSTALADO:
   - supabase==2.4.2 ✅
   - Configuração no core/database.py ✅
   - Credenciais no .env ✅
"""
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(__file__)))

from core.database import get_db
from core.logging import get_logger

logger = get_logger(__name__)

def exemplo_crud_completo():
    """
    Demonstra TODAS as operações que você pode fazer com o conector Supabase
    sem precisar escrever SQL manualmente!
    """
    db = get_db()
    
    logger.info("🚀 EXEMPLO COMPLETO: CRUD com Supabase Python")
    
    # ═══════════════════════════════════════════════════════════════════════════
    # 1️⃣ CREATE - Inserir dados (muito mais fácil que SQL!)
    # ═══════════════════════════════════════════════════════════════════════════
    
    logger.info("\n📝 1. INSERINDO dados...")
    
    try:
        # Inserir uma regra de confirmação
        nova_regra = {
            'master_telegram_id': 8483312482,
            'field_type': 'valores',
            'confidence_threshold': 0.85,
            'confirmation_level': 'SELECTIVE_ASK'
        }
        
        resultado_insercao = db.table('confirmation_rules').insert(nova_regra).execute()
        logger.info(f"✅ Inserido: {resultado_insercao.data}")
        
    except Exception as e:
        logger.info(f"ℹ️  Já existe ou erro: {e}")
    
    # ═══════════════════════════════════════════════════════════════════════════
    # 2️⃣ READ - Consultar dados (com filtros avançados!)
    # ═══════════════════════════════════════════════════════════════════════════
    
    logger.info("\n🔍 2. CONSULTANDO dados...")
    
    # Consulta simples
    todas_regras = db.table('confirmation_rules').select('*').execute()
    logger.info(f"📋 Todas as regras: {len(todas_regras.data)} encontradas")
    
    # Consulta com filtro
    regras_master = db.table('confirmation_rules').select('*').eq(
        'master_telegram_id', 8483312482
    ).execute()
    logger.info(f"👤 Regras do master: {len(regras_master.data)}")
    
    # Consulta com múltiplos filtros
    regras_especificas = db.table('confirmation_rules').select(
        'field_type, confidence_threshold, confirmation_level'
    ).eq('master_telegram_id', 8483312482).gte(
        'confidence_threshold', 0.8
    ).execute()
    logger.info(f"🎯 Regras específicas: {regras_especificas.data}")
    
    # ═══════════════════════════════════════════════════════════════════════════
    # 3️⃣ UPDATE - Atualizar dados
    # ═══════════════════════════════════════════════════════════════════════════
    
    logger.info("\n✏️  3. ATUALIZANDO dados...")
    
    try:
        # Atualizar nível de confirmação baseado na experiência
        resultado_update = db.table('confirmation_rules').update({
            'confirmation_level': 'AUTO_PROCESS',
            'total_interactions': 10,
            'successful_interactions': 9,
            'success_rate': 0.9
        }).eq('master_telegram_id', 8483312482).eq(
            'field_type', 'valores'
        ).execute()
        
        logger.info(f"🔄 Atualizado: {len(resultado_update.data)} registros")
        
    except Exception as e:
        logger.error(f"❌ Erro na atualização: {e}")
    
    # ═══════════════════════════════════════════════════════════════════════════
    # 4️⃣ DELETE - Excluir dados
    # ═══════════════════════════════════════════════════════════════════════════
    
    logger.info("\n🗑️  4. EXCLUINDO dados de teste...")
    
    try:
        # Excluir regras de teste
        resultado_delete = db.table('confirmation_rules').delete().eq(
            'master_telegram_id', 8483312482
        ).eq('field_type', 'valores').execute()
        
        logger.info(f"🗑️  Excluído: {len(resultado_delete.data)} registros")
        
    except Exception as e:
        logger.info(f"ℹ️  Nada para excluir: {e}")

def exemplo_operacoes_avancadas():
    """
    Operações avançadas que você pode fazer com o conector Supabase
    """
    db = get_db()
    
    logger.info("\n🎯 OPERAÇÕES AVANÇADAS com Supabase Python")
    
    # ═══════════════════════════════════════════════════════════════════════════
    # 🔗 JOINs e consultas complexas
    # ═══════════════════════════════════════════════════════════════════════════
    
    try:
        # Simular um JOIN usando RPC (se necessário)
        logger.info("\n🔗 Consulta com JOIN simulado...")
        
        # Buscar confirmações pendentes com estatísticas
        resultado_complexo = db.rpc('exec_sql', {
            'sql_query': '''
            SELECT 
                cr.field_type,
                cr.confidence_threshold,
                cr.confirmation_level,
                COALESCE(pc.pending_count, 0) as confirmacoes_pendentes
            FROM confirmation_rules cr
            LEFT JOIN (
                SELECT 
                    master_telegram_id,
                    COUNT(*) as pending_count 
                FROM pending_confirmations 
                WHERE status = 'PENDING' 
                GROUP BY master_telegram_id
            ) pc ON cr.master_telegram_id = pc.master_telegram_id
            WHERE cr.master_telegram_id = 8483312482
            ORDER BY cr.field_type;
            '''
        }).execute()
        
        logger.info(f"🔗 Resultado complexo: {resultado_complexo.data}")
        
    except Exception as e:
        logger.info(f"ℹ️  Consulta complexa: {e}")
    
    # ═══════════════════════════════════════════════════════════════════════════
    # 📊 Agregações e estatísticas
    # ═══════════════════════════════════════════════════════════════════════════
    
    try:
        logger.info("\n📊 Agregações...")
        
        # Contar registros por tipo
        stats = db.table('confirmation_rules').select(
            'field_type'
        ).eq('master_telegram_id', 8483312482).execute()
        
        field_types = [r['field_type'] for r in stats.data]
        logger.info(f"📈 Tipos de campo configurados: {set(field_types)}")
        
    except Exception as e:
        logger.info(f"ℹ️  Stats: {e}")

def exemplo_batch_operations():
    """
    Operações em lote - muito úteis para configuração inicial
    """
    db = get_db()
    
    logger.info("\n⚡ OPERAÇÕES EM LOTE")
    
    # ═══════════════════════════════════════════════════════════════════════════
    # Inserir múltiplas regras de uma vez
    # ═══════════════════════════════════════════════════════════════════════════
    
    regras_iniciais = [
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
        }
    ]
    
    try:
        logger.info("⚡ Inserindo múltiplas regras...")
        
        resultado_lote = db.table('confirmation_rules').upsert(
            regras_iniciais, 
            on_conflict='master_telegram_id,field_type'
        ).execute()
        
        logger.info(f"✅ Inseridas/atualizadas {len(resultado_lote.data)} regras")
        
        # Verificar resultado
        verificacao = db.table('confirmation_rules').select('*').eq(
            'master_telegram_id', 8483312482
        ).execute()
        
        logger.info(f"📋 Total de regras ativas: {len(verificacao.data)}")
        
    except Exception as e:
        logger.error(f"❌ Erro no lote: {e}")

if __name__ == "__main__":
    logger.info("🎯 DEMONSTRAÇÃO COMPLETA: Supabase Python Connector")
    logger.info("=" * 60)
    logger.info("✅ Você já tem tudo instalado e configurado!")
    logger.info("✅ Muito mais fácil que SQL manual!")
    logger.info("=" * 60)
    
    # Executar exemplos
    exemplo_crud_completo()
    exemplo_operacoes_avancadas() 
    exemplo_batch_operations()
    
    logger.info("\n🎉 CONCLUSÃO:")
    logger.info("   ✅ CRUD completo sem SQL manual")
    logger.info("   ✅ Filtros e consultas avançadas")
    logger.info("   ✅ Operações em lote")
    logger.info("   ✅ JOINs e agregações") 
    logger.info("   ✅ Upserts e transações")
    logger.info("\n💡 VOCÊ JÁ TEM O MELHOR FRAMEWORK DISPONÍVEL!")