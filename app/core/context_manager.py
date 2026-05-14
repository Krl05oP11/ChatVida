"""
ChatVida - Gestor de Contexto por Usuario
Mantiene el contexto completo de cada usuario a través de múltiples sesiones
Usa PostgreSQL para persistencia y Redis para cache
"""

import json
import redis.asyncio as aioredis
from typing import List, Dict, Optional, Any
from datetime import datetime, timedelta
from sqlalchemy import select, and_, desc
from sqlalchemy.ext.asyncio import AsyncSession
import hashlib

from config import settings
from database.models import User, Conversation, Message
from utils.logger import get_logger

logger = get_logger(__name__)


class ContextManager:
    """
    Gestor de contexto que mantiene el historial de conversaciones por usuario

    Features:
    - Cache en Redis para acceso rápido
    - Persistencia en PostgreSQL
    - Gestión automática de sesiones
    - Detección de nuevas conversaciones vs continuación
    """

    def __init__(self):
        self.redis_client: Optional[aioredis.Redis] = None
        self._initialized = False

    async def initialize(self):
        """Inicializa la conexión a Redis"""
        if not self._initialized:
            self.redis_client = await aioredis.from_url(
                settings.redis_url,
                encoding="utf-8",
                decode_responses=True
            )
            self._initialized = True
            logger.info("✅ ContextManager inicializado con Redis")

    async def close(self):
        """Cierra las conexiones"""
        if self.redis_client:
            await self.redis_client.close()
            logger.info("ContextManager cerrado")

    def _get_cache_key(self, user_identifier: str) -> str:
        """Genera la clave de cache para un usuario"""
        return f"chatvida:context:{user_identifier}"

    def _get_session_key(self, user_identifier: str) -> str:
        """Genera la clave de sesión activa para un usuario"""
        return f"chatvida:session:{user_identifier}"

    async def get_or_create_user(
        self,
        db: AsyncSession,
        user_identifier: str,
        channel: str,
        **kwargs
    ) -> User:
        """
        Obtiene un usuario existente o crea uno nuevo

        Args:
            db: Sesión de base de datos
            user_identifier: Identificador único del usuario (wa_123, tg_456, etc.)
            channel: Canal de comunicación (whatsapp, telegram, email)
            **kwargs: Campos adicionales del usuario (first_name, last_name, etc.)

        Returns:
            Usuario (existente o recién creado)
        """
        # Buscar usuario existente
        result = await db.execute(
            select(User).where(User.user_identifier == user_identifier)
        )
        user = result.scalar_one_or_none()

        if user:
            # Actualizar last_interaction
            user.last_interaction = datetime.utcnow()
            logger.debug(f"Usuario existente encontrado: {user_identifier}")
        else:
            # Crear nuevo usuario
            anonymized_id = self._generate_anonymized_id(user_identifier)
            user = User(
                user_identifier=user_identifier,
                channel=channel,
                anonymized_id=anonymized_id,
                **kwargs
            )
            db.add(user)
            await db.flush()  # Para obtener el ID generado
            logger.info(f"✨ Nuevo usuario creado: {user_identifier} ({channel})")

        await db.commit()
        return user

    def _generate_anonymized_id(self, user_identifier: str) -> str:
        """Genera un ID anonimizado para investigación"""
        if settings.ANONYMIZE_LOGS:
            return hashlib.sha256(
                f"{user_identifier}{settings.SECRET_KEY}".encode()
            ).hexdigest()[:16]
        return user_identifier

    async def get_or_create_conversation(
        self,
        db: AsyncSession,
        user: User,
        force_new: bool = False
    ) -> Conversation:
        """
        Obtiene la conversación activa del usuario o crea una nueva

        Args:
            db: Sesión de base de datos
            user: Usuario
            force_new: Forzar creación de nueva conversación

        Returns:
            Conversación (activa o nueva)
        """
        if not force_new:
            # Prioridad 1: conversación con handoff activo (nunca expira por timeout)
            handoff_result = await db.execute(
                select(Conversation)
                .where(
                    and_(
                        Conversation.user_id == user.id,
                        Conversation.is_active == True,
                        Conversation.human_handoff_chat_id.isnot(None),
                    )
                )
                .order_by(desc(Conversation.started_at))
                .limit(1)
            )
            conversation = handoff_result.scalar_one_or_none()
            if conversation:
                logger.debug(f"Conversación con handoff activo reutilizada: {conversation.id}")
                return conversation

            # Prioridad 2: conversación activa dentro del timeout normal
            timeout = datetime.utcnow() - timedelta(minutes=settings.SESSION_TIMEOUT_MINUTES)
            result = await db.execute(
                select(Conversation)
                .where(
                    and_(
                        Conversation.user_id == user.id,
                        Conversation.is_active == True,
                        Conversation.started_at > timeout
                    )
                )
                .order_by(desc(Conversation.started_at))
                .limit(1)
            )
            conversation = result.scalar_one_or_none()

            if conversation:
                logger.debug(f"Conversación activa encontrada: {conversation.id}")
                return conversation

        # Crear nueva conversación
        session_identifier = f"{user.user_identifier}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}"
        conversation = Conversation(
            user_id=user.id,
            session_identifier=session_identifier,
            is_active=True
        )
        db.add(conversation)
        await db.flush()
        logger.info(f"✨ Nueva conversación creada: {conversation.id} para usuario {user.user_identifier}")

        await db.commit()
        return conversation

    async def add_message(
        self,
        db: AsyncSession,
        conversation: Conversation,
        user: User,
        role: str,
        content: str,
        channel: str,
        **kwargs
    ) -> Message:
        """
        Agrega un mensaje al historial

        Args:
            db: Sesión de base de datos
            conversation: Conversación a la que pertenece el mensaje
            user: Usuario
            role: Rol del mensaje (user, assistant, system)
            content: Contenido del mensaje
            channel: Canal de comunicación
            **kwargs: Campos adicionales (sentiment_score, crisis_keywords, etc.)

        Returns:
            Mensaje creado
        """
        message = Message(
            conversation_id=conversation.id,
            user_id=user.id,
            role=role,
            content=content,
            channel=channel,
            **kwargs
        )
        db.add(message)

        # Actualizar contadores
        conversation.message_count += 1
        user.total_messages += 1
        user.last_interaction = datetime.utcnow()

        await db.commit()
        await db.refresh(message)

        # Actualizar cache en Redis
        await self._update_cache(user.user_identifier, message)

        logger.debug(f"Mensaje agregado: {role} - {len(content)} caracteres")

        return message

    async def get_conversation_history(
        self,
        db: AsyncSession,
        user_identifier: str,
        limit: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """
        Obtiene el historial de conversación de un usuario

        Args:
            db: Sesión de base de datos
            user_identifier: Identificador del usuario
            limit: Número máximo de mensajes a retornar (None = todos)

        Returns:
            Lista de mensajes en formato dict
        """
        # Intentar obtener desde cache primero
        cached = await self._get_from_cache(user_identifier)
        if cached:
            logger.debug(f"Historial obtenido desde cache: {len(cached)} mensajes")
            if limit:
                return cached[-limit:]
            return cached

        # Si no está en cache, obtener desde BD
        limit_value = limit or settings.MAX_CONTEXT_MESSAGES

        result = await db.execute(
            select(Message)
            .join(User, Message.user_id == User.id)
            .where(User.user_identifier == user_identifier)
            .order_by(desc(Message.timestamp))
            .limit(limit_value)
        )
        messages = result.scalars().all()

        # Convertir a formato dict y ordenar cronológicamente
        history = [
            {
                "role": msg.role,
                "content": msg.content,
                "timestamp": msg.timestamp.isoformat(),
                "sentiment_score": msg.sentiment_score,
            }
            for msg in reversed(messages)
        ]

        # Guardar en cache
        if history:
            await self._set_cache(user_identifier, history)

        logger.debug(f"Historial obtenido desde BD: {len(history)} mensajes")
        return history

    async def get_context_for_llm(
        self,
        db: AsyncSession,
        user_identifier: str,
        limit: Optional[int] = None
    ) -> List[Dict[str, str]]:
        """
        Obtiene el contexto formateado para enviar al LLM

        Args:
            db: Sesión de base de datos
            user_identifier: Identificador del usuario
            limit: Número máximo de mensajes (default: MAX_CONTEXT_MESSAGES)

        Returns:
            Lista de mensajes en formato [{"role": "user", "content": "..."}, ...]
        """
        limit = limit or settings.MAX_CONTEXT_MESSAGES
        history = await self.get_conversation_history(db, user_identifier, limit)

        # Formatear para LLM (solo role y content)
        return [
            {"role": msg["role"], "content": msg["content"]}
            for msg in history
        ]

    async def _get_from_cache(self, user_identifier: str) -> Optional[List[Dict[str, Any]]]:
        """Obtiene el historial desde Redis cache"""
        if not self.redis_client:
            return None

        try:
            cache_key = self._get_cache_key(user_identifier)
            cached_data = await self.redis_client.get(cache_key)

            if cached_data:
                return json.loads(cached_data)
        except Exception as e:
            logger.warning(f"Error obteniendo desde cache: {e}")

        return None

    async def _set_cache(self, user_identifier: str, messages: List[Dict[str, Any]]):
        """Guarda el historial en Redis cache"""
        if not self.redis_client:
            return

        try:
            cache_key = self._get_cache_key(user_identifier)
            await self.redis_client.setex(
                cache_key,
                settings.CONTEXT_CACHE_TTL,
                json.dumps(messages, ensure_ascii=False)
            )
        except Exception as e:
            logger.warning(f"Error guardando en cache: {e}")

    async def _update_cache(self, user_identifier: str, message: Message):
        """Actualiza el cache agregando un nuevo mensaje"""
        if not self.redis_client:
            return

        try:
            cache_key = self._get_cache_key(user_identifier)
            cached_data = await self.redis_client.get(cache_key)

            if cached_data:
                messages = json.loads(cached_data)
            else:
                messages = []

            # Agregar nuevo mensaje
            messages.append({
                "role": message.role,
                "content": message.content,
                "timestamp": message.timestamp.isoformat(),
                "sentiment_score": message.sentiment_score,
            })

            # Mantener solo los últimos N mensajes
            if len(messages) > settings.MAX_CONTEXT_MESSAGES:
                messages = messages[-settings.MAX_CONTEXT_MESSAGES:]

            # Guardar de vuelta en cache
            await self.redis_client.setex(
                cache_key,
                settings.CONTEXT_CACHE_TTL,
                json.dumps(messages, ensure_ascii=False)
            )
        except Exception as e:
            logger.warning(f"Error actualizando cache: {e}")

    async def clear_cache(self, user_identifier: str):
        """Limpia el cache de un usuario específico"""
        if not self.redis_client:
            return

        try:
            cache_key = self._get_cache_key(user_identifier)
            await self.redis_client.delete(cache_key)
            logger.info(f"Cache limpiado para usuario: {user_identifier}")
        except Exception as e:
            logger.warning(f"Error limpiando cache: {e}")

    async def end_conversation(self, db: AsyncSession, conversation: Conversation):
        """Marca una conversación como finalizada"""
        conversation.is_active = False
        conversation.ended_at = datetime.utcnow()
        await db.commit()
        logger.info(f"Conversación finalizada: {conversation.id}")


# Instancia global del context manager
context_manager = ContextManager()


async def get_context_manager() -> ContextManager:
    """
    Obtiene la instancia del context manager
    Útil para dependency injection
    """
    if not context_manager._initialized:
        await context_manager.initialize()
    return context_manager
