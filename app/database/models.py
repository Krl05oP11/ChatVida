"""
ChatVida - Modelos de base de datos SQLAlchemy
Corresponden al esquema definido en scripts/init_db.sql
"""

from sqlalchemy import (
    Column, String, Integer, Float, Boolean, Text, BigInteger,
    ForeignKey, DateTime, CheckConstraint, Index
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship, declarative_base
from sqlalchemy.sql import func
import uuid
from datetime import datetime
from typing import Optional, List, Dict, Any

Base = declarative_base()


class User(Base):
    """Modelo de usuario que interactúa con el sistema"""
    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_identifier = Column(String(255), unique=True, nullable=False, index=True)
    channel = Column(String(50), nullable=False, index=True)
    phone_number = Column(String(50), nullable=True, index=True)
    email = Column(String(255), nullable=True, index=True)
    telegram_user_id = Column(BigInteger, nullable=True, index=True)
    telegram_username = Column(String(255), nullable=True)
    first_name = Column(String(255), nullable=True)
    last_name = Column(String(255), nullable=True)
    extra_metadata = Column(JSONB, default={})
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    last_interaction = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    total_messages = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)
    consent_research = Column(Boolean, default=False)
    anonymized_id = Column(String(255), nullable=True)

    # Relationships
    conversations = relationship("Conversation", back_populates="user", cascade="all, delete-orphan")
    messages = relationship("Message", back_populates="user", cascade="all, delete-orphan")

    # Constraints
    __table_args__ = (
        CheckConstraint(
            "channel IN ('whatsapp', 'telegram', 'email')",
            name='valid_channel'
        ),
    )

    def __repr__(self):
        return f"<User {self.user_identifier} ({self.channel})>"

    def to_dict(self) -> Dict[str, Any]:
        """Convierte el modelo a diccionario"""
        return {
            "id": str(self.id),
            "user_identifier": self.user_identifier,
            "channel": self.channel,
            "phone_number": self.phone_number,
            "email": self.email,
            "telegram_user_id": self.telegram_user_id,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "last_interaction": self.last_interaction.isoformat() if self.last_interaction else None,
            "total_messages": self.total_messages,
        }


class Conversation(Base):
    """Modelo de conversación (sesión de chat)"""
    __tablename__ = "conversations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    session_identifier = Column(String(255), nullable=False)
    started_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    message_count = Column(Integer, default=0)
    is_active = Column(Boolean, default=True, index=True)
    crisis_level = Column(String(50), default='none', index=True)
    topics = Column(JSONB, default=[])
    sentiment_analysis = Column(JSONB, default={})
    escalated_to_human = Column(Boolean, default=False, index=True)
    escalation_timestamp = Column(DateTime(timezone=True), nullable=True)
    human_handoff_chat_id = Column(BigInteger, nullable=True)
    handoff_psychologist_name = Column(String(255), nullable=True)
    crisis_category_auto = Column(String(100), nullable=True)
    crisis_category = Column(String(100), nullable=True)
    resolution_type = Column(String(100), nullable=True)
    resolution_notes = Column(Text, nullable=True)
    extra_metadata = Column(JSONB, default={})

    # Relationships
    user = relationship("User", back_populates="conversations")
    messages = relationship("Message", back_populates="conversation", cascade="all, delete-orphan")
    metrics = relationship("ResearchMetric", back_populates="conversation", cascade="all, delete-orphan")

    # Constraints
    __table_args__ = (
        CheckConstraint(
            "crisis_level IN ('none', 'low', 'medium', 'high', 'critical')",
            name='valid_crisis_level'
        ),
    )

    def __repr__(self):
        return f"<Conversation {self.id} - User: {self.user_id} - Crisis: {self.crisis_level}>"

    def to_dict(self) -> Dict[str, Any]:
        """Convierte el modelo a diccionario"""
        return {
            "id": str(self.id),
            "user_id": str(self.user_id),
            "session_identifier": self.session_identifier,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
            "message_count": self.message_count,
            "is_active": self.is_active,
            "crisis_level": self.crisis_level,
            "escalated_to_human": self.escalated_to_human,
        }


