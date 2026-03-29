# services/vision/handwriting_ocr.py
"""
🖋️ HANDWRITING OCR SERVICE - Reconhecimento de Caligrafia GRATUITO
Usando Microsoft TrOCR - Estado da arte para manuscritos

Modelos disponíveis:
- microsoft/trocr-base-handwritten (rápido, 558MB)
- microsoft/trocr-large-handwritten (melhor, 1.3GB)
- microsoft/trocr-base-printed (texto impresso)
"""
from __future__ import annotations
import io
from typing import List, Optional, Union
from pathlib import Path
from dataclasses import dataclass

import numpy as np
from PIL import Image
import cv2

from core.config import settings
from core.logging import get_logger

logger = get_logger(__name__)

@dataclass
class HandwritingResult:
    """Resultado do reconhecimento de caligrafia"""
    text: str
    confidence: float
    bbox: Optional[list] = None
    model_used: str = "trocr"

class HandwritingOCRService:
    """
    Serviço de OCR especializado em CALIGRAFIA usando TrOCR
    """
    
    def __init__(self, model_size: str = "base"):
        """
        Inicializa o serviço de caligrafia
        
        Args:
            model_size: "base" (558MB) ou "large" (1.3GB)
        """
        self.model_size = model_size
        self.processor = None
        self.model = None
        self._initialized = False
        
        logger.info(f"🖋️ HandwritingOCR configurado - modelo: {model_size}")
    
    def _initialize(self):
        """Inicialização lazy dos modelos (pesados)"""
        if self._initialized:
            return
            
        try:
            logger.info("📦 Carregando modelos TrOCR para caligrafia...")
            
            # Importações condicionais (só carrega se usar)
            from transformers import TrOCRProcessor, VisionEncoderDecoderModel
            import torch
            
            # Escolher modelo baseado no tamanho
            if self.model_size == "large":
                model_name = "microsoft/trocr-large-handwritten"
                logger.info("🏆 Carregando modelo LARGE (melhor qualidade, ~1.3GB)")
            else:
                model_name = "microsoft/trocr-base-handwritten" 
                logger.info("⚡ Carregando modelo BASE (mais rápido, ~558MB)")
            
            # Carregar modelo e processor
            self.processor = TrOCRProcessor.from_pretrained(model_name)
            self.model = VisionEncoderDecoderModel.from_pretrained(model_name)
            
            # Detectar se tem GPU
            if torch.cuda.is_available():
                self.model = self.model.to('cuda')
                logger.info("🚀 GPU detectada - usando aceleração CUDA")
            else:
                logger.info("💻 Usando CPU - pode ser mais lento")
            
            self._initialized = True
            logger.info("✅ TrOCR inicializado com sucesso!")
            
        except ImportError as e:
            logger.error(f"❌ Faltam dependências: {e}")
            logger.error("📦 Instale: pip install transformers torch torchvision pillow")
            raise
        except Exception as e:
            logger.error(f"❌ Erro inicializando TrOCR: {e}")
            raise
    
    def recognize_handwriting(
        self, 
        image: Union[bytes, np.ndarray, str, Path],
        crop_boxes: Optional[List[List[int]]] = None
    ) -> List[HandwritingResult]:
        """
        Reconhece texto manuscrito em uma imagem
        
        Args:
            image: Imagem (bytes, array, ou caminho)
            crop_boxes: Lista de caixas [x, y, w, h] para processar
            
        Returns:
            Lista de resultados com texto reconhecido
        """
        self._initialize()
        
        try:
            # Converter para PIL Image
            pil_image = self._to_pil_image(image)
            
            results = []
            
            if crop_boxes:
                # Processar cada região separadamente
                for i, box in enumerate(crop_boxes):
                    x, y, w, h = box
                    cropped = pil_image.crop((x, y, x + w, y + h))
                    
                    text = self._process_single_image(cropped)
                    
                    result = HandwritingResult(
                        text=text,
                        confidence=0.85,  # TrOCR não retorna confiança
                        bbox=box,
                        model_used=f"trocr-{self.model_size}"
                    )
                    results.append(result)
                    
                    logger.debug(f"🖋️ Região {i+1}: '{text}'")
            else:
                # Processar imagem inteira
                text = self._process_single_image(pil_image)
                
                result = HandwritingResult(
                    text=text,
                    confidence=0.85,
                    model_used=f"trocr-{self.model_size}"
                )
                results.append(result)
                
                logger.debug(f"🖋️ Texto completo: '{text}'")
            
            return results
            
        except Exception as e:
            logger.error(f"❌ Erro no reconhecimento de caligrafia: {e}")
            return []
    
    def _process_single_image(self, pil_image: Image.Image) -> str:
        """Processa uma única imagem PIL"""
        try:
            # Pré-processar imagem
            processed_img = self._preprocess_for_handwriting(pil_image)
            
            # Gerar encoding
            pixel_values = self.processor(processed_img, return_tensors="pt").pixel_values
            
            # Mover para GPU se disponível
            if self.model.device.type == 'cuda':
                pixel_values = pixel_values.to('cuda')
            
            # Gerar texto
            with torch.no_grad():
                generated_ids = self.model.generate(pixel_values)
            
            # Decodificar resultado
            generated_text = self.processor.batch_decode(
                generated_ids, 
                skip_special_tokens=True
            )[0]
            
            return generated_text.strip()
            
        except Exception as e:
            logger.error(f"❌ Erro processando imagem: {e}")
            return ""
    
    def _preprocess_for_handwriting(self, image: Image.Image) -> Image.Image:
        """Otimiza imagem para reconhecimento de caligrafia"""
        try:
            # Converter para array numpy
            img_array = np.array(image)
            
            # Converter para escala de cinza se colorida
            if len(img_array.shape) == 3:
                img_array = cv2.cvtColor(img_array, cv2.COLOR_RGB2GRAY)
            
            # Aplicar filtros para melhorar caligrafia
            
            # 1. Redução de ruído
            denoised = cv2.fastNlMeansDenoising(img_array)
            
            # 2. Melhoria de contraste (CLAHE)
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
            enhanced = clahe.apply(denoised)
            
            # 3. Afinamento/engrossamento adaptativo
            kernel = np.ones((2,2), np.uint8)
            
            # Se texto muito fino, engrosse
            if np.mean(enhanced) > 200:  # Fundo muito claro = texto fino
                processed = cv2.dilate(enhanced, kernel, iterations=1)
            else:  # Texto já grosso, apenas suavize
                processed = cv2.morphologyEx(enhanced, cv2.MORPH_CLOSE, kernel)
            
            # 4. Redimensionar para tamanho ótimo (TrOCR gosta de ~384px altura)
            height, width = processed.shape
            if height < 200:
                scale = 384 / height
                new_width = int(width * scale)
                processed = cv2.resize(processed, (new_width, 384), interpolation=cv2.INTER_CUBIC)
            
            # Converter de volta para PIL
            return Image.fromarray(processed).convert('RGB')
            
        except Exception as e:
            logger.warning(f"⚠️ Erro no pré-processamento, usando imagem original: {e}")
            return image.convert('RGB')
    
    def _to_pil_image(self, image: Union[bytes, np.ndarray, str, Path]) -> Image.Image:
        """Converte qualquer formato para PIL Image"""
        if isinstance(image, (str, Path)):
            return Image.open(image)
        elif isinstance(image, bytes):
            return Image.open(io.BytesIO(image))
        elif isinstance(image, np.ndarray):
            return Image.fromarray(image)
        elif isinstance(image, Image.Image):
            return image
        else:
            raise ValueError(f"Formato de imagem não suportado: {type(image)}")
    
    def get_model_info(self) -> dict:
        """Retorna informações sobre o modelo carregado"""
        return {
            "model_size": self.model_size,
            "model_name": f"microsoft/trocr-{self.model_size}-handwritten",
            "initialized": self._initialized,
            "specialization": "handwritten_text",
            "cost": "FREE",
            "offline": True
        }

# Para facilitar importação
def create_handwriting_service(model_size: str = "base") -> HandwritingOCRService:
    """
    Factory para criar serviço de caligrafia
    
    Args:
        model_size: "base" (rápido) ou "large" (melhor)
    """
    return HandwritingOCRService(model_size=model_size)