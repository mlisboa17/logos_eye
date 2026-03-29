#!/usr/bin/env python3
"""
🔍 DIAGNÓSTICO COMPLETO - Sistema de Detecção
Testa todos os componentes para encontrar onde está o problema
"""

import os
import sys
sys.path.append('.')

from core.config import settings
from core.logging import get_logger
from services.vision.card_detector import CardFieldDetector
from services.vision.ocr_service import OCRService
import cv2
import numpy as np

logger = get_logger(__name__)

def criar_imagem_teste():
    """Cria uma imagem de teste com texto simulado de cartão"""
    # Imagem branca 800x600
    img = np.ones((600, 800, 3), dtype=np.uint8) * 255
    
    # Adicionar texto simulado
    font = cv2.FONT_HERSHEY_SIMPLEX
    cv2.putText(img, "VISA CREDITO", (50, 100), font, 1, (0, 0, 0), 2)
    cv2.putText(img, "R$ 150,00", (50, 150), font, 1, (0, 0, 0), 2)
    cv2.putText(img, "14:30", (50, 200), font, 1, (0, 0, 0), 2)
    cv2.putText(img, "123456789", (50, 250), font, 1, (0, 0, 0), 2)
    
    return img

def testar_ocr():
    """Testa se o OCR está funcionando"""
    print("🔍 TESTE 1: OCR Service")
    print("=" * 50)
    
    try:
        ocr = OCRService()
        img_teste = criar_imagem_teste()
        
        # Testar OCR
        results = ocr.run(img_teste)
        print(f"✅ OCR funcionando! Encontrou {len(results)} blocos de texto:")
        
        for i, result in enumerate(results):
            print(f"  {i+1}. '{result.texto}' (confiança: {result.confianca:.2f})")
        
        return True, results
        
    except Exception as e:
        print(f"❌ Erro no OCR: {e}")
        return False, []

def testar_detector():
    """Testa se o detector de cartões está funcionando"""
    print("\n🎯 TESTE 2: Card Detector")
    print("=" * 50)
    
    try:
        detector = CardFieldDetector()
        img_teste = criar_imagem_teste()
        
        # Testar detector
        transacoes, perguntas = detector.processar(img_teste, "teste-session")
        
        print(f"✅ Detector funcionando!")
        print(f"📋 Encontrou {len(transacoes)} transações")
        print(f"❓ Gerou {len(perguntas)} perguntas")
        
        for i, t in enumerate(transacoes):
            print(f"  Transação {i+1}:")
            print(f"    Bandeira: {t.bandeira_cartao}")
            print(f"    Valor: R$ {t.valor_compra}")
            print(f"    Horário: {t.horario_transacao}")
        
        return True
        
    except Exception as e:
        print(f"❌ Erro no Detector: {e}")
        import traceback
        traceback.print_exc()
        return False

def testar_imagem_real():
    """Testa com uma imagem real se existir"""
    print("\n📸 TESTE 3: Imagem Real")
    print("=" * 50)
    
    # Procurar imagens de exemplo
    pastas = ["data", "examples", "test"]
    extensoes = [".jpg", ".jpeg", ".png", ".bmp"]
    
    imagem_encontrada = None
    for pasta in pastas:
        if os.path.exists(pasta):
            for arquivo in os.listdir(pasta):
                if any(arquivo.lower().endswith(ext) for ext in extensoes):
                    imagem_encontrada = os.path.join(pasta, arquivo)
                    break
            if imagem_encontrada:
                break
    
    if not imagem_encontrada:
        print("⚠️  Nenhuma imagem real encontrada para teste")
        print("   Coloque uma imagem de cartão em 'data/' para testar")
        return
    
    try:
        print(f"📂 Testando: {imagem_encontrada}")
        
        detector = CardFieldDetector()
        transacoes, perguntas = detector.processar(imagem_encontrada, "teste-real")
        
        print(f"📋 Resultado: {len(transacoes)} transações, {len(perguntas)} perguntas")
        
        if len(transacoes) == 0:
            print("❌ PROBLEMA: Nenhuma transação detectada!")
            print("   Isso explica por que o sistema mostra 'R$ 0.00'")
        else:
            print("✅ Transações detectadas com sucesso!")
            
    except Exception as e:
        print(f"❌ Erro ao processar imagem real: {e}")

def main():
    print("🚀 DIAGNÓSTICO COMPLETO - LOGOS EYE")
    print("=" * 60)
    print()
    
    # Teste 1: OCR
    ocr_ok, ocr_results = testar_ocr()
    
    # Teste 2: Detector
    if ocr_ok:
        detector_ok = testar_detector()
    else:
        print("⏭️  Pulando teste do detector (OCR falhou)")
        detector_ok = False
    
    # Teste 3: Imagem real
    if detector_ok:
        testar_imagem_real()
    else:
        print("⏭️  Pulando teste de imagem real (detector falhou)")
    
    # Resumo
    print("\n📊 RESUMO DO DIAGNÓSTICO")
    print("=" * 50)
    print(f"OCR Service:     {'✅ OK' if ocr_ok else '❌ ERRO'}")
    print(f"Card Detector:   {'✅ OK' if detector_ok else '❌ ERRO'}")
    
    if not ocr_ok:
        print("\n🔧 SOLUÇÃO: Instalar dependências do OCR")
        print("   pip install easyocr paddlepaddle paddleocr")
    elif not detector_ok:
        print("\n🔧 SOLUÇÃO: Verificar código do detector")
        print("   Erro na lógica de extração de campos")
    else:
        print("\n🎯 SISTEMA OK: Problema pode ser na qualidade da imagem")

if __name__ == "__main__":
    main()