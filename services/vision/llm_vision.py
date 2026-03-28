# services/vision/llm_vision.py
"""
Camada LLM Vision para interpretação semântica.
Usado quando OCR puro não resolve (caligrafia difícil, contexto ambíguo).
Suporta: Gemini 2.0 Flash (padrão) e Ollama/LLaVA (offline).
"""
from __future__ import annotations
import base64
import json
from typing import Optional, Any, Union
from pathlib import Path

import numpy as np

from core.config import settings
from core.logging import get_logger

logger = get_logger(__name__)


# ─── Prompt Templates ────────────────────────────────────────────────────────

PROMPT_CARD_FIELDS = """
Você é um especialista em leitura de fechamentos de caixa de postos de combustíveis.
Analise esta imagem de um comprovante/registro manual de transação por cartão POS.

Extraia os seguintes campos em JSON:
{
  "bandeira": "VISA|MASTERCARD|ELO|AMEX|HIPERCARD|PIX|DESCONHECIDA",
  "modalidade": "DEBITO|CREDITO_1X|CREDITO_PARCELADO|PIX",
  "valor_brl": <float ou null>,
  "horario": "<HH:MM> ou null",
  "autorizacao": "<codigo> ou null",
  "notas": "<observações relevantes>"
}

REGRAS:
- Se não conseguir ler um campo com certeza, retorne null para aquele campo.
- Para bandeira, se ver "master" ou "mc" → MASTERCARD. "vi" → VISA.
- Para modalidade, "deb" ou "D" → DEBITO; "cred" ou "C" → CREDITO_1X.
- Retorne APENAS o JSON, sem markdown, sem explicações.
"""

PROMPT_BENEFICIARIO = """
Analise esta anotação manuscrita de um fechamento de caixa.
Identifique o nome do beneficiário ou tipo de serviço pago.

Possíveis valores esperados:
- Nomes de pessoas: Wanderson, Moisés, nomes de frentistas
- Tipos de serviço: pedreiro, eletricista, folguista, limpeza
- Outros beneficiários

Retorne JSON:
{
  "nome_detectado": "<nome ou tipo>",
  "confianca": <0.0 a 1.0>,
  "contexto": "<o que você viu na imagem>"
}

Retorne APENAS o JSON.
"""

PROMPT_VALOR = """
Leia o valor monetário neste recorte de anotação manuscrita.
O valor está em Reais (R$). Exemplos de formato: "150,00", "R$ 50", "35.00"

Retorne JSON:
{
  "valor_brl": <float ou null>,
  "texto_original": "<exatamente o que você viu>",
  "confianca": <0.0 a 1.0>
}

Retorne APENAS o JSON.
"""


# ─── Service ─────────────────────────────────────────────────────────────────

