"""
ChatVida - EscalationManager
Notificación y transferencia a profesionales de salud mental ante crisis alta/crítica.
Soporta múltiples psicólogos/psiquiatras gestionados desde el dashboard.
"""

import asyncio
from datetime import datetime
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from database.models import User, Conversation, Psychologist
from utils.logger import get_logger

logger = get_logger(__name__)


class EscalationManager:
    """
    Gestiona el escalado a profesionales de salud mental.

    Lógica:
    - crisis=critical → notificación inmediata a todos los profesionales activos
    - crisis=high     → notificación inmediata a todos los profesionales activos
    - crisis≤medium   → sin escalado automático

    Todos los profesionales activos reciben la alerta simultáneamente.
    Quien esté disponible responde — sin turno ni ACK requerido.
    """

    ESCALATION_LEVELS = {"high", "critical"}

    async def check_and_escalate(
        self,
        db: AsyncSession,
        user_identifier: str,
        crisis_level: str,
        last_user_message: str,
        conv_id: str = "",
    ) -> bool:
        """
        Evalúa si corresponde escalar y, de ser así, notifica y registra.

        Returns:
            True si se realizó un escalado.
        """
        if crisis_level not in self.ESCALATION_LEVELS:
            return False

        try:
            user = await self._get_user(db, user_identifier)
            if not user:
                logger.error(f"Usuario no encontrado para escalado: {user_identifier}")
                return False

            conversation = await self._get_active_conversation(db, user.id)

            # Evitar escalados duplicados en la misma conversación
            if conversation and conversation.escalated_to_human:
                logger.info(f"Conversación ya escalada: {user_identifier}")
                return False

            # Marcar como escalada en BD
            if conversation:
                await self._mark_escalated(db, conversation)
                if not conv_id:
                    conv_id = str(conversation.id)

            # Obtener psicólogos activos
            psychologists = await self._get_active_psychologists(db)

            if not psychologists:
                logger.warning(
                    "⚠️ No hay profesionales activos configurados — "
                    "escalado registrado en BD pero sin notificación. "
                    "Agregá profesionales desde el dashboard: http://localhost:18000/dashboard"
                )
                await self._notify_user_no_professional(db, user_identifier, user.channel)
            else:
                # Notificar a todos los profesionales activos en paralelo
                await asyncio.gather(
                    *[
                        self._notify_psychologist(
                            psychologist=p,
                            user_identifier=user_identifier,
                            crisis_level=crisis_level,
                            last_message=last_user_message,
                            channel=user.channel or "unknown",
                            conv_id=conv_id,
                        )
                        for p in psychologists
                    ],
                    return_exceptions=True,
                )
                logger.info(f"Notificados {len(psychologists)} profesional(es)")

            logger.warning(
                f"🚨 ESCALADO [{crisis_level.upper()}] "
                f"usuario={user_identifier} | {last_user_message[:60]}"
            )
            return True

        except Exception as e:
            logger.error(f"Error en escalado: {e}", exc_info=True)
            return False

    async def _get_user(self, db: AsyncSession, user_identifier: str) -> Optional[User]:
        result = await db.execute(
            select(User).where(User.user_identifier == user_identifier)
        )
        return result.scalar_one_or_none()

    async def _get_active_conversation(self, db: AsyncSession, user_id) -> Optional[Conversation]:
        result = await db.execute(
            select(Conversation)
            .where(Conversation.user_id == user_id, Conversation.is_active == True)
            .order_by(Conversation.started_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def _mark_escalated(self, db: AsyncSession, conversation: Conversation):
        conversation.escalated_to_human = True
        conversation.escalation_timestamp = datetime.utcnow()
        await db.commit()

    async def _get_active_psychologists(self, db: AsyncSession) -> List[Psychologist]:
        result = await db.execute(
            select(Psychologist).where(Psychologist.is_active == True)
        )
        return list(result.scalars().all())

    async def _notify_psychologist(
        self,
        psychologist: Psychologist,
        user_identifier: str,
        crisis_level: str,
        last_message: str,
        channel: str,
        conv_id: str = "",
    ):
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup

        urgency = "🚨 URGENTE" if crisis_level == "critical" else "⚠️ ATENCIÓN"
        level_label = "CRISIS CRÍTICA" if crisis_level == "critical" else "CRISIS ALTA"

        text = (
            f"{urgency} — {level_label}\n\n"
            f"📱 Canal: {channel.upper()}\n"
            f"👤 Usuario: {user_identifier}\n"
            f"🕐 Hora: {datetime.now().strftime('%H:%M del %d/%m/%Y')}\n\n"
            f"Último mensaje:\n«{last_message[:300]}»"
        )

        keyboard = None
        if conv_id:
            keyboard = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("🤝 Tomar el chat", callback_data=f"takechat:{conv_id}"),
                    InlineKeyboardButton("📋 Últimos mensajes", callback_data=f"history:{conv_id}"),
                ]
            ])

        try:
            from integrations.telegram import get_telegram_bot
            bot = await get_telegram_bot()
            if bot.application:
                await bot.application.bot.send_message(
                    chat_id=psychologist.telegram_chat_id,
                    text=text,
                    reply_markup=keyboard,
                )
                logger.info(
                    f"✅ Alerta enviada a {psychologist.name} "
                    f"(chat_id={psychologist.telegram_chat_id})"
                )
        except Exception as e:
            logger.error(
                f"Error notificando a {psychologist.name} "
                f"(chat_id={psychologist.telegram_chat_id}): {e}"
            )


    async def _notify_user_no_professional(self, db: AsyncSession, user_identifier: str, channel: str):
        """Cuando no hay psicólogos disponibles, avisa al usuario y le da los números de emergencia."""
        text = (
            "En este momento no tengo a ningún profesional disponible para acompañarte.\n\n"
            "Por favor, comunicate ahora con:\n"
            "📞 135 — Centro de Asistencia al Suicida (gratuito, 24hs)\n"
            "📞 107 — Emergencias médicas\n"
            "📞 911 — Emergencias\n\n"
            "No estás solo/a. Llamar lleva solo un minuto y hay alguien esperando."
        )
        try:
            if channel == "telegram":
                user_id_int = int(user_identifier.replace("tg_", ""))
                from integrations.telegram import get_telegram_bot
                bot = await get_telegram_bot()
                if bot.application:
                    await bot.application.bot.send_message(chat_id=user_id_int, text=text)
                    logger.info(f"Fallback de emergencia enviado a {user_identifier}")
        except Exception as e:
            logger.error(f"Error enviando fallback de emergencia a {user_identifier}: {e}")


# Instancia global
escalation_manager = EscalationManager()


async def get_escalation_manager() -> EscalationManager:
    return escalation_manager
