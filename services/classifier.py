# services/classifier.py
"""
ClassifierService — Classificação de nomes, beneficiários e códigos contábeis.

Estratégia:
  1. Verifica memória de decisões (DecisionMemory) → aprendizado prévio
  2. Fuzzy matching contra o mapa do PlanoDeContas
  3. Fallback → retorna AMBÍGUO e gera pergunta ao frentista
"""
from __future__ import annotations
import re
from difflib import SequenceMatcher
from typing import Optional

from core.logging import get_logger
from models.accounts import AccountCode, PlanoDeContas
from models.learning import DecisionMemory

logger = get_logger(__name__)


class ClassifierService:

    def __init__(self) -> None:
        PlanoDeContas.build_name_map()
        self._decisoes: list[DecisionMemory] = []  # carregado do DB em startup
        logger.info("ClassifierService inicializado.")

    # ── API Pública ───────────────────────────────────────────────────────────

    def classificar_nome(
        self,
        texto: str,
        frentista_id: Optional[int] = None,
    ) -> tuple[Optional[AccountCode], float]:
        """
        Classifica um texto (nome/serviço) em um AccountCode.

        Returns:
            (AccountCode ou None, confiança 0.0-1.0)
        """
        texto_norm = self._normalizar(texto)

        # 1. Memória de decisões (aprendizado)
        decisao = self._buscar_decisao(texto_norm, frentista_id)
        if decisao:
            codigo = self._codigo_por_str(decisao.codigo_correto)
            logger.debug(
                "[Classifier] Decisão aprendida: '%s' → %s (confiança: %.2f)",
                texto,
                decisao.codigo_correto,
                decisao.confianca_match,
            )
            decisao.aplicar()
            return codigo, decisao.confianca_match

        # 2. Match exato no mapa de nomes
        for chave, account in PlanoDeContas.NOME_PARA_CODIGO.items():
            if chave in texto_norm:
                logger.debug("[Classifier] Match exato: '%s' → %s", texto, account.codigo)
                return account, 0.95

        # 3. Fuzzy matching
        melhor_match, melhor_score = self._fuzzy_match(texto_norm)
        if melhor_score >= 0.80:
            logger.debug(
                "[Classifier] Fuzzy match: '%s' → %s (score: %.2f)",
                texto,
                melhor_match.codigo if melhor_match else None,
                melhor_score,
            )
            return melhor_match, melhor_score

        logger.debug("[Classifier] Sem match para: '%s'", texto)
        return None, 0.0

    def classificar_bandeira_modalidade(
        self,
        bandeira: Optional[str],
        modalidade: Optional[str],
    ) -> Optional[str]:
        """Retorna código de conta a partir de bandeira + modalidade."""
        if not bandeira:
            return None

        b = (bandeira or "").upper()
        m = (modalidade or "").upper()

        if "PIX" in b or "PIX" in m:
            return PlanoDeContas.PAGBANK_PIX.codigo

        if "DEB" in m:
            return PlanoDeContas.PAGBANK_DEBITO.codigo

        if "CRED" in m or not m:
            return PlanoDeContas.PAGBANK_CREDITO.codigo

        return PlanoDeContas.PAGBANK_CREDITO.codigo  # fallback seguro

    def aprender_correcao(
        self,
        texto_detectado: str,
        codigo_sugerido: str,
        codigo_correto: str,
        campo: str,
        frentista_id: Optional[int] = None,
    ) -> DecisionMemory:
        """
        Registra uma correção para aprendizado futuro.
        Deve ser chamado pelo LearningService ao salvar a correção.
        """
        decisao = DecisionMemory(
            frentista_telegram_id=frentista_id,
            texto_detectado=self._normalizar(texto_detectado),
            codigo_sugerido=codigo_sugerido,
            codigo_correto=codigo_correto,
            campo=campo,
        )
        self._decisoes.append(decisao)
        logger.info(
            "[Classifier] Correção aprendida: '%s' %s → %s",
            texto_detectado,
            codigo_sugerido,
            codigo_correto,
        )
        return decisao

    def carregar_decisoes(self, decisoes: list[DecisionMemory]) -> None:
        """Carrega decisões do banco de dados no startup."""
        self._decisoes = decisoes
        logger.info("[Classifier] %d decisões carregadas do banco.", len(decisoes))

    # ── Internos ──────────────────────────────────────────────────────────────

    def _buscar_decisao(
        self, texto_norm: str, frentista_id: Optional[int]
    ) -> Optional[DecisionMemory]:
        """
        Busca decisão prévia que melhor corresponde ao texto.
        Prioriza decisões específicas do frentista sobre as globais.
        """
        candidatos = [
            d for d in self._decisoes
            if (d.frentista_telegram_id == frentista_id or d.frentista_telegram_id is None)
            and self._similaridade(d.texto_detectado, texto_norm) >= 0.85
        ]

        if not candidatos:
            return None

        # Prioriza: específico do frentista > global, maior confiança
        candidatos.sort(
            key=lambda d: (d.frentista_telegram_id is not None, d.confianca_match),
            reverse=True,
        )
        return candidatos[0]

    def _fuzzy_match(
        self, texto_norm: str
    ) -> tuple[Optional[AccountCode], float]:
        melhor_score = 0.0
        melhor_account: Optional[AccountCode] = None

        for chave, account in PlanoDeContas.NOME_PARA_CODIGO.items():
            score = self._similaridade(texto_norm, chave)
            if score > melhor_score:
                melhor_score = score
                melhor_account = account

        return melhor_account, melhor_score

    @staticmethod
    def _similaridade(a: str, b: str) -> float:
        return SequenceMatcher(None, a.lower(), b.lower()).ratio()

    @staticmethod
    def _normalizar(texto: str) -> str:
        """Normaliza texto para matching: minúsculas, sem acentos, sem pontuação."""
        import unicodedata
        texto = texto.lower().strip()
        texto = unicodedata.normalize("NFKD", texto)
        texto = "".join(c for c in texto if not unicodedata.combining(c))
        texto = re.sub(r"[^\w\s]", " ", texto)
        texto = re.sub(r"\s+", " ", texto).strip()
        return texto

    @staticmethod
    def _codigo_por_str(codigo: str) -> Optional[AccountCode]:
        """Busca AccountCode pelo código string."""
        for account in PlanoDeContas.get_all():
            if account.codigo == codigo:
                return account
        return None
