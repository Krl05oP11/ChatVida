"""
ChatVida - Gestión de sesiones de base de datos
Maneja conexiones síncronas y asíncronas a PostgreSQL
"""

from sqlalchemy import create_engine, text, event
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import NullPool, QueuePool
from contextlib import contextmanager, asynccontextmanager
from typing import Generator, AsyncGenerator
import logging

from config import settings
from database.models import Base

logger = logging.getLogger(__name__)


# ============================================================================
# Configuración de engines (motores de BD)
# ============================================================================

# Engine síncrono
engine = create_engine(
    settings.database_url,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,  # Verifica conexiones antes de usarlas
    pool_recycle=3600,   # Recicla conexiones cada hora
    echo=settings.DEBUG,  # Log de queries SQL en modo debug
)

# Engine asíncrono (para operaciones async)
async_engine = create_async_engine(
    settings.async_database_url,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
    pool_recycle=3600,
    echo=settings.DEBUG,
)

# Session makers
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    class_=Session
)

AsyncSessionLocal = async_sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False
)


# ============================================================================
# Context managers para sesiones
# ============================================================================

@contextmanager
def get_db() -> Generator[Session, None, None]:
    """
    Context manager para sesiones síncronas de base de datos

    Uso:
        with get_db() as db:
            user = db.query(User).first()
    """
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception as e:
        db.rollback()
        logger.error(f"Error en sesión de BD: {e}")
        raise
    finally:
        db.close()


@asynccontextmanager
async def get_async_db() -> AsyncGenerator[AsyncSession, None]:
    """
    Context manager para sesiones asíncronas de base de datos

    Uso:
        async with get_async_db() as db:
            result = await db.execute(select(User))
            user = result.scalars().first()
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception as e:
            await session.rollback()
            logger.error(f"Error en sesión async de BD: {e}")
            raise
        finally:
            await session.close()


# ============================================================================
# Dependency injection para FastAPI
# ============================================================================

async def get_db_dependency() -> AsyncGenerator[AsyncSession, None]:
    """
    Dependency para FastAPI que proporciona sesión de BD asíncrona

    Uso en FastAPI:
        @app.get("/users")
        async def get_users(db: AsyncSession = Depends(get_db_dependency)):
            result = await db.execute(select(User))
            return result.scalars().all()
    """
    async with get_async_db() as session:
        yield session


# ============================================================================
# Inicialización y utilidades
# ============================================================================

def init_db():
    """
    Inicializa la base de datos creando todas las tablas
    NOTA: En producción, usar Alembic para migraciones
    """
    try:
        logger.info("Inicializando base de datos...")
        Base.metadata.create_all(bind=engine)
        logger.info("✅ Base de datos inicializada correctamente")
    except Exception as e:
        logger.error(f"❌ Error inicializando base de datos: {e}")
        raise


async def init_db_async():
    """
    Inicializa la base de datos de forma asíncrona
    """
    try:
        logger.info("Inicializando base de datos (async)...")
        async with async_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("✅ Base de datos inicializada correctamente (async)")
    except Exception as e:
        logger.error(f"❌ Error inicializando base de datos (async): {e}")
        raise


def check_db_connection() -> bool:
    """
    Verifica la conexión a la base de datos
    Returns: True si la conexión es exitosa, False en caso contrario
    """
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        logger.info("✅ Conexión a base de datos verificada")
        return True
    except Exception as e:
        logger.error(f"❌ Error conectando a base de datos: {e}")
        return False


async def check_db_connection_async() -> bool:
    """
    Verifica la conexión a la base de datos de forma asíncrona
    Returns: True si la conexión es exitosa, False en caso contrario
    """
    try:
        async with async_engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        logger.info("✅ Conexión async a base de datos verificada")
        return True
    except Exception as e:
        logger.error(f"❌ Error conectando a base de datos (async): {e}")
        return False


def close_db_connections():
    """Cierra todas las conexiones a la base de datos"""
    logger.info("Cerrando conexiones a base de datos...")
    engine.dispose()
    logger.info("✅ Conexiones cerradas")


async def close_db_connections_async():
    """Cierra todas las conexiones asíncronas a la base de datos"""
    logger.info("Cerrando conexiones async a base de datos...")
    await async_engine.dispose()
    logger.info("✅ Conexiones async cerradas")


# ============================================================================
# Event listeners para logging y debugging
# ============================================================================

if settings.DEBUG:
    @event.listens_for(engine, "connect")
    def receive_connect(dbapi_conn, connection_record):
        """Log cuando se establece una nueva conexión"""
        logger.debug("🔌 Nueva conexión a base de datos establecida")

    @event.listens_for(engine, "close")
    def receive_close(dbapi_conn, connection_record):
        """Log cuando se cierra una conexión"""
        logger.debug("🔌 Conexión a base de datos cerrada")