class Message(Base):
    """Modelo de mensaje individual"""
    __tablename__ = "messages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(50), nullable=False, index=True)
    content = Column(Text, nullable=False)
    timestamp = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    token_count = Column(Integer, nullable=True)

    # Metadata del mensaje
    channel = Column(String(50), nullable=False)
    message_type = Column(String(50), default='text')
    attachments = Column(JSONB, default=[])

    # Análisis automático
    sentiment_score = Column(Float, nullable=True)
    crisis_keywords = Column(JSONB, default=[])
    requires_escalation = Column(Boolean, default=False, index=True)

    # Metadata adicional
    extra_metadata = Column(JSONB, default={})

    # Relationships
    conversation = relationship("Conversation", back_populates="messages")
    user = relationship("User", back_populates="messages")

    # Constraints
    __table_args__ = (
        CheckConstraint(
            "role IN ('user', 'assistant', 'system')",
            name='valid_role'
        ),
        CheckConstraint(
            "channel IN ('whatsapp', 'telegram', 'email')",
            name='valid_channel'
        ),
        Index('idx_messages_content_search', 'content', postgresql_using='gin',
              postgresql_ops={'content': 'gin_trgm_ops'}),
    )

    def __repr__(self):
        return f"<Message {self.id} - {self.role} - {self.channel}>"

    def to_dict(self) -> Dict[str, Any]:
        """Convierte el modelo a diccionario"""
        return {
            "id": str(self.id),
            "conversation_id": str(self.conversation_id),
            "role": self.role,
            "content": self.content,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "channel": self.channel,
            "message_type": self.message_type,
            "sentiment_score": self.sentiment_score,
            "requires_escalation": self.requires_escalation,
        }


class PromptTemplate(Base):
    """Modelo de plantillas de prompts configurables"""
    __tablename__ = "prompt_templates"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), unique=True, nullable=False)
    description = Column(Text, nullable=True)
    system_prompt = Column(Text, nullable=False)
    crisis_level = Column(String(50), nullable=True)
    is_active = Column(Boolean, default=True)
    version = Column(Integer, default=1)
    created_by = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    extra_metadata = Column(JSONB, default={})

    # Constraints
    __table_args__ = (
        CheckConstraint(
            "crisis_level IN ('none', 'low', 'medium', 'high', 'critical', 'all')",
            name='valid_crisis_level'
        ),
    )

    def __repr__(self):
        return f"<PromptTemplate {self.name} - v{self.version}>"

    def to_dict(self) -> Dict[str, Any]:
        """Convierte el modelo a diccionario"""
        return {
            "id": str(self.id),
            "name": self.name,
            "description": self.description,
            "system_prompt": self.system_prompt,
            "crisis_level": self.crisis_level,
            "is_active": self.is_active,
            "version": self.version,
            "created_by": self.created_by,
        }


class SystemLog(Base):
    """Modelo de logs del sistema"""
    __tablename__ = "system_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    timestamp = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    level = Column(String(50), nullable=False, index=True)
    component = Column(String(100), nullable=False, index=True)
    message = Column(Text, nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    conversation_id = Column(UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True)
    extra_metadata = Column(JSONB, default={})

    # Constraints
    __table_args__ = (
        CheckConstraint(
            "level IN ('DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL')",
            name='valid_log_level'
        ),
    )

    def __repr__(self):
        return f"<SystemLog {self.level} - {self.component}>"


class Psychologist(Base):
    """Profesionales de salud mental que reciben alertas de escalado."""
    __tablename__ = "psychologists"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)
    telegram_chat_id = Column(String(100), nullable=False, unique=True)
    role = Column(String(100), default="psicólogo")
    is_active = Column(Boolean, default=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    def __repr__(self):
        return f"<Psychologist {self.name} ({'activo' if self.is_active else 'inactivo'})>"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": str(self.id),
            "name": self.name,
            "telegram_chat_id": self.telegram_chat_id,
            "role": self.role,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ResearchMetric(Base):
    """Modelo de métricas para investigación"""
    __tablename__ = "research_metrics"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    metric_name = Column(String(255), nullable=False, index=True)
    metric_value = Column(Float, nullable=True)
    metric_data = Column(JSONB, default={})
    calculated_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    # Relationships
    conversation = relationship("Conversation", back_populates="metrics")

    def __repr__(self):
        return f"<ResearchMetric {self.metric_name} - {self.metric_value}>"

    def to_dict(self) -> Dict[str, Any]:
        """Convierte el modelo a diccionario"""
        return {
            "id": str(self.id),
            "conversation_id": str(self.conversation_id),
            "metric_name": self.metric_name,
            "metric_value": self.metric_value,
            "metric_data": self.metric_data,
            "calculated_at": self.calculated_at.isoformat() if self.calculated_at else None,
        }


class SystemSetting(Base):
    """Configuración del sistema editable desde el dashboard."""
    __tablename__ = "system_settings"

    key = Column(String(100), primary_key=True)
    value = Column(Text, nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    def __repr__(self):
        return f"<SystemSetting {self.key}={self.value}>"
