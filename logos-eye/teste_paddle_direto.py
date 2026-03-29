#!/usr/bin/env python3
"""
🇨🇳 TESTE DIRETO PaddleOCR
Testa PaddleOCR diretamente sem o framework do sistema
"""

import os
import sys
import numpy as np
import cv2

def teste_paddleocr_direto():
    print("🇨🇳 TESTE DIRETO PaddleOCR")
    print("=" * 50)
    
    try:
        # Importar PaddleOCR
        print("📦 Importando PaddleOCR...")
        from paddleocr import PaddleOCR
        
        print("🔧 Inicializando PaddleOCR...")
        # Tentar com configurações mais compatíveis
        ocr = PaddleOCR(
            use_angle_cls=True, 
            lang='pt',
            use_gpu=False,
            show_log=False,
            det_model_dir=None,  # Usar modelo padrão
            rec_model_dir=None,  # Usar modelo padrão
            cls_model_dir=None   # Usar modelo padrão
        )
        
        print("🎨 Criando imagem de teste...")
        # Criar imagem simples
        img = np.ones((200, 400, 3), dtype=np.uint8) * 255
        
        # Texto grande e claro
        font = cv2.FONT_HERSHEY_SIMPLEX
        cv2.putText(img, "VISA CREDITO", (50, 80), font, 1, (0, 0, 0), 3)
        cv2.putText(img, "R$ 150,00", (50, 130), font, 1, (0, 0, 0), 3)
        
        print("🔍 Executando OCR...")
        result = ocr.ocr(img, cls=True)
        
        print("✅ PaddleOCR FUNCIONOU!")
        print(f"📊 Resultado: {len(result[0]) if result and result[0] else 0} textos detectados")
        
        if result and result[0]:
            for i, line in enumerate(result[0]):
                text = line[1][0]  # Texto
                confidence = line[1][1]  # Confiança
                print(f"  {i+1}. '{text}' (confiança: {confidence:.2f})")
        
        return True
        
    except Exception as e:
        print(f"❌ ERRO: {e}")
        print("\n🔧 POSSÍVEIS SOLUÇÕES:")
        print("1. Versão incompatível do PaddlePaddle")
        print("2. Reinstalar: pip uninstall paddleocr paddlepaddle")
        print("3. Instalar versão estável: pip install paddlepaddle==2.6.1 paddleocr==2.7.0")
        
        return False

if __name__ == "__main__":
    success = teste_paddleocr_direto()
    
    print("\n" + "="*50)
    if success:
        print("🎉 PaddleOCR ESTÁ FUNCIONANDO!")
        print("💡 Agora podemos configurar o sistema para usá-lo")
    else:
        print("❌ PaddleOCR tem problemas de compatibilidade")
        print("🔄 Recomendo usar EasyOCR que já está funcionando")
    print("="*50)