# services/vision/card_detector.py
"""
CardFieldDetector — Serviço principal de detecção de campos POS.

Pipeline:
  1. Pré-processamento da imagem (OCRService.preprocessar)
  2. OCR completo (PaddleOCR/EasyOCR)
  3. Extração de campos via regex + heurísticas
  4. Se confiança < threshold → LLM Vision preenche os gaps
  5. Retorna POSCardTransaction pronta para validação humana
"""
from __future__ import annotations
import re
from datetime import time
from typing import Optional, Union
from pathlib import Path

import numpy as np

from core.config import settings
from core.logging import get_logger
from models.transactions import POSCardTransaction, AmbiguityQuestion, QuestionType
from models.accounts import BandeiraCartao, ModalidadeCartao, PlanoDeContas
from services.vision.ocr_service import OCRService, OCRResult
from services.vision.llm_vision import LLMVisionService

logger = get_logger(__name__)


# ─── Padrões de Extração ─────────────────────────────────────────────────────

# Valor monetário: "R$ 150,00" | "150.00" | "150,00" | "R$150"
RE_VALOR = re.compile(
    r"R?\$?\s*(\d{1,6}[.,]\d{2})",
    re.IGNORECASE,
)

# Horário: "14:30" | "14:30:59" | "14h30"
RE_HORARIO = re.compile(
    r"\b(\d{1,2})[h:](\d{2})(?:[:](\d{2}))?\b",
    re.IGNORECASE,
)

# Código de autorização: sequência de 6-12 dígitos isolada
RE_AUTORIZACAO = re.compile(r"\b(\d{6,12})\b")

# Bandeiras (case insensitive)
BANDEIRA_PATTERNS: dict[str, BandeiraCartao] = {
    r"visa": BandeiraCartao.VISA,
    r"master(?:card)?|mc": BandeiraCartao.MASTERCARD,
    r"elo": BandeiraCartao.ELO,
    r"amex|american\s*express": BandeiraCartao.AMEX,
    r"hiper(?:card)?": BandeiraCartao.HIPERCARD,
    r"pix": BandeiraCartao.PIX,
}

# Modalidade
MODALIDADE_PATTERNS: dict[str, ModalidadeCartao] = {
    r"d[eé]b(?:ito)?|\bD\b": ModalidadeCartao.DEBITO,
    r"cr[eé]d(?:ito)?\s*1[xX]|\bC\b(?!\d)": ModalidadeCartao.CREDITO_1X,
    r"cr[eé]d(?:ito)?\s*\d+[xX]": ModalidadeCartao.CREDITO_PARCELADO,
    r"pix": ModalidadeCartao.PIX,
}

# Mapa bandeira → código de conta
BANDEIRA_PARA_CONTA: dict[BandeiraCartao, dict[ModalidadeCartao, str]] = {
    BandeiraCartao.VISA: {
        ModalidadeCartao.DEBITO: PlanoDeContas.PAGBANK_DEBITO.codigo,
        ModalidadeCartao.CREDITO_1X: PlanoDeContas.PAGBANK_CREDITO.codigo,
        ModalidadeCartao.CREDITO_PARCELADO: PlanoDeContas.PAGBANK_CREDITO.codigo,
    },
    BandeiraCartao.MASTERCARD: {
        ModalidadeCartao.DEBITO: PlanoDeContas.PAGBANK_DEBITO.codigo,
        ModalidadeCartao.CREDITO_1X: PlanoDeContas.PAGBANK_CREDITO.codigo,
        ModalidadeCartao.CREDITO_PARCELADO: PlanoDeContas.PAGBANK_CREDITO.codigo,
    },
    BandeiraCartao.ELO: {
        ModalidadeCartao.DEBITO: PlanoDeContas.PAGBANK_DEBITO.codigo,
        ModalidadeCartao.CREDITO_1X: PlanoDeContas.PAGBANK_CREDITO.codigo,
        ModalidadeCartao.CREDITO_PARCELADO: PlanoDeContas.PAGBANK_CREDITO.codigo,
    },
    BandeiraCartao.PIX: {
        ModalidadeCartao.PIX: PlanoDeContas.PAGBANK_PIX.codigo,
    },
}


# ─── Detector Principal ──────────────────────────────────────────────────────

