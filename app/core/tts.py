"""
ChatVida - Text-to-Speech
Primario: Coqui TTS service en el host (puerto 5002) — voz con clonación XTTS v2.
Fallback: Microsoft Edge TTS (edge-tts) si el servicio local no está disponible.
"""

import asyncio
import os
import re
import tempfile
from typing import Optional
from utils.logger import get_logger

logger = get_logger(__name__)

COQUI_TTS_URL = os.getenv("COQUI_TTS_URL", "http://host.docker.internal:5002")

# Defaults desde env (sobrescritos por DB al iniciar)
_settings: dict = {
    "voice": os.getenv("TTS_VOICE", "es-AR-TomasNeural"),
    "rate":  os.getenv("TTS_RATE",  "-18%"),
    "pitch": os.getenv("TTS_PITCH", "-5Hz"),
}
_tts_available: Optional[bool] = None
_coqui_available: Optional[bool] = None

# Voces de español curadas para el selector del dashboard
TTS_VOICES_ES = [
    ("es-AR-TomasNeural",     "♂ Tomás — Argentina"),
    ("es-ES-AlvaroNeural",    "♂ Álvaro — España"),
    ("es-MX-JorgeNeural",     "♂ Jorge — México"),
    ("es-CO-GonzaloNeural",   "♂ Gonzalo — Colombia"),
    ("es-CL-LorenzoNeural",   "♂ Lorenzo — Chile"),
    ("es-UY-MateoNeural",     "♂ Mateo — Uruguay"),
    ("es-VE-SebastianNeural", "♂ Sebastián — Venezuela"),
    ("es-PE-AlexNeural",      "♂ Alex — Perú"),
    ("es-AR-ElenaNeural",     "♀ Elena — Argentina"),
    ("es-ES-ElviraNeural",    "♀ Elvira — España"),
    ("es-MX-DaliaNeural",     "♀ Dalia — México"),
    ("es-CO-SalomeNeural",    "♀ Salomé — Colombia"),
]


def update_tts_settings(voice: str, rate: str, pitch: str) -> None:
    """Actualiza configuración TTS en memoria (llamar después de guardar en DB)."""
    _settings["voice"] = voice
    _settings["rate"] = rate
    _settings["pitch"] = pitch
    logger.info(f"TTS settings actualizados: voice={voice} rate={rate} pitch={pitch}")


def get_tts_settings() -> dict:
    return dict(_settings)


async def _check_coqui() -> bool:
    """Devuelve True si el servicio Coqui TTS local está operativo."""
    global _coqui_available
    if _coqui_available is not None:
        return _coqui_available
    try:
        import aiohttp
        async with aiohttp.ClientSession() as session:
            async with session.get(f"{COQUI_TTS_URL}/health", timeout=aiohttp.ClientTimeout(total=3)) as r:
                data = await r.json()
                _coqui_available = data.get("ready", False)
    except Exception:
        _coqui_available = False
    if _coqui_available:
        logger.info(f"✅ Coqui TTS disponible en {COQUI_TTS_URL}")
    else:
        logger.info("⚠️ Coqui TTS no disponible, usando edge-tts")
    return _coqui_available


async def is_tts_available() -> bool:
    global _tts_available
    if _tts_available is None:
        coqui = await _check_coqui()
        if coqui:
            _tts_available = True
        else:
            try:
                import edge_tts  # noqa: F401
                _tts_available = True
                logger.info(f"✅ TTS disponible (edge-tts) — {_settings['voice']}")
            except ImportError:
                _tts_available = False
                logger.warning("⚠️ edge-tts no instalado y Coqui TTS no disponible")
    return _tts_available


def reset_coqui_availability() -> None:
    """Fuerza re-chequeo del servicio Coqui en el próximo uso."""
    global _coqui_available, _tts_available
    _coqui_available = None
    _tts_available = None


def _prepare_text(text: str) -> str:
    """Preprocesa texto para edge-tts (pausas via espaciado, sin SSML)."""
    text = re.sub(r'([.!])\s+', r'\1   ', text)
    text = re.sub(r'([?])\s+',  r'\1    ', text)
    text = re.sub(r',\s+',      r',  ', text)
    text = re.sub(r'\.\.\.\s*', r'...    ', text)
    return text


async def _synth_coqui(text: str) -> Optional[bytes]:
    """Llama al servicio Coqui TTS local. Devuelve OGG bytes o None."""
    try:
        import aiohttp
        payload = {"text": text, "language": "es"}
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{COQUI_TTS_URL}/synthesize",
                json=payload,
                timeout=aiohttp.ClientTimeout(total=60),
            ) as r:
                if r.status == 200:
                    data = await r.read()
                    logger.info(f"Coqui TTS: {len(data)}B | {len(text)} chars")
                    return data
                logger.warning(f"Coqui TTS HTTP {r.status}")
    except Exception as e:
        logger.warning(f"Coqui TTS error: {e}")
    return None


async def _synth_edge(text: str) -> Optional[bytes]:
    """Síntesis con edge-tts como fallback. Devuelve OGG bytes o None."""
    voice = _settings["voice"]
    rate  = _settings["rate"]
    pitch = _settings["pitch"]

    mp3_fd, mp3_path = tempfile.mkstemp(suffix=".mp3")
    ogg_fd, ogg_path = tempfile.mkstemp(suffix=".ogg")
    os.close(mp3_fd)
    os.close(ogg_fd)

    try:
        import edge_tts
        processed = _prepare_text(text)
        communicate = edge_tts.Communicate(processed, voice, rate=rate, pitch=pitch)
        await communicate.save(mp3_path)

        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-y", "-i", mp3_path,
            "-c:a", "libopus", "-b:a", "24k", "-ar", "24000",
            ogg_path,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()

        with open(ogg_path, "rb") as f:
            data = f.read()

        logger.info(f"edge-tts: {len(data)}B | voice={voice} | {len(text)} chars")
        return data

    except Exception as e:
        logger.error(f"edge-tts error: {e}", exc_info=True)
        return None
    finally:
        os.unlink(mp3_path)
        try:
            os.unlink(ogg_path)
        except FileNotFoundError:
            pass


async def text_to_ogg(text: str) -> Optional[bytes]:
    """
    Convierte texto a OGG Opus para send_voice() de Telegram.
    Intenta Coqui TTS primero; si falla, cae a edge-tts.
    """
    if not await is_tts_available():
        return None

    if await _check_coqui():
        result = await _synth_coqui(text)
        if result:
            return result
        # Coqui falló en esta llamada — marcar para re-chequeo
        global _coqui_available, _tts_available
        _coqui_available = None
        _tts_available = None

    return await _synth_edge(text)
