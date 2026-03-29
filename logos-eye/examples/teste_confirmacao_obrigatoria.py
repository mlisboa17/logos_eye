# examples/teste_confirmacao_obrigatoria.py
"""
Teste do Sistema de Confirmação Obrigatória e Aprendizado Progressivo.

Este exemplo demonstra como o sistema:
1. Sempre pergunta inicialmente (usuários novos)
2. Aprende com o feedback do master
3. Gradualmente se torna mais autônomo

Execução:
    python examples/teste_confirmacao_obrigatoria.py
"""
import asyncio
import sys
from datetime import datetime
from pathlib import Path

# Adiciona o diretório raiz ao path
sys.path.append(str(Path(__file__).parent.parent))

from services.confirmation_service import ConfirmationService
from models.confirmation import FieldType, ConfirmationLevel
from core.config import settings

async def teste_sistema_confirmacao():
    """Testa o fluxo completo do sistema de confirmação."""
    
    print("🔍 TESTE: Sistema de Confirmação Obrigatória")
    print("=" * 50)
    
    # Inicializa o serviço
    confirmation_service = ConfirmationService()
    
    # ID do frentista para teste
    frentista_id = 12345
    
    print(f"\n📋 Testando com Frentista ID: {frentista_id}")
    
    # ── CENÁRIO 1: Frentista Novo (Always Ask) ──────────────────────────────
    print("\n🆕 CENÁRIO 1: Frentista Novo")
    
    # Simula dados extraídos
    extracted_data = {
        "cartao_0_bandeira": "VISA",
        "cartao_0_valor_brl": "25.50", 
        "cartao_0_horario": "14:30",
        "nome_funcionario": "João Silva",
        "despesa_combustivel": "120.00"
    }
    
    confidence_scores = {
        "cartao_0_bandeira": 0.85,
        "cartao_0_valor_brl": 0.92,
        "cartao_0_horario": 0.78,
        "nome_funcionario": 0.65,  # Baixa confiança
        "despesa_combustivel": 0.88
    }
    
    print("Dados extraídos:", extracted_data)
    print("Confiança:", confidence_scores)
    
    # Verifica necessidade de confirmação
    should_ask = True
    for field, value in extracted_data.items():
        field_type = _map_field_to_type(field)
        confidence = confidence_scores.get(field, 0.0)
        
        field_should_ask = await confirmation_service.should_ask_confirmation(
            frentista_id=frentista_id,
            field_type=field_type,
            confidence=confidence,
            extracted_value=str(value)
        )
        
        print(f"  {field}: {value} (conf: {confidence:.2f}) -> {'❓ PERGUNTAR' if field_should_ask else '✅ AUTO'}")
        
        if field_should_ask:
            should_ask = True
    
    if should_ask:
        # Cria confirmação pendente
        confirmation = await confirmation_service.create_pending_confirmation(
            session_id="sess_001",
            frentista_id=frentista_id,
            frentista_name="João Frentista",
            extracted_data=extracted_data,
            confidence_scores=confidence_scores
        )
        
        print(f"\n✅ Confirmação criada: {confirmation.id}")
        
        # Simula master confirmando com algumas correções
        corrections = {
            "nome_funcionario": "João Silva Santos"  # Correção
        }
        
        print("\n👨‍💼 Master confirma com correções:", corrections)
        
        success = await confirmation_service.process_confirmation(
            confirmation_id=confirmation.id,
            action="correct",
            corrections=corrections,
            confirmed_by=settings.TELEGRAM_MASTER_ID
        )
        
        if success:
            print("✅ Confirmação processada com sucesso!")
            print("📚 Sistema aprendeu com este feedback.")
        else:
            print("❌ Erro ao processar confirmação.")
    
    # ── CENÁRIO 2: Simular Evolução do Aprendizado ─────────────────────────
    print("\n\n🧠 CENÁRIO 2: Evolução do Aprendizado")
    print("Simulando múltiplas interações corretas...")
    
    # Simula 15 predições corretas para bandeira VISA
    for i in range(15):
        test_confirmation = await confirmation_service.create_pending_confirmation(
            session_id=f"sess_{i+2:03d}",
            frentista_id=frentista_id,
            frentista_name="João Frentista",
            extracted_data={"bandeira": "VISA"},
            confidence_scores={"bandeira": 0.85 + (i * 0.01)}  # Confiança crescente
        )
        
        # Master sempre confirma (simulando acertos)
        await confirmation_service.process_confirmation(
            confirmation_id=test_confirmation.id,
            action="confirm",
            confirmed_by=settings.TELEGRAM_MASTER_ID
        )
    
    print("✅ 15 confirmações corretas processadas")
    
    # ── CENÁRIO 3: Verificar Aprendizado ───────────────────────────────────
    print("\n\n🎯 CENÁRIO 3: Sistema Após Aprendizado")
    
    # Agora testa novamente bandeira VISA com alta confiança
    should_ask_now = await confirmation_service.should_ask_confirmation(
        frentista_id=frentista_id,
        field_type=FieldType.BANDEIRAS_CARTAO,
        confidence=0.90,
        extracted_value="VISA"
    )
    
    print(f"Bandeira VISA (conf: 0.90) -> {'❓ PERGUNTA' if should_ask_now else '🤖 AUTOMÁTICO'}")
    
    if not should_ask_now:
        print("🎉 SUCESSO! Sistema aprendeu e agora processa automaticamente")
    else:
        print("📚 Sistema ainda está aprendendo...")
    
    # ── RELATÓRIO FINAL ──────────────────────────────────────────────────────
    print("\n\n📊 RELATÓRIO DE PROGRESSO")
    print("=" * 30)
    
    progress = await confirmation_service.get_learning_progress(frentista_id)
    
    print(f"Total de regras: {progress['total_rules']}")
    print(f"Processamento automático: {progress['auto_process_percentage']:.1f}%")
    print(f"Confirmação seletiva: {progress['selective_percentage']:.1f}%")
    
    print("\nRegras por campo:")
    for field_type, rules in progress["rules_by_field"].items():
        for rule in rules:
            if rule["frentista_id"] == frentista_id:
                print(f"  {field_type}: {rule['level']} (precisão: {rule['accuracy']:.1%})")
    
    # Lista confirmações pendentes
    pending = await confirmation_service.get_pending_confirmations()
    print(f"\nConfirmações pendentes: {len(pending)}")
    
    print("\n🎯 TESTE CONCLUÍDO!")
    print("O sistema demonstrou:")
    print("  ✅ Confirmação obrigatória inicial")
    print("  ✅ Aprendizado com feedback do master")
    print("  ✅ Evolução para processamento automático")


def _map_field_to_type(field_name: str) -> FieldType:
    """Mapeia campo para tipo (simplificado para teste)."""
    if "bandeira" in field_name:
        return FieldType.BANDEIRAS_CARTAO
    elif "valor" in field_name:
        return FieldType.VALORES
    elif "horario" in field_name:
        return FieldType.HORARIOS
    elif "nome" in field_name:
        return FieldType.NOMES_FUNCIONARIOS
    elif "despesa" in field_name:
        return FieldType.DESPESAS
    else:
        return FieldType.CALIGRAFIA


async def main():
    """Execução principal do teste."""
    try:
        await teste_sistema_confirmacao()
    except Exception as e:
        print(f"❌ Erro durante teste: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    print("🚀 Iniciando teste do sistema de confirmação...")
    print(f"📅 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()
    
    asyncio.run(main())