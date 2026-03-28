# models/learning.py
"""
Modelos para o sistema de aprendizado contínuo.
Armazena patches de caligrafia e memória de decisões por frentista.
"""
from __future__ import annotations
import uuid
from datetime import datetime
from typing import Optional, Any
from pydantic import BaseModel, Field


class HandwritingPatch(BaseModel):
    """
    Fragmento de caligrafia extraído de um campo específico.
    Usado para treinar/calibrar o OCR por frentista.
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    frentista_telegram_id: int
    campo: str = Field(..., description="Campo que originou o patch: valor, nome, hora, etc.")

    # Texto correto (confirmado pelo frentista ou corrigido)
    texto_correto: str
    texto_ocr_original: Optional[str] = Field(
        default=None,
        description="O que o OCR leu antes da correção.",
    )

    # Path do recorte da imagem no Supabase Storage
    imagem_recorte_path: str
    imagem_sessao_path: str

    # Bounding box do campo na imagem original [x_min, y_min, x_max, y_max]
    bbox: Optional[list[int]] = None

    # Metadados de aprendizado
    confianca_ocr: float = Field(default=0.0)
    foi_correcao: bool = Field(
        default=False,
        description="True se o frentista corrigiu o valor do OCR.",
    )
    vezes_usado_no_treino: int = Field(default=0)

    criado_em: datetime = Field(default_factory=datetime.utcnow)

    def marcar_uso_treino(self) -> None:
        self.vezes_usado_no_treino += 1


class DecisionMemory(BaseModel):
    """
    Memória de decisão de classificação.
    Quando o sistema erra e o usuário corrige, guarda o padrão para
    não errar de novo.
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    frentista_telegram_id: Optional[int] = None  # None = regra global

    # O que foi detectado vs. o que deveria ser
    texto_detectado: str = Field(..., description="Texto bruto que gerou a decisão errada.")
    codigo_sugerido: str = Field(..., description="Código que o sistema sugeriu.")
    codigo_correto: str = Field(..., description="Código correto conforme correção do usuário.")
    campo: str = Field(..., description="Campo: nome_beneficiario, bandeira, tipo_servico, etc.")

    # Contexto adicional para matching futuro
    contexto: dict[str, Any] = Field(default_factory=dict)
    confianca_match: float = Field(
        default=1.0,
        description="Confiança ao aplicar esta regra em decisões futuras.",
    )
    vezes_aplicada: int = Field(default=0)
    criado_em: datetime = Field(default_factory=datetime.utcnow)
    ultima_aplicacao: Optional[datetime] = None

    def aplicar(self) -> None:
        self.vezes_aplicada += 1
        self.ultima_aplicacao = datetime.utcnow()


class FrentistaProfile(BaseModel):
    """
    Perfil acumulado de um frentista com estatísticas de uso e aprendizado.
    """
    telegram_id: int
    nome: Optional[str] = None
    turno_preferencial: Optional[str] = None

    # Estatísticas
    total_fechamentos: int = 0
    total_correcoes: int = 0
    total_perguntas_respondidas: int = 0
    taxa_acerto_ocr: float = Field(
        default=0.0,
        description="Percentual de campos extraídos sem necessidade de correção.",
    )

    # Patches e memórias vinculadas
    patches_ids: list[str] = Field(default_factory=list)
    decisions_ids: list[str] = Field(default_factory=list)

    criado_em: datetime = Field(default_factory=datetime.utcnow)
    atualizado_em: datetime = Field(default_factory=datetime.utcnow)

    def atualizar_taxa_acerto(self) -> None:
        if self.total_fechamentos == 0:
            return
        acertos = self.total_fechamentos - self.total_correcoes
        self.taxa_acerto_ocr = round(acertos / self.total_fechamentos, 4)
        self.atualizado_em = datetime.utcnow()
