# models/user.py
"""
Modelos de usuário e empresa para o sistema multi-tenant.

Hierarquia:
  Company (empresa/posto)
    └── User (frentista/operador)
          └── UserAction (log de cada ação do usuário)

O campo company_id é a chave de isolamento multi-tenant.
Toda query de dados DEVE filtrar por company_id.
"""
from __future__ import annotations
import uuid
from datetime import datetime
from enum import Enum
from typing import Optional, Any
from pydantic import BaseModel, Field


# ─── Enumerações ─────────────────────────────────────────────────────────────

class UserStatus(str, Enum):
    ATIVO = "ATIVO"
    INATIVO = "INATIVO"
    BLOQUEADO = "BLOQUEADO"
    PENDENTE_APROVACAO = "PENDENTE_APROVACAO"


class UserRole(str, Enum):
    FRENTISTA = "FRENTISTA"       # envia fechamentos
    SUPERVISOR = "SUPERVISOR"      # valida e corrige
    GERENTE = "GERENTE"            # aprova e exporta
    MASTER = "MASTER"              # acesso total (Moisés, presidência)
    SISTEMA = "SISTEMA"            # usuário técnico interno


class ActionType(str, Enum):
    # Imagem
    FOTO_ENVIADA = "FOTO_ENVIADA"

    # OCR / Classificação
    LEITURA_OCR = "LEITURA_OCR"
    CLASSIFICACAO_AUTO = "CLASSIFICACAO_AUTO"

    # Interação humana
    CONFIRMACAO = "CONFIRMACAO"      # usuário confirmou leitura do OCR
    CORRECAO = "CORRECAO"           # usuário corrigiu campo
    REJEICAO = "REJEICAO"           # usuário rejeitou lançamento

    # Pergunta / Resposta
    PERGUNTA_RECEBIDA = "PERGUNTA_RECEBIDA"
    RESPOSTA_DADA = "RESPOSTA_DADA"

    # Exportação
    EXPORTACAO = "EXPORTACAO"
    EXPORTACAO_FALHOU = "EXPORTACAO_FALHOU"

    # Auth
    LOGIN = "LOGIN"
    ACESSO_NEGADO = "ACESSO_NEGADO"


# ─── Company (Multi-tenant) ───────────────────────────────────────────────────

class Company(BaseModel):
    """
    Empresa/posto. Toda a lógica de negócio é isolada por company_id.
    O Posto Real = company_id fixo, mas o sistema suporta N empresas.
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    nome: str
    cnpj: Optional[str] = None
    slug: str = Field(..., description="Identificador curto único. Ex: posto-real")

    # Configurações de negócio por empresa
    threshold_divergencia_brl: float = Field(
        default=10.0,
        description="Valor máximo de diferença antes de AlertaCritico.",
    )
    gateway_padrao: str = Field(
        default="PAGBANK",
        description="Gateway de cartões padrão da empresa.",
    )

    # Plano de Contas customizado (sobrepõe o padrão se preenchido)
    plano_contas_custom: dict[str, str] = Field(
        default_factory=dict,
        description="Mapeamento adicional nome→código específico da empresa.",
    )

    ativo: bool = True
    criado_em: datetime = Field(default_factory=datetime.utcnow)

    class Config:
        frozen = False


# ─── User ─────────────────────────────────────────────────────────────────────

class User(BaseModel):
    """
    Usuário do sistema. Autenticado via telegram_id.
    Pertence a exatamente uma Company (company_id).
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    company_id: str = Field(..., description="FK → Company.id (isolamento multi-tenant)")

    # Identificação
    telegram_id: int = Field(..., description="ID único do Telegram — chave de auth")
    telegram_username: Optional[str] = None
    nome_completo: Optional[str] = None
    turno_preferencial: Optional[str] = None  # MANHA | TARDE | NOITE

    # Controle de acesso
    role: UserRole = UserRole.FRENTISTA
    status: UserStatus = UserStatus.ATIVO

    # Métricas de aprendizado (atualizadas pelo UncertaintyService)
    total_confirmacoes: int = Field(default=0)
    total_correcoes: int = Field(default=0)
    total_fechamentos: int = Field(default=0)
    threshold_atual: float = Field(
        default=0.90,
        description="Threshold de confiança atual. Começa em 0.90 (alfa).",
    )
    taxa_acerto: float = Field(default=0.0)

    criado_em: datetime = Field(default_factory=datetime.utcnow)
    ultimo_acesso: Optional[datetime] = None

    @property
    def ativo(self) -> bool:
        return self.status == UserStatus.ATIVO

    def pode_processar(self) -> bool:
        """Verifica se o usuário pode enviar imagens para processamento."""
        return self.status == UserStatus.ATIVO

    def atualizar_taxa_acerto(self) -> None:
        total = self.total_confirmacoes + self.total_correcoes
        if total == 0:
            self.taxa_acerto = 0.0
            return
        self.taxa_acerto = round(self.total_confirmacoes / total, 4)


# ─── UserAction ───────────────────────────────────────────────────────────────

class UserAction(BaseModel):
    """
    Log imutável de cada ação relevante de um usuário.
    Base para auditoria, métricas e aprendizado de caligrafia.
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    company_id: str
    user_id: str
    telegram_id: int
    session_id: Optional[str] = None
    transaction_id: Optional[str] = None

    tipo: ActionType
    descricao: str

    # Dados da ação
    campo_afetado: Optional[str] = None          # valor, bandeira, nome, etc.
    valor_lido_ocr: Optional[str] = None          # o que o OCR leu
    valor_confirmado: Optional[str] = None         # o que o usuário confirmou/corrigiu
    confianca_ocr: Optional[float] = None

    # Para ações de CORRECAO: o que estava errado
    codigo_conta_sugerido: Optional[str] = None
    codigo_conta_correto: Optional[str] = None

    metadata: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=datetime.utcnow)

    class Config:
        frozen = True  # imutável — log não se altera

    @classmethod
    def confirmacao(
        cls,
        user: "User",
        session_id: str,
        campo: str,
        valor_ocr: str,
        confianca: float,
    ) -> "UserAction":
        return cls(
            company_id=user.company_id,
            user_id=user.id,
            telegram_id=user.telegram_id,
            session_id=session_id,
            tipo=ActionType.CONFIRMACAO,
            descricao=f"Confirmou leitura do campo '{campo}': '{valor_ocr}'",
            campo_afetado=campo,
            valor_lido_ocr=valor_ocr,
            valor_confirmado=valor_ocr,
            confianca_ocr=confianca,
        )

    @classmethod
    def correcao(
        cls,
        user: "User",
        session_id: str,
        campo: str,
        valor_ocr: str,
        valor_correto: str,
        codigo_sugerido: Optional[str] = None,
        codigo_correto: Optional[str] = None,
    ) -> "UserAction":
        return cls(
            company_id=user.company_id,
            user_id=user.id,
            telegram_id=user.telegram_id,
            session_id=session_id,
            tipo=ActionType.CORRECAO,
            descricao=f"Corrigiu '{campo}': '{valor_ocr}' → '{valor_correto}'",
            campo_afetado=campo,
            valor_lido_ocr=valor_ocr,
            valor_confirmado=valor_correto,
            codigo_conta_sugerido=codigo_sugerido,
            codigo_conta_correto=codigo_correto,
        )
