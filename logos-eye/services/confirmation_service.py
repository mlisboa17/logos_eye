# services/confirmation_service.py
"""
ConfirmationService — Sistema de confirmação obrigatória e aprendizado progressivo.

Responsabilidades:
  - Determinar quando perguntar vs. processar automaticamente
  - Criar confirmações pendentes para o usuário master  
  - Registrar feedback para aprendizado
  - Atualizar regras de confirmação baseado na performance
  - Fornecer estatísticas de aprendizado
"""
from __future__ import annotations
import json
from datetime import datetime, timedelta
from typing import Optional, Dict, List, Any, Tuple
from collections import defaultdict

from core.config import settings
from core.database import get_db
from core.logging import get_logger
from models.confirmation import (
    ConfirmationRule, PendingConfirmation, ConfirmationInteraction,
    ConfirmationLevel, FieldType, MasterConfirmationStats
)
from models.audit import AuditLog, AuditAction

logger = get_logger(__name__)


class ConfirmationService:
    
    TABLE_RULES = "confirmation_rules"
    TABLE_PENDING = "pending_confirmations"
    TABLE_INTERACTIONS = "confirmation_interactions"
    TABLE_STATS = "master_confirmation_stats"
    
    def __init__(self):
        self.master_id = settings.MASTER_TELEGRAM_ID
        logger.info("ConfirmationService inicializado.")
    
    # ── Verificação de Necessidade de Confirmação ─────────────────────────────
    
    async def should_ask_confirmation(
        self,
        frentista_id: int,
        field_type: FieldType,
        confidence: float,
        extracted_value: str
    ) -> bool:
        """
        Determina se deve perguntar para confirmar um campo específico.
        
        Returns:
            True se deve perguntar, False se pode processar automaticamente
        """
        rule = await self._get_or_create_rule(frentista_id, field_type)
        
        if rule.confirmation_level == ConfirmationLevel.ALWAYS_ASK:
            logger.debug(f"[Confirmation] ALWAYS_ASK: frentista={frentista_id}, field={field_type}")
            return True
        
        if rule.confirmation_level == ConfirmationLevel.AUTO_PROCESS:
            if confidence >= rule.confidence_threshold:
                logger.debug(f"[Confirmation] AUTO_PROCESS: confiança {confidence} >= {rule.confidence_threshold}")
                return False
            else:
                logger.debug(f"[Confirmation] AUTO_PROCESS mas confiança baixa: {confidence}")
                return True
        
        # SELECTIVE_ASK - verifica padrões históricos
        if rule.confirmation_level == ConfirmationLevel.SELECTIVE_ASK:
            # Verifica se é um padrão conhecido
            similar_cases = await self._find_similar_cases(frentista_id, field_type, extracted_value)
            if similar_cases and confidence >= rule.confidence_threshold:
                return False
            return True
        
        return True  # Default: sempre perguntar
    
    # ── Criação de Confirmações Pendentes ─────────────────────────────────────
    
    async def create_pending_confirmation(
        self,
        session_id: str,
        frentista_id: int,
        frentista_name: str,
        extracted_data: Dict[str, Any],
        confidence_scores: Dict[str, float]
    ) -> PendingConfirmation:
        """
        Cria uma nova confirmação pendente para o usuário master.
        """
        confirmation = PendingConfirmation(
            session_id=session_id,
            frentista_id=frentista_id,
            frentista_name=frentista_name,
            extracted_data=extracted_data,
            confidence_scores=confidence_scores
        )
        
        # Salva no banco
        result = get_db().table(self.TABLE_PENDING).insert(
            confirmation.model_dump()
        ).execute()
        
        logger.info(f"[Confirmation] Confirmação pendente criada: {confirmation.id}")
        return confirmation
    
    async def get_pending_confirmation(self, confirmation_id: str) -> Optional[PendingConfirmation]:
        """Recupera uma confirmação pendente pelo ID"""
        result = get_db().table(self.TABLE_PENDING).select("*").eq(
            "id", confirmation_id
        ).execute()
        
        if result.data:
            return PendingConfirmation(**result.data[0])
        return None
    
    # ── Formatação para Telegram ─────────────────────────────────────────────
    
    def format_confirmation_message(self, confirmation: PendingConfirmation) -> str:
        """
        Formata a mensagem de confirmação para o Telegram.
        """
        lines = [
            f"🔍 *Confirmação Necessária*",
            f"👤 Frentista: {confirmation.frentista_name}",
            f"🆔 Sessão: `{confirmation.session_id}`",
            "",
            "📋 *Dados Extraídos:*"
        ]
        
        # Agrupa dados por tipo de campo
        field_groups = self._group_extracted_data(confirmation.extracted_data, confirmation.confidence_scores)
        
        for group_name, fields in field_groups.items():
            lines.append(f"\n*{group_name}:*")
            for field_name, value, confidence in fields:
                confidence_icon = self._get_confidence_icon(confidence)
                lines.append(f"• {field_name}: `{value}` {confidence_icon}")
        
        lines.extend([
            "",
            "✅ *Confirmar* - Dados estão corretos",
            "❌ *Rejeitar* - Dados estão incorretos", 
            "✏️ *Corrigir* - Corrigir campos específicos"
        ])
        
        return "\n".join(lines)
    
    def _group_extracted_data(self, data: Dict[str, Any], confidences: Dict[str, float]) -> Dict[str, List[Tuple[str, Any, float]]]:
        """Agrupa dados extraídos por categoria para melhor visualização"""
        groups = defaultdict(list)
        
        field_mapping = {
            # Cartões
            "bandeira": ("💳 Cartões", "Bandeira"),
            "modalidade": ("💳 Cartões", "Modalidade"),
            "valor_brl": ("💳 Cartões", "Valor"),
            "autorizacao": ("💳 Cartões", "Autorização"),
            "horario": ("💳 Cartões", "Horário"),
            
            # Funcionários
            "nome_funcionario": ("👥 Funcionários", "Nome"),
            "caligrafia": ("👥 Funcionários", "Caligrafia"),
            
            # Despesas
            "tipo_despesa": ("💸 Despesas", "Tipo"),
            "valor_despesa": ("💸 Despesas", "Valor"),
            "descricao_despesa": ("💸 Despesas", "Descrição"),
        }
        
        for field, value in data.items():
            confidence = confidences.get(field, 0.0)
            group_name, display_name = field_mapping.get(field, ("📄 Outros", field))
            groups[group_name].append((display_name, value, confidence))
        
        return dict(groups)
    
    def _get_confidence_icon(self, confidence: float) -> str:
        """Retorna ícone baseado na confiança"""
        if confidence >= 0.9:
            return "🟢"
        elif confidence >= 0.7:
            return "🟡"
        else:
            return "🔴"
    
    # ── Processamento de Feedback ─────────────────────────────────────────────
    
    async def process_confirmation(
        self,
        confirmation_id: str,
        action: str,  # "confirm", "reject", "correct"
        corrections: Optional[Dict[str, Any]] = None,
        confirmed_by: Optional[int] = None
    ) -> bool:
        """
        Processa uma resposta de confirmação do usuário master.
        
        Args:
            confirmation_id: ID da confirmação
            action: "confirm", "reject", ou "correct"
            corrections: Dicionário com correções (se action="correct")
            confirmed_by: ID do usuário que confirmou
            
        Returns:
            True se processado com sucesso
        """
        confirmation = await self.get_pending_confirmation(confirmation_id)
        if not confirmation:
            logger.error(f"[Confirmation] Confirmação não encontrada: {confirmation_id}")
            return False
        
        # Atualiza status da confirmação
        confirmation.is_confirmed = True
        confirmation.confirmed_at = datetime.utcnow()
        confirmation.confirmed_by = confirmed_by or self.master_id
        
        if corrections:
            for field, value in corrections.items():
                confirmation.apply_correction(field, value)
        
        # Registra interações para aprendizado
        interactions = []
        for field, original_value in confirmation.extracted_data.items():
            field_type = self._map_field_to_type(field)
            confidence = confirmation.confidence_scores.get(field, 0.0)
            
            was_correct = action == "confirm" or field not in (corrections or {})
            corrected_value = corrections.get(field) if corrections else None
            
            interaction = ConfirmationInteraction(
                confirmation_id=confirmation_id,
                frentista_id=confirmation.frentista_id,
                field_type=field_type,
                predicted_value=str(original_value),
                confidence_score=confidence,
                was_correct=was_correct,
                corrected_value=str(corrected_value) if corrected_value else None,
                correction_type=action
            )
            interactions.append(interaction)
        
        # Salva interações no banco
        for interaction in interactions:
            get_db().table(self.TABLE_INTERACTIONS).insert(
                interaction.model_dump()
            ).execute()
        
        # Atualiza confirmação no banco
        get_db().table(self.TABLE_PENDING).update(
            confirmation.model_dump()
        ).eq("id", confirmation_id).execute()
        
        # Atualiza regras de confirmação baseado no feedback
        await self._update_confirmation_rules(interactions)
        
        # Atualiza estatísticas master
        await self._update_master_stats(confirmation, interactions)
        
        logger.info(f"[Confirmation] Processado: {confirmation_id}, action={action}")
        return True
    
    # ── Aprendizado e Estatísticas ─────────────────────────────────────────────
    
    async def _update_confirmation_rules(self, interactions: List[ConfirmationInteraction]):
        """Atualiza regras de confirmação baseado no feedback"""
        for interaction in interactions:
            rule = await self._get_or_create_rule(interaction.frentista_id, interaction.field_type)
            rule.update_accuracy(interaction.was_correct)
            
            # Salva regra atualizada
            get_db().table(self.TABLE_RULES).upsert(
                rule.model_dump()
            ).execute()
    
    async def _get_or_create_rule(self, frentista_id: int, field_type: FieldType) -> ConfirmationRule:
        """Obtém ou cria uma regra de confirmação"""
        result = get_db().table(self.TABLE_RULES).select("*").eq(
            "frentista_id", frentista_id
        ).eq("field_type", field_type.value).execute()
        
        if result.data:
            return ConfirmationRule(**result.data[0])
        
        # Cria nova regra
        rule = ConfirmationRule(frentista_id=frentista_id, field_type=field_type)
        get_db().table(self.TABLE_RULES).insert(rule.model_dump()).execute()
        return rule
    
    async def _find_similar_cases(self, frentista_id: int, field_type: FieldType, value: str) -> List[ConfirmationInteraction]:
        """Encontra casos similares para decisão automática"""
        # Busca interações similares dos últimos 30 dias
        since_date = datetime.utcnow() - timedelta(days=30)
        
        result = get_db().table(self.TABLE_INTERACTIONS).select("*").eq(
            "frentista_id", frentista_id
        ).eq("field_type", field_type.value).eq(
            "predicted_value", value
        ).eq("was_correct", True).gte(
            "created_at", since_date.isoformat()
        ).execute()
        
        return [ConfirmationInteraction(**row) for row in result.data]
    
    async def _update_master_stats(self, confirmation: PendingConfirmation, interactions: List[ConfirmationInteraction]):
        """Atualiza estatísticas do master"""
        # Recupera ou cria estatísticas
        result = get_db().table(self.TABLE_STATS).select("*").limit(1).execute()
        
        if result.data:
            stats = MasterConfirmationStats(**result.data[0])
        else:
            stats = MasterConfirmationStats()
        
        stats.update_stats(confirmation, interactions)
        
        # Salva estatísticas atualizadas
        get_db().table(self.TABLE_STATS).upsert(stats.model_dump()).execute()
    
    def _map_field_to_type(self, field_name: str) -> FieldType:
        """Mapeia nome do campo para FieldType"""
        mapping = {
            "bandeira": FieldType.BANDEIRAS_CARTAO,
            "valor_brl": FieldType.VALORES,
            "horario": FieldType.HORARIOS,
            "nome_funcionario": FieldType.NOMES_FUNCIONARIOS,
            "caligrafia": FieldType.CALIGRAFIA,
            "autorizacao": FieldType.AUTORIZACOES,
            "tipo_despesa": FieldType.DESPESAS,
            "valor_despesa": FieldType.DESPESAS,
        }
        return mapping.get(field_name, FieldType.CALIGRAFIA)  # Default
    
    # ── Relatórios e Status ─────────────────────────────────────────────────────
    
    async def get_learning_progress(self, frentista_id: Optional[int] = None) -> Dict[str, Any]:
        """Retorna progresso do aprendizado"""
        query = get_db().table(self.TABLE_RULES).select("*")
        if frentista_id:
            query = query.eq("frentista_id", frentista_id)
        
        result = query.execute()
        rules = [ConfirmationRule(**row) for row in result.data]
        
        # Calcula estatísticas gerais
        total_rules = len(rules)
        auto_process_rules = len([r for r in rules if r.confirmation_level == ConfirmationLevel.AUTO_PROCESS])
        selective_rules = len([r for r in rules if r.confirmation_level == ConfirmationLevel.SELECTIVE_ASK])
        
        progress = {
            "total_rules": total_rules,
            "auto_process_percentage": (auto_process_rules / total_rules * 100) if total_rules > 0 else 0,
            "selective_percentage": (selective_rules / total_rules * 100) if total_rules > 0 else 0,
            "rules_by_field": {},
            "rules_by_frentista": {}
        }
        
        # Agrupa por campo e frentista
        for rule in rules:
            field_name = rule.field_type.value
            if field_name not in progress["rules_by_field"]:
                progress["rules_by_field"][field_name] = []
            progress["rules_by_field"][field_name].append({
                "frentista_id": rule.frentista_id,
                "level": rule.confirmation_level.value,
                "accuracy": rule.accuracy_rate,
                "predictions": rule.total_predictions
            })
            
            if rule.frentista_id not in progress["rules_by_frentista"]:
                progress["rules_by_frentista"][rule.frentista_id] = []
            progress["rules_by_frentista"][rule.frentista_id].append({
                "field_type": field_name,
                "level": rule.confirmation_level.value,
                "accuracy": rule.accuracy_rate
            })
        
        return progress
    
    async def get_pending_confirmations(self) -> List[PendingConfirmation]:
        """Retorna todas as confirmações pendentes"""
        result = get_db().table(self.TABLE_PENDING).select("*").eq(
            "is_confirmed", False
        ).execute()
        
        return [PendingConfirmation(**row) for row in result.data]