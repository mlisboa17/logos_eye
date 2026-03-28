# services/voice/gold_hint.py
"""
GoldHintProcessor — Contexto Híbrido Foto + Áudio.

Quando um frentista envia FOTO + ÁUDIO na mesma sessão, o texto transcrito
do áudio atua como "Dica de Ouro" para o OCR: aumenta a confiança de certas
classificações antes mesmo de rodar o ExtractionService.

Exemplos:
  Áudio: "essa nota de 50 é do Sr. Moises"
  → GoldHint.pessoa = "Moises", GoldHint.conta = "2.02.02", GoldHint.valor = 50.0
  → ExtractionService recebe o hint e prioriza código 2.02.02 para qualquer
    entrada de R$50 encontrada na foto.

  Áudio: "mudar para Premmia crédito"
  → GoldHint.bandeira = "PREMMIA CRÉDITO", GoldHint.ref = "022"
  → CardFieldDetector assume Ref 022 para o próximo cartão não identificado.

  Áudio: "essa é uma nota de Wanderson, abastecimento"
  → GoldHint.pessoa = "Wanderson", GoldHint.conta = "2.03.01.016"

A dica de ouro expira após ser utilizada UMA VEZ ou após TIMEOUT (padrão 5min).
"""
from __future__ import annotations
import time
from dataclasses import dataclass, field
from typing import Optional

from services.voice.intent_parser import (
    IntentParser,
    ResultadoIntencao,
    TipoIntencao,
    EntidadesVoz,
)
from core.logging import get_logger

logger = get_logger(__name__)

_HINT_TIMEOUT_S = 300.0  # 5 minutos antes de expirar automaticamente


# ─── GoldHint ─────────────────────────────────────────────────────────────────

@dataclass
class GoldHint:
    """
    Contexto extraído do áudio que será injetado no pipeline de OCR.
    Imutável após criação — só pode ser consumido (usado) uma vez.
    """
    session_id: str
    frentista_telegram_id: int

    # Entidades extraídas
    pessoa: Optional[str] = None
    conta_sugerida: Optional[str] = None   # código de conta ERP
    bandeira: Optional[str] = None
    ref_gateway: Optional[str] = None      # ex: "022"
    valores_brl: list[float] = field(default_factory=list)

    # Metadados
    texto_original: str = ""
    intencao: TipoIntencao = TipoIntencao.DESCONHECIDA
    confianca: float = 0.0
    criado_em: float = field(default_factory=time.monotonic)

    # Controle de consumo
    _consumido: bool = field(default=False, init=False, repr=False)

    @property
    def expirado(self) -> bool:
        return (time.monotonic() - self.criado_em) > _HINT_TIMEOUT_S

    @property
    def valido(self) -> bool:
        return not self._consumido and not self.expirado

    def consumir(self) -> "GoldHint":
        """Marca o hint como consumido (use-once)."""
        self._consumido = True
        return self

    def __str__(self) -> str:
        partes = []
        if self.pessoa:
            partes.append(f"pessoa={self.pessoa}")
        if self.conta_sugerida:
            partes.append(f"conta={self.conta_sugerida}")
        if self.bandeira:
            partes.append(f"bandeira={self.bandeira}")
        if self.ref_gateway:
            partes.append(f"ref={self.ref_gateway}")
        if self.valores_brl:
            partes.append(f"valores={self.valores_brl}")
        return f"GoldHint[{' | '.join(partes)}]"


# ─── Patch que o hint aplica sobre a extração ─────────────────────────────────

@dataclass
class ExtractionPatch:
    """
    Modificações sugeridas pelo GoldHint para serem aplicadas
    sobre o resultado bruto do OCR/ExtractionService.
    """
    # Campos a sobrescrever com confiança aumentada
    campo_conta: Optional[str] = None         # código de conta a forçar
    campo_bandeira: Optional[str] = None       # bandeira/ref a forçar
    campo_valor_hint: Optional[float] = None   # valor de referência do áudio

    # Boost de confiança para campos que casam com o hint
    boost_confianca: float = 0.20             # +20pp se campo casa com hint
    fonte: str = "gold_hint_audio"

    def tem_patch(self) -> bool:
        return any([self.campo_conta, self.campo_bandeira, self.campo_valor_hint])

    def aplicar(self, campos: dict[str, tuple[str, float]]) -> dict[str, tuple[str, float]]:
        """
        Recebe dict {campo: (valor, confiança)} e aplica os patches.
        Retorna dict modificado.
        """
        resultado = dict(campos)

        # Boost em campos que casam com os valores do hint
        for campo, (valor, conf) in campos.items():
            nova_conf = conf

            # Se o campo é conta e o hint tem uma conta → aumenta confiança
            if self.campo_conta and campo in ("codigo_conta", "conta"):
                if valor == self.campo_conta:
                    nova_conf = min(1.0, conf + self.boost_confianca)
                    logger.debug(
                        "[GoldHint] Boost conta %s: %.0f%% → %.0f%%",
                        valor, conf * 100, nova_conf * 100,
                    )

            # Se o campo é bandeira e o hint tem uma bandeira
            if self.campo_bandeira and campo in ("bandeira", "gateway"):
                nova_conf = min(1.0, conf + self.boost_confianca)

            resultado[campo] = (valor, nova_conf)

        # Injeta campos que o OCR não detectou mas o hint tem
        if self.campo_conta and "codigo_conta" not in resultado:
            resultado["codigo_conta"] = (self.campo_conta, 0.75 + self.boost_confianca)

        if self.campo_bandeira and "bandeira" not in resultado:
            resultado["bandeira"] = (self.campo_bandeira, 0.70 + self.boost_confianca)

        return resultado