class LLMVisionService:
    """
    Interface única de LLM Vision.
    Escolhe automaticamente o provider conforme settings.LLM_PROVIDER.
    """

    def __init__(self) -> None:
        self.provider = settings.LLM_PROVIDER.lower()
        self.cascade_mode = self.provider == "auto"  # cascata: gemini → ollama
        logger.info(
            "LLMVisionService configurado: provider=%s, cascade=%s",
            self.provider, self.cascade_mode
        )
        # Mapeia providers para modelos Ollama
        self._ollama_models = {
            "ollama": settings.OLLAMA_MODEL,
            "minicpm": "minicpm-v:latest",
            "qwen": "qwen2-vl:7b",
        }

    # ── API Pública ───────────────────────────────────────────────────────────

    def extrair_campos_cartao(
        self, image: Union[bytes, np.ndarray, Path]
    ) -> dict[str, Any]:
        """
        Extrai campos de cartão POS de uma imagem via LLM.
        Retorna dict com: bandeira, modalidade, valor_brl, horario, autorizacao.
        """
        return self._call(PROMPT_CARD_FIELDS, image)

    def extrair_beneficiario(
        self, image: Union[bytes, np.ndarray, Path]
    ) -> dict[str, Any]:
        """Identifica beneficiário/tipo de serviço em anotação manuscrita."""
        return self._call(PROMPT_BENEFICIARIO, image)

    def extrair_valor(
        self, image: Union[bytes, np.ndarray, Path]
    ) -> dict[str, Any]:
        """Lê valor monetário de um recorte de anotação."""
        return self._call(PROMPT_VALOR, image)

    def interpretar_livre(
        self, prompt: str, image: Union[bytes, np.ndarray, Path]
    ) -> str:
        """Chamada livre para casos não cobertos pelos prompts padrão."""
        raw = self._call_raw(prompt, image)
        return raw

    # ── Dispatcher ───────────────────────────────────────────────────────────

    def _call(
        self, prompt: str, image: Union[bytes, np.ndarray, Path]
    ) -> dict[str, Any]:
        raw = self._call_raw(prompt, image)
        try:
            # Remove possível markdown code block se o LLM não obedecer
            clean = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            return json.loads(clean)
        except json.JSONDecodeError:
            logger.warning("LLM retornou resposta não-JSON: %s", raw[:200])
            return {"raw_response": raw, "parse_error": True}

    def _call_raw(
        self, prompt: str, image: Union[bytes, np.ndarray, Path]
    ) -> str:
        img_bytes = self._to_bytes(image)
        
        # Modo cascata: tenta Gemini primeiro, depois Ollama
        if self.cascade_mode or self.provider == "gemini":
            try:
                return self._call_gemini(prompt, img_bytes)
            except Exception as e:
                if self.cascade_mode:
                    logger.warning(
                        "[LLM Cascade] Gemini falhou (%s), tentando Ollama local...", 
                        str(e)[:100]
                    )
                    return self._call_ollama(prompt, img_bytes, model="minicpm-v:latest")
                else:
                    raise  # se não for cascade, propaga erro
        
        elif self.provider in ["ollama", "minicpm", "qwen"]:
            model = self._ollama_models.get(self.provider, settings.OLLAMA_MODEL)
            return self._call_ollama(prompt, img_bytes, model=model)
        else:
            raise ValueError(f"LLM provider desconhecido: {self.provider}")

    # ── Gemini ────────────────────────────────────────────────────────────────

    def _call_gemini(self, prompt: str, img_bytes: bytes) -> str:
        try:
            import google.generativeai as genai
        except ImportError:
            raise ImportError("Rode: pip install google-generativeai")

        if not settings.GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY não configurada no .env")

        genai.configure(api_key=settings.GEMINI_API_KEY)
        model = genai.GenerativeModel(settings.GEMINI_MODEL)

        from google.generativeai.types import HarmCategory, HarmBlockThreshold
        response = model.generate_content(
            [
                prompt,
                {"mime_type": "image/jpeg", "data": base64.b64encode(img_bytes).decode()},
            ],
            safety_settings={
                HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_NONE,
            },
        )
        return response.text

    # ── Ollama (offline) ──────────────────────────────────────────────────────

    def _call_ollama(self, prompt: str, img_bytes: bytes, model: Optional[str] = None) -> str:
        try:
            import httpx
        except ImportError:
            raise ImportError("Rode: pip install httpx")

        img_b64 = base64.b64encode(img_bytes).decode()
        model_name = model or settings.OLLAMA_MODEL
        
        payload = {
            "model": model_name,
            "prompt": prompt,
            "images": [img_b64],
            "stream": False,
        }

        response = httpx.post(
            f"{settings.OLLAMA_BASE_URL}/api/generate",
            json=payload,
            timeout=60.0,
        )
        response.raise_for_status()
        return response.json().get("response", "")

    # ── Utilidades ────────────────────────────────────────────────────────────

    @staticmethod
    def _to_bytes(image: Union[bytes, np.ndarray, Path, str]) -> bytes:
        if isinstance(image, bytes):
            return image

        if isinstance(image, (str, Path)):
            with open(str(image), "rb") as f:
                return f.read()

        if isinstance(image, np.ndarray):
            import cv2
            _, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])
            return buf.tobytes()

        raise TypeError(f"Tipo não suportado: {type(image)}")
