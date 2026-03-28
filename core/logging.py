# core/logging.py
import logging
import sys
from typing import Optional
from core.config import settings


LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def get_logger(name: Optional[str] = None) -> logging.Logger:
    """
    Retorna um logger configurado para o módulo solicitado.
    Em produção, nível INFO. Em development/debug, nível DEBUG.
    """
    logger = logging.getLogger(name or __name__)

    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT))
        logger.addHandler(handler)

    level = logging.DEBUG if settings.DEBUG else logging.INFO
    logger.setLevel(level)
    return logger