# ─── GoldHintProcessor ────────────────────────────────────────────────────────

class GoldHintProcessor:
    """
    Gerencia hints ativos por sessão.

    Uma sessão pode ter NO MÁXIMO 1 hint ativo — o mais recente substitui o anterior.
    """

    def __init__(self) -> None:
        self._hints: dict[str, GoldHint] = {}  # session_id → GoldHint
        self._parser = IntentParser()

    # ── Registrar hint a partir de transcrição ────────────────────────────────

    def registrar_transcricao(
        self,
        session_id: str,
        frentista_telegram_id: int,
        texto_transcrito: str,
        confianca_ocr: float = 1.0,
    ) -> Optional[GoldHint]:
        """
        Processa o texto transcrito e registra um GoldHint se houver entidades úteis.
        Retorna None se o áudio não contiver informação útil para o OCR.
        """
        intencao = self._parser.parse(texto_transcrito)

        # Só registra hints de contexto (não comandos diretos)
        tipos_contexto = {
            TipoIntencao.CONTEXTO_PESSOA,
            TipoIntencao.CONTEXTO_BANDEIRA,
            TipoIntencao.CONTEXTO_VALOR,
        }
        if intencao.tipo not in tipos_contexto:
            logger.debug("[GoldHint] Áudio é comando direto, não hint: %s", intencao.tipo)
            return None

        ent: EntidadesVoz = intencao.entidades
        hint = GoldHint(
            session_id=session_id,
            frentista_telegram_id=frentista_telegram_id,
            pessoa=ent.pessoas[0] if ent.pessoas else None,
            conta_sugerida=ent.conta_sugerida,
            bandeira=ent.bandeiras[0] if ent.bandeiras else None,
            ref_gateway=ent.codigo_gateway,
            valores_brl=ent.valores_brl,
            texto_original=texto_transcrito,
            intencao=intencao.tipo,
            confianca=intencao.confianca * confianca_ocr,
        )

        self._hints[session_id] = hint

        logger.info(
            "[GoldHint] Hint registrado: session=%s | %s | conf=%.0f%%",
            session_id, hint, hint.confianca * 100,
        )
        return hint

    # ── Obter patch para o ExtractionService ─────────────────────────────────

    def obter_patch(self, session_id: str) -> Optional[ExtractionPatch]:
        """
        Retorna o ExtractionPatch para a sessão se houver hint válido.
        Consome o hint após retornar (use-once).
        """
        hint = self._hints.get(session_id)
        if not hint or not hint.valido:
            if hint and hint.expirado:
                logger.info("[GoldHint] Hint expirado para session=%s", session_id)
                del self._hints[session_id]
            return None

        patch = ExtractionPatch(
            campo_conta=hint.conta_sugerida,
            campo_bandeira=hint.bandeira,
            campo_valor_hint=hint.valores_brl[0] if hint.valores_brl else None,
            boost_confianca=0.20 if hint.confianca >= 0.80 else 0.10,
        )

        hint.consumir()
        logger.info(
            "[GoldHint] Patch consumido: session=%s | conta=%s | bandeira=%s",
            session_id, patch.campo_conta, patch.campo_bandeira,
        )
        return patch

    def tem_hint_ativo(self, session_id: str) -> bool:
        hint = self._hints.get(session_id)
        return hint is not None and hint.valido

    def limpar(self, session_id: str) -> None:
        self._hints.pop(session_id, None)


# ─── Singleton global ─────────────────────────────────────────────────────────

gold_hint_processor = GoldHintProcessor()
