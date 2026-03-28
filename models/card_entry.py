# models/card_entry.py
"""
CardEntry — Modelo canônico de uma entrada de cartão/PIX no fechamento.

Prioridade de classificação (da mais para menos específica):
  1. PREMMIA    → Gateway.PREMMIA   (fidelidade, independente da bandeira)
  2. PIX/PAGPIX → Gateway.PAGPIX   → conta 1.04
  3. Demais     → Gateway.PAGBANK  → conta 1.01.03

Regras de geração automática:
  - autorizacao ausente → DDMMAAAA + sequencial (ex: 2803202601)
  - hora ausente        → 14:59:59
  - cliente             → sempre 1
"""
from __future__ import annotations
import re
import uuid
from datetime import date, time, datetime
from enum import Enum
from typing import Optional, Any
from pydantic import BaseModel, Field, model_validator


# ─── Enums ────────────────────────────────────────────────────────────────────

class Gateway(str, Enum):
    PAGBANK  = "PAGBANK"   # cartões convencionais (débito/crédito)
    PAGPIX   = "PAGPIX"    # PIX via PagBank
    PREMMIA  = "PREMMIA"   # programa de fidelidade (independe de bandeira)


class Bandeira(str, Enum):
    VISA       = "VISA"
    MASTERCARD = "MASTERCARD"
    ELO        = "ELO"
    MAESTRO    = "MAESTRO"
    AMEX       = "AMEX"
    HIPERCARD  = "HIPERCARD"
    PIX        = "PIX"
    DESCONHECIDA = "DESCONHECIDA"


class ModalidadeCartao(str, Enum):
    DEBITO            = "DEBITO"
    CREDITO_1X        = "CREDITO_1X"
    CREDITO_PARCELADO = "CREDITO_PARCELADO"
    PIX               = "PIX"
    FIDELIDADE        = "FIDELIDADE"   # Premmia


class CardStatus(str, Enum):
    PENDENTE   = "PENDENTE"
    CONFIRMADO = "CONFIRMADO"
    CORRIGIDO  = "CORRIGIDO"
    REJEITADO  = "REJEITADO"
    EXPORTADO  = "EXPORTADO"


# ─── Mapeamento Gateway → Código Contábil ────────────────────────────────────

GATEWAY_PARA_CONTA: dict[Gateway, dict[ModalidadeCartao, str]] = {
    Gateway.PAGBANK: {
        ModalidadeCartao.DEBITO:            "1.01.03",
        ModalidadeCartao.CREDITO_1X:        "1.01.03",
        ModalidadeCartao.CREDITO_PARCELADO: "1.01.03",
    },
    Gateway.PAGPIX: {
        ModalidadeCartao.PIX: "1.04",
    },
    Gateway.PREMMIA: {
        ModalidadeCartao.FIDELIDADE: "1.05",   # Fidelidade — confirmar código final com contabilidade
        ModalidadeCartao.DEBITO:     "1.05",
        ModalidadeCartao.CREDITO_1X: "1.05",
    },
}

# Padrões de detecção de gateway no texto
_PREMMIA_RE = re.compile(r"\bpremmi[ao]?\b", re.IGNORECASE)
_PIX_RE     = re.compile(r"\bpix\b|\bpagpix\b|\bpospix\b|\bpos\s*pix\b|\bpag\s*vendas\b|\bmantra\b", re.IGNORECASE)
_DEBITO_RE  = re.compile(r"\bd[eé]b(ito)?\b|\bdb\b", re.IGNORECASE)
_MAESTRO_RE = re.compile(r"\bmaestro\b", re.IGNORECASE)
_VISA_RE    = re.compile(r"\bvisa\b", re.IGNORECASE)
_MC_RE      = re.compile(r"\bmaster(card)?\b|\bmc\b", re.IGNORECASE)
_ELO_RE     = re.compile(r"\belo\b", re.IGNORECASE)
_AMEX_RE    = re.compile(r"\bamex\b|\bamerican\s*express\b", re.IGNORECASE)
_HIPER_RE   = re.compile(r"\bhiper(card)?\b", re.IGNORECASE)


# ─── Modelo Principal ─────────────────────────────────────────────────────────

