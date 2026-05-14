"""
ChatVida - Configuración centralizada
Carga todas las variables de entorno y proporciona configuración tipada
"""

from pydantic_settings import BaseSettings
from pydantic import Field, PostgresDsn, RedisDsn
from typing import Optional
import os


class Settings(BaseSettings):
    """Configuración de la aplicación ChatVida"""

    # Información de la aplicación
    APP_NAME: str = "ChatVida"
    APP_VERSION: str = "0.1.0"
    APP_DESCRIPTION: str = "Sistema de asistencia para prevención de crisis"
    ENVIRONMENT: str = Field(default="development", env="ENVIRONMENT")
    DEBUG: bool = Field(default=True, env="DEBUG")
    # Habilita borrado de conversaciones — solo para pruebas. NUNCA activar en producción.
    ALLOW_DELETE_CONVERSATIONS: bool = Field(default=False, env="ALLOW_DELETE_CONVERSATIONS")

    # PostgreSQL Configuration
    POSTGRES_HOST: str = Field(default="postgres", env="POSTGRES_HOST")
    POSTGRES_PORT: int = Field(default=5432, env="POSTGRES_PORT")
    POSTGRES_DB: str = Field(default="chatvida", env="POSTGRES_DB")
    POSTGRES_USER: str = Field(default="chatvida_user", env="POSTGRES_USER")
    POSTGRES_PASSWORD: str = Field(default="chatvida_secure_password", env="POSTGRES_PASSWORD")

    @property
    def database_url(self) -> str:
        """Genera la URL de conexión a PostgreSQL"""
        return f"postgresql://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"

    @property
    def async_database_url(self) -> str:
        """Genera la URL de conexión asíncrona a PostgreSQL"""
        return f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"

    # Redis Configuration
    REDIS_HOST: str = Field(default="redis", env="REDIS_HOST")
    REDIS_PORT: int = Field(default=6379, env="REDIS_PORT")
    REDIS_PASSWORD: Optional[str] = Field(default=None, env="REDIS_PASSWORD")
    REDIS_DB: int = Field(default=0, env="REDIS_DB")

    @property
    def redis_url(self) -> str:
        """Genera la URL de conexión a Redis"""
        if self.REDIS_PASSWORD:
            return f"redis://:{self.REDIS_PASSWORD}@{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"

    # Ollama/LLM Configuration
    OLLAMA_HOST: str = Field(default="http://localhost:11434", env="OLLAMA_HOST")
    LLM_MODEL: str = Field(default="llama3.2:latest", env="LLM_MODEL")
    LLM_TEMPERATURE: float = Field(default=0.7, env="LLM_TEMPERATURE")
    LLM_MAX_TOKENS: int = Field(default=2048, env="LLM_MAX_TOKENS")
    LLM_TIMEOUT: int = Field(default=120, env="LLM_TIMEOUT")  # segundos

    # Context Management
    MAX_CONTEXT_MESSAGES: int = Field(default=50, env="MAX_CONTEXT_MESSAGES")
    CONTEXT_CACHE_TTL: int = Field(default=3600, env="CONTEXT_CACHE_TTL")  # 1 hora en segundos
    SESSION_TIMEOUT_MINUTES: int = Field(default=30, env="SESSION_TIMEOUT_MINUTES")

    # Concurrency & Performance
    MAX_CONCURRENT_CHATS: int = Field(default=50, env="MAX_CONCURRENT_CHATS")
    WORKER_COUNT: int = Field(default=4, env="WORKER_COUNT")
    MESSAGE_QUEUE_MAX_SIZE: int = Field(default=1000, env="MESSAGE_QUEUE_MAX_SIZE")

    # Telegram Configuration
    TELEGRAM_BOT_TOKEN: Optional[str] = Field(default=None, env="TELEGRAM_BOT_TOKEN")
    TELEGRAM_WEBHOOK_URL: Optional[str] = Field(default=None, env="TELEGRAM_WEBHOOK_URL")
    TELEGRAM_USE_WEBHOOK: bool = Field(default=False, env="TELEGRAM_USE_WEBHOOK")

    # WhatsApp Configuration - Evolution API
    EVOLUTION_API_URL: str = Field(default="http://evolution-api:8080", env="EVOLUTION_API_URL")
    EVOLUTION_API_KEY: str = Field(default="change_this_api_key", env="EVOLUTION_API_KEY")
    EVOLUTION_INSTANCE_NAME: str = Field(default="chatvida_whatsapp", env="EVOLUTION_INSTANCE_NAME")
    WHATSAPP_SESSION_PATH: str = Field(default="/app/data/whatsapp_session", env="WHATSAPP_SESSION_PATH")
    WHATSAPP_WEBHOOK_URL: Optional[str] = Field(default=None, env="WHATSAPP_WEBHOOK_URL")

    # Email Configuration
    EMAIL_IMAP_HOST: Optional[str] = Field(default=None, env="EMAIL_IMAP_HOST")
    EMAIL_IMAP_PORT: int = Field(default=993, env="EMAIL_IMAP_PORT")
    EMAIL_SMTP_HOST: Optional[str] = Field(default=None, env="EMAIL_SMTP_HOST")
    EMAIL_SMTP_PORT: int = Field(default=587, env="EMAIL_SMTP_PORT")
    EMAIL_USERNAME: Optional[str] = Field(default=None, env="EMAIL_USERNAME")
    EMAIL_PASSWORD: Optional[str] = Field(default=None, env="EMAIL_PASSWORD")
    EMAIL_CHECK_INTERVAL: int = Field(default=60, env="EMAIL_CHECK_INTERVAL")  # segundos

    # Security
    SECRET_KEY: str = Field(default="CHANGE_THIS_SECRET_KEY", env="SECRET_KEY")
    SESSION_EXPIRY_HOURS: int = Field(default=24, env="SESSION_EXPIRY_HOURS")

    # Logging Configuration
    LOG_LEVEL: str = Field(default="INFO", env="LOG_LEVEL")
    LOG_FORMAT: str = Field(default="json", env="LOG_FORMAT")  # json o text
    LOG_FILE_PATH: str = Field(default="/app/logs", env="LOG_FILE_PATH")
    ENABLE_FILE_LOGGING: bool = Field(default=True, env="ENABLE_FILE_LOGGING")

    # Research & Data Collection
    ENABLE_CONVERSATION_LOGGING: bool = Field(default=True, env="ENABLE_CONVERSATION_LOGGING")
    ANONYMIZE_LOGS: bool = Field(default=True, env="ANONYMIZE_LOGS")
    EXPORT_FORMAT: str = Field(default="json", env="EXPORT_FORMAT")  # json, csv

    # Crisis Detection
    CRISIS_KEYWORDS_FILE: str = Field(default="/app/config/crisis_keywords.json", env="CRISIS_KEYWORDS_FILE")
    ENABLE_SENTIMENT_ANALYSIS: bool = Field(default=True, env="ENABLE_SENTIMENT_ANALYSIS")
    AUTO_ESCALATION_THRESHOLD: str = Field(default="high", env="AUTO_ESCALATION_THRESHOLD")  # low, medium, high, critical

    # Monitoring & Health
    HEALTH_CHECK_INTERVAL: int = Field(default=30, env="HEALTH_CHECK_INTERVAL")  # segundos
    ENABLE_METRICS: bool = Field(default=True, env="ENABLE_METRICS")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = True


# Instancia global de configuración
settings = Settings()


def get_settings() -> Settings:
    """
    Obtiene la instancia de configuración
    Útil para dependency injection en FastAPI
    """
    return settings


# Validación de configuración crítica al importar
def validate_critical_config():
    """Valida que la configuración crítica esté presente"""
    errors = []

    if settings.SECRET_KEY == "CHANGE_THIS_SECRET_KEY":
        errors.append("SECRET_KEY no ha sido configurada")

    if settings.ENVIRONMENT == "production":
        if settings.DEBUG:
            errors.append("DEBUG debe estar en False en producción")
        if settings.POSTGRES_PASSWORD == "chatvida_secure_password":
            errors.append("POSTGRES_PASSWORD debe cambiarse en producción")

    if errors:
        error_msg = "Errores de configuración críticos:\n" + "\n".join(f"- {e}" for e in errors)
        print(f"⚠️  WARNING: {error_msg}")

    return len(errors) == 0


# Ejecutar validación al importar
validate_critical_config()
