# services/fast_learning.py
"""
🚀 FAST LEARNING SERVICE - Aprendizado Ultra-Rápido
Sistema que aprende com apenas 3-5 exemplos em vez de centenas

Estratégia:
1. Pattern Matching Inteligente
2. Template Recognition  
3. Confidence Boosting
4. Smart Caching
"""
from __future__ import annotations
import json
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta

from core.database import get_db
from core.logging import get_logger
from models.transactions import POSCardTransaction

logger = get_logger(__name__)

@dataclass
class FastPattern:
    """Padrão rápido de aprendizado"""
    field_type: str          # bandeira, valor, horario, etc
    pattern_text: str        # texto original
    normalized_text: str     # texto normalizado
    confidence_boost: float  # quanto aumentar a confiança
    usage_count: int         # quantas vezes foi usado
    last_used: datetime      # última vez usado
    
class FastLearningService:
    """Sistema de aprendizado ultra-rápido baseado em few-shot learning"""
    
    # Configurações agressivas para aprendizado rápido
    MIN_PATTERN_MATCHES = 2      # Apenas 2 confirmações = padrão
    CONFIDENCE_BOOST = 0.25      # +25% de confiança por padrão
    MAX_CACHE_SIZE = 1000        # Cache em memória
    PATTERN_DECAY_DAYS = 30      # Padrões expiram em 30 dias
    
    def __init__(self):
        self.pattern_cache: Dict[str, FastPattern] = {}
        logger.info("🚀 FastLearningService inicializado - Aprendizado ultra-rápido ativo")
    
    async def learn_from_confirmation(
        self, 
        field_type: str,
        original_text: str, 
        confirmed_text: str,
        user_id: int
    ) -> bool:
        """
        Aprende com uma confirmação e imediatamente melhora futuros reconhecimentos
        
        Args:
            field_type: tipo do campo (bandeira, valor, etc)
            original_text: texto que foi lido pelo OCR
            confirmed_text: texto confirmado pelo usuário
            user_id: ID do usuário que confirmou
            
        Returns:
            True se criou/atualizou um padrão
        """
        try:
            # Normalizar textos
            norm_original = self._normalize_text(original_text)
            norm_confirmed = self._normalize_text(confirmed_text)
            
            # Chave do padrão
            pattern_key = f"{field_type}:{norm_original}"
            
            # Atualizar ou criar padrão
            if pattern_key in self.pattern_cache:
                pattern = self.pattern_cache[pattern_key]
                pattern.usage_count += 1
                pattern.last_used = datetime.now()
                
                # Boost de confiança proporcional ao uso
                pattern.confidence_boost = min(
                    0.45,  # Máximo 45% de boost
                    self.CONFIDENCE_BOOST * pattern.usage_count
                )
                
                logger.info(
                    f"🔥 Padrão atualizado {field_type}='{original_text}' "
                    f"(uso #{pattern.usage_count}, boost: +{pattern.confidence_boost:.0%})"
                )
            else:
                # Criar novo padrão
                pattern = FastPattern(
                    field_type=field_type,
                    pattern_text=original_text,
                    normalized_text=norm_confirmed,
                    confidence_boost=self.CONFIDENCE_BOOST,
                    usage_count=1,
                    last_used=datetime.now()
                )
                
                self.pattern_cache[pattern_key] = pattern
                
                logger.info(
                    f"✨ Novo padrão criado {field_type}='{original_text}' → '{confirmed_text}'"
                )
            
            # Salvar no banco
            await self._save_pattern_to_db(pattern, user_id)
            
            return True
            
        except Exception as e:
            logger.error(f"❌ Erro no aprendizado rápido: {e}")
            return False
    
    async def boost_confidence(
        self,
        field_type: str,
        text: str,
        base_confidence: float
    ) -> float:
        """
        Aumenta a confiança baseado em padrões aprendidos
        
        Args:
            field_type: tipo do campo
            text: texto a verificar  
            base_confidence: confiança base do OCR
            
        Returns:
            Confiança aumentada
        """
        try:
            norm_text = self._normalize_text(text)
            pattern_key = f"{field_type}:{norm_text}"
            
            if pattern_key in self.pattern_cache:
                pattern = self.pattern_cache[pattern_key]
                
                # Verificar se padrão não expirou
                if (datetime.now() - pattern.last_used).days <= self.PATTERN_DECAY_DAYS:
                    boosted = base_confidence + pattern.confidence_boost
                    
                    logger.debug(
                        f"🚀 Boost aplicado {field_type}='{text}': "
                        f"{base_confidence:.2f} → {boosted:.2f} "
                        f"(+{pattern.confidence_boost:.0%})"
                    )
                    
                    return min(0.95, boosted)  # Máximo 95%
                    
            return base_confidence
            
        except Exception as e:
            logger.error(f"❌ Erro no boost de confiança: {e}")
            return base_confidence
    
    async def load_patterns_from_db(self) -> int:
        """Carrega padrões salvos do banco para o cache"""
        try:
            db = get_db()
            
            # Buscar padrões dos últimos 30 dias
            since_date = datetime.now() - timedelta(days=self.PATTERN_DECAY_DAYS)
            
            result = db.table("fast_learning_patterns").select("*").gte(
                "last_used", since_date.isoformat()
            ).execute()
            
            count = 0
            for row in result.data:
                pattern_key = f"{row['field_type']}:{row['normalized_text']}"
                
                self.pattern_cache[pattern_key] = FastPattern(
                    field_type=row['field_type'],
                    pattern_text=row['pattern_text'],
                    normalized_text=row['normalized_text'],
                    confidence_boost=row['confidence_boost'],
                    usage_count=row['usage_count'],
                    last_used=datetime.fromisoformat(row['last_used'])
                )
                count += 1
            
            logger.info(f"📚 {count} padrões carregados para aprendizado rápido")
            return count
            
        except Exception as e:
            logger.error(f"❌ Erro carregando padrões: {e}")
            return 0
    
    async def get_learning_stats(self) -> Dict:
        """Retorna estatísticas do aprendizado rápido"""
        try:
            active_patterns = len([
                p for p in self.pattern_cache.values()
                if (datetime.now() - p.last_used).days <= self.PATTERN_DECAY_DAYS
            ])
            
            avg_boost = sum(p.confidence_boost for p in self.pattern_cache.values()) / max(1, len(self.pattern_cache))
            
            return {
                "active_patterns": active_patterns,
                "total_patterns": len(self.pattern_cache),
                "average_confidence_boost": avg_boost,
                "learning_mode": "ultra_fast",
                "min_examples_needed": self.MIN_PATTERN_MATCHES
            }
            
        except Exception as e:
            logger.error(f"❌ Erro nas estatísticas: {e}")
            return {}
    
    def _normalize_text(self, text: str) -> str:
        """Normaliza texto para comparação"""
        if not text:
            return ""
        
        # Remover espaços extras, converter para minúsculas
        normalized = text.strip().lower()
        
        # Normalizar valores monetários
        if "r$" in normalized or "," in normalized:
            normalized = normalized.replace("r$", "").replace(" ", "").strip()
        
        # Normalizar bandeiras
        if any(brand in normalized for brand in ["visa", "master", "elo", "american"]):
            normalized = normalized.replace("card", "").replace("crédito", "credito").strip()
        
        return normalized
    
    async def _save_pattern_to_db(self, pattern: FastPattern, user_id: int):
        """Salva padrão no banco de dados"""
        try:
            db = get_db()
            
            pattern_data = {
                "field_type": pattern.field_type,
                "pattern_text": pattern.pattern_text,
                "normalized_text": pattern.normalized_text,
                "confidence_boost": pattern.confidence_boost,
                "usage_count": pattern.usage_count,
                "last_used": pattern.last_used.isoformat(),
                "created_by_user_id": user_id,
                "updated_at": datetime.now().isoformat()
            }
            
            # Upsert (insert or update)
            db.table("fast_learning_patterns").upsert(
                pattern_data,
                on_conflict="field_type,normalized_text"
            ).execute()
            
        except Exception as e:
            logger.error(f"❌ Erro salvando padrão: {e}")

# Instância global para cache
_fast_learning_service = None

def get_fast_learning_service() -> FastLearningService:
    """Singleton para o serviço de aprendizado rápido"""
    global _fast_learning_service
    if _fast_learning_service is None:
        _fast_learning_service = FastLearningService()
    return _fast_learning_service