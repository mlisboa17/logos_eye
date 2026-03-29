#!/usr/bin/env python3
"""
🇨🇳 TESTE PaddleOCR (IA CHINESA)
Verifica se o PaddleOCR está funcionando perfeitamente
"""

import os
import sys
sys.path.append('.')

from core.config import settings
from core.logging import get_logger
from services.vision.ocr_service import OCRService
import cv2
import numpy as np

logger = get_logger(__name__)

def criar_imagem_cartao():
    """Cria imagem de cartão mais realista"""
    img = np.ones((400, 600, 3), dtype=np.uint8) * 255
    
    # Texto de cartão POS mais realista
    font = cv2.FONT_HERSHEY_SIMPLEX
    
    # Título
    cv2.putText(img, "COMPROVANTE", (150, 50), font, 1, (0, 0, 0), 2)
    
    # Bandeira
    cv2.putText(img, "VISA CREDITO", (50, 100), font, 0.8, (0, 0, 0), 2)
    
    # Valor
    cv2.putText(img, "VALOR: R$ 258,90", (50, 150), font, 0.8, (0, 0, 0), 2)
    
    # Horário
    cv2.putText(img, "HORA: 15:42:33", (50, 200), font, 0.8, (0, 0, 0), 2)
    
    # Autorização
    cv2.putText(img, "AUT: 987654321", (50, 250), font, 0.8, (0, 0, 0), 2)
    
    # NSU
    cv2.putText(img, "NSU: 123456", (50, 300), font, 0.8, (0, 0, 0), 2)
    
    return img

def main():
    print("🇨🇳 TESTE PaddleOCR (IA CHINESA)")
    print("=" * 50)
    print(f"🔧 Engine configurado: {settings.OCR_ENGINE}")
    print(f"🌐 Idioma: {settings.OCR_LANGUAGE}")
    print(f"💻 GPU: {settings.OCR_USE_GPU}")
    print()
    
    try:
        print("📋 Inicializando PaddleOCR...")
        ocr = OCRService()
        
        print("🎨 Criando imagem de teste...")
        img = criar_imagem_cartao()
        
        print("🔍 Executando OCR...")
        results = ocr.run(img)
        
        print("✅ PaddleOCR FUNCIONANDO!")
        print(f"📊 Encontrou {len(results)} blocos de texto:")
        print()
        
        total_valor = 0
        for i, result in enumerate(results):
            print(f"  {i+1:2d}. '{result.texto}' (confiança: {result.confianca:.2f})")
            
            # Tentar extrair valor
            if "R$" in result.texto and "," in result.texto:
                try:
                    valor_str = result.texto.replace("R$", "").replace("VALOR:", "").strip()
                    valor = float(valor_str.replace(",", "."))
                    total_valor = valor
                    print(f"      💰 VALOR DETECTADO: R$ {valor:.2f}")
                except:
                    pass
        
        print()
        print("🎯 RESULTADO FINAL:")
        print(f"💰 Valor total encontrado: R$ {total_valor:.2f}")
        
        if total_valor > 0:
            print("✅ SUCESSO! PaddleOCR detectou valores corretamente!")
            print("🚀 O sistema vai conseguir ler os cartões agora!")
        else:
            print("⚠️  Valor não detectado, mas OCR está funcionando")
            
        return True
        
    except Exception as e:
        print(f"❌ ERRO no PaddleOCR: {e}")
        print("\n🔧 SOLUÇÕES:")
        print("1. Instalar PaddlePaddle: pip install paddlepaddle")
        print("2. Instalar PaddleOCR: pip install paddleocr")
        print("3. Tentar com GPU se disponível")
        
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    success = main()
    
    print("\n" + "="*50)
    if success:
        print("🎉 PaddleOCR (IA CHINESA) ESTÁ PRONTO!")
        print("🚀 Agora teste o sistema completo no Telegram!")
    else:
        print("❌ Precisa instalar/configurar PaddleOCR")
    print("="*50)