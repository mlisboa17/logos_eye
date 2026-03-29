#!/usr/bin/env python3
"""
🖋️ TESTE CALIGRAFIA LEVE - Alternativa ao TrOCR
Usando modelos menores e otimizações
"""

import os
import sys
sys.path.append('.')

def testar_alternativa_leve():
    """Testa alternativa mais leve para caligrafia"""
    print("🔍 TESTANDO ALTERNATIVAS LEVES PARA CALIGRAFIA")
    print("=" * 60)
    
    # Opção 1: EasyOCR otimizado para manuscritos
    print("📝 OPÇÃO 1: EasyOCR + Processamento Avançado")
    try:
        import easyocr
        import cv2
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont
        
        # Criar imagem manuscrita simulada
        img = Image.new('RGB', (400, 300), color='white')
        draw = ImageDraw.Draw(img)
        
        # Simular caligrafia mais realista
        font = ImageFont.load_default()
        
        # Texto com variações típicas de caligrafia
        draw.text((50, 50), "VISA CREDITO", fill='black', font=font)
        draw.text((50, 100), "R$ 258,90", fill='black', font=font) 
        draw.text((50, 150), "15:42", fill='black', font=font)
        
        # Converter para array e aplicar filtros de caligrafia
        img_array = np.array(img)
        gray = cv2.cvtColor(img_array, cv2.COLOR_RGB2GRAY)
        
        # Processamento específico para manuscritos
        
        # 1. Desfoque gaussiano leve para suavizar
        blurred = cv2.GaussianBlur(gray, (3, 3), 0)
        
        # 2. Threshold adaptativo para lidar com variações
        adaptive = cv2.adaptiveThreshold(
            blurred, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
            cv2.THRESH_BINARY, 11, 2
        )
        
        # 3. Morphological closing para conectar letras
        kernel = np.ones((2,2), np.uint8)
        closed = cv2.morphologyEx(adaptive, cv2.MORPH_CLOSE, kernel)
        
        # Inicializar EasyOCR
        print("🤖 Inicializando EasyOCR otimizado...")
        reader = easyocr.Reader(['pt'], gpu=False)
        
        # OCR na imagem processada
        results = reader.readtext(closed)
        
        print("✅ RESULTADOS EasyOCR OTIMIZADO:")
        for bbox, text, confidence in results:
            print(f"  📝 '{text}' (confiança: {confidence:.2f})")
        
        return True
        
    except Exception as e:
        print(f"❌ Erro: {e}")
        return False

def testar_opcao_pytesseract():
    """Testa Tesseract com configuração para manuscritos"""
    print("\n📖 OPÇÃO 2: Tesseract + Configuração Manuscrita")
    try:
        import pytesseract
        import cv2
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont
        
        # Verificar se Tesseract está instalado
        try:
            version = pytesseract.get_tesseract_version()
            print(f"✅ Tesseract versão: {version}")
        except:
            print("❌ Tesseract não instalado")
            print("💡 Instale: https://github.com/UB-Mannheim/tesseract/wiki")
            return False
        
        # Criar imagem de teste
        img = Image.new('RGB', (400, 200), color='white')
        draw = ImageDraw.Draw(img)
        draw.text((50, 50), "VISA CREDITO", fill='black')
        draw.text((50, 100), "R$ 150,00", fill='black')
        
        img_array = np.array(img)
        
        # Configuração específica para manuscritos
        custom_config = r'--oem 3 --psm 8 -c tessedit_char_whitelist=0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ$,.: '
        
        # OCR com configuração manuscrita
        text = pytesseract.image_to_string(img_array, config=custom_config, lang='por')
        
        print(f"✅ Tesseract resultado: '{text.strip()}'")
        return True
        
    except ImportError:
        print("❌ pytesseract não instalado: pip install pytesseract")
        return False
    except Exception as e:
        print(f"❌ Erro: {e}")
        return False

def sugestoes_alternativas():
    """Sugere outras abordagens"""
    print("\n💡 OUTRAS ALTERNATIVAS GRATUITAS:")
    print("=" * 50)
    
    print("1. 🌐 GOOGLE COLAB + TrOCR")
    print("   - Roda na nuvem (GPU gratuita)")
    print("   - Upload imagem → processa → baixa resultado")
    print("   - Link: colab.research.google.com")
    
    print("\n2. 📱 MICROSOFT FORM RECOGNIZER (Grátis até 500 páginas/mês)")
    print("   - API especializada em manuscritos")
    print("   - 500 páginas/mês GRÁTIS")
    print("   - Precisão: ~95% em caligrafia")
    
    print("\n3. 🔧 HÍBRIDO: EasyOCR + Correção Manual")
    print("   - EasyOCR faz primeira leitura") 
    print("   - Sistema mostra resultado para correção")
    print("   - Funcionário corrige apenas se necessário")
    
    print("\n4. 🎯 SEGMENTAÇÃO + OCR SIMPLES")
    print("   - Detectar regiões de texto manuscrito")
    print("   - Aplicar OCR normal em cada região")
    print("   - Combinar resultados")

def main():
    print("🖋️ TESTE ALTERNATIVAS LEVES PARA CALIGRAFIA")
    print("TrOCR muito pesado - testando opções menores")
    print("=" * 60)
    
    # Testar EasyOCR otimizado
    success1 = testar_alternativa_leve()
    
    # Testar Tesseract
    success2 = testar_opcao_pytesseract()
    
    # Mostrar sugestões
    sugestoes_alternativas()
    
    print("\n" + "="*60)
    print("🎯 RECOMENDAÇÃO:")
    if success1:
        print("✅ Use EasyOCR OTIMIZADO para começar")
        print("📝 + Sistema de CORREÇÃO MANUAL quando precisar")
        print("💰 CUSTO: R$ 0,00")
    else:
        print("💡 Considere Microsoft Form Recognizer:")
        print("   - 500 páginas/mês GRÁTIS")
        print("   - Excelente para manuscritos")
        print("   - Integração simples")
    print("="*60)

if __name__ == "__main__":
    main()