class CardFieldDetector:
    """
    Detecta e extrai campos de uma linha POS em um fechamento manual.
    Orquestra OCR + LLM e gera lista de perguntas para campos incertos.
    """

    def __init__(self) -> None:
        self.ocr = OCRService()
        self.llm = LLMVisionService()

    def processar(
        self,
        image: Union[bytes, np.ndarray, str, Path],
        session_id: str,
    ) -> tuple[list[POSCardTransaction], list[AmbiguityQuestion]]:
        """
        Processa uma imagem de fechamento.

        Returns:
            - lista de POSCardTransaction extraídas
            - lista de AmbiguityQuestion para campos incertos
        """
        logger.info("[CardDetector] Iniciando processamento. session_id=%s", session_id)

        # 1. Pré-processamento
        img_array = OCRService._to_numpy(image)
        img_pre = OCRService.preprocessar(img_array)

        # 2. OCR completo
        ocr_results = self.ocr.run(img_pre)
        logger.debug("[CardDetector] OCR retornou %d blocos.", len(ocr_results))

        # 3. Agrupar linhas e extrair transações
        transacoes, perguntas = self._extrair_transacoes(
            ocr_results, img_array, session_id
        )

        logger.info(
            "[CardDetector] Extraídas %d transações, %d perguntas abertas.",
            len(transacoes),
            len(perguntas),
        )
        return transacoes, perguntas

    # ── Extração por linha ────────────────────────────────────────────────────

    def _extrair_transacoes(
        self,
        ocr_results: list[OCRResult],
        img_original: np.ndarray,
        session_id: str,
    ) -> tuple[list[POSCardTransaction], list[AmbiguityQuestion]]:
        """
        Estratégia de agrupamento: agrupa blocos OCR por proximidade vertical
        (assumindo cada linha = 1 transação).
        """
        linhas = self._agrupar_por_linha(ocr_results, tolerancia_px=20)
        transacoes = []
        perguntas = []

        for linha_textos in linhas:
            texto_linha = " ".join(r.texto for r in linha_textos)
            conf_media = sum(r.confianca for r in linha_textos) / len(linha_textos)

            # Tenta extração via regex
            t, q = self._extrair_campos_linha(
                texto_linha, conf_media, linha_textos, img_original, session_id
            )

            if t is not None:
                transacoes.append(t)
                perguntas.extend(q)

        return transacoes, perguntas

    def _extrair_campos_linha(
        self,
        texto: str,
        confianca_media: float,
        blocos: list[OCRResult],
        img: np.ndarray,
        session_id: str,
    ) -> tuple[Optional[POSCardTransaction], list[AmbiguityQuestion]]:
        """
        Extrai campos de uma linha de texto.
        Usa LLM como fallback se confiança baixa.
        """
        campos: dict[str, Optional[str]] = {}
        confiancas: dict[str, float] = {}
        perguntas: list[AmbiguityQuestion] = []

        # ── Valor ──
        m_valor = RE_VALOR.search(texto)
        if m_valor:
            raw_val = m_valor.group(1).replace(",", ".")
            try:
                campos["valor_brl"] = float(raw_val)
                confiancas["valor_brl"] = confianca_media
            except ValueError:
                campos["valor_brl"] = None
                confiancas["valor_brl"] = 0.0
        else:
            campos["valor_brl"] = None
            confiancas["valor_brl"] = 0.0

        # ── Horário ──
        m_hora = RE_HORARIO.search(texto)
        if m_hora:
            h, m_, s = m_hora.group(1), m_hora.group(2), m_hora.group(3) or "00"
            campos["horario"] = f"{int(h):02d}:{int(m_):02d}:{int(s):02d}"
            confiancas["horario"] = confianca_media
        else:
            campos["horario"] = None
            confiancas["horario"] = 0.0

        # ── Bandeira ──
        bandeira = self._detectar_bandeira(texto)
        campos["bandeira"] = bandeira.value if bandeira else None
        confiancas["bandeira"] = confianca_media if bandeira else 0.0

        # ── Modalidade ──
        modalidade = self._detectar_modalidade(texto)
        campos["modalidade"] = modalidade.value if modalidade else None
        confiancas["modalidade"] = confianca_media if modalidade else 0.0

        # ── Autorização ──
        m_auth = RE_AUTORIZACAO.findall(texto)
        if m_auth:
            campos["autorizacao"] = m_auth[0]
            confiancas["autorizacao"] = confianca_media
        else:
            campos["autorizacao"] = None
            confiancas["autorizacao"] = 0.0

        # ── Campos nulos com baixa confiança → LLM Vision ──
        campos_nulos = [k for k, v in campos.items() if v is None]
        if campos_nulos and confianca_media < settings.AMBIGUITY_CONFIDENCE_THRESHOLD:
            logger.debug(
                "[CardDetector] Confiança baixa (%.2f). Tentando LLM para: %s",
                confianca_media,
                campos_nulos,
            )
            try:
                llm_result = self.llm.extrair_campos_cartao(img)
                self._merge_llm(campos, confiancas, llm_result, campos_nulos)
            except Exception as e:
                logger.warning(
                    "[CardDetector] LLM falhou (%s), continuando apenas com OCR",
                    str(e)
                )

        # Se não há valor, provavelmente não é linha de transação
        if not campos.get("valor_brl"):
            return None, []

        # ── Monta transação ──
        t = POSCardTransaction(
            session_id=session_id,
            bandeira=campos.get("bandeira"),
            modalidade=campos.get("modalidade"),
            valor_brl=campos.get("valor_brl"),
            horario_raw=campos.get("horario"),
            horario=self._parse_time(campos.get("horario")),
            autorizacao=campos.get("autorizacao"),
            confianca=confiancas,
        )

        # ── Atribui código de conta ──
        t.codigo_conta = self._resolver_codigo_conta(t)

        # ── Gera perguntas para campos incertos ──
        for campo, conf in confiancas.items():
            if conf < settings.AMBIGUITY_CONFIDENCE_THRESHOLD:
                q = self._criar_pergunta(t, campo, campos.get(campo))
                if q:
                    perguntas.append(q)

        return t, perguntas

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _agrupar_por_linha(
        blocos: list[OCRResult], tolerancia_px: int = 20
    ) -> list[list[OCRResult]]:
        """Agrupa blocos OCR por proximidade vertical."""
        if not blocos:
            return []

        sorted_blocos = sorted(blocos, key=lambda b: b.bbox[0][1])
        grupos: list[list[OCRResult]] = []
        grupo_atual = [sorted_blocos[0]]
        y_ref = sorted_blocos[0].bbox[0][1]

        for bloco in sorted_blocos[1:]:
            y = bloco.bbox[0][1]
            if abs(y - y_ref) <= tolerancia_px:
                grupo_atual.append(bloco)
            else:
                grupos.append(grupo_atual)
                grupo_atual = [bloco]
                y_ref = y

        grupos.append(grupo_atual)
        return grupos

    @staticmethod
    def _detectar_bandeira(texto: str) -> Optional[BandeiraCartao]:
        for pattern, bandeira in BANDEIRA_PATTERNS.items():
            if re.search(pattern, texto, re.IGNORECASE):
                return bandeira
        return None

    @staticmethod
    def _detectar_modalidade(texto: str) -> Optional[ModalidadeCartao]:
        for pattern, modalidade in MODALIDADE_PATTERNS.items():
            if re.search(pattern, texto):
                return modalidade
        return None

    @staticmethod
    def _merge_llm(
        campos: dict,
        confiancas: dict,
        llm_result: dict,
        campos_alvo: list[str],
    ) -> None:
        """Preenche campos nulos com resultado LLM, se disponível."""
        mapping = {
            "valor_brl": "valor_brl",
            "bandeira": "bandeira",
            "modalidade": "modalidade",
            "horario": "horario",
            "autorizacao": "autorizacao",
        }
        for campo in campos_alvo:
            llm_key = mapping.get(campo)
            if llm_key and llm_result.get(llm_key) is not None:
                campos[campo] = str(llm_result[llm_key])
                confiancas[campo] = 0.65  # Confiança padrão LLM (abaixo do threshold → ainda pergunta)

    @staticmethod
    def _resolver_codigo_conta(t: POSCardTransaction) -> Optional[str]:
        """Resolve código contábil com base em bandeira + modalidade."""
        try:
            bandeira_enum = BandeiraCartao(t.bandeira)
            modalidade_enum = ModalidadeCartao(t.modalidade)
            return BANDEIRA_PARA_CONTA.get(bandeira_enum, {}).get(modalidade_enum)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _parse_time(horario_str: Optional[str]) -> Optional[time]:
        if not horario_str:
            return None
        try:
            partes = horario_str.split(":")
            h, m = int(partes[0]), int(partes[1])
            s = int(partes[2]) if len(partes) > 2 else 0
            return time(h, m, s)
        except Exception:
            return None

    @staticmethod
    def _criar_pergunta(
        t: POSCardTransaction, campo: str, valor_ocr: Optional[str]
    ) -> Optional[AmbiguityQuestion]:
        """Cria uma AmbiguityQuestion para o campo incerto."""
        configs: dict[str, dict] = {
            "bandeira": {
                "tipo": QuestionType.BANDEIRA,
                "texto": f"Não consegui identificar a bandeira do cartão (valor OCR: '{valor_ocr or 'não lido'}').\nQual é a bandeira?",
                "opcoes": [b.value for b in BandeiraCartao if b != BandeiraCartao.DESCONHECIDA],
            },
            "modalidade": {
                "tipo": QuestionType.HORARIO,
                "texto": f"Débito ou crédito? (OCR leu: '{valor_ocr or 'não lido'}')",
                "opcoes": ["DEBITO", "CREDITO_1X", "CREDITO_PARCELADO", "PIX"],
            },
            "valor_brl": {
                "tipo": QuestionType.VALOR,
                "texto": "Não consegui ler o valor. Quanto foi essa transação? (Ex: 150,00)",
                "opcoes": [],
            },
            "horario": {
                "tipo": QuestionType.HORARIO,
                "texto": "Não identifiquei o horário. Qual foi o horário da transação? (Ex: 14:30)",
                "opcoes": [],
            },
        }

        if campo not in configs:
            return None

        cfg = configs[campo]
        return AmbiguityQuestion(
            session_id=t.session_id,
            transaction_id=t.id,
            question_type=cfg["tipo"],
            campo_alvo=campo,
            valor_ocr=valor_ocr,
            opcoes=cfg["opcoes"],
            pergunta_texto=cfg["texto"],
        )
