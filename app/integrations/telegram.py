"""
ChatVida - Integración con Telegram
Bot de Telegram para interactuar con usuarios
"""

import asyncio
import base64
import io
from telegram import Update
from telegram.ext import (
    Application,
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

Soy ChatVida, un asistente diseñado para acompañarte en momentos difíciles.

Estoy aquí para:
- Escucharte sin juzgar
- Ayudarte a expresar lo que sientes
- Ofrecerte apoyo emocional

*Importante*: Soy una herramienta experimental de apoyo, no sustituyo la ayuda profesional.

Si necesitas ayuda inmediata:
📞 Teléfono de la Esperanza: 717 003 717
📞 Línea de Atención al Suicidio: 911 385 385
🚨 Emergencias: 112

¿En qué puedo ayudarte hoy?

Comandos disponibles:
/help - Mostrar ayuda
/new - Iniciar nueva conversación
/stats - Ver tus estadísticas
"""
        await update.message.reply_text(welcome_message)

    async def _help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para comando /help"""
        help_message = """
*Comandos disponibles:*

/start - Iniciar conversación
/help - Mostrar esta ayuda
/new - Comenzar una nueva conversación
/stats - Ver tus estadísticas

*Líneas de ayuda profesional:*

📞 Teléfono de la Esperanza: 717 003 717
📞 Línea de Atención al Suicidio: 911 385 385
🚨 Emergencias: 112

*Privacidad:*
Tus conversaciones son confidenciales y se usan solo para mejorar el servicio (con fines de investigación anónimos).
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
        Handler principal para mensajes de texto de usuarios
        """
        user = update.effective_user
        message_text = update.message.text
        user_identifier = f"tg_{user.id}"

        # Logger con contexto
        msg_logger = ChatVidaLogger(
            name=__name__,
            user_id=user_identifier,
            channel="telegram"
        )

        msg_logger.info(f"Mensaje recibido de {user.username}: {len(message_text)} caracteres")

        # Mostrar indicador de "escribiendo..."
        await update.message.chat.send_action("typing")

        async with get_async_db() as db:
            try:
                # Obtener componentes
                context_manager = await get_context_manager()
                llm_agent = await get_llm_agent()

                # Obtener o crear usuario
                db_user = await context_manager.get_or_create_user(
                    db=db,
                    user_identifier=user_identifier,
                    channel="telegram",
                    telegram_user_id=user.id,
                    telegram_username=user.username,
                    first_name=user.first_name,
                    last_name=user.last_name
                )

                # Obtener o crear conversación
                conversation = await context_manager.get_or_create_conversation(
                    db=db,
                    user=db_user
                )

                # Guardar mensaje del usuario
                await context_manager.add_message(
                    db=db,
                    conversation=conversation,
                    user=db_user,
                    role="user",
                    content=message_text,
                    channel="telegram"
                )

                # Obtener contexto
                chat_context = await context_manager.get_context_for_llm(
                    db=db,
                    user_identifier=user_identifier
                )

                # Generar respuesta + detectar crisis en una sola llamada LLM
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

                # Guardar respuesta del asistente
                await context_manager.add_message(
                    db=db,
                    conversation=conversation,
                    user=db_user,
                    role="assistant",
                    content=response["content"],
                    channel="telegram"
                )

                # Escalar a profesional si corresponde
                escalation_mgr = await get_escalation_manager()
                await escalation_mgr.check_and_escalate(
                    db=db,
                    user_identifier=user_identifier,
                    crisis_level=crisis_level,
                    last_user_message=message_text,
                )

                # Enviar respuesta al usuario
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
        user_identifier = f"tg_{user.id}"
        caption = update.message.caption or ""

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

                # Descargar la foto más grande disponible
                photo = update.message.photo[-1]
                tg_file = await context.bot.get_file(photo.file_id)
                buf = io.BytesIO()
                await tg_file.download_to_memory(buf)
                image_b64 = base64.b64encode(buf.getvalue()).decode("utf-8")

                # Guardar mensaje del usuario (caption o placeholder)
                user_text = caption if caption else "[imagen]"
                await context_manager.add_message(
                    db=db, conversation=conversation, user=db_user,
                    role="user", content=user_text, channel="telegram",
                )

                chat_context = await context_manager.get_context_for_llm(
                    db=db, user_identifier=user_identifier
                )
                crisis_level = await llm_agent.detect_crisis_level(caption) if caption else "none"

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
        user_identifier = f"tg_{user.id}"
        msg_logger = ChatVidaLogger(name=__name__, user_id=user_identifier, channel="telegram")
        msg_logger.info(f"Mensaje de voz recibido de {user.username} ({update.message.voice.duration}s)")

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
                await context_manager.add_message(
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


# Instancia global del bot
telegram_bot = TelegramBot()


async def get_telegram_bot() -> TelegramBot:
    """Obtiene la instancia del bot de Telegram"""
    if not telegram_bot.application:
        await telegram_bot.initialize()
    return telegram_bot
