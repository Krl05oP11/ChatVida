"""
ChatVida - Integración con WhatsApp usando Evolution API
Implementa comunicación bidireccional con WhatsApp usando Evolution API y Baileys
"""

import httpx
import asyncio
from typing import Optional, Dict, Any, List
from datetime import datetime
from uuid import UUID, uuid4

from config import settings
from utils.logger import get_logger
from core.context_manager import get_context_manager
from core.llm_agent import get_llm_agent
from core.escalation import get_escalation_manager
from database import get_db_dependency, get_async_db
from database.models import User, Conversation, Message

logger = get_logger(__name__)


class WhatsAppClient:
    """
    Cliente de WhatsApp para ChatVida usando Evolution API

    Evolution API proporciona una REST API completa para interactuar con WhatsApp
    utilizando el protocolo Baileys (WhatsApp Web).
    """

    def __init__(self):
        self.api_url = settings.EVOLUTION_API_URL
        self.api_key = settings.EVOLUTION_API_KEY
        self.instance_name = settings.EVOLUTION_INSTANCE_NAME
        self._initialized = False
        self._client: Optional[httpx.AsyncClient] = None
        self._instance_id: Optional[str] = None

    async def initialize(self):
        """
        Inicializa el cliente de WhatsApp y verifica la conexión con Evolution API
        """
        try:
            # Crear cliente HTTP
            self._client = httpx.AsyncClient(
                base_url=self.api_url,
                headers={
                    "apikey": self.api_key,
                    "Content-Type": "application/json"
                },
                timeout=30.0
            )

            # Verificar conexión con Evolution API
            await self._check_connection()

            # Verificar o crear instancia
            await self._ensure_instance()

            self._initialized = True
            logger.info("✅ WhatsAppClient inicializado con Evolution API")
            return True

        except Exception as e:
            logger.error(f"❌ Error inicializando WhatsApp client: {e}", exc_info=True)
            return False

    async def _check_connection(self):
        """Verifica que Evolution API esté accesible"""
        try:
            response = await self._client.get("/")
            if response.status_code == 200:
                logger.info("✅ Conexión con Evolution API establecida")
            else:
                raise Exception(f"Evolution API respondió con código {response.status_code}")
        except Exception as e:
            logger.error(f"❌ No se pudo conectar con Evolution API: {e}")
            raise

    async def _ensure_instance(self):
        """Verifica si la instancia existe, si no la crea"""
        try:
            # Verificar si la instancia ya existe
            response = await self._client.get(f"/instance/fetchInstances")

            if response.status_code == 200:
                instances = response.json()

                # Buscar nuestra instancia
                for instance in instances:
                    if instance.get("instance", {}).get("instanceName") == self.instance_name:
                        self._instance_id = instance["instance"]["instanceName"]
                        logger.info(f"✅ Instancia de WhatsApp encontrada: {self.instance_name}")

                        # Verificar estado de conexión
                        connection_state = instance.get("instance", {}).get("state")
                        if connection_state == "open":
                            logger.info("✅ WhatsApp conectado y listo")
                        else:
                            logger.warning(f"⚠️ WhatsApp en estado: {connection_state}")
                            logger.info("💡 Para conectar, escanea el código QR desde la interfaz web")
                        return

                # Si no existe, crear la instancia
                await self._create_instance()
            else:
                logger.error(f"Error obteniendo instancias: {response.status_code}")

        except Exception as e:
            logger.error(f"Error verificando instancia: {e}", exc_info=True)
            raise

    async def _create_instance(self):
        """Crea una nueva instancia de WhatsApp"""
        try:
            payload = {
                "instanceName": self.instance_name,
                "qrcode": True,
                "integration": "WHATSAPP-BAILEYS",
                "webhookUrl": settings.WHATSAPP_WEBHOOK_URL or f"http://chatvida_app:8000/api/whatsapp/webhook",
                "webhookByEvents": False,
                "webhookBase64": False,
                "rejectCall": False,
                "msgCall": "¡Hola! Por favor envíame un mensaje de texto.",
                "groupsIgnore": True,
                "alwaysOnline": True,
                "readMessages": True,
                "readStatus": True,
                "syncFullHistory": False
            }

            response = await self._client.post("/instance/create", json=payload)

            if response.status_code in [200, 201]:
                data = response.json()
                self._instance_id = self.instance_name
                logger.info(f"✅ Instancia de WhatsApp creada: {self.instance_name}")
                logger.info("📱 Para conectar WhatsApp:")
                logger.info(f"   1. Abre en el navegador: {self.api_url.replace('evolution-api', 'localhost').replace('8080', '18080')}/manager")
                logger.info(f"   2. Busca la instancia: {self.instance_name}")
                logger.info("   3. Haz clic en 'Connect' y escanea el código QR con tu teléfono")
                logger.info("   4. WhatsApp > Dispositivos vinculados > Vincular un dispositivo")

                # Obtener QR code si está disponible
                qr_code = data.get("qrcode", {}).get("base64")
                if qr_code:
                    logger.info("📱 Código QR disponible para escanear")

            else:
                logger.error(f"Error creando instancia: {response.status_code} - {response.text}")

        except Exception as e:
            logger.error(f"Error creando instancia de WhatsApp: {e}", exc_info=True)
            raise

    async def start(self):
        """Inicia el cliente de WhatsApp"""
        if not self._initialized:
            await self.initialize()

        logger.info("🚀 Cliente de WhatsApp activo")
        logger.info(f"📱 Panel de administración: {self.api_url.replace('evolution-api', 'localhost').replace('8080', '18080')}/manager")

    async def stop(self):
        """Detiene el cliente de WhatsApp"""
        if self._client:
            await self._client.aclose()
            logger.info("✅ Cliente de WhatsApp detenido")

    async def send_message(self, phone_number: str, message: str) -> bool:
        """
        Envía un mensaje de WhatsApp

        Args:
            phone_number: Número de teléfono en formato internacional (ej: 5491112345678)
            message: Texto del mensaje a enviar

        Returns:
            bool: True si el mensaje se envió correctamente
        """
        try:
            # Asegurar formato correcto del número
            if not phone_number.endswith("@s.whatsapp.net"):
                phone_number = f"{phone_number}@s.whatsapp.net"

            payload = {
                "number": phone_number,
                "text": message
            }

            response = await self._client.post(
                f"/message/sendText/{self.instance_name}",
                json=payload
            )

            if response.status_code == 200:
                logger.info(f"✅ Mensaje enviado a {phone_number}")
                return True
            else:
                logger.error(f"❌ Error enviando mensaje: {response.status_code} - {response.text}")
                return False

        except Exception as e:
            logger.error(f"Error enviando mensaje de WhatsApp: {e}", exc_info=True)
            return False

    async def get_connection_status(self) -> Dict[str, Any]:
        """Obtiene el estado de conexión de la instancia"""
        try:
            response = await self._client.get(f"/instance/connectionState/{self.instance_name}")
            if response.status_code == 200:
                return response.json()
            return {"state": "unknown", "error": f"Status code: {response.status_code}"}
        except Exception as e:
            logger.error(f"Error obteniendo estado de conexión: {e}")
            return {"state": "error", "error": str(e)}

    async def get_qr_code(self) -> Optional[str]:
        """Obtiene el código QR de conexión si está disponible"""
        try:
            response = await self._client.get(f"/instance/qrcode/{self.instance_name}")
            if response.status_code == 200:
                data = response.json()
                return data.get("qrcode", {}).get("base64")
            return None
        except Exception as e:
            logger.error(f"Error obteniendo QR code: {e}")
            return None

    async def handle_incoming_message(self, webhook_data: Dict[str, Any]):
        """
        Procesa un mensaje entrante de WhatsApp

        Args:
            webhook_data: Datos del webhook de Evolution API
        """
        try:
            # Extraer datos del mensaje
            event_type = webhook_data.get("event")

            # Solo procesar mensajes recibidos
            if event_type != "messages.upsert":
                return

            data = webhook_data.get("data", {})
            message_info = data.get("key", {})
            message_data = data.get("message", {})

            # Extraer información del remitente
            remote_jid = message_info.get("remoteJid", "")
            from_me = message_info.get("fromMe", False)

            # Ignorar mensajes propios
            if from_me:
                return

            # Ignorar mensajes de grupos
            if remote_jid.endswith("@g.us"):
                logger.info(f"Mensaje de grupo ignorado: {remote_jid}")
                return

            # Extraer el texto del mensaje
            message_text = None
            if "conversation" in message_data:
                message_text = message_data["conversation"]
            elif "extendedTextMessage" in message_data:
                message_text = message_data["extendedTextMessage"].get("text")

            if not message_text:
                logger.warning("Mensaje sin texto recibido")
                return

            # Extraer número de teléfono
            phone_number = remote_jid.replace("@s.whatsapp.net", "")

            logger.info(f"📱 Mensaje de WhatsApp recibido de {phone_number}: {len(message_text)} caracteres")

            # Procesar el mensaje
            await self._process_message(phone_number, message_text)

        except Exception as e:
            logger.error(f"Error procesando mensaje de WhatsApp: {e}", exc_info=True)

    async def _process_message(self, phone_number: str, message_text: str):
        """
        Procesa un mensaje y genera una respuesta

        Args:
            phone_number: Número de teléfono del usuario
            message_text: Texto del mensaje
        """
        try:
            start_time = datetime.now()

            # Obtener dependencias
            context_manager = await get_context_manager()
            llm_agent = await get_llm_agent()

            # Crear identificador único del usuario
            user_identifier = f"wa_{phone_number}"

            # Obtener o crear usuario en la base de datos
            async with get_async_db() as db:
                user = await self._get_or_create_user(db, user_identifier, phone_number)

                # Detectar nivel de crisis antes de generar respuesta
                crisis_level = await llm_agent.detect_crisis_level(message_text)

                # Guardar mensaje del usuario en BD
                await context_manager.add_message(
                    db=db,
                    user_identifier=user_identifier,
                    role="user",
                    content=message_text,
                    channel="whatsapp",
                    crisis_level=crisis_level,
                )

                # Obtener contexto de la conversación
                context = await context_manager.get_context_for_llm(
                    db=db,
                    user_identifier=user_identifier,
                )

                # Generar respuesta con el LLM
                result = await llm_agent.generate_response(
                    db=db,
                    messages=context,
                    crisis_level=crisis_level,
                )
                response_text = result.get("content", "")

                # Guardar respuesta del asistente en BD
                await context_manager.add_message(
                    db=db,
                    user_identifier=user_identifier,
                    role="assistant",
                    content=response_text,
                    channel="whatsapp",
                )

                # Escalar a profesional si corresponde
                escalation_manager = await get_escalation_manager()
                await escalation_manager.check_and_escalate(
                    db=db,
                    user_identifier=user_identifier,
                    crisis_level=crisis_level,
                    last_user_message=message_text,
                )

                # Enviar respuesta
                success = await self.send_message(phone_number, response_text)

                if success:
                    elapsed_time = (datetime.now() - start_time).total_seconds()
                    logger.info(
                        f"Respuesta enviada ({elapsed_time:.2f}s) crisis={crisis_level}",
                        extra={"user_id": user_identifier, "channel": "whatsapp"}
                    )
                else:
                    logger.error(f"Error enviando respuesta a {user_identifier}")

        except Exception as e:
            logger.error(f"Error procesando mensaje: {e}", exc_info=True)

    async def _get_or_create_user(self, db, user_identifier: str, phone_number: str) -> User:
        """Obtiene o crea un usuario en la base de datos"""
        from sqlalchemy import select

        # Buscar usuario existente
        result = await db.execute(
            select(User).where(User.user_identifier == user_identifier)
        )
        user = result.scalar_one_or_none()

        if not user:
            # Crear nuevo usuario
            user = User(
                user_identifier=user_identifier,
                channel="whatsapp",
                phone_number=phone_number,
                is_active=True,
                consent_research=False  # Por defecto no tiene consentimiento
            )
            db.add(user)
            await db.commit()
            await db.refresh(user)
            logger.info(f"Nuevo usuario de WhatsApp creado: {user_identifier}")
        else:
            # Actualizar última interacción
            user.last_interaction = datetime.utcnow()
            await db.commit()

        return user


# Instancia global
whatsapp_client = WhatsAppClient()


async def get_whatsapp_client() -> WhatsAppClient:
    """Obtiene la instancia del cliente de WhatsApp"""
    return whatsapp_client
