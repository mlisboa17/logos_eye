# models/transactions.py
"""
Modelos de transação do fechamento de caixa.
Cobre: Cartão POS (manual), Espécie, Sangria e a Sessão de Fechamento completa.
"""
from __future__ import annotations
import uuid
from datetime import datetime, date, time
from enum import Enum
from typing import Optional, Any
from pydantic import BaseModel, Field, field_validator, model_validator


# ─── Enums de Estado ─────────────────────────────────────────────────────────

class TransactionStatus(str, Enum):
    PENDENTE            = "PENDENTE"             # Aguardando confirmação do frentista
    CONFIRMADO          = "CONFIRMADO"           # Frentista confirmou
    CORRIGIDO           = "CORRIGIDO"            # Frentista corrigiu dado
    REJEITADO           = "REJEITADO"            # Cancelado
    EXPORTADO           = "EXPORTADO"            # JSON enviado ao ERP
    PENDENTE_AUDITORIA  = "PENDENTE_AUDITORIA"   # Escalado para Master via 🚩
    NAO_IDENTIFICADO    = "NAO_IDENTIFICADO"     # Post-it digital (campo ilegível)
    CLOSEUP_SOLICITADO  = "CLOSEUP_SOLICITADO"   # Aguardando foto de close


class QuestionType(str, Enum):
    VALOR = "VALOR"
    BANDEIRA = "BANDEIRA"
    HORARIO = "HORARIO"
    NOME_BENEFICIARIO = "NOME_BENEFICIARIO"
    TIPO_SERVICO = "TIPO_SERVICO"
    JUSTIFICATIVA_DIVERGENCIA = "JUSTIFICATIVA_DIVERGENCIA"
    CONFIRMACAO_GERAL = "CONFIRMACAO_GERAL"


# ─── Cartão POS (lançamento manual) ──────────────────────────────────────────

class POSCardTransaction(BaseModel):
    """
    Representa uma linha de cartão POS lida do fechamento manual.
    Regras de negócio embutidas no validator.
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str = Field(..., description="ID da ClosingSession pai.")

    # Campos lidos pelo OCR
    bandeira: Optional[str] = None
    modalidade: Optional[str] = None       # débito / crédito / pix
    valor_brl: Optional[float] = None
    horario_raw: Optional[str] = None      # string bruta do OCR
    horario: Optional[time] = None         # normalizado

    # Campos gerados/completados pelo sistema
    autorizacao: Optional[str] = None      # Gerado se ausente: DDMMAAAA01
    adquirente: str = Field(default="PAGBANK", description="Sempre PagBank.")
    codigo_conta: Optional[str] = None     # Do Plano de Contas

    # Confiança do OCR por campo (0.0 – 1.0)
    confianca: dict[str, float] = Field(default_factory=dict)

    # Estado
    status: TransactionStatus = TransactionStatus.PENDENTE
    imagem_path: Optional[str] = None      # path no Supabase Storage
    criado_em: datetime = Field(default_factory=datetime.utcnow)
    atualizado_em: datetime = Field(default_factory=datetime.utcnow)

    @model_validator(mode="after")
    def gerar_autorizacao_se_ausente(self) -> "POSCardTransaction":
        """
        Regra: se autorizacao estiver ausente, gera DDMMAAAA01
        usando a data atual como fallback.
        """
        if not self.autorizacao:
            hoje = date.today()
            self.autorizacao = hoje.strftime("%d%m%Y") + "01"
        return self

    @model_validator(mode="after")
    def normalizar_horario(self) -> "POSCardTransaction":
        """
        Regra: horário ausente → 14:59:59 (padrão POS manual PagBank).
        """
        if self.horario is None:
            self.horario = time(14, 59, 59)
        return self

    def campos_com_baixa_confianca(self, threshold: float = 0.75) -> list[str]:
        """Retorna lista de campos que precisam de confirmação humana."""
        return [campo for campo, conf in self.confianca.items() if conf < threshold]

    def to_erp_dict(self) -> dict[str, Any]:
        """Serialização no formato esperado pela tela de Inclusão de Cartão."""
        return {
            "autorizacao": self.autorizacao,
            "adquirente": self.adquirente,
            "bandeira": (self.bandeira or "").upper(),
            "modalidade": (self.modalidade or "").upper(),
            "valor": self.valor_brl,
            "horario": self.horario.strftime("%H:%M:%S") if self.horario else "14:59:59",
            "codigo_conta": self.codigo_conta,
            "status": self.status.value,
        }


# ─── Espécie / Sangria ────────────────────────────────────────────────────────

class CashTransaction(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str
    tipo: str = Field(..., description="ESPECIE | SANGRIA | MOEDA")
    valor_brl: float
    beneficiario: Optional[str] = None
    codigo_conta: Optional[str] = None
    justificativa: Optional[str] = None
    confianca: dict[str, float] = Field(default_factory=dict)
    status: TransactionStatus = TransactionStatus.PENDENTE
    criado_em: datetime = Field(default_factory=datetime.utcnow)

    @field_validator("valor_brl")
    @classmethod
    def valor_positivo(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("Valor deve ser positivo.")
        return round(v, 2)


# ─── Pergunta de Ambiguidade ──────────────────────────────────────────────────

class AmbiguityQuestion(BaseModel):
    """
    Questão enviada ao frentista via Telegram quando o OCR é inconclusivo.
    Mantém rastreio de resposta para o learning service.
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str
    transaction_id: str
    question_type: QuestionType
    campo_alvo: str = Field(..., description="Nome do campo em dúvida.")
    valor_ocr: Optional[str] = Field(
        default=None, description="O que o OCR leu (pode estar errado)."
    )
    opcoes: list[str] = Field(
        default_factory=list,
        description="Opções apresentadas como botão inline no Telegram.",
    )
    pergunta_texto: str
    resposta: Optional[str] = None
    respondida_em: Optional[datetime] = None
    criado_em: datetime = Field(default_factory=datetime.utcnow)

    def responder(self, valor: str) -> None:
        self.resposta = valor
        self.respondida_em = datetime.utcnow()


