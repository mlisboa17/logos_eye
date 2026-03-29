# main.py
"""
Logos Eye — Alfa
Entrypoint FastAPI com lifespan para webhook Telegram + API REST.
"""
from __future__ import annotations
import asyncio
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, Request, HTTPException, Header
from fastapi.responses import JSONResponse

from core.config import settings
from core.database import init_db
from core.logging import get_logger
from services.telegram.bot import create_bot, process_update

logger = get_logger(__name__)


# ─── Lifespan ────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator:
    logger.info("═══ %s v%s iniciando... ═══", settings.APP_NAME, settings.APP_VERSION)

    # 1. Banco de dados
    init_db()

    # 2. Bot Telegram
    bot, dp = await create_bot()

    # 3. Webhook (produção) ou Polling (dev)
    if settings.TELEGRAM_WEBHOOK_URL:
        webhook_url = f"{settings.TELEGRAM_WEBHOOK_URL}/webhook/telegram"
        await bot.set_webhook(
            url=webhook_url,
            secret_token=settings.TELEGRAM_WEBHOOK_SECRET,
            drop_pending_updates=True,
        )
        logger.info("Webhook configurado: %s", webhook_url)
    else:
        # Polling em background para dev
        asyncio.create_task(dp.start_polling(bot, allowed_updates=["message", "callback_query"]))
        logger.info("Bot rodando em modo POLLING (dev).")

    logger.info("═══ %s pronto. ═══", settings.APP_NAME)
    yield

    # Shutdown
    await bot.session.close()
    logger.info("Bot encerrado.")


# ─── App ─────────────────────────────────────────────────────────────────────

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Módulo de visão computacional para fechamentos de caixa do Posto Real.",
    lifespan=lifespan,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url=None,
)


# ─── Webhook Endpoint ────────────────────────────────────────────────────────

@app.post("/webhook/telegram")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str = Header(default=""),
) -> JSONResponse:
    """Recebe updates do Telegram via webhook."""
    # Valida secret token
    if (
        settings.TELEGRAM_WEBHOOK_SECRET
        and x_telegram_bot_api_secret_token != settings.TELEGRAM_WEBHOOK_SECRET
    ):
        raise HTTPException(status_code=403, detail="Token inválido.")

    update_data = await request.json()

    try:
        await process_update(update_data)
    except Exception as e:
        logger.error("Erro ao processar update: %s", str(e), exc_info=True)
        # Retorna 200 mesmo com erro para não re-tentar (Telegram policy)

    return JSONResponse({"ok": True})


# ─── Health Check ────────────────────────────────────────────────────────────

@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "env": settings.APP_ENV,
    }


# ─── Dev Entry ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,  # Disable reload to fix multiprocessing issues
        log_level="debug" if settings.DEBUG else "info",
    )