class CardEntry(BaseModel):
    """
    Entrada canônica de cartão/PIX/fidelidade no fechamento.
    Contém os campos exigidos pela tela de Inclusão de Cartão do ERP.
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    company_id: str = Field(..., description="Multi-tenant: FK → Company.id")
    session_id: str = Field(..., description="FK → ClosingSession.id")

    # ── Dados lidos do OCR ──────────────────────────────────────────────────
    texto_original: str = Field(..., description="Linha bruta lida pelo OCR.")
    valor: float = Field(..., gt=0, description="Valor em R$.")
    bandeira: Bandeira = Bandeira.DESCONHECIDA
    modalidade: ModalidadeCartao = ModalidadeCartao.CREDITO_1X
    gateway: Gateway = Gateway.PAGBANK
    hora_raw: Optional[str] = None    # string bruta

    # ── Campos gerados automaticamente ────────────────────────────────────
    autorizacao: Optional[str] = None  # gerado em model_validator
    hora: Optional[time] = None        # gerado em model_validator
    cliente: int = Field(default=1)
    codigo_conta: Optional[str] = None # resolvido por resolver_conta()

    # ── Confiança por campo ────────────────────────────────────────────────
    confianca: dict[str, float] = Field(
        default_factory=dict,
        description="Confiança OCR por campo: valor, bandeira, gateway, hora.",
    )

    # ── Estado ────────────────────────────────────────────────────────────
    status: CardStatus = CardStatus.PENDENTE
    campos_em_duvida: list[str] = Field(
        default_factory=list,
        description="Campos abaixo do threshold — exigem confirmação humana.",
    )
    data_referencia: Optional[date] = None
    criado_em: datetime = Field(default_factory=datetime.utcnow)

    # ── Validators ────────────────────────────────────────────────────────

    @model_validator(mode="after")
    def gerar_autorizacao(self) -> "CardEntry":
        if not self.autorizacao:
            ref = self.data_referencia or date.today()
            self.autorizacao = ref.strftime("%d%m%Y") + "01"
        return self

    @model_validator(mode="after")
    def normalizar_hora(self) -> "CardEntry":
        if self.hora is None:
            if self.hora_raw:
                parsed = _parse_hora(self.hora_raw)
                self.hora = parsed if parsed else time(14, 59, 59)
            else:
                self.hora = time(14, 59, 59)
        return self

    @model_validator(mode="after")
    def resolver_conta(self) -> "CardEntry":
        if self.codigo_conta is None:
            mapa_mod = GATEWAY_PARA_CONTA.get(self.gateway, {})
            self.codigo_conta = (
                mapa_mod.get(self.modalidade)
                or mapa_mod.get(list(mapa_mod.keys())[0])
                if mapa_mod else None
            )
        return self

    # ── API ───────────────────────────────────────────────────────────────

    def campos_abaixo_threshold(self, threshold: float) -> list[str]:
        """Retorna campos com confiança OCR abaixo do threshold."""
        return [c for c, v in self.confianca.items() if v < threshold]

    def to_erp_dict(self) -> dict[str, Any]:
        """Serialização para a tela de Inclusão de Cartão do ERP."""
        return {
            "CLIENTE":       self.cliente,
            "ADQUIRENTE":    self.gateway.value,
            "BANDEIRA":      self.bandeira.value,
            "MODALIDADE":    self.modalidade.value,
            "VALOR":         self.valor,
            "DATA":          self.data_referencia.strftime("%d/%m/%Y") if self.data_referencia else "",
            "HORARIO":       self.hora.strftime("%H:%M:%S") if self.hora else "14:59:59",
            "AUTORIZACAO":   self.autorizacao,
            "CODIGO_CONTA":  self.codigo_conta,
            # rastreabilidade
            "_id":           self.id,
            "_status":       self.status.value,
            "_confianca":    self.confianca,
            "_em_duvida":    self.campos_em_duvida,
        }

    # ── Factory ───────────────────────────────────────────────────────────

    @classmethod
    def from_text(
        cls,
        texto: str,
        valor: float,
        company_id: str,
        session_id: str,
        confianca_media: float = 1.0,
        data_ref: Optional[date] = None,
    ) -> "CardEntry":
        """
        Factory que detecta gateway, bandeira e modalidade a partir do texto.
        Aplica a matriz de prioridade: PREMMIA > PIX > PAGBANK.
        """
        gateway, modalidade = _detectar_gateway_modalidade(texto)
        bandeira = _detectar_bandeira(texto)

        # Confiança por campo (simulada a partir da média)
        confianca = {
            "valor":    confianca_media,
            "gateway":  confianca_media,
            "bandeira": confianca_media if bandeira != Bandeira.DESCONHECIDA else 0.0,
            "hora":     0.0,  # hora geralmente não está na linha
        }

        entry = cls(
            company_id=company_id,
            session_id=session_id,
            texto_original=texto,
            valor=valor,
            bandeira=bandeira,
            modalidade=modalidade,
            gateway=gateway,
            confianca=confianca,
            data_referencia=data_ref or date.today(),
        )
        return entry


# ─── Helpers de detecção ─────────────────────────────────────────────────────

def _detectar_gateway_modalidade(texto: str) -> tuple[Gateway, ModalidadeCartao]:
    """
    Aplica a matriz de prioridade:
    1. PREMMIA → Gateway.PREMMIA + FIDELIDADE (independente da bandeira)
    2. PIX / PAGPIX → Gateway.PAGPIX + PIX
    3. Demais → Gateway.PAGBANK + DEBITO/CREDITO
    """
    # Prioridade 1: Premmia
    if _PREMMIA_RE.search(texto):
        return Gateway.PREMMIA, ModalidadeCartao.FIDELIDADE

    # Prioridade 2: PIX / PAGPIX
    if _PIX_RE.search(texto):
        return Gateway.PAGPIX, ModalidadeCartao.PIX

    # Prioridade 3: PagBank (débito ou crédito)
    if _DEBITO_RE.search(texto) or _MAESTRO_RE.search(texto):
        return Gateway.PAGBANK, ModalidadeCartao.DEBITO

    return Gateway.PAGBANK, ModalidadeCartao.CREDITO_1X


def _detectar_bandeira(texto: str) -> Bandeira:
    if _VISA_RE.search(texto):    return Bandeira.VISA
    if _MC_RE.search(texto):      return Bandeira.MASTERCARD
    if _ELO_RE.search(texto):     return Bandeira.ELO
    if _MAESTRO_RE.search(texto): return Bandeira.MAESTRO
    if _AMEX_RE.search(texto):    return Bandeira.AMEX
    if _HIPER_RE.search(texto):   return Bandeira.HIPERCARD
    if _PIX_RE.search(texto):     return Bandeira.PIX
    return Bandeira.DESCONHECIDA


def _parse_hora(raw: str) -> Optional[time]:
    m = re.search(r"\b(\d{1,2})[h:](\d{2})(?::(\d{2}))?\b", raw, re.IGNORECASE)
    if not m:
        return None
    try:
        h, mi = int(m.group(1)), int(m.group(2))
        s = int(m.group(3)) if m.group(3) else 0
        return time(h, mi, s)
    except ValueError:
        return None
