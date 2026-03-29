# models/confirmation.py
"""
Modelos para o sistema de confirmação obrigatória e aprendizado progressivo.
Controla quando o sistema deve perguntar vs. quando pode processar automaticamente.
"""
from __future__ import annotations
import uuid
from datetime import datetime
from typing import Optional, Any, List
from enum import Enum
from pydantic import BaseModel, Field


class ConfirmationLevel(Enum):
    """Nível de necessidade de confirmação"""
    ALWAYS_ASK = "always_ask"        # Sempre perguntar (usuários novos)
    SELECTIVE_ASK = "selective_ask"   # Perguntar em casos específicos  
    AUTO_PROCESS = "auto_process"     # Processar automaticamente (alta confiança)


class FieldType(Enum):
    """Tipos de campos que podem precisar de confirmação"""
    CALIGRAFIA = "caligrafia"           # Texto manuscrito dos funcionários
    DESPESAS = "despesas"               # Anotações de gastos
    BANDEIRAS_CARTAO = "bandeiras_cartao"  # Bandeiras dos cartões
    VALORES = "valores"                 # Valores monetários
    HORARIOS = "horarios"               # Horários das transações
    NOMES_FUNCIONARIOS = "nomes_funcionarios"  # Nomes dos funcionários
    AUTORIZACOES = "autorizacoes"       # Códigos de autorização


class ConfirmationRule(BaseModel):
    """
    Regra de confirmação para um campo específico.
    Define quando o sistema deve perguntar ou processar automaticamente.
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    frentista_id: int
    field_type: FieldType
    
    # Configuração da regra
    confirmation_level: ConfirmationLevel = ConfirmationLevel.ALWAYS_ASK
    confidence_threshold: float = Field(default=0.8, description="Confiança mínima para auto-processamento")
    
    # Estatísticas de aprendizado
    total_predictions: int = 0
    correct_predictions: int = 0
    accuracy_rate: float = 0.0
    
    # Controle temporal
    created_at: datetime = Field(default_factory=datetime.utcnow)
    last_updated: datetime = Field(default_factory=datetime.utcnow)
    
    def update_accuracy(self, was_correct: bool):
        """Atualiza a taxa de acerto e ajusta o nível de confirmação"""
        self.total_predictions += 1
        if was_correct:
            self.correct_predictions += 1
        
        self.accuracy_rate = self.correct_predictions / self.total_predictions
        self.last_updated = datetime.utcnow()
        
        # Ajusta o nível baseado na performance
        if self.total_predictions >= 10:  # Mínimo de 10 predições
            if self.accuracy_rate >= 0.9:
                self.confirmation_level = ConfirmationLevel.AUTO_PROCESS
                self.confidence_threshold = 0.7
            elif self.accuracy_rate >= 0.75:
                self.confirmation_level = ConfirmationLevel.SELECTIVE_ASK
                self.confidence_threshold = 0.8
            else:
                self.confirmation_level = ConfirmationLevel.ALWAYS_ASK
                self.confidence_threshold = 0.9


class PendingConfirmation(BaseModel):
    """
    Confirmação pendente que será apresentada ao usuário master.
    Contém todos os dados extraídos aguardando validação.
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str
    frentista_id: int
    frentista_name: str
    
    # Dados extraídos
    extracted_data: dict[str, Any] = Field(default_factory=dict)
    confidence_scores: dict[str, float] = Field(default_factory=dict)
    
    # Status da confirmação
    is_confirmed: bool = False
    confirmed_at: Optional[datetime] = None
    confirmed_by: Optional[int] = None  # ID do usuário master
    
    # Correções aplicadas
    corrections: dict[str, Any] = Field(default_factory=dict)
    
    # Metadados
    created_at: datetime = Field(default_factory=datetime.utcnow)
    telegram_message_id: Optional[int] = None
    
    def apply_correction(self, field: str, corrected_value: Any):
        """Aplica uma correção a um campo específico"""
        self.corrections[field] = corrected_value
    
    def get_final_value(self, field: str) -> Any:
        """Retorna o valor final (corrigido ou original)"""
        return self.corrections.get(field, self.extracted_data.get(field))


class ConfirmationInteraction(BaseModel):
    """
    Registro de uma interação de confirmação para aprendizado.
    Usado para treinar quando perguntar vs. processar automaticamente.
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    confirmation_id: str
    frentista_id: int
    field_type: FieldType
    
    # Dados da predição
    predicted_value: str
    confidence_score: float
    was_correct: bool
    
    # Dados da correção (se aplicável)
    corrected_value: Optional[str] = None
    correction_type: Optional[str] = None  # "manual_edit", "option_select", etc.
    
    # Tempo de resposta
    response_time_seconds: Optional[float] = None
    
    created_at: datetime = Field(default_factory=datetime.utcnow)


class MasterConfirmationStats(BaseModel):
    """
    Estatísticas consolidadas para o usuário master.
    Mostra o progresso do aprendizado do sistema.
    """
    total_confirmations: int = 0
    total_corrections: int = 0
    accuracy_by_field: dict[str, float] = Field(default_factory=dict)
    accuracy_by_frentista: dict[str, float] = Field(default_factory=dict)
    
    # Evolução temporal
    daily_stats: dict[str, dict] = Field(default_factory=dict)  # date -> stats
    
    last_updated: datetime = Field(default_factory=datetime.utcnow)
    
    def update_stats(self, confirmation: PendingConfirmation, interactions: List[ConfirmationInteraction]):
        """Atualiza as estatísticas com base em uma confirmação processada"""
        self.total_confirmations += 1
        
        # Conta correções
        corrections_made = len(confirmation.corrections)
        self.total_corrections += corrections_made
        
        # Atualiza estatísticas por campo
        for interaction in interactions:
            field_name = interaction.field_type.value
            if field_name not in self.accuracy_by_field:
                self.accuracy_by_field[field_name] = 0.0
            
            # Recalcula média móvel simples
            if interaction.was_correct:
                self.accuracy_by_field[field_name] = min(1.0, self.accuracy_by_field[field_name] + 0.1)
            else:
                self.accuracy_by_field[field_name] = max(0.0, self.accuracy_by_field[field_name] - 0.1)
        
        self.last_updated = datetime.utcnow()