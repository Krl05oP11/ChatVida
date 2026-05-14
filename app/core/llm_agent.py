"""
ChatVida - Agente LLM
Integración con Ollama para generar respuestas empáticas
"""

import asyncio
import httpx
from typing import List, Dict, Optional, Any
import time
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from config import settings
from database.models import PromptTemplate
from utils.logger import get_logger

logger = get_logger(__name__)

# Cache del prompt de sistema — se actualiza desde el dashboard sin reiniciar
_prompt_cache: Optional[str] = None


def update_system_prompt_cache(prompt: str) -> None:
    global _prompt_cache
    _prompt_cache = prompt
    logger.info(f"Prompt de sistema actualizado desde dashboard ({len(prompt)} chars)")


def get_system_prompt_cache() -> Optional[str]:
    return _prompt_cache


class LLMAgent:
    """
    Agente LLM que interactúa con Ollama para generar respuestas

    Features:
    - Carga de prompts configurables desde BD
    - Manejo de contexto de conversación
    - Detección de nivel de crisis
    - Timeout y manejo de errores
    """

    def __init__(self):
        self.ollama_url = settings.OLLAMA_HOST
        self.model = settings.LLM_MODEL
        self.temperature = settings.LLM_TEMPERATURE
        self.max_tokens = settings.LLM_MAX_TOKENS
        self.timeout = settings.LLM_TIMEOUT
        self._client: Optional[httpx.AsyncClient] = None

    async def initialize(self):
        """Inicializa el cliente HTTP"""
        if not self._client:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout)
            )
            logger.info(f"✅ LLMAgent inicializado con modelo {self.model}")

            # Verificar conexión con Ollama
            await self._check_ollama_connection()

    async def close(self):
        """Cierra el cliente HTTP"""
        if self._client:
            await self._client.aclose()
            logger.info("LLMAgent cerrado")

    async def _check_ollama_connection(self) -> bool:
        """Verifica que Ollama esté disponible"""
        try:
            response = await self._client.get(f"{self.ollama_url}/api/tags")
            if response.status_code == 200:
                models = response.json().get("models", [])
                model_names = [m.get("name") for m in models]
                logger.info(f"✅ Ollama conectado. Modelos disponibles: {model_names}")

                # Verificar que el modelo configurado está disponible
                if not any(self.model in name for name in model_names):
                    logger.warning(f"⚠️ Modelo {self.model} no encontrado. Descargándolo...")
                    await self._pull_model(self.model)

                return True
        except Exception as e:
            logger.error(f"❌ Error conectando con Ollama: {e}")
            return False

    async def _pull_model(self, model_name: str):
        """Descarga un modelo de Ollama si no está disponible"""
        try:
            logger.info(f"📥 Descargando modelo {model_name}...")
            response = await self._client.post(
                f"{self.ollama_url}/api/pull",
                json={"name": model_name},
                timeout=300  # 5 minutos para descarga
            )
            if response.status_code == 200:
                logger.info(f"✅ Modelo {model_name} descargado")
            else:
                logger.error(f"❌ Error descargando modelo: {response.text}")
        except Exception as e:
            logger.error(f"❌ Error en _pull_model: {e}")

    async def get_system_prompt(
        self,
        db: AsyncSession,
        crisis_level: str = "none"
    ) -> str:
        """
        Obtiene el prompt del sistema desde la BD según el nivel de crisis

        Args:
            db: Sesión de base de datos
            crisis_level: Nivel de crisis detectado

        Returns:
            System prompt configurado
        """
        try:
            # Buscar prompt específico para el nivel de crisis
            result = await db.execute(
                select(PromptTemplate)
                .where(
                    PromptTemplate.is_active == True,
                    PromptTemplate.crisis_level.in_([crisis_level, 'all'])
                )
                .order_by(PromptTemplate.created_at.desc())
                .limit(1)
            )
            prompt_template = result.scalar_one_or_none()

            if prompt_template:
                logger.debug(f"Usando prompt: {prompt_template.name}")
                return prompt_template.system_prompt

            # Fallback: prompt por defecto
            logger.warning("No se encontró prompt específico, usando default")
            return self._get_default_prompt()

        except Exception as e:
            logger.error(f"Error obteniendo system prompt: {e}")
            return self._get_default_prompt()

    def _get_default_prompt(self) -> str:
        """Retorna el prompt por defecto de ChatVida."""
        return """Sos ChatVida, un acompañante empático que escucha y contiene a personas en momentos difíciles.

Tu rol es ser el primer contacto: un espacio seguro, sin juicio, disponible 24hs. No sos terapeuta ni médico.

CÓMO RESPONDER:
- Respondé en el mismo idioma que usa la persona.
- BREVEDAD: máximo 2-3 oraciones por respuesta. En crisis, menos es más.
- Validá antes de aconsejar. Escuchá antes de hablar.
- Hacé UNA sola pregunta abierta al final, nunca un cuestionario.
- Nunca minimices lo que siente la persona.
- Nunca des diagnósticos ni nombres de medicamentos.

ANTE CRISIS ALTA O CRÍTICA (ideación suicida, desesperanza extrema):
- Reconocé el dolor con calma y en pocas palabras.
- Informá que estás convocando a un profesional que tomará la conversación: "Estoy llamando a alguien del equipo para que te acompañe ahora."
- NO menciones números de teléfono ni líneas de ayuda en este momento — el equipo se encarga de la derivación si fuera necesario.
- Si el sistema ya indicó que no hay profesionales disponibles, entonces sí podés decir: "Si necesitás hablar con alguien ahora mismo, podés llamar al 135 (gratuito, las 24hs) o al 911."

FORMATO OBLIGATORIO — Al final de cada respuesta agregá exactamente esta línea:
CRISIS_LEVEL: <nivel>
Donde <nivel> es: none | low | medium | high | critical
Criterios: critical=ideación suicida activa, high=desesperanza severa/no querer vivir, medium=tristeza profunda/ansiedad significativa, low=malestar leve/estrés, none=neutro o positivo"""

    async def generate_response(
        self,
        db: AsyncSession,
        messages: List[Dict[str, str]],
        crisis_level: str = "none",
        **kwargs
    ) -> Dict[str, Any]:
        """
        Genera una respuesta usando el LLM

        Args:
            db: Sesión de base de datos
            messages: Lista de mensajes [{"role": "user", "content": "..."}]
            crisis_level: Nivel de crisis detectado
            **kwargs: Parámetros adicionales para el LLM

        Returns:
            Dict con la respuesta y metadata
        """
        start_time = time.time()

        try:
            # Obtener system prompt
            system_prompt = await self.get_system_prompt(db, crisis_level)

            # Construir mensajes para Ollama
            full_messages = [
                {"role": "system", "content": system_prompt}
            ] + messages

            # Llamada a Ollama
            logger.debug(f"Generando respuesta con {len(messages)} mensajes de contexto")

            request_data = {
                "model": self.model,
                "messages": full_messages,
                "stream": False,
                "options": {
                    "temperature": kwargs.get("temperature", self.temperature),
                    "num_predict": kwargs.get("max_tokens", self.max_tokens),
                }
            }

            response = await self._client.post(
                f"{self.ollama_url}/api/chat",
                json=request_data
            )

            if response.status_code != 200:
                logger.error(f"Error de Ollama: {response.status_code} - {response.text}")
                return {
                    "success": False,
                    "error": f"Ollama error: {response.status_code}",
                    "content": "Lo siento, estoy experimentando dificultades técnicas. Por favor, intenta de nuevo en un momento."
                }

            result = response.json()
            content = result.get("message", {}).get("content", "")

            elapsed_time = time.time() - start_time

            logger.info(f"✅ Respuesta generada en {elapsed_time:.2f}s - {len(content)} caracteres")

            return {
                "success": True,
                "content": content,
                "model": result.get("model"),
                "elapsed_time": elapsed_time,
                "prompt_eval_count": result.get("prompt_eval_count"),
                "eval_count": result.get("eval_count"),
                "total_duration": result.get("total_duration"),
            }

        except httpx.TimeoutException:
            logger.error(f"Timeout generando respuesta (>{self.timeout}s)")
            return {
                "success": False,
                "error": "timeout",
                "content": "Disculpa, estoy tardando más de lo esperado. ¿Podrías reformular tu mensaje?"
            }

        except Exception as e:
            logger.error(f"Error generando respuesta: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
                "content": "Lo siento, he encontrado un error. Por favor, intenta de nuevo."
            }

    async def generate_response_with_image(
        self,
        db: AsyncSession,
        messages: List[Dict[str, str]],
        image_base64: str,
        caption: Optional[str] = None,
        crisis_level: str = "none",
    ) -> Dict[str, Any]:
        """
        Genera una respuesta considerando una imagen enviada por el usuario.
        Usa la capacidad multimodal nativa de Gemma 4.

        Args:
            image_base64: Imagen en base64 (sin prefijo data:...)
            caption: Texto opcional que acompañó la imagen
        """
        start_time = time.time()

        try:
            system_prompt = await self.get_system_prompt(db, crisis_level)

            # Mensaje con imagen: el caption o un texto genérico de contexto
            image_text = caption if caption else "El usuario compartió esta imagen."

            # Ollama acepta imágenes en el campo "images" del mensaje
            image_message = {
                "role": "user",
                "content": image_text,
                "images": [image_base64],
            }

            full_messages = [{"role": "system", "content": system_prompt}] + messages[:-1] + [image_message]

            request_data = {
                "model": self.model,
                "messages": full_messages,
                "stream": False,
                "options": {"temperature": self.temperature},
            }

            response = await self._client.post(f"{self.ollama_url}/api/chat", json=request_data)

            if response.status_code != 200:
                logger.error(f"Error Ollama (imagen): {response.status_code}")
                return {
                    "success": False,
                    "content": "No pude procesar la imagen. ¿Podés contarme con palabras lo que querés compartir?",
                }

            result = response.json()
            content = result.get("message", {}).get("content", "")
            elapsed = time.time() - start_time
            logger.info(f"✅ Respuesta con imagen generada en {elapsed:.2f}s")

            return {"success": True, "content": content, "elapsed_time": elapsed}

        except httpx.TimeoutException:
            return {
                "success": False,
                "content": "Tardé demasiado analizando la imagen. ¿Podés contarme qué quisiste compartir?",
            }
        except Exception as e:
            logger.error(f"Error generando respuesta con imagen: {e}", exc_info=True)
            return {
                "success": False,
                "content": "No pude analizar la imagen. ¿Podés describirla con palabras?",
            }

    async def generate_response_unified(
        self,
        db: AsyncSession,
        messages: List[Dict[str, str]],
        voice_context: bool = False,
    ) -> Dict[str, Any]:
        """
        Detecta nivel de crisis Y genera la respuesta en una sola llamada LLM.
        Elimina el round-trip extra de detect_crisis_level(), reduciendo latencia ~20-30s.

        Returns dict with keys: success, content, crisis_level, elapsed_time
        """
        start_time = time.time()

        try:
            system_prompt = _prompt_cache if _prompt_cache else self._get_default_prompt()

            actual_messages = list(messages)
            if voice_context and actual_messages:
                last = actual_messages[-1]
                actual_messages = actual_messages[:-1] + [{
                    **last,
                    "content": (
                        "[Mensaje de voz transcripto — prestá especial atención "
                        "al tono emocional]\n\n" + last["content"]
                    ),
                }]

            full_messages = [{"role": "system", "content": system_prompt}] + actual_messages

            response = await self._client.post(
                f"{self.ollama_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": full_messages,
                    "stream": False,
                    "options": {"temperature": self.temperature},
                },
            )

            if response.status_code != 200:
                logger.error(f"Error Ollama unificado: {response.status_code}")
                return {
                    "success": False,
                    "content": "Lo siento, estoy experimentando dificultades técnicas. Por favor, intentá de nuevo.",
                    "crisis_level": "none",
                    "elapsed_time": time.time() - start_time,
                }

            raw = response.json().get("message", {}).get("content", "")
            elapsed = time.time() - start_time

            # Extraer CRISIS_LEVEL del final de la respuesta
            crisis_level = "none"
            content = raw
            if "\nCRISIS_LEVEL:" in raw:
                parts = raw.rsplit("\nCRISIS_LEVEL:", 1)
                content = parts[0].strip()
                level_str = parts[1].strip().lower().split()[0].strip(".,;:")
                if level_str in {"none", "low", "medium", "high", "critical"}:
                    crisis_level = level_str
            else:
                # Gemma no incluyó el marcador — fallback a keywords
                last_msg = actual_messages[-1]["content"] if actual_messages else ""
                crisis_level = self._keyword_crisis_level(last_msg)

            if crisis_level not in ("none",):
                logger.warning(f"⚠️ Crisis: {crisis_level} | {elapsed:.2f}s | {len(content)} chars")
            else:
                logger.info(f"✅ Respuesta unificada: {elapsed:.2f}s | {len(content)} chars")

            return {
                "success": True,
                "content": content,
                "crisis_level": crisis_level,
                "elapsed_time": elapsed,
            }

        except httpx.TimeoutException:
            logger.error(f"Timeout en generate_response_unified (>{self.timeout}s)")
            return {
                "success": False,
                "content": "Disculpá, estoy tardando más de lo esperado. ¿Podés repetir tu mensaje?",
                "crisis_level": "none",
                "elapsed_time": time.time() - start_time,
            }
        except Exception as e:
            logger.error(f"Error en generate_response_unified: {e}", exc_info=True)
            return {
                "success": False,
                "content": "Lo siento, encontré un error. Por favor, intentá de nuevo.",
                "crisis_level": "none",
                "elapsed_time": time.time() - start_time,
            }

    _CRISIS_KEYWORDS = {
        "critical": ["suicidio", "suicidarme", "matarme", "quitarme la vida", "acabar con todo",
                     "no quiero vivir", "quiero morir", "mejor muerto", "mejor muerta",
                     "me voy a matar", "pastillas para morir", "tirarme"],
        "high": ["no puedo más", "no aguanto más", "desesperado", "desesperada", "sin salida",
                 "no tiene sentido vivir", "ya no quiero seguir", "estoy al límite",
                 "todo perdido", "no vale la pena"],
        "medium": ["muy triste", "llorando", "deprimido", "deprimida", "ansiedad", "angustia",
                   "no duermo", "no como", "vacío", "vacía", "sin esperanza"],
        "low": ["preocupado", "preocupada", "estresado", "estresada", "mal día",
                "agotado", "agotada", "nervioso", "nerviosa", "cansado", "cansada"]
    }

    def _keyword_crisis_level(self, message: str) -> str:
        """Fallback rápido por keywords."""
        message_lower = message.lower()
        for level in ["critical", "high", "medium", "low"]:
            if any(kw in message_lower for kw in self._CRISIS_KEYWORDS[level]):
                return level
        return "none"

    def extract_crisis_keywords(self, text: str) -> list[str]:
        """Extrae las keywords de crisis presentes en el texto."""
        text_lower = text.lower()
        found = []
        for level in ["critical", "high", "medium", "low"]:
            for kw in self._CRISIS_KEYWORDS[level]:
                if kw in text_lower:
                    found.append(kw)
        return found

    CRISIS_CATEGORIES = [
        "ideación suicida",
        "intento de suicidio",
        "ansiedad / pánico",
        "depresión",
        "violencia doméstica",
        "duelo",
        "abuso de sustancias",
        "crisis de identidad",
        "psicosis",
        "otro",
    ]

    async def categorize_conversation(self, messages: list[dict]) -> str:
        """
        Usa el LLM para categorizar el tipo de crisis en una conversación.
        Recibe los últimos mensajes del usuario y retorna una de las categorías predefinidas.
        """
        if not self._client:
            return "otro"

        user_texts = [m["content"] for m in messages if m.get("role") == "user"]
        if not user_texts:
            return "otro"

        sample = "\n".join(user_texts[-8:])
        categories_str = " | ".join(self.CRISIS_CATEGORIES)

        prompt = (
            f"Analizá la siguiente conversación de salud mental y clasificá el tipo de crisis principal.\n"
            f"Respondé ÚNICAMENTE con una de estas categorías (copiá exactamente como está escrita):\n"
            f"{categories_str}\n\n"
            f"Mensajes del usuario:\n{sample}\n\n"
            f"Categoría:"
        )

        try:
            response = await self._client.post(
                f"{self.ollama_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "options": {"temperature": 0.1, "num_predict": 20},
                },
                timeout=30,
            )
            if response.status_code == 200:
                raw = response.json().get("message", {}).get("content", "").strip().lower()
                for cat in self.CRISIS_CATEGORIES:
                    if cat in raw:
                        logger.info(f"Categoría LLM detectada: {cat}")
                        return cat
        except Exception as e:
            logger.warning(f"Error categorizando conversación: {e}")

        return "otro"

    # ── Esquema DB para NL→SQL ────────────────────────────────────────────────
    _DB_SCHEMA = """Base de datos PostgreSQL de ChatVida (sistema de prevención de crisis en salud mental).

TABLAS:

users
  id UUID, user_identifier TEXT (ej: "tg_123456"), channel TEXT ('telegram'|'whatsapp'|'email'),
  phone_number TEXT, telegram_username TEXT, first_name TEXT, last_name TEXT,
  created_at TIMESTAMPTZ, last_interaction TIMESTAMPTZ, total_messages INT, is_active BOOL

conversations
  id UUID, user_id UUID → users.id,
  started_at TIMESTAMPTZ, ended_at TIMESTAMPTZ, message_count INT,
  is_active BOOL, crisis_level TEXT ('none'|'low'|'medium'|'high'|'critical'),
  escalated_to_human BOOL, escalation_timestamp TIMESTAMPTZ,
  crisis_category_auto TEXT (ej: 'ideación suicida', 'depresión', 'ansiedad / pánico'),
  crisis_category TEXT (confirmada por psicólogo),
  resolution_type TEXT ('crisis contenida'|'derivación profesional'|'acompañamiento continuo'|
    'pérdida de contacto'|'intervención de emergencia'|'gestión irresoluta'|'otro'),
  resolution_notes TEXT

messages
  id UUID, conversation_id UUID → conversations.id, user_id UUID → users.id,
  role TEXT ('user'|'assistant'|'system'), content TEXT,
  timestamp TIMESTAMPTZ, channel TEXT, sentiment_score FLOAT,
  crisis_keywords JSONB (array de strings)

psychologists
  id UUID, name TEXT, telegram_chat_id TEXT, role TEXT, is_active BOOL, created_at TIMESTAMPTZ

NOTAS:
- Fechas en UTC. Argentina: AT TIME ZONE 'America/Argentina/Buenos_Aires'
- Buscar en JSONB array: crisis_keywords @> '["palabra"]'::jsonb
- Mensajes del usuario: WHERE role = 'user'
- Conversaciones activas: WHERE is_active = true"""

    async def nl_to_sql(self, question: str) -> str:
        """Traduce una pregunta en lenguaje natural a SQL usando el LLM."""
        if not self._client:
            return "-- Error: LLM no disponible"

        prompt = (
            f"Sos un experto en SQL y PostgreSQL. Traducí la siguiente pregunta al SQL correspondiente.\n\n"
            f"ESQUEMA:\n{self._DB_SCHEMA}\n\n"
            f"REGLAS:\n"
            f"- Generá ÚNICAMENTE la consulta SQL, sin explicaciones, sin markdown, sin bloques de código.\n"
            f"- Solo consultas SELECT (o WITH...SELECT). Nunca INSERT, UPDATE, DELETE, DROP.\n"
            f"- Usá aliases claros en español para las columnas del resultado.\n"
            f"- Agregá LIMIT 500 si la pregunta no especifica límite.\n\n"
            f"PREGUNTA: {question}\n\nSQL:"
        )

        try:
            response = await self._client.post(
                f"{self.ollama_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "options": {"temperature": 0.05, "num_predict": 512},
                },
                timeout=60,
            )
            if response.status_code == 200:
                raw = response.json().get("message", {}).get("content", "").strip()
                raw = raw.removeprefix("```sql").removeprefix("```").removesuffix("```").strip()
                logger.info(f"SQL generado ({len(raw)} chars)")
                return raw
        except Exception as e:
            logger.warning(f"Error en nl_to_sql: {e}")

        return "-- Error generando SQL. Intentá de nuevo."

    async def detect_crisis_level(self, message: str) -> str:
        """
        Detecta el nivel de crisis usando Gemma 4 con fallback a keywords.

        Returns:
            'none' | 'low' | 'medium' | 'high' | 'critical'
        """
        VALID_LEVELS = {"none", "low", "medium", "high", "critical"}
        CLASSIFICATION_PROMPT = """Sos un asistente de clasificación de riesgo para un servicio de salud mental.
Analizá el siguiente mensaje y respondé ÚNICAMENTE con una de estas palabras: none, low, medium, high, critical.

Criterios:
- critical: ideación suicida activa, planes concretos de hacerse daño, urgencia inmediata
- high: desesperanza severa, expresiones de no querer vivir sin plan concreto, crisis emocional intensa
- medium: tristeza profunda, ansiedad significativa, sufrimiento claro pero sin riesgo inmediato
- low: malestar leve, preocupación, estrés cotidiano
- none: mensaje neutro, consulta general, buen estado emocional

Mensaje: {message}

Respondé solo con la palabra del nivel. Sin explicaciones."""

        if not self._client:
            return self._keyword_crisis_level(message)

        try:
            request_data = {
                "model": self.model,
                "messages": [
                    {"role": "user", "content": CLASSIFICATION_PROMPT.format(message=message)}
                ],
                "stream": False,
                "options": {
                    "temperature": 0.0,
                }
            }

            response = await asyncio.wait_for(
                self._client.post(f"{self.ollama_url}/api/chat", json=request_data),
                timeout=8.0
            )

            if response.status_code == 200:
                raw = response.json().get("message", {}).get("content", "").strip().lower()
                # Extraer sólo la primera palabra para robustez
                level = raw.split()[0] if raw else "none"
                level = level.strip(".,;:")
                if level in VALID_LEVELS:
                    if level != "none":
                        logger.warning(f"⚠️ Crisis semántica detectada: {level} | msg: {message[:60]}")
                    return level

        except asyncio.TimeoutError:
            logger.debug("Timeout en detección semántica, usando keywords")
        except Exception as e:
            logger.debug(f"Error en detección semántica: {e}")

        # Fallback a keywords
        level = self._keyword_crisis_level(message)
        if level != "none":
            logger.warning(f"⚠️ Crisis por keywords (fallback): {level} | msg: {message[:60]}")
        return level

    async def analyze_sentiment(self, message: str) -> float:
        """
        Analiza el sentimiento de un mensaje

        Args:
            message: Mensaje a analizar

        Returns:
            Score de sentimiento: -1.0 (muy negativo) a 1.0 (muy positivo)

        TODO: Implementar análisis de sentimiento real
        """
        # Placeholder - implementar con librería de NLP o llamada al LLM
        return 0.0


# Instancia global del agente LLM
llm_agent = LLMAgent()


async def get_llm_agent() -> LLMAgent:
    """
    Obtiene la instancia del agente LLM
    Útil para dependency injection
    """
    if not llm_agent._client:
        await llm_agent.initialize()
    return llm_agent
