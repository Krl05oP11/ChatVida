"""
ChatVida - Integración con Telegram
Bot de Telegram para interactuar con usuarios
"""

import asyncio
import base64
import io
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes
)
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database.session import get_async_db
from core.context_manager import get_context_manager
from core.llm_agent import get_llm_agent
from core.escalation import get_escalation_manager
from core.voice_transcriber import get_voice_transcriber
from core.tts import text_to_ogg, is_tts_available
from utils.logger import get_logger, ChatVidaLogger

logger = get_logger(__name__)

# psych_chat_id → user_identifier: sesiones de handoff activas en memoria
_active_relays: dict[int, str] = {}

_CRISIS_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "none": 4}


async def _auto_categorize(conv_id):
    """Categoriza una conversación en background usando el LLM y guarda el resultado."""
    try:
        from database.models import Conversation, Message
        from sqlalchemy import select, desc
        from core.llm_agent import get_llm_agent
        async with get_async_db() as db:
            msgs_result = await db.execute(
                select(Message)
                .where(Message.conversation_id == conv_id)
                .order_by(desc(Message.timestamp))
                .limit(20)
            )
            messages = [{"role": m.role, "content": m.content} for m in reversed(msgs_result.scalars().all())]
            agent = await get_llm_agent()
            category = await agent.categorize_conversation(messages)
            conv_result = await db.execute(select(Conversation).where(Conversation.id == conv_id))
            conv = conv_result.scalar_one_or_none()
            if conv and not conv.crisis_category_auto:
                conv.crisis_category_auto = category
                await db.commit()
                logger.info(f"Categoría automática guardada: {category} → conv {conv_id}")
    except Exception as e:
        logger.warning(f"Error en _auto_categorize: {e}")


async def _apply_crisis_to_conversation(
    db,
    conversation,
    crisis_level: str,
    user_message_obj=None,
    raw_text: str = "",
):
    """
    Actualiza crisis_level de la conversación (solo sube, nunca baja),
    guarda keywords detectadas y dispara categorización LLM cuando escala
    a high/critical y aún no tiene crisis_category_auto.
    """
    if crisis_level == "none":
        return
    current_order = _CRISIS_ORDER.get(conversation.crisis_level or "none", 4)
    new_order = _CRISIS_ORDER.get(crisis_level, 4)
    changed = False
    if new_order < current_order:
        conversation.crisis_level = crisis_level
        changed = True
    if user_message_obj is not None and raw_text:
        from core.llm_agent import get_llm_agent
        agent = await get_llm_agent()
        keywords = agent.extract_crisis_keywords(raw_text)
        if keywords:
            user_message_obj.crisis_keywords = keywords
            changed = True
    if changed:
        await db.commit()

    # Categorización automática en background cuando llega a high/critical
    if crisis_level in ("high", "critical") and not conversation.crisis_category_auto:
        asyncio.create_task(_auto_categorize(conversation.id))


