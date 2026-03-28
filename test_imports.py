# test_imports.py
"""
Teste rápido de importações para verificar dependências circulares.
"""

def test_imports():
    print("🔍 Testando importações...")
    
    try:
        # Core (sem carregar settings ainda)
        from core.logging import get_logger
        print("✅ Core imports OK")
        
        # Models
        from models.transactions import ClosingSession, POSCardTransaction
        from models.employees import Employee
        print("✅ Models imports OK")
        
        # Vision Services
        from services.vision.ocr_service import OCRService
        from services.vision.extraction_service import ExtractionService
        print("✅ Vision services OK")
        
        # Core Services
        from services.accounting_service import AccountingService
        from services.employee_service import EmployeeService
        from services.pipeline_service import PipelineService
        print("✅ Core services OK")
        
        # Telegram Services
        from services.telegram.bot import create_bot
        from services.telegram.handlers import init_services
        print("✅ Telegram services OK")
        
        # Voice Services (pode ter dependências mais complexas)
        from services.voice.voice_processor import VoiceProcessor
        from services.voice.intent_parser import IntentParser
        from services.voice.gold_hint import gold_hint_processor
        print("✅ Voice services OK")
        
        # Master Mode
        from services.master_mode import master_mode_service
        print("✅ Master mode OK")
        
    except ImportError as e:
        print(f"❌ Erro de importação: {e}")
        return False
    except Exception as e:
        print(f"❌ Erro geral: {e}")
        return False
    
    print("\n🎉 Todas as importações funcionando corretamente!")
    return True

if __name__ == "__main__":
    test_imports()