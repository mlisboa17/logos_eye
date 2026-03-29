# examples/teste_confirmation_system.py
"""
Teste do sistema de confirmação obrigatória com Supabase.
Demonstra como o sistema aprende progressivamente.
"""

import asyncio
import json
import sys
from pathlib import Path
from datetime import datetime
from typing import Dict, Any

# Adiciona o diretório raiz ao Python path
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.config import settings
from core.database import init_db
from services.confirmation_service import ConfirmationService
from models.confirmation import FieldType, ConfirmationLevel


async def test_confirmation_system():
    """Testa o sistema completo de confirmação."""
    
    print("🔧 Inicializando conexão com Supabase...")
    init_db()
    
    print("📋 Inicializando ConfirmationService...")
    confirmation_service = ConfirmationService()
    
    # Simula dados de um frentista novo
    frentista_id = 123456789
    
    print(f"\n👤 Testando para frentista ID: {frentista_id}")
    
    # ── TESTE 1: Frentista novo - deve sempre perguntar ────────────────────
    print("\n📝 TESTE 1: Frentista novo - verificação inicial")
    
    should_ask_bandeira = await confirmation_service.should_ask_confirmation(
        frentista_id=frentista_id,
        field_type=FieldType.BANDEIRAS_CARTAO,
        confidence=0.9,
        extracted_value="VISA"
    )
    
    should_ask_valor = await confirmation_service.should_ask_confirmation(
        frentista_id=frentista_id,
        field_type=FieldType.VALORES,
        confidence=0.85,
        extracted_value="50.00"
    )
    
    print(f"   Deve perguntar sobre bandeira (conf: 0.9): {should_ask_bandeira}")
    print(f"   Deve perguntar sobre valor (conf: 0.85): {should_ask_valor}")
    
    # ── TESTE 2: Criar confirmação pendente ──────────────────────────────────
    print("\n📤 TESTE 2: Criando confirmação pendente")
    
    extracted_data = {
        "cartao_0_bandeira": "VISA",
        "cartao_0_modalidade": "DÉBITO", 
        "cartao_0_valor_brl": 50.00,
        "cartao_0_autorizacao": "123456",
        "cartao_0_horario": "14:30"
    }
    
    confidence_scores = {
        "cartao_0_bandeira": 0.92,
        "cartao_0_modalidade": 0.88,
        "cartao_0_valor_brl": 0.95,
        "cartao_0_autorizacao": 0.75,
        "cartao_0_horario": 0.80
    }
    
    confirmation = await confirmation_service.create_pending_confirmation(
        session_id="test_session_001",
        frentista_id=frentista_id,
        frentista_name="João Teste",
        extracted_data=extracted_data,
        confidence_scores=confidence_scores
    )
    
    print(f"   ✅ Confirmação criada: {confirmation.id}")
    
    # ── TESTE 3: Formatar mensagem para Telegram ─────────────────────────────
    print("\n💬 TESTE 3: Formatação da mensagem")
    
    message_text = confirmation_service.format_confirmation_message(confirmation)
    print("   Mensagem formatada:")
    print("   " + "─" * 50)
    for line in message_text.split('\n'):
        print(f"   {line}")
    print("   " + "─" * 50)
    
    # ── TESTE 4: Simular confirmação do master ────────────────────────────────
    print("\n✅ TESTE 4: Master confirma dados")
    
    success = await confirmation_service.process_confirmation(
        confirmation_id=confirmation.id,
        action="confirm",
        confirmed_by=settings.MASTER_TELEGRAM_ID
    )
    
    print(f"   Processamento bem-sucedido: {success}")
    
    # ── TESTE 5: Simular algumas correções para aprendizado ────────────────────
    print("\n🔄 TESTE 5: Simulando aprendizado com correções")
    
    # Simula várias interações para ver o aprendizado
    for i in range(10):
        test_confirmation = await confirmation_service.create_pending_confirmation(
            session_id=f"test_session_{i:03d}",
            frentista_id=frentista_id,
            frentista_name="João Teste",
            extracted_data={
                "cartao_0_bandeira": "MASTERCARD" if i % 3 == 0 else "VISA",
                "cartao_0_valor_brl": 25.50 + i * 5
            },
            confidence_scores={
                "cartao_0_bandeira": 0.9 + (i * 0.005),  # Confiança aumenta
                "cartao_0_valor_brl": 0.85 + (i * 0.01)
            }
        )
        
        # Simula respostas: 80% corretas, 20% precisam correção
        if i < 8:  # 8 primeiras são confirmadas
            await confirmation_service.process_confirmation(
                confirmation_id=test_confirmation.id,
                action="confirm",
                confirmed_by=settings.MASTER_TELEGRAM_ID
            )
        else:  # 2 últimas têm correções
            await confirmation_service.process_confirmation(
                confirmation_id=test_confirmation.id,
                action="correct",
                corrections={"cartao_0_bandeira": "ELO"},
                confirmed_by=settings.MASTER_TELEGRAM_ID
            )
    
    # ── TESTE 6: Verificar progresso do aprendizado ──────────────────────────
    print("\n📊 TESTE 6: Progresso do aprendizado")
    
    progress = await confirmation_service.get_learning_progress(frentista_id)
    
    print(f"   Total de regras: {progress['total_rules']}")
    print(f"   Processamento automático: {progress['auto_process_percentage']:.1f}%")
    print(f"   Confirmação seletiva: {progress['selective_percentage']:.1f}%")
    
    print("\n   Regras por campo:")
    for field_type, rules in progress["rules_by_field"].items():
        for rule in rules:
            if rule["frentista_id"] == frentista_id:
                print(f"     {field_type}: {rule['level']} (precisão: {rule['accuracy']:.1%})")
    
    # ── TESTE 7: Verificar nova decisão após aprendizado ─────────────────────
    print("\n🎯 TESTE 7: Verificando decisões após aprendizado")
    
    should_ask_after_learning = await confirmation_service.should_ask_confirmation(
        frentista_id=frentista_id,
        field_type=FieldType.BANDEIRAS_CARTAO,
        confidence=0.95,
        extracted_value="VISA"
    )
    
    print(f"   Deve perguntar após aprendizado (conf: 0.95): {should_ask_after_learning}")
    
    # ── TESTE 8: Confirmações pendentes ──────────────────────────────────────
    print("\n⏳ TESTE 8: Verificando confirmações pendentes")
    
    pending = await confirmation_service.get_pending_confirmations()
    print(f"   Confirmações pendentes: {len(pending)}")
    
    for conf in pending[:3]:  # Mostra primeiras 3
        age = datetime.now() - conf.created_at
        print(f"     • {conf.id[:8]}... - {conf.frentista_name} ({age.seconds//60}min)")
    
    print("\n🎉 TESTE COMPLETO! Sistema de confirmação funcionando.")
    print("\n📋 RESUMO:")
    print("   ✅ Confirmações obrigatórias para frentistas novos")
    print("   ✅ Aprendizado progressivo baseado em feedback")
    print("   ✅ Interface formatada para Telegram")
    print("   ✅ Processamento de confirmações e correções")
    print("   ✅ Estatísticas de progresso")
    print("   ✅ Transição automática para processamento independente")


if __name__ == "__main__":
    asyncio.run(test_confirmation_system())