# ─── Sessão de Fechamento ─────────────────────────────────────────────────────

class ClosingSession(BaseModel):
    """
    Representa o fechamento de caixa de um turno completo.
    Agrega todas as transações e perguntas pendentes.
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    posto_id: str = Field(default="POSTO_REAL_01")
    frentista_telegram_id: int
    frentista_nome: Optional[str] = None
    turno: Optional[str] = None            # MANHA | TARDE | NOITE
    data_fechamento: date = Field(default_factory=date.today)

    # Imagens originais (paths no Supabase Storage)
    imagens_paths: list[str] = Field(default_factory=list)

    # Transações extraídas
    cartoes: list[POSCardTransaction] = Field(default_factory=list)
    especie: list[CashTransaction] = Field(default_factory=list)

    # Controle de qualidade
    perguntas_pendentes: list[AmbiguityQuestion] = Field(default_factory=list)
    divergencia_brl: float = Field(default=0.0)
    justificativa_divergencia: Optional[str] = None

    status: TransactionStatus = TransactionStatus.PENDENTE
    criado_em: datetime = Field(default_factory=datetime.utcnow)
    atualizado_em: datetime = Field(default_factory=datetime.utcnow)
    exportado_em: Optional[datetime] = None

    # JSON final gerado para o ERP
    erp_payload: Optional[dict[str, Any]] = None

    def total_cartoes(self) -> float:
        return round(
            sum(t.valor_brl or 0 for t in self.cartoes if t.status != TransactionStatus.REJEITADO),
            2,
        )

    def total_especie(self) -> float:
        return round(
            sum(t.valor_brl for t in self.especie if t.status != TransactionStatus.REJEITADO),
            2,
        )

    def tem_perguntas_abertas(self) -> bool:
        return any(q.resposta is None for q in self.perguntas_pendentes)

    def pode_exportar(self) -> bool:
        return (
            not self.tem_perguntas_abertas()
            and self.status not in (TransactionStatus.EXPORTADO, TransactionStatus.REJEITADO)
        )
