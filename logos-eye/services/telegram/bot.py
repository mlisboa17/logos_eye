# services/telegram/bot.py
"""
Inicialização e configuração do Telegram Bot (aiogram v3).
Suporta dois modos:
  - Polling (desenvolvimento local)
  - Webhook (produção via FastAPI)
"""
from __future__ import annotations
import asyncio
from typing import Optional

from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.default import DefaultBotProperties

from core.config import settings
from core.logging import get_logger
from services.vision import CardFieldDetector
from services.classifier import ClassifierService
from services.learning_service import LearningService
from services.confirmation_service import ConfirmationService
from services.erp.erp_service import ERPService
from services.pipeline_service import PipelineService
from services.vision.ocr_service import OCRService
from services.vision.extraction_service import ExtractionService
from services.accounting_service import AccountingService
from services.employee_service import EmployeeService
from .handlers import router, init_services

logger = get_logger(__name__)

# Instâncias globais do bot
bot: Optional[Bot] = None
dp: Optional[Dispatcher] = None


async def create_bot() -> tuple[Bot, Dispatcher]:
    """
    Cria e configura o bot e o dispatcher.
    Deve ser chamado no lifespan do FastAPI.
    """
    global bot, dp

    bot = Bot(
        token=settings.TELEGRAM_BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.MARKDOWN),
    )

    # MemoryStorage em alfa. Em produção → RedisStorage
    storage = MemoryStorage()
    dp = Dispatcher(storage=storage)

    # Registra router principal
    dp.include_router(router)

    # Inicializa serviços e injeta nos handlers
    detector = CardFieldDetector()
    classifier = ClassifierService()
    learning = LearningService()
    confirmation = ConfirmationService()
    erp = ERPService()
    
    # Serviços do pipeline
    ocr_service = OCRService()
    extraction_service = ExtractionService()
    accounting_service = AccountingService()
    employee_service = EmployeeService()
    
    # Pipeline principal
    pipeline = PipelineService(
        ocr_service=ocr_service,
        extraction_service=extraction_service,
        accounting_service=accounting_service,
        employee_service=employee_service
    )

    # Carrega decisões de aprendizado do banco (skip se tabela não existe)
    try:
        decisoes = await learning.carregar_decisoes()
        classifier.carregar_decisoes(decisoes)
    except Exception as e:
        logger.warning("[Bot] Não foi possível carregar decisões: %s", e)

    init_services(detector, classifier, learning, confirmation, erp, pipeline)

    logger.info("Bot Telegram configurado: @%s", (await bot.get_me()).username)
    return bot, dp


async def start_polling() -> None:
    """Modo polling — desenvolvimento local."""
    _bot, _dp = await create_bot()
    logger.info("Iniciando bot em modo POLLING...")
    try:
        await _dp.start_polling(_bot, allowed_updates=["message", "callback_query"])
    finally:
        await _bot.session.close()


async def set_webhook(url: str) -> None:
    """Configura webhook para produção."""
    _bot, _ = await create_bot()
    await _bot.set_webhook(
        url=url,
        secret_token=settings.TELEGRAM_WEBHOOK_SECRET,
        drop_pending_updates=True,
    )
    logger.info("Webhook configurado: %s", url)


async def process_update(update_data: dict) -> None:
    """Processa um update recebido via webhook."""
    from aiogram.types import Update

    if bot is None or dp is None:
        raise RuntimeError("Bot não inicializado. Chame create_bot() primeiro.")

    update = Update.model_validate(update_data, context={"bot": bot})
    await dp.feed_update(bot, update)