class TelegramBot:
    """
    Bot de Telegram para ChatVida

    Maneja:
    - Comandos (/start, /help, /new)
    - Mensajes de usuarios
    - Integración con context manager y LLM
    """

    def __init__(self):
        self.token = settings.TELEGRAM_BOT_TOKEN
        self.application: Application = None
        self._running = False

        if not self.token:
            logger.warning("⚠️ TELEGRAM_BOT_TOKEN no configurado")

    async def initialize(self):
        """Inicializa la aplicación de Telegram"""
        if not self.token:
            logger.error("❌ No se puede inicializar bot de Telegram sin token")
            return False

        try:
            # Crear aplicación
            self.application = Application.builder().token(self.token).build()

            # Registrar handlers
            self.application.add_handler(CommandHandler("start", self._start_command))
            self.application.add_handler(CommandHandler("help", self._help_command))
            self.application.add_handler(CommandHandler("new", self._new_conversation_command))
            self.application.add_handler(CommandHandler("stats", self._stats_command))
            self.application.add_handler(CommandHandler("liberar", self._liberar_command))

            # Callbacks de botones inline (psicólogos)
            self.application.add_handler(CallbackQueryHandler(self._handle_callback_query))

            # Handler para mensajes de texto
            self.application.add_handler(
                MessageHandler(filters.TEXT & ~filters.COMMAND, self._handle_message)
            )

            # Handler para fotos (multimodal Gemma 4)
            self.application.add_handler(
                MessageHandler(filters.PHOTO, self._handle_photo)
            )

            # Handler para mensajes de voz (Whisper → Gemma 4)
            self.application.add_handler(
                MessageHandler(filters.VOICE, self._handle_voice)
            )

            logger.info("✅ Bot de Telegram inicializado")
            return True

        except Exception as e:
            logger.error(f"❌ Error inicializando bot de Telegram: {e}", exc_info=True)
            return False

    async def start(self):
        """Inicia el bot de Telegram"""
        if not self.application:
            if not await self.initialize():
                return

        try:
            logger.info("🚀 Iniciando bot de Telegram...")
            await self.application.initialize()
            await self.application.start()
            await self._restore_relays_from_db()
            await self.application.updater.start_polling()
            self._running = True
            logger.info("✅ Bot de Telegram activo y escuchando")

        except Exception as e:
            logger.error(f"❌ Error iniciando bot: {e}", exc_info=True)

    async def stop(self):
        """Detiene el bot de Telegram"""
        if self.application and self._running:
            logger.info("🛑 Deteniendo bot de Telegram...")
            await self.application.updater.stop()
            await self.application.stop()
            await self.application.shutdown()
            self._running = False
            logger.info("✅ Bot de Telegram detenido")

    # ========================================================================
    # Command Handlers
    # ========================================================================

    async def _start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para comando /start"""
        user = update.effective_user
        logger.info(f"Usuario {user.id} ({user.username}) inició conversación")

        welcome_message = f"""
¡Hola {user.first_name}! 👋

Soy ChatVida, un espacio para escucharte en momentos difíciles.

Estoy aquí para acompañarte, sin juzgar. Si en algún momento lo que sentís supera lo que puedo ofrecerte, voy a conectarte con alguien del equipo.

Si necesitás hablar con alguien ahora mismo:
📞 135 — gratuito, las 24hs
📞 911 — emergencias

