# services/vision/ocr_service.py
"""
Camada de abstração de OCR.
Suporta PaddleOCR (padrão) e EasyOCR como fallback.
Retorna sempre a mesma estrutura: lista de OCRResult.
"""
from __future__ import annotations
import io
import numpy as np
from pathlib import Path
from typing import Optional, Union
from dataclasses import dataclass, field

from core.config import settings
from core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class OCRResult:
    """Unidade de resultado de OCR para um único bloco de texto."""
    texto: str
    confianca: float                        # 0.0 – 1.0
    bbox: list[list[int]] = field(          # [[x1,y1],[x2,y1],[x2,y2],[x1,y2]]
        default_factory=list
    )
    bbox_normalizado: Optional[list[float]] = None  # relativo à imagem (0..1)

    @property
    def confiante(self) -> bool:
        return self.confianca >= settings.AMBIGUITY_CONFIDENCE_THRESHOLD

    def bbox_to_xyxy(self) -> list[int]:
        """Converte bbox em [x_min, y_min, x_max, y_max]."""
        xs = [p[0] for p in self.bbox]
        ys = [p[1] for p in self.bbox]
        return [min(xs), min(ys), max(xs), max(ys)]


class OCRService:
    """
    Interface única de OCR — troca de engine sem mudar código cliente.
    Inicializa lazy (pesado para import).
    """

    def __init__(self) -> None:
        self._engine = settings.OCR_ENGINE.lower()
        self._paddle = None
        self._easy = None
        logger.info("OCRService configurado com engine: %s", self._engine)

    # ── Inicialização Lazy ────────────────────────────────────────────────────

    def _get_paddle(self):
        if self._paddle is None:
            try:
                from paddleocr import PaddleOCR
                self._paddle = PaddleOCR(
                    use_angle_cls=True,
                    lang=settings.OCR_LANGUAGE,
                    use_gpu=settings.OCR_USE_GPU,
                    show_log=False,
                )
                logger.info("PaddleOCR inicializado.")
            except ImportError:
                logger.error("PaddleOCR não instalado. Rode: pip install paddleocr")
                raise
        return self._paddle

    def _get_easy(self):
        if self._easy is None:
            try:
                import easyocr
                self._easy = easyocr.Reader(
                    ["pt", "en"],
                    gpu=settings.OCR_USE_GPU,
                )
                logger.info("EasyOCR inicializado.")
            except ImportError:
                logger.error("EasyOCR não instalado. Rode: pip install easyocr")
                raise
        return self._easy

    # ── API Pública ───────────────────────────────────────────────────────────

    def run(
        self,
        image: Union[bytes, np.ndarray, str, Path],
    ) -> list[OCRResult]:
        """
        Processa uma imagem e retorna todos os blocos de texto detectados.

        Args:
            image: bytes de uma imagem, numpy array (BGR/RGB),
                   path de arquivo, ou string de path.

        Returns:
            list[OCRResult] ordenado por posição vertical (topo → base).
        """
        img_array = self._to_numpy(image)

        if self._engine == "easyocr":
            return self._run_easyocr(img_array)
        else:
            return self._run_paddleocr(img_array)

    def run_region(
        self,
        image: Union[bytes, np.ndarray, str, Path],
        bbox: list[int],  # [x_min, y_min, x_max, y_max]
    ) -> list[OCRResult]:
        """OCR em uma região específica da imagem (recorte por bbox)."""
        img_array = self._to_numpy(image)
        x1, y1, x2, y2 = bbox
        crop = img_array[y1:y2, x1:x2]
        results = self.run(crop)

        # Ajusta as coordenadas bbox para a imagem original
        for r in results:
            r.bbox = [[p[0] + x1, p[1] + y1] for p in r.bbox]
        return results

    # ── Engines Internos ─────────────────────────────────────────────────────

    def _run_paddleocr(self, img: np.ndarray) -> list[OCRResult]:
        paddle = self._get_paddle()
        raw = paddle.ocr(img, cls=True)

        results: list[OCRResult] = []
        if not raw or not raw[0]:
            return results

        for line in raw[0]:
            bbox_raw, (texto, conf) = line
            results.append(
                OCRResult(
                    texto=texto.strip(),
                    confianca=float(conf),
                    bbox=[[int(p[0]), int(p[1])] for p in bbox_raw],
                )
            )

        return sorted(results, key=lambda r: r.bbox[0][1])  # ordena por Y

    def _run_easyocr(self, img: np.ndarray) -> list[OCRResult]:
        easy = self._get_easy()
        raw = easy.readtext(img)

        results: list[OCRResult] = []
        for (bbox_raw, texto, conf) in raw:
            results.append(
                OCRResult(
                    texto=texto.strip(),
                    confianca=float(conf),
                    bbox=[[int(p[0]), int(p[1])] for p in bbox_raw],
                )
            )

        return sorted(results, key=lambda r: r.bbox[0][1])

    # ── Utilidades ────────────────────────────────────────────────────────────

    @staticmethod
    def _to_numpy(image: Union[bytes, np.ndarray, str, Path]) -> np.ndarray:
        import cv2

        if isinstance(image, np.ndarray):
            return image

        if isinstance(image, (str, Path)):
            arr = cv2.imread(str(image))
            if arr is None:
                raise FileNotFoundError(f"Imagem não encontrada: {image}")
            return arr

        if isinstance(image, bytes):
            arr = np.frombuffer(image, dtype=np.uint8)
            return cv2.imdecode(arr, cv2.IMREAD_COLOR)

        raise TypeError(f"Tipo de imagem não suportado: {type(image)}")

    @staticmethod
    def preprocessar(image: np.ndarray) -> np.ndarray:
        """
        Pipeline de pré-processamento para melhorar OCR em imagens de celular.
        Aplica: escala, sharpening, binarização adaptativa.
        """
        import cv2

        # Escala para 1200px de largura (mínimo recomendado para OCR)
        h, w = image.shape[:2]
        if w < 1200:
            scale = 1200 / w
            image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)

        # Sharpening
        kernel = np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]])
        image = cv2.filter2D(image, -1, kernel)

        # Grayscale + threshold adaptativo
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        denoised = cv2.fastNlMeansDenoising(gray, h=10)
        thresh = cv2.adaptiveThreshold(
            denoised, 255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY, 11, 2,
        )
        return cv2.cvtColor(thresh, cv2.COLOR_GRAY2BGR)
