"""
ChatVida - Sistema de logging estructurado
Proporciona logging unificado para toda la aplicación con soporte para consola y archivos
"""

import logging
import sys
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from logging.handlers import RotatingFileHandler, TimedRotatingFileHandler
import colorlog

from config import settings


class StructuredFormatter(logging.Formatter):
    """Formateador personalizado para logs estructurados en JSON"""

    def format(self, record: logging.LogRecord) -> str:
        """Formatea el log record como JSON estructurado"""
        log_data = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }

        # Agregar información adicional si está disponible
        if hasattr(record, "user_id"):
            log_data["user_id"] = record.user_id
        if hasattr(record, "conversation_id"):
            log_data["conversation_id"] = record.conversation_id
        if hasattr(record, "channel"):
            log_data["channel"] = record.channel
        if hasattr(record, "extra"):
            log_data["extra"] = record.extra

        # Agregar información de excepción si existe
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_data, ensure_ascii=False)


class ColoredConsoleFormatter(colorlog.ColoredFormatter):
    """Formateador con colores para consola"""

    def __init__(self):
        super().__init__(
            fmt="%(log_color)s%(levelname)-8s%(reset)s %(blue)s[%(name)s]%(reset)s %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
            reset=True,
            log_colors={
                'DEBUG': 'cyan',
                'INFO': 'green',
                'WARNING': 'yellow',
                'ERROR': 'red',
                'CRITICAL': 'red,bg_white',
            },
            secondary_log_colors={},
            style='%'
        )


def setup_logger(
    name: str,
    level: Optional[str] = None,
    log_to_file: bool = True,
    log_to_console: bool = True
) -> logging.Logger:
    """
    Configura y retorna un logger con las opciones especificadas

    Args:
        name: Nombre del logger (típicamente __name__ del módulo)
        level: Nivel de logging (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_to_file: Si debe escribir logs a archivo
        log_to_console: Si debe escribir logs a consola

    Returns:
        Logger configurado
    """
    logger = logging.getLogger(name)

    # Evitar duplicación de handlers
    if logger.handlers:
        return logger

    # Establecer nivel
    log_level = level or settings.LOG_LEVEL
    logger.setLevel(getattr(logging, log_level.upper()))

    # Handler para consola
    if log_to_console:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.DEBUG)

        if settings.LOG_FORMAT == "json":
            console_handler.setFormatter(StructuredFormatter())
        else:
            console_handler.setFormatter(ColoredConsoleFormatter())

        logger.addHandler(console_handler)

    # Handler para archivo
    if log_to_file and settings.ENABLE_FILE_LOGGING:
        log_dir = Path(settings.LOG_FILE_PATH)
        log_dir.mkdir(parents=True, exist_ok=True)

        # Archivo de logs general (rota diariamente)
        general_log_file = log_dir / "chatvida.log"
        file_handler = TimedRotatingFileHandler(
            filename=general_log_file,
            when="midnight",
            interval=1,
            backupCount=30,  # Mantener 30 días de logs
            encoding="utf-8"
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(StructuredFormatter())
        logger.addHandler(file_handler)

        # Archivo de errores (rota por tamaño)
        error_log_file = log_dir / "errors.log"
        error_handler = RotatingFileHandler(
            filename=error_log_file,
            maxBytes=10 * 1024 * 1024,  # 10 MB
            backupCount=5,
            encoding="utf-8"
        )
        error_handler.setLevel(logging.ERROR)
        error_handler.setFormatter(StructuredFormatter())
        logger.addHandler(error_handler)

    # No propagar al root logger
    logger.propagate = False

    return logger


def get_logger(name: str) -> logging.Logger:
    """
    Obtiene o crea un logger para el módulo especificado

    Args:
        name: Nombre del logger (típicamente __name__)

    Returns:
        Logger configurado

    Uso:
        from utils.logger import get_logger
        logger = get_logger(__name__)
        logger.info("Mensaje de log")
    """
    return setup_logger(name)


class ChatVidaLogger:
    """
    Clase auxiliar para logging con contexto de usuario/conversación

    Permite agregar información de contexto automáticamente a los logs
    """

    def __init__(
        self,
        name: str,
        user_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
        channel: Optional[str] = None
    ):
        self.logger = get_logger(name)
        self.user_id = user_id
        self.conversation_id = conversation_id
        self.channel = channel

    def _add_context(self, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Agrega contexto al log"""
        context = {}
        if self.user_id:
            context["user_id"] = self.user_id
        if self.conversation_id:
            context["conversation_id"] = self.conversation_id
        if self.channel:
            context["channel"] = self.channel
        if extra:
            context["extra"] = extra
        return context

    def debug(self, message: str, **kwargs):
        """Log nivel DEBUG con contexto"""
        extra = self._add_context(kwargs)
        self.logger.debug(message, extra=extra)

    def info(self, message: str, **kwargs):
        """Log nivel INFO con contexto"""
        extra = self._add_context(kwargs)
        self.logger.info(message, extra=extra)

    def warning(self, message: str, **kwargs):
        """Log nivel WARNING con contexto"""
        extra = self._add_context(kwargs)
        self.logger.warning(message, extra=extra)

    def error(self, message: str, exc_info: bool = False, **kwargs):
        """Log nivel ERROR con contexto"""
        extra = self._add_context(kwargs)
        self.logger.error(message, exc_info=exc_info, extra=extra)

    def critical(self, message: str, exc_info: bool = False, **kwargs):
        """Log nivel CRITICAL con contexto"""
        extra = self._add_context(kwargs)
        self.logger.critical(message, exc_info=exc_info, extra=extra)


# Logger global de la aplicación
app_logger = get_logger("chatvida")


def log_startup_info():
    """Log de información al iniciar la aplicación"""
    app_logger.info("=" * 60)
    app_logger.info(f"🚀 Iniciando {settings.APP_NAME} v{settings.APP_VERSION}")
    app_logger.info(f"📝 Descripción: {settings.APP_DESCRIPTION}")
    app_logger.info(f"🌍 Entorno: {settings.ENVIRONMENT}")
    app_logger.info(f"🔧 Debug mode: {settings.DEBUG}")
    app_logger.info(f"📊 Log level: {settings.LOG_LEVEL}")
    app_logger.info(f"🤖 LLM Model: {settings.LLM_MODEL}")
    app_logger.info(f"💾 Database: {settings.POSTGRES_HOST}:{settings.POSTGRES_PORT}/{settings.POSTGRES_DB}")
    app_logger.info(f"📦 Redis: {settings.REDIS_HOST}:{settings.REDIS_PORT}")
    app_logger.info(f"👥 Max concurrent chats: {settings.MAX_CONCURRENT_CHATS}")
    app_logger.info("=" * 60)


def log_shutdown_info():
    """Log de información al cerrar la aplicación"""
    app_logger.info("=" * 60)
    app_logger.info(f"👋 Cerrando {settings.APP_NAME}")
    app_logger.info("=" * 60)