¿Cómo estás hoy?
"""
        await update.message.reply_text(welcome_message)

    async def _help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para comando /help"""
        help_message = """
*Comandos disponibles:*

/new — Iniciar una nueva conversación
/stats — Ver tus estadísticas

*Si necesitás ayuda ahora:*

📞 135 — Centro de Asistencia al Suicida (gratuito, 24hs)
📞 911 — Emergencias

*Privacidad:*
Tus conversaciones son confidenciales.
"""
        await update.message.reply_text(help_message, parse_mode="Markdown")

    async def _new_conversation_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para comando /new - Inicia una nueva conversación"""
        user_id = update.effective_user.id
        user_identifier = f"tg_{user_id}"

        async with get_async_db() as db:
            try:
                context_manager = await get_context_manager()

                # Obtener usuario
                user = await context_manager.get_or_create_user(
                    db=db,
                    user_identifier=user_identifier,
                    channel="telegram"
                )

                # Forzar nueva conversación
                conversation = await context_manager.get_or_create_conversation(
                    db=db,
                    user=user,
                    force_new=True
                )

                # Limpiar cache
                await context_manager.clear_cache(user_identifier)

                await update.message.reply_text(
                    "✨ Nueva conversación iniciada. ¿De qué te gustaría hablar?"
                )

                logger.info(f"Nueva conversación iniciada para usuario {user_identifier}")

            except Exception as e:
                logger.error(f"Error en /new: {e}", exc_info=True)
                await update.message.reply_text(
                    "Lo siento, hubo un error al iniciar la conversación. Por favor, intenta de nuevo."
                )

    async def _stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para comando /stats - Muestra estadísticas del usuario"""
        user_id = update.effective_user.id
        user_identifier = f"tg_{user_id}"

        async with get_async_db() as db:
            try:
                from database.models import User, Conversation
                from sqlalchemy import select, func

                # Obtener usuario
                result = await db.execute(
                    select(User).where(User.user_identifier == user_identifier)
                )
                user = result.scalar_one_or_none()

                if not user:
                    await update.message.reply_text("No tengo datos tuyos aún. Envíame un mensaje primero.")
                    return

                # Contar conversaciones
                result = await db.execute(
                    select(func.count(Conversation.id))
                    .where(Conversation.user_id == user.id)
                )
                total_conversations = result.scalar()

                stats_message = f"""
📊 *Tus estadísticas:*

💬 Mensajes totales: {user.total_messages}
🗨️ Conversaciones: {total_conversations}
📅 Primera interacción: {user.created_at.strftime('%Y-%m-%d')}
🕐 Última interacción: {user.last_interaction.strftime('%Y-%m-%d %H:%M')}

¡Gracias por confiar en mí! 🌟
"""
                await update.message.reply_text(stats_message, parse_mode="Markdown")

            except Exception as e:
                logger.error(f"Error en /stats: {e}", exc_info=True)
                await update.message.reply_text("Error obteniendo estadísticas.")

    # ========================================================================
    # Message Handler
    # ========================================================================

    async def _handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """
        Handler principal para mensajes de texto.
        Maneja tres casos:
          1. Psicólogo en relay activo → reenvía su mensaje al usuario en crisis
          2. Usuario en conversación bajo handoff → reenvía al psicólogo, sin LLM
          3. Usuario normal → flujo LLM habitual
        """
        user = update.effective_user
        message_text = update.message.text
        sender_chat_id = user.id

        # ── Caso 1: psicólogo escribiendo en sesión de relay ──────────────────
        # Chequea memoria + DB como fallback (cubre restarts del container)
        relay_target = await self._psych_relay_user(sender_chat_id)
        if relay_target:
            await self._relay_psych_to_user(update, context, sender_chat_id, message_text)
            return

        # ── Casos 2 y 3: mensaje de usuario ──────────────────────────────────
        user_identifier = f"tg_{user.id}"
        msg_logger = ChatVidaLogger(name=__name__, user_id=user_identifier, channel="telegram")
        msg_logger.info(f"Mensaje recibido de {user.username}: {len(message_text)} caracteres")

        await update.message.chat.send_action("typing")

        async with get_async_db() as db:
            try:
                context_manager = await get_context_manager()
                llm_agent = await get_llm_agent()

                db_user = await context_manager.get_or_create_user(
                    db=db,
                    user_identifier=user_identifier,
                    channel="telegram",
                    telegram_user_id=user.id,
                    telegram_username=user.username,
                    first_name=user.first_name,
                    last_name=user.last_name
                )

                conversation = await context_manager.get_or_create_conversation(
                    db=db,
                    user=db_user
                )

                # Guardar mensaje del usuario siempre (sea handoff o LLM)
                user_msg = await context_manager.add_message(
                    db=db,
                    conversation=conversation,
                    user=db_user,
                    role="user",
                    content=message_text,
                    channel="telegram"
                )

                # ── Caso 2a: conversación bajo handoff activo ─────────────────
                if conversation.human_handoff_chat_id:
                    await self._relay_user_to_psych(
                        update=update,
                        psych_chat_id=conversation.human_handoff_chat_id,
                        psych_name=conversation.handoff_psychologist_name or "Psicólogo/a",
                        user_display=user.first_name or user.username or user_identifier,
                        message_text=message_text,
                        context=context,
                    )
                    return

                # ── Caso 2b: escalada pero psicólogo aún no tomó el chat ──────
                if conversation.escalated_to_human:
                    await update.message.reply_text(
                        "El profesional está en camino. Por favor aguardá un momento. 💙"
                    )
                    return

                # ── Caso 3: flujo LLM normal ──────────────────────────────────
                chat_context = await context_manager.get_context_for_llm(
                    db=db,
                    user_identifier=user_identifier
                )

                response = await llm_agent.generate_response_unified(
                    db=db,
                    messages=chat_context,
                )
                crisis_level = response.get("crisis_level", "none")

                if not response.get("success"):
                    await update.message.reply_text(
                        "Lo siento, estoy teniendo dificultades técnicas. Por favor, intenta de nuevo en un momento."
                    )
                    return

                if crisis_level in ("high", "critical"):
                    msg_logger.warning(f"⚠️ Crisis nivel {crisis_level} detectado")

                await _apply_crisis_to_conversation(
                    db, conversation, crisis_level, user_msg, message_text
                )

                await context_manager.add_message(
                    db=db,
                    conversation=conversation,
                    user=db_user,
                    role="assistant",
                    content=response["content"],
                    channel="telegram"
                )

                escalation_mgr = await get_escalation_manager()
                await escalation_mgr.check_and_escalate(
                    db=db,
                    user_identifier=user_identifier,
                    crisis_level=crisis_level,
                    last_user_message=message_text,
                    conv_id=str(conversation.id),
                )

                await update.message.reply_text(response["content"])
                msg_logger.info(f"Respuesta enviada ({response.get('elapsed_time', 0):.2f}s)")

            except Exception as e:
                msg_logger.error(f"Error procesando mensaje: {e}", exc_info=True)
                await update.message.reply_text(
                    "Lo siento, he encontrado un error procesando tu mensaje. Por favor, intenta de nuevo."
                )


    async def _handle_photo(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """
        Handler para imágenes. Descarga la foto y la analiza con Gemma 4 (multimodal).
        El caption opcional se usa como texto del mensaje.
        """
        user = update.effective_user
        sender_chat_id = user.id
        user_identifier = f"tg_{user.id}"
        caption = update.message.caption or ""

        # Psicólogo en relay: fotos no se reenvían, solo texto
        if await self._psych_relay_user(sender_chat_id):
            await update.message.reply_text("Solo texto en modo de atención directa.")
            return

        msg_logger = ChatVidaLogger(name=__name__, user_id=user_identifier, channel="telegram")
        msg_logger.info(f"Foto recibida de {user.username} (caption: {len(caption)} chars)")

        await update.message.chat.send_action("typing")

        async with get_async_db() as db:
            try:
                context_manager = await get_context_manager()
                llm_agent = await get_llm_agent()

                db_user = await context_manager.get_or_create_user(
                    db=db,
                    user_identifier=user_identifier,
                    channel="telegram",
                    telegram_user_id=user.id,
                    telegram_username=user.username,
                    first_name=user.first_name,
                    last_name=user.last_name,
                )
                conversation = await context_manager.get_or_create_conversation(db=db, user=db_user)

                # Usuario en handoff: notificar al psicólogo y no llamar al LLM
                if conversation.human_handoff_chat_id or conversation.escalated_to_human:
                    user_text = caption if caption else "[imagen]"
                    await context_manager.add_message(
                        db=db, conversation=conversation, user=db_user,
                        role="user", content=user_text, channel="telegram",
                    )
                    if conversation.human_handoff_chat_id:
                        await self._relay_user_to_psych(
                            update=update,
                            psych_chat_id=conversation.human_handoff_chat_id,
                            psych_name=conversation.handoff_psychologist_name or "Psicólogo/a",
                            user_display=user.first_name or user.username or user_identifier,
                            message_text=f"[imagen] {caption}".strip(),
                            context=context,
                        )
                    else:
                        await update.message.reply_text("El profesional está en camino. Por favor aguardá un momento. 💙")
                    return

                # Descargar la foto más grande disponible
                photo = update.message.photo[-1]
                tg_file = await context.bot.get_file(photo.file_id)
                buf = io.BytesIO()
                await tg_file.download_to_memory(buf)
                image_b64 = base64.b64encode(buf.getvalue()).decode("utf-8")

                # Guardar mensaje del usuario (caption o placeholder)
                user_text = caption if caption else "[imagen]"
                user_msg = await context_manager.add_message(
                    db=db, conversation=conversation, user=db_user,
                    role="user", content=user_text, channel="telegram",
                )

                chat_context = await context_manager.get_context_for_llm(
                    db=db, user_identifier=user_identifier
                )
                crisis_level = await llm_agent.detect_crisis_level(caption) if caption else "none"

                await _apply_crisis_to_conversation(
                    db, conversation, crisis_level, user_msg, caption
                )

                response = await llm_agent.generate_response_with_image(
                    db=db,
                    messages=chat_context,
                    image_base64=image_b64,
                    caption=caption or None,
                    crisis_level=crisis_level,
                )

                await context_manager.add_message(
                    db=db, conversation=conversation, user=db_user,
                    role="assistant", content=response["content"], channel="telegram",
                )

                escalation_mgr = await get_escalation_manager()
                await escalation_mgr.check_and_escalate(
                    db=db, user_identifier=user_identifier,
                    crisis_level=crisis_level, last_user_message=user_text,
                )

                await update.message.reply_text(response["content"])
                msg_logger.info(f"Respuesta a foto enviada ({response.get('elapsed_time', 0):.2f}s)")

            except Exception as e:
                msg_logger.error(f"Error procesando foto: {e}", exc_info=True)
                await update.message.reply_text(
                    "No pude procesar la imagen. ¿Podés contarme con palabras lo que querés compartir?"
                )


    async def _handle_voice(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """
        Handler para mensajes de voz.
        Flujo: OGG/Opus → Whisper (transcripción) → Gemma 4 (análisis emocional + respuesta).
        """
        user = update.effective_user
        sender_chat_id = user.id
        user_identifier = f"tg_{user.id}"
        msg_logger = ChatVidaLogger(name=__name__, user_id=user_identifier, channel="telegram")
        msg_logger.info(f"Mensaje de voz recibido de {user.username} ({update.message.voice.duration}s)")

        # Psicólogo en relay: audios no se reenvían
        if await self._psych_relay_user(sender_chat_id):
            await update.message.reply_text("Solo texto en modo de atención directa.")
            return

        await update.message.chat.send_action("typing")

        # Avisar al usuario que estamos procesando
        processing_msg = await update.message.reply_text(
            "🎙️ Escuchando tu mensaje de voz..."
        )

        async with get_async_db() as db:
            try:
                context_manager = await get_context_manager()
                llm_agent = await get_llm_agent()
                transcriber = await get_voice_transcriber()

                db_user = await context_manager.get_or_create_user(
                    db=db,
                    user_identifier=user_identifier,
                    channel="telegram",
                    telegram_user_id=user.id,
                    telegram_username=user.username,
                    first_name=user.first_name,
                    last_name=user.last_name,
                )
                conversation = await context_manager.get_or_create_conversation(db=db, user=db_user)

                # Usuario en handoff: notificar al psicólogo sin llamar al LLM
                if conversation.human_handoff_chat_id or conversation.escalated_to_human:
                    await context_manager.add_message(
                        db=db, conversation=conversation, user=db_user,
                        role="user", content="[mensaje de voz]", channel="telegram",
                    )
                    await processing_msg.delete()
                    if conversation.human_handoff_chat_id:
                        await self._relay_user_to_psych(
                            update=update,
                            psych_chat_id=conversation.human_handoff_chat_id,
                            psych_name=conversation.handoff_psychologist_name or "Psicólogo/a",
                            user_display=user.first_name or user.username or user_identifier,
                            message_text="[mensaje de voz]",
                            context=context,
                        )
                    else:
                        await update.message.reply_text("El profesional está en camino. Por favor aguardá un momento. 💙")
                    return

                # Descargar el audio OGG de Telegram
                tg_file = await context.bot.get_file(update.message.voice.file_id)
                buf = io.BytesIO()
                await tg_file.download_to_memory(buf)
                audio_bytes = buf.getvalue()

                # Transcribir con Whisper
                await update.message.chat.send_action("typing")
                transcription = await transcriber.transcribe(audio_bytes)

                if not transcription:
                    await processing_msg.delete()
                    await update.message.reply_text(
                        "No pude entender el audio. ¿Podés repetirlo o escribirme lo que querías decir?"
                    )
                    return

                msg_logger.info(f"Transcripción: '{transcription[:80]}...'")

                # Guardar el texto transcripto como mensaje del usuario
                user_msg = await context_manager.add_message(
                    db=db, conversation=conversation, user=db_user,
                    role="user", content=transcription, channel="telegram",
                )

                chat_context = await context_manager.get_context_for_llm(
                    db=db, user_identifier=user_identifier
                )

                # Detectar crisis + generar respuesta en una sola llamada LLM
                # voice_context=True añade el tag de tono emocional al último mensaje
                response = await llm_agent.generate_response_unified(
                    db=db,
                    messages=chat_context,
                    voice_context=True,
                )
                crisis_level = response.get("crisis_level", "none")

                if crisis_level in ("high", "critical"):
                    msg_logger.warning(f"⚠️ Crisis nivel {crisis_level} en mensaje de voz")

                await _apply_crisis_to_conversation(
                    db, conversation, crisis_level, user_msg, transcription
                )

                # Guardar en DB + generar TTS en paralelo (ahorra ~2s)
                escalation_mgr = await get_escalation_manager()
                tts_task = asyncio.create_task(text_to_ogg(response["content"]))

                await context_manager.add_message(
                    db=db, conversation=conversation, user=db_user,
                    role="assistant", content=response["content"], channel="telegram",
                )
                await escalation_mgr.check_and_escalate(
                    db=db, user_identifier=user_identifier,
                    crisis_level=crisis_level, last_user_message=transcription,
                )

                # Enviar texto y esperar audio
                await processing_msg.delete()
                await update.message.reply_text(response["content"])

                ogg_bytes = await tts_task
                if ogg_bytes:
                    await update.message.reply_voice(io.BytesIO(ogg_bytes))

                msg_logger.info(
                    f"Respuesta a voz enviada | crisis={crisis_level} | "
                    f"{response.get('elapsed_time', 0):.2f}s"
                )

            except Exception as e:
                msg_logger.error(f"Error procesando mensaje de voz: {e}", exc_info=True)
                await processing_msg.delete()
                await update.message.reply_text(
                    "Tuve un problema procesando tu mensaje de voz. ¿Podés escribirme lo que querías decir?"
                )


    # ========================================================================
    # Handoff — relay psicólogo ↔ usuario
    # ========================================================================

    async def _restore_relays_from_db(self):
        """Repuebla _active_relays desde la DB al iniciar (recovery tras restart)."""
        try:
            async with get_async_db() as db:
                from database.models import Conversation, User
                from sqlalchemy import select
                result = await db.execute(
                    select(Conversation.human_handoff_chat_id, User.user_identifier)
                    .join(User, Conversation.user_id == User.id)
                    .where(Conversation.is_active == True)
                    .where(Conversation.human_handoff_chat_id.isnot(None))
                    .where(Conversation.human_handoff_chat_id != -1)
                )
                for chat_id, user_id in result.all():
                    _active_relays[chat_id] = user_id
            if _active_relays:
                logger.info(f"✅ Relays restaurados desde DB: {list(_active_relays.keys())}")
        except Exception as e:
            logger.error(f"Error restaurando relays desde DB: {e}")

    async def _psych_relay_user(self, sender_chat_id: int) -> str | None:
        """
        Devuelve el user_identifier de la persona en crisis si el sender es un
        psicólogo con relay activo. Chequea primero el dict en memoria y luego
        la DB como fallback (cubre restarts del container).
        """
        # Camino rápido: dict en memoria
        if sender_chat_id in _active_relays:
            return _active_relays[sender_chat_id]

        # Fallback DB: cubre el caso de restart con handoff activo en DB
        try:
            async with get_async_db() as db:
                from database.models import Conversation, User
                from sqlalchemy import select
                result = await db.execute(
                    select(User.user_identifier)
                    .join(Conversation, Conversation.user_id == User.id)
                    .where(Conversation.human_handoff_chat_id == sender_chat_id)
                    .where(Conversation.is_active == True)
                    .limit(1)
                )
                user_identifier = result.scalar_one_or_none()
                if user_identifier:
                    _active_relays[sender_chat_id] = user_identifier  # restaurar caché
                    logger.info(f"Relay restaurado desde DB para psych {sender_chat_id}")
                    return user_identifier
        except Exception as e:
            logger.error(f"Error en fallback DB para relay: {e}")
        return None

    async def _handle_callback_query(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Maneja los botones inline de las alertas de escalación."""
        query = update.callback_query
        await query.answer()

        data = query.data or ""
        psych_chat_id = update.effective_user.id
        psych_name = update.effective_user.full_name or "Psicólogo/a"

        if data.startswith("takechat:"):
            conv_id_str = data.split(":", 1)[1]
            await self._take_chat(query, psych_chat_id, psych_name, conv_id_str)

        elif data.startswith("history:"):
            conv_id_str = data.split(":", 1)[1]
            await self._send_history(query, conv_id_str)

    async def _take_chat(self, query, psych_chat_id: int, psych_name: str, conv_id_str: str):
        """El psicólogo toma el control de una conversación en crisis."""
        from uuid import UUID
        try:
            uid = UUID(conv_id_str)
        except ValueError:
            await query.message.reply_text("❌ ID de conversación inválido.")
            return

        async with get_async_db() as db:
            from database.models import Conversation, User
            from sqlalchemy import select

            result = await db.execute(
                select(Conversation, User)
                .join(User, Conversation.user_id == User.id)
                .where(Conversation.id == uid)
            )
            row = result.first()
            if not row:
                await query.message.reply_text("❌ Conversación no encontrada.")
                return

            conv, user = row

            if conv.human_handoff_chat_id:
                await query.message.reply_text(
                    f"⚠️ Este chat ya fue tomado por otro profesional."
                )
                return

            # Registrar handoff en DB y en memoria
            conv.human_handoff_chat_id = psych_chat_id
            conv.handoff_psychologist_name = psych_name
            await db.commit()
            _active_relays[psych_chat_id] = user.user_identifier

            user_display = user.telegram_username or user.phone_number or user.user_identifier

            # Notificar al psicólogo con urgencia de responder de inmediato
            await query.message.reply_text(
                f"✅ *Chat tomado — respondé AHORA*\n\n"
                f"La persona está esperando tu mensaje.\n"
                f"Escribí normalmente para responderle — tus mensajes llegan directamente a *{user_display}*.\n\n"
                f"Ejemplo de primer mensaje:\n"
                f"_\"Hola, soy {psych_name}. Estoy aquí con vos. ¿Cómo estás en este momento?\"_\n\n"
                f"Enviá /liberar cuando termines la atención.",
                parse_mode="Markdown",
            )

            # Notificar al usuario en crisis
            try:
                tg_user_id = int(user.user_identifier.replace("tg_", ""))
                await query.get_bot().send_message(
                    chat_id=tg_user_id,
                    text=(
                        f"👨‍⚕️ *{psych_name}* (humano) se ha unido para acompañarte.\n"
                        "Estás hablando ahora directamente con un profesional. 💙"
                    ),
                    parse_mode="Markdown",
                )
            except Exception as e:
                logger.error(f"Error notificando al usuario sobre handoff: {e}")

            logger.info(f"Handoff iniciado: {psych_name} tomó chat de {user.user_identifier}")

    async def _send_history(self, query, conv_id_str: str):
        """Envía los últimos 8 mensajes de la conversación al psicólogo."""
        from uuid import UUID
        try:
            uid = UUID(conv_id_str)
        except ValueError:
            await query.message.reply_text("❌ ID inválido.")
            return

        async with get_async_db() as db:
            from database.models import Message, Conversation, User
            from sqlalchemy import select

            result = await db.execute(
                select(Conversation, User)
                .join(User, Conversation.user_id == User.id)
                .where(Conversation.id == uid)
            )
            row = result.first()
            if not row:
                await query.message.reply_text("Conversación no encontrada.")
                return
            conv, user = row

            msg_result = await db.execute(
                select(Message)
                .where(Message.conversation_id == uid, Message.role != "system")
                .order_by(Message.timestamp.desc())
                .limit(8)
            )
            messages = list(reversed(msg_result.scalars().all()))

        if not messages:
            await query.message.reply_text("Sin mensajes aún.")
            return

        user_display = user.telegram_username or user.user_identifier
        lines = [f"📋 *Últimos mensajes de {user_display}:*\n"]
        for m in messages:
            ts = m.timestamp.strftime("%H:%M") if m.timestamp else ""
            role = "👤" if m.role == "user" else "🤖"
            lines.append(f"{role} [{ts}] {m.content[:200]}")
        await query.message.reply_text("\n".join(lines), parse_mode="Markdown")

    async def _relay_user_to_psych(
        self,
        update: Update,
        psych_chat_id: int,
        psych_name: str,
        user_display: str,
        message_text: str,
        context: ContextTypes.DEFAULT_TYPE,
    ):
        """Reenvía un mensaje del usuario en crisis al psicólogo que tomó el chat."""
        try:
            await context.bot.send_message(
                chat_id=psych_chat_id,
                text=f"👤 *{user_display}:*\n{message_text}",
                parse_mode="Markdown",
            )
            # Confirmar recepción al usuario
            await update.message.reply_text("✉️ Mensaje enviado al profesional.")
        except Exception as e:
            logger.error(f"Error en relay usuario→psicólogo: {e}")
            await update.message.reply_text(
                "Hubo un problema enviando tu mensaje. Por favor intentá de nuevo."
            )

    async def _relay_psych_to_user(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        psych_chat_id: int,
        message_text: str,
    ):
        """Reenvía la respuesta del psicólogo al usuario en crisis y la guarda en DB."""
        user_identifier = await self._psych_relay_user(psych_chat_id)
        if not user_identifier:
            return

        async with get_async_db() as db:
            from database.models import User, Conversation, Message
            from sqlalchemy import select
            import uuid

            user_result = await db.execute(
                select(User).where(User.user_identifier == user_identifier)
            )
            db_user = user_result.scalar_one_or_none()
            if not db_user:
                return

            conv_result = await db.execute(
                select(Conversation)
                .where(Conversation.user_id == db_user.id, Conversation.is_active == True)
                .order_by(Conversation.started_at.desc())
                .limit(1)
            )
            conv = conv_result.scalar_one_or_none()

            psych_name = update.effective_user.full_name or "Psicólogo/a"

            # Guardar en DB como mensaje del asistente con metadata de handoff
            if conv:
                from core.context_manager import get_context_manager
                ctx_mgr = await get_context_manager()
                await ctx_mgr.add_message(
                    db=db, conversation=conv, user=db_user,
                    role="assistant", content=message_text, channel="telegram",
                    extra_metadata={"handoff": True, "psychologist_name": psych_name},
                )

        # Enviar al usuario
        try:
            tg_user_id = int(user_identifier.replace("tg_", ""))
            await context.bot.send_message(
                chat_id=tg_user_id,
                text=f"👨‍⚕️ *{psych_name}:*\n{message_text}",
                parse_mode="Markdown",
            )
            await update.message.reply_text("✅ Enviado.")
        except Exception as e:
            logger.error(f"Error en relay psicólogo→usuario: {e}")
            await update.message.reply_text("❌ No pude enviar el mensaje al usuario.")

    async def _liberar_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """El psicólogo libera el chat — ChatVida retoma el control."""
        psych_chat_id = update.effective_user.id

        if psych_chat_id not in _active_relays:
            await update.message.reply_text("No tenés ningún chat activo en este momento.")
            return

        user_identifier = _active_relays.pop(psych_chat_id)

        async with get_async_db() as db:
            from database.models import User, Conversation
            from sqlalchemy import select

            user_result = await db.execute(
                select(User).where(User.user_identifier == user_identifier)
            )
            db_user = user_result.scalar_one_or_none()

            if db_user:
                conv_result = await db.execute(
                    select(Conversation)
                    .where(Conversation.user_id == db_user.id, Conversation.is_active == True)
                    .order_by(Conversation.started_at.desc())
                    .limit(1)
                )
                conv = conv_result.scalar_one_or_none()
                if conv:
                    conv.human_handoff_chat_id = None
                    conv.handoff_psychologist_name = None
                    await db.commit()

        await update.message.reply_text(
            "✅ Chat liberado. ChatVida retoma la conversación automáticamente."
        )

        # Notificar al usuario
        try:
            tg_user_id = int(user_identifier.replace("tg_", ""))
            await context.bot.send_message(
                chat_id=tg_user_id,
                text=(
                    "La sesión con el profesional ha finalizado. "
                    "Seguís conectado/a conmigo, ChatVida. 💙\n"
                    "¿Cómo te sentís ahora?"
                ),
            )
        except Exception as e:
            logger.error(f"Error notificando fin de handoff al usuario: {e}")

        logger.info(f"Handoff liberado: psych {psych_chat_id} → {user_identifier}")


# Instancia global del bot
telegram_bot = TelegramBot()


async def get_telegram_bot() -> TelegramBot:
    """Obtiene la instancia del bot de Telegram"""
    if not telegram_bot.application:
        await telegram_bot.initialize()
    return telegram_bot
