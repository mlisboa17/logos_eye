# models/audit.py
"""
Log de Auditoria imutável.
Todo evento relevante (OCR, confirmação, correção, exportação) é registrado aqui.
"""
from __future__ import annotations
import uuid
from datetime import datetime
from enum import Enum
from typing import Optional, Any
from pydantic import BaseModel, Field


class AuditAction(str, Enum):
    # Imagem
    IMAGEM_RECEBIDA = "IMAGEM_RECEBIDA"
    OCR_EXECUTADO = "OCR_EXECUTADO"
    LLM_EXECUTADO = "LLM_EXECUTADO"

    # Classificação
    CLASSIFICACAO_AUTO = "CLASSIFICACAO_AUTO"
    CLASSIFICACAO_CORRIGIDA = "CLASSIFICACAO_CORRIGIDA"

    # Interação humana
    PERGUNTA_ENVIADA = "PERGUNTA_ENVIADA"
    PERGUNTA_RESPONDIDA = "PERGUNTA_RESPONDIDA"
    CONFIRMACAO_RECEBIDA = "CONFIRMACAO_RECEBIDA"
    REJEICAO_RECEBIDA = "REJEICAO_RECEBIDA"

    # Divergência
    DIVERGENCIA_DETECTADA = "DIVERGENCIA_DETECTADA"
    JUSTIFICATIVA_RECEBIDA = "JUSTIFICATIVA_RECEBIDA"

    # ERP
    JSON_GERADO = "JSON_GERADO"
    EXPORTADO_ERP = "EXPORTADO_ERP"
    EXPORTACAO_FALHOU = "EXPORTACAO_FALHOU"

    # Aprendizado
    PATCH_SALVO = "PATCH_SALVO"
    DECISAO_APRENDIDA = "DECISAO_APRENDIDA"


class AuditLog(BaseModel):
    """
    Entrada imutável no log de auditoria.
    Nunca deletar — base para rastreabilidade e compliance.
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: Optional[str] = None
    transaction_id: Optional[str] = None
    frentista_telegram_id: Optional[int] = None

    acao: AuditAction
    descricao: str = Field(..., description="Descrição legível do evento.")

    # Dados antes e depois (para correções)
    valor_anterior: Optional[Any] = None
    valor_novo: Optional[Any] = None

    # Metadados técnicos
    metadata: dict[str, Any] = Field(default_factory=dict)
    executado_por: str = Field(
        default="sistema",
        description="'sistema' ou telegram_id do usuário.",
    )

    timestamp: datetime = Field(default_factory=datetime.utcnow)

    class Config:
        frozen = True  # Log é imutável

    @classmethod
    def create(
        cls,
        acao: AuditAction,
        descricao: str,
        session_id: Optional[str] = None,
        transaction_id: Optional[str] = None,
        frentista_telegram_id: Optional[int] = None,
        valor_anterior: Optional[Any] = None,
        valor_novo: Optional[Any] = None,
        metadata: Optional[dict] = None,
        executado_por: str = "sistema",
    ) -> "AuditLog":
        return cls(
            session_id=session_id,
            transaction_id=transaction_id,
            frentista_telegram_id=frentista_telegram_id,
            acao=acao,
            descricao=descricao,
            valor_anterior=valor_anterior,
            valor_novo=valor_novo,
            metadata=metadata or {},
            executado_por=executado_por,
        )
