"""
ChatVida - Transcripción de voz con Whisper
Convierte mensajes de voz a texto para análisis con Gemma 4.
El modelo se descarga automáticamente en el primer uso (~500 MB para 'small').
"""

import asyncio
import io
import os
from typing import Optional
from utils.logger import get_logger

logger = get_logger(__name__)

WHISPER_MODEL_SIZE = os.getenv("WHISPER_MODEL_SIZE", "small")
WHISPER_MODELS_DIR = os.getenv("HF_HOME", "/app/data/huggingface")


class VoiceTranscriber:
    """
    Transcribe audio a texto usando faster-whisper (Whisper local).

    - Modelo 'small': ~500 MB, buena precisión multilingüe, ~5-15s en CPU
    - Modelo 'base':  ~150 MB, más rápido, algo menos preciso
    - Corre en CPU con cuantización int8 para eficiencia

    El modelo se descarga solo la primera vez y queda cacheado en disco.
    """

    def __init__(self, model_size: str = WHISPER_MODEL_SIZE):
        self.model_size = model_size
        self._model = None
        self._lock = asyncio.Lock()

    def _load_model_sync(self):
        """Carga el modelo Whisper (operación bloqueante, se llama desde executor)."""
        if self._model is not None:
            return
        try:
            from faster_whisper import WhisperModel
            os.makedirs(WHISPER_MODELS_DIR, exist_ok=True)
            logger.info(f"Cargando modelo Whisper '{self.model_size}' (puede tardar en el primer inicio)...")
            self._model = WhisperModel(
                self.model_size,
                device="cpu",
                compute_type="int8",
                download_root=WHISPER_MODELS_DIR,
            )
            logger.info(f"✅ Whisper '{self.model_size}' listo")
        except Exception as e:
            logger.error(f"Error cargando Whisper: {e}")
            raise

    def _transcribe_sync(self, audio_bytes: bytes) -> str:
        """Transcribe bytes de audio a texto (operación bloqueante)."""
        self._load_model_sync()
        audio_io = io.BytesIO(audio_bytes)
        segments, info = self._model.transcribe(
            audio_io,
            beam_size=1,         # greedy decoding: 3-4x más rápido, mínima pérdida de calidad
            language=None,       # detección automática de idioma
            vad_filter=True,     # filtra silencios
            vad_parameters={"min_silence_duration_ms": 500},
        )
        text = " ".join(s.text.strip() for s in segments).strip()
        logger.info(f"Transcripción Whisper: lang={info.language} ({info.language_probability:.0%}) | {len(text)} chars")
        return text

    async def transcribe(self, audio_bytes: bytes) -> Optional[str]:
        """
        Transcribe audio a texto de forma asíncrona.
        Corre Whisper en un thread pool para no bloquear el event loop.
        """
        async with self._lock:
            loop = asyncio.get_event_loop()
            try:
                text = await loop.run_in_executor(None, self._transcribe_sync, audio_bytes)
                return text if text else None
            except Exception as e:
                logger.error(f"Error en transcripción de voz: {e}", exc_info=True)
                return None


# Instancia global — modelo se carga una sola vez
_transcriber: Optional[VoiceTranscriber] = None


async def get_voice_transcriber() -> VoiceTranscriber:
    global _transcriber
    if _transcriber is None:
        _transcriber = VoiceTranscriber()
    return _transcriber
