# core/config.py
import json
from functools import lru_cache
from typing import Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # ── App ──────────────────────────────────────────────────────────────────
    APP_NAME: str = "Logos Eye"
    APP_VERSION: str = "0.1.0-alfa"
    APP_ENV: str = Field(default="development", env="APP_ENV")
    DEBUG: bool = Field(default=False, env="DEBUG")

    # ── Telegram ─────────────────────────────────────────────────────────────
    TELEGRAM_BOT_TOKEN: str = Field(..., env="TELEGRAM_BOT_TOKEN")
    TELEGRAM_ALLOWED_CHAT_IDS: list[int] = Field(
        default_factory=list, env="TELEGRAM_ALLOWED_CHAT_IDS"
    )
    TELEGRAM_WEBHOOK_URL: Optional[str] = Field(default=None, env="TELEGRAM_WEBHOOK_URL")
    TELEGRAM_WEBHOOK_SECRET: Optional[str] = Field(
        default=None, env="TELEGRAM_WEBHOOK_SECRET"
    )

    @field_validator("TELEGRAM_ALLOWED_CHAT_IDS", mode="before")
    @classmethod
    def _parse_telegram_allowed_chat_ids(cls, v):
        """Aceita lista, JSON list ("[1,2]"), CSV ("1,2") ou inteiro ("1")."""
        if v is None:
            return []

        if isinstance(v, list):
            return [int(x) for x in v]

        if isinstance(v, int):
            return [v]

        if isinstance(v, str):
            s = v.strip()
            if not s:
                return []

            # JSON list
            if s.startswith("["):
                try:
                    parsed = json.loads(s)
                    if isinstance(parsed, list):
                        return [int(x) for x in parsed]
                except Exception:
                    pass

            # CSV
            parts = [p.strip() for p in s.split(",") if p.strip()]
            return [int(p) for p in parts]

        return v

    # ── Supabase ──────────────────────────────────────────────────────────────
    SUPABASE_URL: str = Field(..., env="SUPABASE_URL")
    SUPABASE_ANON_KEY: str = Field(..., env="SUPABASE_ANON_KEY")
    # Preferível em backend (privilégios elevados). Em dev pode ficar vazio e
    # o sistema usa SUPABASE_ANON_KEY como fallback (pode limitar permissões).
    SUPABASE_SERVICE_KEY: Optional[str] = Field(default=None, env="SUPABASE_SERVICE_KEY")
    SUPABASE_BUCKET_IMAGES: str = Field(
        default="fechamentos-imagens", env="SUPABASE_BUCKET_IMAGES"
    )
    SUPABASE_BUCKET_HANDWRITING: str = Field(
        default="caligrafia-patches", env="SUPABASE_BUCKET_HANDWRITING"
    )

    # ── OCR ──────────────────────────────────────────────────────────────────
    OCR_ENGINE: str = Field(default="easyocr", env="OCR_ENGINE")  # paddleocr | easyocr
    OCR_LANGUAGE: str = Field(default="pt", env="OCR_LANGUAGE")     # Português otimizado
    OCR_USE_GPU: bool = Field(default=False, env="OCR_USE_GPU")

    # ── LLM Vision ───────────────────────────────────────────────────────────
    LLM_PROVIDER: str = Field(default="gemini", env="LLM_PROVIDER")  # gemini | ollama
    GEMINI_API_KEY: Optional[str] = Field(default=None, env="GEMINI_API_KEY")
    GEMINI_MODEL: str = Field(default="gemini-2.0-flash", env="GEMINI_MODEL")
    OLLAMA_BASE_URL: str = Field(
        default="http://localhost:11434", env="OLLAMA_BASE_URL"
    )
    OLLAMA_MODEL: str = Field(default="llava:13b", env="OLLAMA_MODEL")

    # ── Regras de Negócio ────────────────────────────────────────────────────
    DIVERGENCE_THRESHOLD_BRL: float = Field(
        default=10.00,
        env="DIVERGENCE_THRESHOLD_BRL",
        description="Divergência acima deste valor exige justificativa.",
    )
    AMBIGUITY_CONFIDENCE_THRESHOLD: float = Field(
        default=0.30,
        env="AMBIGUITY_CONFIDENCE_THRESHOLD",
        description="Confiança mínima OCR para não perguntar ao frentista.",
    )

    # ── Modo Treinador Master (Calibração) ───────────────────────────────────
    MODO_CALIBRACAO: bool = Field(
        default=False,
        env="MODO_CALIBRACAO",
        description=(
            "Quando True, TODAS as dúvidas da IA e AlertasCriticos são "
            "redirecionados ao MASTER_TELEGRAM_ID (Márcio), nunca ao frentista. "
            "Ativar nas primeiras 100-200 transações para construir a base de conhecimento."
        ),
    )
    MASTER_TELEGRAM_ID: Optional[int] = Field(
        default=None,
        env="MASTER_TELEGRAM_ID",
        description="Telegram ID do usuário Master (gestor). Obrigatório quando MODO_CALIBRACAO=True.",
    )
    CALIBRACAO_META_TRANSACOES: int = Field(
        default=150,
        env="CALIBRACAO_META_TRANSACOES",
        description="Número de transações validadas pelo Master para encerrar o modo calibração.",
    )

    # ── Segurança ─────────────────────────────────────────────────────────────
    SECRET_KEY: str = Field(..., env="SECRET_KEY")
    API_KEY_HEADER: str = "X-Logos-API-Key"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = True


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
