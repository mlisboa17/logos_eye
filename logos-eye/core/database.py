# core/database.py
"""
Singleton de conexão com o Supabase.
Expõe:
  - `db`      → supabase.Client (queries PostgreSQL via PostgREST)
  - `storage` → supabase.StorageClient (imagens e patches de caligrafia)
"""
from supabase import create_client, Client
from core.config import settings
from core.logging import get_logger

logger = get_logger(__name__)

_client: Client | None = None


def get_db() -> Client:
    global _client
    if _client is None:
        supabase_key = settings.SUPABASE_SERVICE_KEY or settings.SUPABASE_ANON_KEY
        _client = create_client(
            settings.SUPABASE_URL,
            supabase_key,
        )
        logger.info("Supabase client inicializado.")
    return _client


# Atalho para uso direto nos services
db: Client = None  # type: ignore  # inicializado em startup


def init_db() -> None:
    """Chamar no lifespan do FastAPI."""
    global db
    db = get_db()
    logger.info("Database conectado: %s", settings.SUPABASE_URL)
