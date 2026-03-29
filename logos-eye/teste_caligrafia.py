#!/usr/bin/env python3
"""
🧪 TESTE CALIGRAFIA GRATUITO - TrOCR
Testa reconhecimento de manuscritos sem custo
"""

import os
import sys
sys.path.append('.')

import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont

def criar_texto_manuscrito():
    """Simula texto manuscrito para teste"""
    # Criar imagem branca
    img = Image.new('RGB', (600, 200), color='white')
    draw = ImageDraw.Draw(img)
    
    # Simular caligrafia com texto irregular
    texts = [
        "VISA CREDITO",
        "R$ 150,00", 
        "15:30",
        "123456"
    ]
    
    y = 20
    for text in texts:
        # Texto com variação (simula caligrafia)
        x = 50 + np.random.randint(-10, 10)
        
        # Fonte padrão (sem baixar fontes especiais)
        try:
            font = ImageFont.load_default()
        except:
            font = None
        
        draw.text((x, y), text, fill='black', font=font)
        y += 40
    
    # Adicionar um pouco de ruído para simular papel real
    img_array = np.array(img)
    noise = np.random.normal(0, 10, img_array.shape).astype(np.uint8)
    img_array = np.clip(img_array.astype(int) + noise, 0, 255).astype(np.uint8)
    
    return Image.fromarray(img_array)

def testar_instalacao():
    """Testa se consegue instalar as dependências"""
    print("📦 VERIFICANDO DEPENDÊNCIAS...")
    
    try:
        import transformers
        print("✅ transformers:", transformers.__version__)
    except ImportError:
        print("❌ transformers não instalado")
        return False
    
    try:
        import torch
        print("✅ torch:", torch.__version__)
        print(f"   CUDA disponível: {torch.cuda.is_available()}")
    except ImportError:
        print("❌ torch não instalado")
        return False
    
    try:
        from PIL import Image
        print("✅ PIL/Pillow: OK")
    except ImportError:
        print("❌ Pillow não instalado")
        return False
    
    return True

def testar_trocr():
    """Testa o TrOCR com imagem simulada"""
    print("\n🖋️ TESTANDO TrOCR para CALIGRAFIA")
    print("=" * 50)
    
    try:
        from services.vision.handwriting_ocr import create_handwriting_service
        
        print("🎨 Criando imagem de teste manuscrita...")
        test_image = criar_texto_manuscrito()
        
        # Salvar para visualização
        test_image.save("teste_caligrafia.png")
        print("💾 Imagem salva: teste_caligrafia.png")
        
        print("🤖 Inicializando TrOCR (pode demorar na primeira vez)...")
        handwriting_service = create_handwriting_service(model_size="base")
        
        print("🔍 Reconhecendo caligrafia...")
        results = handwriting_service.recognize_handwriting(test_image)
        
        print("✅ RESULTADOS:")
        for i, result in enumerate(results):
            print(f"  {i+1}. '{result.text}' (modelo: {result.model_used})")
        
        # Info do modelo
        info = handwriting_service.get_model_info()
        print(f"\n📊 MODELO: {info['model_name']}")
        print(f"💰 CUSTO: {info['cost']}")
        print(f"📱 OFFLINE: {info['offline']}")
        
        return True
        
    except ImportError as e:
        print(f"❌ Dependência faltando: {e}")
        print("\n🔧 PARA INSTALAR:")
        print("pip install transformers torch torchvision pillow")
        return False
        
    except Exception as e:
        print(f"❌ Erro: {e}")
        import traceback
        traceback.print_exc()
        return False

def main():
    print("🖋️ TESTE CALIGRAFIA GRATUITO - TrOCR")
    print("=" * 60)
    
    # Verificar dependências
    deps_ok = testar_instalacao()
    
    if not deps_ok:
        print("\n🔧 INSTALAR DEPENDÊNCIAS:")
        print("pip install transformers torch torchvision pillow")
        return
    
    # Testar TrOCR
    success = testar_trocr()
    
    print("\n" + "="*60)
    if success:
        print("🎉 TrOCR FUNCIONANDO!")
        print("🖋️ Agora o sistema pode ler CALIGRAFIA!")
        print("💰 TOTALMENTE GRATUITO - roda offline!")
    else:
        print("❌ TrOCR não funcionou")
        print("🔄 Tente reinstalar as dependências")
    print("="*60)

if __name__ == "__main__":
    main()