"""
ChatVida - Database package
"""

from database.models import (
    Base,
    User,
    Conversation,
    Message,
    PromptTemplate,
    SystemLog,
    ResearchMetric
)
from database.session import (
    engine,
    async_engine,
    SessionLocal,
    AsyncSessionLocal,
    get_db,
    get_async_db,
    get_db_dependency,
    init_db,
    init_db_async,
    check_db_connection,
    check_db_connection_async,
    close_db_connections,
    close_db_connections_async
)

__all__ = [
    # Models
    "Base",
    "User",
    "Conversation",
    "Message",
    "PromptTemplate",
    "SystemLog",
    "ResearchMetric",
    # Session management
    "engine",
    "async_engine",
    "SessionLocal",
    "AsyncSessionLocal",
    "get_db",
    "get_async_db",
    "get_db_dependency",
    # Utilities
    "init_db",
    "init_db_async",
    "check_db_connection",
    "check_db_connection_async",
    "close_db_connections",
    "close_db_connections_async",
]
