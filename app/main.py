"""
ChatVida - Aplicación principal FastAPI
Sistema de asistencia para prevención de crisis
"""

from fastapi import FastAPI, Depends, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, HTMLResponse, StreamingResponse, RedirectResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
import secrets
from contextlib import asynccontextmanager
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func, cast, Date
import asyncio
import json as _json
from datetime import datetime, timedelta, timezone

from config import settings
from database import (
    check_db_connection_async,
    close_db_connections_async,
    get_db_dependency
)
from database.session import get_async_db, init_db_async
from core.context_manager import get_context_manager
from core.llm_agent import get_llm_agent
from core.tts import update_tts_settings, get_tts_settings, TTS_VOICES_ES
from core.llm_agent import update_system_prompt_cache, get_system_prompt_cache
from utils.logger import app_logger, log_startup_info, log_shutdown_info
from database.models import User, Conversation, Message, SystemSetting

# Importar integraciones
from integrations.telegram import telegram_bot
from integrations.whatsapp import whatsapp_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifespan context manager para inicialización y limpieza
    Se ejecuta al iniciar y cerrar la aplicación
    """
    # Startup
    log_startup_info()

    # Verificar conexión a base de datos
    if not await check_db_connection_async():
        app_logger.critical("❌ No se pudo conectar a la base de datos")
        raise Exception("Database connection failed")

    # Crear tablas nuevas (no-destructivo, solo crea las que no existen)
    await init_db_async()

    # Inicializar componentes
    try:
        # Context Manager
        context_manager = await get_context_manager()
        app_logger.info("✅ Context Manager inicializado")

        # LLM Agent
        llm_agent = await get_llm_agent()
        app_logger.info("✅ LLM Agent inicializado")

        # Cargar configuración TTS desde DB (si existe)
        try:
            async with get_async_db() as db:
                result = await db.execute(
                    select(SystemSetting).where(
                        SystemSetting.key.in_(["tts_voice", "tts_rate", "tts_pitch"])
                    )
                )
                db_settings = {s.key: s.value for s in result.scalars().all()}
                if db_settings:
                    update_tts_settings(
                        voice=db_settings.get("tts_voice", get_tts_settings()["voice"]),
                        rate=db_settings.get("tts_rate",  get_tts_settings()["rate"]),
                        pitch=db_settings.get("tts_pitch", get_tts_settings()["pitch"]),
                    )
                # Cargar prompt del sistema si fue editado desde el dashboard
                result2 = await db.execute(
                    select(SystemSetting).where(SystemSetting.key == "system_prompt")
                )
                ps = result2.scalar_one_or_none()
                if ps:
                    update_system_prompt_cache(ps.value)
        except Exception as e:
            app_logger.warning(f"No se pudieron cargar settings desde DB: {e}")

        # Inicializar integraciones
        await telegram_bot.start()
        app_logger.info("✅ Bot de Telegram iniciado")

        await whatsapp_client.start()
        app_logger.info("✅ Cliente de WhatsApp iniciado")

        app_logger.info("🚀 ChatVida iniciado correctamente")

    except Exception as e:
        app_logger.critical(f"❌ Error durante inicio: {e}", exc_info=True)
        raise

    yield  # Aquí la aplicación está corriendo

    # Shutdown
    log_shutdown_info()

    # Cerrar componentes
    try:
        # Cerrar integraciones
        await telegram_bot.stop()
        app_logger.info("✅ Bot de Telegram detenido")

        await whatsapp_client.stop()
        app_logger.info("✅ Cliente de WhatsApp detenido")

        # Cerrar servicios
        context_manager = await get_context_manager()
        await context_manager.close()

        llm_agent = await get_llm_agent()
        await llm_agent.close()

        await close_db_connections_async()

        app_logger.info("✅ ChatVida cerrado correctamente")

    except Exception as e:
        app_logger.error(f"Error durante cierre: {e}", exc_info=True)


# Crear aplicación FastAPI
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=settings.APP_DESCRIPTION,
    lifespan=lifespan
)

# Configurar CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # En producción, especificar orígenes permitidos
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================================
# Favicon
# ============================================================================

_FAVICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
  <rect width="32" height="32" rx="6" fill="#1e1e2e"/>
  <path d="M16 25C16 25 5 18 5 12C5 8.1 8.1 5 12 5C13.9 5 15.6 5.8 16 7.5C16.4 5.8 18.1 5 20 5C23.9 5 27 8.1 27 12C27 18 16 25 16 25Z" fill="#4ade80"/>
  <polyline points="5,15 9,15 11,10 13.5,20 15.5,13 17,15 21,15 27,15"
    stroke="white" stroke-width="1.8" fill="none"
    stroke-linecap="round" stroke-linejoin="round"/>
</svg>"""

@app.get("/favicon.svg", include_in_schema=False)
async def favicon():
    return Response(content=_FAVICON_SVG, media_type="image/svg+xml")


# ============================================================================
# Endpoints de la API
# ============================================================================

@app.get("/")
async def root():
    """Endpoint raíz con información del servicio"""
    return {
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "description": settings.APP_DESCRIPTION,
        "status": "operational",
        "environment": settings.ENVIRONMENT
    }


@app.get("/health")
async def health_check():
    """
    Health check endpoint
    Verifica el estado de la aplicación y sus dependencias
    """
    health_status = {
        "status": "healthy",
        "version": settings.APP_VERSION,
        "environment": settings.ENVIRONMENT,
        "checks": {}
    }

    # Check database
    try:
        db_ok = await check_db_connection_async()
        health_status["checks"]["database"] = "ok" if db_ok else "error"
    except Exception as e:
        health_status["checks"]["database"] = f"error: {str(e)}"
        health_status["status"] = "unhealthy"

    # Check LLM
    try:
        llm_agent = await get_llm_agent()
        health_status["checks"]["llm"] = "ok"
        health_status["checks"]["llm_model"] = settings.LLM_MODEL
    except Exception as e:
        health_status["checks"]["llm"] = f"error: {str(e)}"
        health_status["status"] = "degraded"

    # Check Context Manager
    try:
        context_manager = await get_context_manager()
        health_status["checks"]["context_manager"] = "ok"
    except Exception as e:
        health_status["checks"]["context_manager"] = f"error: {str(e)}"
        health_status["status"] = "degraded"

    status_code = 200 if health_status["status"] == "healthy" else 503

    return JSONResponse(content=health_status, status_code=status_code)


@app.post("/api/whatsapp/webhook")
async def whatsapp_webhook(webhook_data: dict):
    """
    Webhook para recibir mensajes de WhatsApp desde Evolution API

    Evolution API enviará eventos de WhatsApp a este endpoint.
    El cliente de WhatsApp procesará los mensajes en segundo plano.
    """
    try:
        app_logger.debug(f"Webhook de WhatsApp recibido: {webhook_data.get('event')}")

        # Procesar el mensaje en segundo plano
        asyncio.create_task(whatsapp_client.handle_incoming_message(webhook_data))

        return {"status": "received"}

    except Exception as e:
        app_logger.error(f"Error procesando webhook de WhatsApp: {e}", exc_info=True)
        return {"status": "error", "message": str(e)}


@app.get("/api/whatsapp/status")
async def whatsapp_status():
    """
    Obtiene el estado de conexión de WhatsApp

    Returns información sobre si WhatsApp está conectado y listo para enviar mensajes
    """
    try:
        status = await whatsapp_client.get_connection_status()
        return {
            "success": True,
            "connection": status,
            "instance_name": whatsapp_client.instance_name
        }
    except Exception as e:
        app_logger.error(f"Error obteniendo estado de WhatsApp: {e}")
        return {
            "success": False,
            "error": str(e)
        }


@app.get("/api/whatsapp/qr")
async def whatsapp_qr():
    """
    Obtiene el código QR para conectar WhatsApp

    Útil para mostrar el QR en una interfaz web personalizada
    """
    try:
        qr_code = await whatsapp_client.get_qr_code()
        if qr_code:
            return {
                "success": True,
                "qr_code": qr_code,
                "message": "Escanea este código QR con tu teléfono"
            }
        else:
            return {
                "success": False,
                "message": "No hay código QR disponible. WhatsApp puede estar ya conectado."
            }
    except Exception as e:
        app_logger.error(f"Error obteniendo QR de WhatsApp: {e}")
        return {
            "success": False,
            "error": str(e)
        }


@app.get("/stats")
async def get_stats(db: AsyncSession = Depends(get_db_dependency)):
    """
    Obtiene estadísticas del sistema

    TODO: Implementar queries para:
    - Total de usuarios
    - Conversaciones activas
    - Mensajes procesados hoy
    - Nivel de crisis promedio
    - Tiempo de respuesta promedio
    """
    return {
        "message": "Endpoint de estadísticas - Por implementar",
        "users_total": 0,
        "conversations_active": 0,
        "messages_today": 0
    }


@app.post("/api/test/message")
async def test_message(
    user_message: str,
    user_identifier: str = "test_user",
    channel: str = "api",
    db: AsyncSession = Depends(get_db_dependency)
):
    """
    Endpoint de prueba para enviar un mensaje y recibir respuesta

    Args:
        user_message: Mensaje del usuario
        user_identifier: Identificador del usuario (opcional)
        channel: Canal de origen (opcional)
    """
    try:
        # Obtener componentes
        context_manager = await get_context_manager()
        llm_agent = await get_llm_agent()

        # Crear o obtener usuario
        user = await context_manager.get_or_create_user(
            db=db,
            user_identifier=user_identifier,
            channel=channel,
            first_name="Test"
        )

        # Crear o obtener conversación
        conversation = await context_manager.get_or_create_conversation(
            db=db,
            user=user
        )

        # Guardar mensaje del usuario
        await context_manager.add_message(
            db=db,
            conversation=conversation,
            user=user,
            role="user",
            content=user_message,
            channel=channel
        )

        # Obtener contexto para LLM
        context = await context_manager.get_context_for_llm(db, user_identifier)

        # Detectar nivel de crisis
        crisis_level = await llm_agent.detect_crisis_level(user_message)

        # Generar respuesta
        response = await llm_agent.generate_response(
            db=db,
            messages=context,
            crisis_level=crisis_level
        )

        if not response.get("success"):
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=response.get("error", "Error generando respuesta")
            )

        # Guardar respuesta del asistente
        await context_manager.add_message(
            db=db,
            conversation=conversation,
            user=user,
            role="assistant",
            content=response["content"],
            channel=channel
        )

        return {
            "success": True,
            "user_message": user_message,
            "assistant_response": response["content"],
            "crisis_level": crisis_level,
            "conversation_id": str(conversation.id),
            "elapsed_time": response.get("elapsed_time"),
            "model": response.get("model")
        }

    except HTTPException:
        raise
    except Exception as e:
        app_logger.error(f"Error en test_message: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


# ============================================================================
# ── Métricas (Fase 5) ─────────────────────────────────────────────────────────

def _nav_bar(active: str) -> str:
    links = [
        ("crisis",   "/dashboard",          "🔴 Conversaciones"),
        ("config",   "/dashboard?tab=config","⚙️ Configuración"),
        ("metrics",  "/dashboard/metrics",  "📊 Métricas"),
        ("queries",  "/dashboard/queries",  "🔍 Consultas"),
    ]
    items = "".join(
        f'<a href="{href}" style="margin-right:24px;font-size:15px;text-decoration:none;'
        + ('color:#cba6f7;border-bottom:2px solid #cba6f7;padding-bottom:6px;font-weight:bold;"'
           if key == active else 'color:#6c7086;"')
        + f'>{label}</a>'
        for key, href, label in links
    )
    return f'<div style="margin-bottom:28px;border-bottom:1px solid #313244;padding-bottom:14px;">{items}</div>'


async def _compute_metrics(db: AsyncSession, days: int) -> dict:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)) if days > 0 else None

    conv_q = select(Conversation)
    if cutoff:
        conv_q = conv_q.where(Conversation.started_at >= cutoff)
    conversations = list((await db.execute(conv_q)).scalars().all())

    msg_q = select(Message).order_by(Message.conversation_id, Message.timestamp)
    if cutoff:
        msg_q = msg_q.where(Message.timestamp >= cutoff)
    messages = list((await db.execute(msg_q)).scalars().all())

    user_q = select(func.count(User.id))
    if cutoff:
        user_q = user_q.where(User.created_at >= cutoff)
    total_users = (await db.execute(user_q)).scalar() or 0

    total_convs = len(conversations)
    total_msgs = len(messages)
    total_escalated = sum(1 for c in conversations if c.escalated_to_human)
    escalation_rate = round(total_escalated / total_convs * 100, 1) if total_convs else 0.0

    crisis_dist = {"none": 0, "low": 0, "medium": 0, "high": 0, "critical": 0}
    conv_by_day: dict = {}
    escl_by_day: dict = {}
    for c in conversations:
        level = c.crisis_level or "none"
        crisis_dist[level] = crisis_dist.get(level, 0) + 1
        if c.started_at:
            day = c.started_at.strftime("%Y-%m-%d")
            conv_by_day[day] = conv_by_day.get(day, 0) + 1
            if c.escalated_to_human:
                escl_by_day[day] = escl_by_day.get(day, 0) + 1

    sent_by_day: dict = {}
    for m in messages:
        if m.role == "user" and m.sentiment_score is not None and m.timestamp:
            day = m.timestamp.strftime("%Y-%m-%d")
            sent_by_day.setdefault(day, []).append(m.sentiment_score)
    sentiment_avg = {d: round(sum(v) / len(v), 3) for d, v in sent_by_day.items()}

    resp_times = []
    conv_msgs: dict = {}
    for m in messages:
        conv_msgs.setdefault(str(m.conversation_id), []).append(m)
    for msgs_list in conv_msgs.values():
        for i, m in enumerate(msgs_list):
            if m.role == "user":
                for nxt in msgs_list[i + 1:]:
                    if nxt.role == "assistant":
                        delta = (nxt.timestamp - m.timestamp).total_seconds()
                        if 0 < delta < 300:
                            resp_times.append(delta)
                        break

    avg_resp = round(sum(resp_times) / len(resp_times), 1) if resp_times else None

    all_days = sorted(set(list(conv_by_day) + list(escl_by_day)))

    return {
        "summary": {
            "total_conversations": total_convs,
            "total_users": total_users,
            "total_messages": total_msgs,
            "total_escalated": total_escalated,
            "escalation_rate": escalation_rate,
            "avg_response_time_seconds": avg_resp,
        },
        "crisis_distribution": crisis_dist,
        "conversations_by_day": [{"date": d, "count": conv_by_day.get(d, 0)} for d in all_days],
        "escalations_by_day": [{"date": d, "count": escl_by_day.get(d, 0)} for d in all_days],
        "sentiment_by_day": [{"date": d, "avg": sentiment_avg[d]} for d in sorted(sentiment_avg)],
    }


def _render_metrics_page(data: dict, days: int) -> str:
    summary = data["summary"]

    avg_rt = summary.get("avg_response_time_seconds")
    if avg_rt is None:
        avg_rt_str = "—"
    elif avg_rt < 60:
        avg_rt_str = f"{avg_rt:.0f}s"
    else:
        avg_rt_str = f"{avg_rt / 60:.1f}min"

    period_btns = ""
    for d, label in [(7, "7 días"), (30, "30 días"), (0, "Todo")]:
        active_s = "background:#cba6f7;color:#11111b;" if d == days else "background:#313244;color:#cdd6f4;"
        period_btns += (
            f'<a href="/dashboard/metrics?days={d}" '
            f'style="{active_s}padding:6px 16px;border-radius:6px;text-decoration:none;'
            f'font-size:13px;font-weight:bold;">{label}</a>'
        )

    crisis_colors = {
        "none": "#6c757d", "low": "#0dcaf0", "medium": "#ffc107",
        "high": "#fd7e14", "critical": "#dc3545",
    }
    crisis_dist = data["crisis_distribution"]

    days_labels = _json.dumps([d["date"] for d in data["conversations_by_day"]])
    conv_counts = _json.dumps([d["count"] for d in data["conversations_by_day"]])
    escl_counts = _json.dumps([d["count"] for d in data["escalations_by_day"]])
    crisis_labels = _json.dumps(list(crisis_dist.keys()))
    crisis_values = _json.dumps(list(crisis_dist.values()))
    crisis_bg = _json.dumps([crisis_colors.get(k, "#888") for k in crisis_dist])
    sent_days = _json.dumps([d["date"] for d in data["sentiment_by_day"]])
    sent_vals = _json.dumps([d["avg"] for d in data["sentiment_by_day"]])

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <link rel="icon" type="image/svg+xml" href="/favicon.svg">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>ChatVida — Métricas</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
  <style>
    *{{box-sizing:border-box;margin:0;padding:0}}
    body{{background:#11111b;color:#cdd6f4;font-family:-apple-system,sans-serif;padding:24px;max-width:1100px;margin:0 auto}}
    h1{{color:#cba6f7;margin-bottom:4px}}
    .subtitle{{color:#6c7086;font-size:14px;margin-bottom:24px}}
    .stats{{display:flex;gap:16px;margin-bottom:24px;flex-wrap:wrap}}
    .stat{{background:#1e1e2e;border-radius:8px;padding:16px 24px;text-align:center;min-width:120px;flex:1}}
    .stat-n{{font-size:28px;font-weight:bold}}
    .stat-l{{font-size:12px;color:#888;margin-top:4px}}
    .grid{{display:grid;grid-template-columns:1fr 1fr;gap:20px;margin-top:20px}}
    .card{{background:#1e1e2e;border-radius:8px;padding:20px}}
    .card h3{{color:#89b4fa;font-size:13px;text-transform:uppercase;letter-spacing:1px;margin-bottom:16px}}
    .empty{{display:flex;align-items:center;justify-content:center;min-height:120px;color:#6c7086;font-size:13px;text-align:center}}
    @media(max-width:700px){{.grid{{grid-template-columns:1fr}}}}
  </style>
</head>
<body>
  <h1>ChatVida — Métricas</h1>
  <p class="subtitle">Indicadores de impacto y uso del sistema</p>

  {_nav_bar("metrics")}

  <div style="display:flex;gap:8px;margin-bottom:24px;">{period_btns}</div>

  <div class="stats">
    <div class="stat"><div class="stat-n" style="color:#cba6f7;">{summary["total_conversations"]}</div><div class="stat-l">Conversaciones</div></div>
    <div class="stat"><div class="stat-n" style="color:#89b4fa;">{summary["total_users"]}</div><div class="stat-l">Usuarios únicos</div></div>
    <div class="stat"><div class="stat-n" style="color:#a6e3a1;">{summary["total_messages"]}</div><div class="stat-l">Mensajes</div></div>
    <div class="stat"><div class="stat-n" style="color:#f38ba8;">{summary["escalation_rate"]}%</div><div class="stat-l">Tasa de escalado</div></div>
    <div class="stat"><div class="stat-n" style="color:#fab387;">{avg_rt_str}</div><div class="stat-l">Resp. promedio</div></div>
  </div>

  <div class="grid">
    <div class="card">
      <h3>Conversaciones por día</h3>
      <canvas id="convChart" height="200"></canvas>
    </div>
    <div class="card">
      <h3>Distribución de crisis</h3>
      <canvas id="crisisChart" height="200"></canvas>
    </div>
    <div class="card">
      <h3>Escalaciones por día</h3>
      <canvas id="escalChart" height="200"></canvas>
    </div>
    <div class="card" id="sentCard">
      <h3>Evolución de sentimiento</h3>
      <canvas id="sentimentChart" height="200"></canvas>
    </div>
  </div>

<script>
const DAYS_LABELS = {days_labels};
const CONV_COUNTS = {conv_counts};
const ESCL_COUNTS = {escl_counts};
const CRISIS_LABELS = {crisis_labels};
const CRISIS_VALUES = {crisis_values};
const CRISIS_BG = {crisis_bg};
const SENT_DAYS = {sent_days};
const SENT_VALS = {sent_vals};

Chart.defaults.color = '#6c7086';
Chart.defaults.borderColor = '#313244';

new Chart(document.getElementById('convChart'), {{
  type: 'bar',
  data: {{
    labels: DAYS_LABELS,
    datasets: [{{ label: 'Conversaciones', data: CONV_COUNTS,
      backgroundColor: 'rgba(137,180,250,0.7)', borderColor: '#89b4fa',
      borderWidth: 1, borderRadius: 4 }}]
  }},
  options: {{
    responsive: true,
    plugins: {{ legend: {{ display: false }} }},
    scales: {{ x: {{ ticks: {{ maxTicksLimit: 10 }} }}, y: {{ beginAtZero: true, ticks: {{ stepSize: 1 }} }} }}
  }}
}});

new Chart(document.getElementById('crisisChart'), {{
  type: 'doughnut',
  data: {{
    labels: CRISIS_LABELS,
    datasets: [{{ data: CRISIS_VALUES, backgroundColor: CRISIS_BG, borderWidth: 2, borderColor: '#1e1e2e' }}]
  }},
  options: {{
    responsive: true,
    plugins: {{ legend: {{ position: 'right', labels: {{ color: '#cdd6f4', padding: 12 }} }} }}
  }}
}});

new Chart(document.getElementById('escalChart'), {{
  type: 'line',
  data: {{
    labels: DAYS_LABELS,
    datasets: [{{ label: 'Escalaciones', data: ESCL_COUNTS,
      borderColor: '#f38ba8', backgroundColor: 'rgba(243,139,168,0.15)',
      tension: 0.3, fill: true, pointRadius: 3 }}]
  }},
  options: {{
    responsive: true,
    plugins: {{ legend: {{ display: false }} }},
    scales: {{ x: {{ ticks: {{ maxTicksLimit: 10 }} }}, y: {{ beginAtZero: true, ticks: {{ stepSize: 1 }} }} }}
  }}
}});

if (SENT_DAYS.length > 0) {{
  new Chart(document.getElementById('sentimentChart'), {{
    type: 'line',
    data: {{
      labels: SENT_DAYS,
      datasets: [{{ label: 'Sentimiento promedio', data: SENT_VALS,
        borderColor: '#a6e3a1', backgroundColor: 'rgba(166,227,161,0.15)',
        tension: 0.3, fill: true, pointRadius: 3 }}]
    }},
    options: {{
      responsive: true,
      plugins: {{ legend: {{ display: false }} }},
      scales: {{ x: {{ ticks: {{ maxTicksLimit: 10 }} }}, y: {{ min: -1, max: 1 }} }}
    }}
  }});
}} else {{
  document.getElementById('sentimentChart').style.display = 'none';
  var empty = document.createElement('div');
  empty.className = 'empty';
  empty.innerHTML = 'Sin datos de sentimiento<br><span style="font-size:11px;margin-top:4px;display:block;">El score se registra cuando el modelo lo calcula</span>';
  document.getElementById('sentCard').appendChild(empty);
}}
</script>
</body>
</html>"""


# ============================================================================
# ── Autenticación del dashboard ───────────────────────────────────────────────
_http_basic = HTTPBasic()

def _require_dashboard_auth(credentials: HTTPBasicCredentials = Depends(_http_basic)):
    """HTTP Basic Auth para el dashboard. Usuario: admin, contraseña: SECRET_KEY."""
    ok_user = secrets.compare_digest(credentials.username.encode(), b"admin")
    ok_pass = secrets.compare_digest(
        credentials.password.encode(), settings.SECRET_KEY.encode()
    )
    if not (ok_user and ok_pass):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales incorrectas",
            headers={"WWW-Authenticate": "Basic realm='ChatVida Dashboard'"},
        )

# Dashboard de psicólogos
# ============================================================================

from fastapi import Form
from fastapi.responses import RedirectResponse
from database.models import Psychologist

CRISIS_ORDER  = {"critical": 0, "high": 1, "medium": 2, "low": 3, "none": 4}
CRISIS_COLOR  = {"critical": "#dc3545", "high": "#fd7e14", "medium": "#ffc107", "low": "#0dcaf0", "none": "#6c757d"}
CRISIS_LABEL  = {"critical": "CRÍTICA", "high": "ALTA", "medium": "MEDIA", "low": "BAJA", "none": "Sin crisis"}


def _render_prompt_editor(current_prompt: str) -> str:
    """Sección de edición del prompt del sistema."""
    import html as _html
    safe_prompt = _html.escape(current_prompt)
    char_count = len(current_prompt)
    return f"""
  <h2 style="color:#89b4fa;margin:32px 0 12px;font-size:16px;text-transform:uppercase;letter-spacing:1px;">
    Prompt del Sistema
    <span style="background:#313244;color:#888;border-radius:10px;padding:1px 8px;
                 font-size:11px;margin-left:8px;vertical-align:middle;font-weight:normal;">
      Editable por profesionales
    </span>
  </h2>
  <p style="color:#6c7086;font-size:13px;margin-bottom:16px;">
    Define la personalidad, tono y protocolos de ChatVida. Los cambios son inmediatos.
    <strong style="color:#f9e2af;">Incluir siempre el bloque <code>CRISIS_LEVEL:</code> al final — es necesario para el sistema de escalado.</strong>
  </p>
  <form method="post" action="/dashboard/prompt/save" style="background:#1e1e2e;border-radius:8px;padding:20px;">
    <textarea name="prompt" id="prompt-editor"
              style="width:100%;height:420px;background:#11111b;border:1px solid #45475a;
                     color:#cdd6f4;padding:14px;border-radius:6px;font-family:monospace;
                     font-size:13px;line-height:1.6;resize:vertical;"
              oninput="document.getElementById('char-count').textContent=this.value.length"
              spellcheck="false">{safe_prompt}</textarea>
    <div style="display:flex;justify-content:space-between;align-items:center;margin-top:12px;flex-wrap:wrap;gap:8px;">
      <span style="color:#6c7086;font-size:12px;">
        <span id="char-count">{char_count}</span> caracteres
      </span>
      <div style="display:flex;gap:10px;">
        <button type="submit" formaction="/dashboard/prompt/restore"
                style="background:#313244;color:#f38ba8;border:1px solid #f38ba8;
                       border-radius:6px;padding:8px 16px;cursor:pointer;font-size:13px;"
                onclick="return confirm('¿Restaurar el prompt por defecto? Se perderán los cambios.')">
          Restaurar por defecto
        </button>
        <button type="submit"
                style="background:#a6e3a1;color:#11111b;border:none;border-radius:6px;
                       padding:8px 20px;cursor:pointer;font-size:14px;font-weight:bold;">
          Guardar cambios
        </button>
      </div>
    </div>
  </form>"""


def _render_tts_settings(current: dict) -> str:
    """Sección de configuración de voz para el dashboard."""
    voice_options = ""
    for v_id, v_label in TTS_VOICES_ES:
        selected = 'selected' if v_id == current.get("voice") else ''
        voice_options += f'<option value="{v_id}" {selected}>{v_label}</option>\n'

    rate_val  = current.get("rate",  "-18%").replace("%", "")
    pitch_val = current.get("pitch", "-5Hz").replace("Hz", "")

    return f"""
  <h2 style="color:#89b4fa;margin:32px 0 12px;font-size:16px;text-transform:uppercase;letter-spacing:1px;">
    Configuración de Voz
  </h2>
  <p style="color:#6c7086;font-size:13px;margin-bottom:16px;">
    Afecta las respuestas de audio en mensajes de voz. Los cambios son inmediatos (sin reiniciar).
  </p>
  <form method="post" action="/dashboard/tts/settings" style="background:#1e1e2e;border-radius:8px;padding:20px;">
    <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:20px;align-items:end;flex-wrap:wrap;">

      <div>
        <label style="color:#888;font-size:12px;text-transform:uppercase;letter-spacing:1px;display:block;margin-bottom:8px;">Voz</label>
        <select name="voice" style="width:100%;background:#313244;border:1px solid #45475a;color:#cdd6f4;
                padding:8px 12px;border-radius:6px;font-size:14px;">
          {voice_options}
        </select>
      </div>

      <div>
        <label style="color:#888;font-size:12px;text-transform:uppercase;letter-spacing:1px;display:block;margin-bottom:8px;">
          Velocidad: <span id="rate-display">{rate_val}%</span>
        </label>
        <input type="range" name="rate" id="rate-slider" min="-50" max="20" step="1"
               value="{rate_val}"
               oninput="document.getElementById('rate-display').textContent=this.value+'%'"
               style="width:100%;accent-color:#89b4fa;">
        <div style="display:flex;justify-content:space-between;color:#6c7086;font-size:11px;margin-top:4px;">
          <span>Más lento</span><span>Normal</span><span>Más rápido</span>
        </div>
      </div>

      <div>
        <label style="color:#888;font-size:12px;text-transform:uppercase;letter-spacing:1px;display:block;margin-bottom:8px;">
          Tono: <span id="pitch-display">{pitch_val}Hz</span>
        </label>
        <input type="range" name="pitch" id="pitch-slider" min="-15" max="10" step="1"
               value="{pitch_val}"
               oninput="document.getElementById('pitch-display').textContent=this.value+'Hz'"
               style="width:100%;accent-color:#cba6f7;">
        <div style="display:flex;justify-content:space-between;color:#6c7086;font-size:11px;margin-top:4px;">
          <span>Más grave</span><span>Normal</span><span>Más agudo</span>
        </div>
      </div>

    </div>

    <div style="display:flex;gap:10px;margin-top:20px;align-items:center;">
      <button type="submit"
              style="background:#89b4fa;color:#11111b;border:none;border-radius:6px;
                     padding:8px 20px;cursor:pointer;font-size:14px;font-weight:bold;">
        Guardar configuración
      </button>
      <a href="/dashboard/tts/test"
         target="_blank"
         style="background:#313244;color:#cdd6f4;border:none;border-radius:6px;
                padding:8px 16px;cursor:pointer;font-size:14px;text-decoration:none;display:inline-block;">
        ▶ Probar voz actual
      </a>
      <span style="color:#6c7086;font-size:12px;">La prueba usa la configuración guardada.</span>
    </div>
  </form>"""


def _render_new_tg_users(users: list) -> str:
    """Sección con usuarios de Telegram recientes que aún no son psicólogos."""
    if not users:
        return ""

    items = ""
    for u in users:
        display = u.telegram_username or u.first_name or u.user_identifier
        chat_id = u.user_identifier.replace("tg_", "")
        since = u.created_at.strftime("%d/%m %H:%M") if u.created_at else ""
        items += f"""
        <div style="display:flex;align-items:center;justify-content:space-between;
                    background:#1e1e2e;border-radius:8px;padding:12px 16px;margin-bottom:8px;
                    border-left:4px solid #89b4fa;">
          <div>
            <strong style="color:#cdd6f4;">@{display}</strong>
            <span style="color:#6c7086;font-size:12px;margin-left:8px;">Chat ID: {chat_id}</span>
            <span style="color:#6c7086;font-size:12px;margin-left:8px;">{since}</span>
          </div>
          <form method="post" action="/dashboard/psychologists/add" style="display:flex;gap:6px;align-items:center;">
            <input type="hidden" name="telegram_chat_id" value="{chat_id}">
            <input type="text" name="name" placeholder="Nombre" required
                   style="background:#313244;border:1px solid #45475a;color:#cdd6f4;
                          padding:6px 10px;border-radius:6px;font-size:13px;width:160px;">
            <input type="text" name="role" value="Psicólogo"
                   style="background:#313244;border:1px solid #45475a;color:#cdd6f4;
                          padding:6px 10px;border-radius:6px;font-size:13px;width:110px;">
            <button type="submit"
                    style="background:#a6e3a1;color:#11111b;border:none;border-radius:6px;
                           padding:6px 14px;cursor:pointer;font-size:13px;font-weight:bold;
                           white-space:nowrap;">
              ✓ Agregar al equipo
            </button>
          </form>
        </div>"""

    return f"""
  <h2 style="color:#89b4fa;margin:32px 0 12px;font-size:16px;text-transform:uppercase;letter-spacing:1px;">
    Nuevos en Telegram
    <span style="background:#89b4fa;color:#11111b;border-radius:10px;padding:1px 8px;
                 font-size:11px;margin-left:8px;vertical-align:middle;">{len(users)}</span>
  </h2>
  <p style="color:#6c7086;font-size:13px;margin-bottom:12px;">
    Estos usuarios enviaron <code>/start</code> al bot pero aún no están en el equipo de profesionales.
  </p>
  {items}"""


_CRISIS_CATEGORIES = [
    "ideación suicida", "intento de suicidio", "ansiedad / pánico", "depresión",
    "violencia doméstica", "duelo", "abuso de sustancias", "crisis de identidad",
    "psicosis", "otro",
]
_RESOLUTION_TYPES = [
    "crisis contenida", "derivación profesional", "acompañamiento continuo",
    "pérdida de contacto", "intervención de emergencia", "gestión irresoluta", "otro",
]


def _render_dashboard(rows, psychologists, total_critical, total_high, total_escalated, new_tg_users=None, tts_settings=None, system_prompt=None, active_tab="crisis", filter_category="", filter_resolution="", filter_escalated="", error=""):
    rows_sorted = sorted(rows, key=lambda r: CRISIS_ORDER.get(r[0].crisis_level, 4))
    allow_delete = settings.ALLOW_DELETE_CONVERSATIONS

    # ── Tab Conversaciones ────────────────────────────────────────────────────
    cards = ""
    for conv, user in rows_sorted:
        color = CRISIS_COLOR.get(conv.crisis_level, "#6c757d")
        label = CRISIS_LABEL.get(conv.crisis_level, conv.crisis_level)
        escalated_badge = '<span style="margin-left:8px;color:#ff6b6b;font-size:12px;font-weight:bold;">🚨 Escalada</span>' if conv.escalated_to_human else ""
        started = conv.started_at.strftime("%d/%m %H:%M") if conv.started_at else "-"
        display_name = user.telegram_username or user.phone_number or user.user_identifier
        conv_id = str(conv.id)
        checkbox = (
            f'<input type="checkbox" name="conv_ids" value="{conv_id}" onclick="event.stopPropagation();syncDeleteBtn();"'
            f' style="width:18px;height:18px;cursor:pointer;accent-color:#f38ba8;flex-shrink:0;margin-right:10px;align-self:center;">'
            if allow_delete else ""
        )
        card_wrapper_open  = (f'<div style="display:flex;align-items:stretch;margin-bottom:12px;">{checkbox}'
                               f'<a href="/dashboard/conversation/{conv_id}" style="text-decoration:none;flex:1;display:block;">'
                               if allow_delete else
                               f'<a href="/dashboard/conversation/{conv_id}" style="text-decoration:none;display:block;margin-bottom:12px;">')
        card_wrapper_close = "</a></div>" if allow_delete else "</a>"
        cards += f"""
        {card_wrapper_open}
        <div style="border-left:5px solid {color};background:#1e1e2e;border-radius:8px;padding:16px;
                    cursor:pointer;transition:background 0.15s;" onmouseover="this.style.background='#24243e'" onmouseout="this.style.background='#1e1e2e'">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <div>
              <span style="background:{color};color:#fff;padding:2px 10px;border-radius:12px;font-size:12px;font-weight:bold;">{label}</span>
              {escalated_badge}
            </div>
            <div style="display:flex;align-items:center;gap:12px;">
              <span style="color:#888;font-size:12px;">{started}</span>
              <span style="color:#45475a;font-size:11px;">Ver conversación →</span>
            </div>
          </div>
          <div style="margin-top:10px;">
            <strong style="color:#cdd6f4;">{display_name}</strong>
            <span style="color:#888;font-size:12px;margin-left:8px;">({user.channel})</span>
          </div>
          <div style="color:#888;font-size:12px;margin-top:4px;">{conv.message_count} mensajes · ID {conv_id[:8]}{(" · <span style='color:#f9e2af;'>🤖 " + (conv.crisis_category or conv.crisis_category_auto) + "</span>") if (conv.crisis_category or conv.crisis_category_auto) else ""}</div>
        </div>
        {card_wrapper_close}"""

    delete_selected_btn_html = (
        '<button id="delete-selected-btn" type="button" disabled onclick="submitDeleteSelected();"'
        ' style="background:#3d1a1a;color:#f38ba8;border:1px solid #f38ba8;border-radius:6px;'
        'padding:6px 16px;cursor:pointer;font-size:13px;font-weight:bold;opacity:0.45;">'
        '🗑 Borrar seleccionadas (<span id="delete-count">0</span>)</button>'
        if allow_delete else ""
    )
    delete_hidden_form_html = (
        '<form id="delete-selected-form" method="post" action="/dashboard/conversations/delete-selected"></form>'
        if allow_delete else ""
    )

    # Opciones de filtro
    cat_opts = '<option value="">Todas las categorías</option>' + "".join(
        f'<option value="{c}"{" selected" if c == filter_category else ""}>{c.capitalize()}</option>'
        for c in _CRISIS_CATEGORIES
    )
    res_opts = '<option value="">Todas las resoluciones</option>' + "".join(
        f'<option value="{r}"{" selected" if r == filter_resolution else ""}>{r.capitalize()}</option>'
        for r in _RESOLUTION_TYPES
    )
    esc_checked = 'checked' if filter_escalated == "1" else ""
    active_filters = any([filter_category, filter_resolution, filter_escalated])
    filter_badge = f' <span style="background:#f9e2af;color:#11111b;border-radius:8px;padding:1px 8px;font-size:11px;vertical-align:middle;">Filtrado</span>' if active_filters else ""

    tab_conversations = f"""
  <div class="stats">
    <div class="stat"><div class="stat-n" style="color:#dc3545;">{total_critical}</div><div class="stat-l">Críticas</div></div>
    <div class="stat"><div class="stat-n" style="color:#fd7e14;">{total_high}</div><div class="stat-l">Altas</div></div>
    <div class="stat"><div class="stat-n" style="color:#ff6b6b;">{total_escalated}</div><div class="stat-l">Escaladas</div></div>
    <div class="stat"><div class="stat-n" style="color:#a6e3a1;">{len(rows)}</div><div class="stat-l">Activas total</div></div>
    <div class="stat"><div class="stat-n" style="color:#89b4fa;">{sum(1 for p in psychologists if p.is_active)}</div><div class="stat-l">Profesionales activos</div></div>
  </div>

  <form method="get" action="/dashboard" style="background:#1e1e2e;border-radius:8px;padding:14px 16px;margin-bottom:16px;display:flex;gap:12px;flex-wrap:wrap;align-items:flex-end;">
    <input type="hidden" name="tab" value="crisis">
    <div style="flex:1;min-width:180px;">
      <label style="color:#888;font-size:11px;text-transform:uppercase;letter-spacing:1px;display:block;margin-bottom:4px;">Categoría de crisis</label>
      <select name="filter_category" style="width:100%;background:#313244;border:1px solid #45475a;color:#cdd6f4;padding:7px 10px;border-radius:6px;font-size:13px;">{cat_opts}</select>
    </div>
    <div style="flex:1;min-width:180px;">
      <label style="color:#888;font-size:11px;text-transform:uppercase;letter-spacing:1px;display:block;margin-bottom:4px;">Resolución</label>
      <select name="filter_resolution" style="width:100%;background:#313244;border:1px solid #45475a;color:#cdd6f4;padding:7px 10px;border-radius:6px;font-size:13px;">{res_opts}</select>
    </div>
    <div style="display:flex;align-items:center;gap:6px;padding-bottom:2px;">
      <input type="checkbox" name="filter_escalated" value="1" id="f_esc" {esc_checked} style="width:16px;height:16px;accent-color:#f38ba8;">
      <label for="f_esc" style="color:#cdd6f4;font-size:13px;cursor:pointer;">Solo escaladas</label>
    </div>
    <button type="submit" style="background:#89b4fa;color:#11111b;border:none;border-radius:6px;padding:7px 16px;cursor:pointer;font-size:13px;font-weight:bold;">Filtrar</button>
    {"" if not active_filters else '<a href="/dashboard?tab=crisis" style="color:#f38ba8;font-size:13px;text-decoration:none;padding:7px 4px;">✕ Limpiar</a>'}
  </form>

  <div style="display:flex;align-items:center;justify-content:space-between;margin:0 0 12px;flex-wrap:wrap;gap:8px;">
    <h2 style="color:#89b4fa;font-size:16px;text-transform:uppercase;letter-spacing:1px;margin:0;">
      Conversaciones activas
      <span style="background:#a6e3a1;color:#11111b;border-radius:10px;padding:1px 8px;
                   font-size:11px;margin-left:8px;vertical-align:middle;">{len(rows)}</span>
      {filter_badge}
    </h2>
    {delete_selected_btn_html}
  </div>
  {delete_hidden_form_html}
  <div style="max-height:calc(100vh - 420px);overflow-y:auto;padding-right:6px;
              scrollbar-width:thin;scrollbar-color:#45475a #1e1e2e;">
    {cards if cards else '<p style="color:#888;text-align:center;padding:40px;">No hay conversaciones activas</p>'}
  </div>"""

    # ── Tab Configuración ─────────────────────────────────────────────────────
    psych_rows = ""
    for p in psychologists:
        status_color = "#a6e3a1" if p.is_active else "#f38ba8"
        status_label = "Activo" if p.is_active else "Inactivo"
        toggle_action = f"/dashboard/psychologists/{p.id}/toggle"
        delete_action = f"/dashboard/psychologists/{p.id}/delete"
        psych_rows += f"""
        <tr>
          <td style="padding:10px 8px;color:#cdd6f4;">{p.name}</td>
          <td style="padding:10px 8px;color:#888;">{p.role}</td>
          <td style="padding:10px 8px;font-family:monospace;font-size:12px;color:#89b4fa;">{p.telegram_chat_id}</td>
          <td style="padding:10px 8px;"><span style="color:{status_color};font-size:12px;font-weight:bold;">{status_label}</span></td>
          <td style="padding:10px 8px;white-space:nowrap;">
            <form method="post" action="{toggle_action}" style="display:inline;">
              <button type="submit" style="background:#313244;color:#cdd6f4;border:none;border-radius:4px;padding:4px 10px;cursor:pointer;font-size:12px;margin-right:4px;">
                {'Desactivar' if p.is_active else 'Activar'}
              </button>
            </form>
            <form method="post" action="{delete_action}" style="display:inline;" onsubmit="return confirm('¿Eliminar a {p.name}?');">
              <button type="submit" style="background:#45283e;color:#f38ba8;border:none;border-radius:4px;padding:4px 10px;cursor:pointer;font-size:12px;">
                Eliminar
              </button>
            </form>
          </td>
        </tr>"""

    tab_config = f"""
  <h2>Equipo de profesionales</h2>
  <table>
    <thead><tr><th>Nombre</th><th>Rol</th><th>Telegram Chat ID</th><th>Estado</th><th>Acciones</th></tr></thead>
    <tbody>
      {psych_rows if psych_rows else '<tr><td colspan="5" style="padding:20px;text-align:center;color:#888;">Sin profesionales configurados</td></tr>'}
    </tbody>
  </table>
  {'<div class="error-box">⚠ ' + _html_escape(error) + '</div>' if error else ''}
  <form method="post" action="/dashboard/psychologists/add">
    <div class="form-row">
      <input type="text" name="name" placeholder="Nombre completo" required>
      <input type="text" name="role" placeholder="Rol (ej: Psicólogo)" value="Psicólogo">
      <input type="text" name="telegram_chat_id" placeholder="Telegram Chat ID" required>
      <button type="submit" class="btn-add">+ Agregar</button>
    </div>
    <p class="hint">También podés pedirle al profesional que envíe <strong>/start</strong> al bot — aparecerá automáticamente en la sección de abajo.</p>
  </form>

  {_render_tts_settings(tts_settings or get_tts_settings())}
  {_render_prompt_editor(system_prompt or get_system_prompt_cache() or "")}
  {_render_new_tg_users(new_tg_users or [])}"""

    # ── Selección de tab activo ───────────────────────────────────────────────
    show_conv   = "block" if active_tab == "crisis"  else "none"
    show_config = "block" if active_tab == "config"  else "none"

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <link rel="icon" type="image/svg+xml" href="/favicon.svg">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <meta http-equiv="refresh" content="30" id="auto-refresh">
  <title>ChatVida — Dashboard</title>
  <style>
    *{{box-sizing:border-box;margin:0;padding:0}}
    body{{background:#11111b;color:#cdd6f4;font-family:-apple-system,sans-serif;padding:24px;max-width:960px;margin:0 auto}}
    h1{{color:#cba6f7;margin-bottom:4px}}
    h2{{color:#89b4fa;margin:32px 0 12px;font-size:16px;text-transform:uppercase;letter-spacing:1px}}
    .subtitle{{color:#6c7086;font-size:14px;margin-bottom:24px}}
    .stats{{display:flex;gap:16px;margin-bottom:24px;flex-wrap:wrap}}
    .stat{{background:#1e1e2e;border-radius:8px;padding:16px 24px;text-align:center;min-width:120px}}
    .stat-n{{font-size:32px;font-weight:bold}}
    .stat-l{{font-size:12px;color:#888;margin-top:4px}}
    table{{width:100%;border-collapse:collapse;background:#1e1e2e;border-radius:8px;overflow:hidden}}
    th{{padding:10px 8px;text-align:left;color:#888;font-size:12px;font-weight:600;text-transform:uppercase;border-bottom:1px solid #313244}}
    tr:hover td{{background:#24243e}}
    .form-row{{display:flex;gap:8px;flex-wrap:wrap;margin-top:16px}}
    input[type=text]{{background:#1e1e2e;border:1px solid #313244;color:#cdd6f4;padding:8px 12px;border-radius:6px;font-size:14px;flex:1;min-width:140px}}
    input[type=text]:focus{{outline:none;border-color:#89b4fa}}
    .btn-add{{background:#313244;color:#a6e3a1;border:1px solid #a6e3a1;border-radius:6px;padding:8px 16px;cursor:pointer;font-size:14px;white-space:nowrap}}
    .btn-add:hover{{background:#a6e3a1;color:#11111b}}
    .hint{{color:#6c7086;font-size:12px;margin-top:8px}}
  </style>
</head>
<body>
  <h1>ChatVida — Dashboard</h1>
  <p class="subtitle">Actualización automática cada 30 segundos · {len(rows)} conversaciones activas</p>

  {_nav_bar(active_tab)}

  <div id="tab-crisis" style="display:{show_conv};">
    {tab_conversations}
  </div>

  <div id="tab-config" style="display:{show_config};">
    {tab_config}
  </div>

<script>
  // Detener auto-refresh mientras el prompt está siendo editado
  (function() {{
    var ed = document.getElementById('prompt-editor');
    var mr = document.getElementById('auto-refresh');
    if (!ed || !mr) return;
    var orig = mr.content;
    ed.addEventListener('focus', function() {{ mr.parentNode && mr.parentNode.removeChild(mr); }});
    ed.addEventListener('blur',  function() {{
      var m = document.createElement('meta');
      m.httpEquiv = 'refresh'; m.content = orig; m.id = 'auto-refresh';
      document.head.appendChild(m);
    }});
  }})();

  function syncDeleteBtn() {{
    var boxes = document.querySelectorAll('input[name="conv_ids"]:checked');
    var btn = document.getElementById('delete-selected-btn');
    var cnt = document.getElementById('delete-count');
    if (!btn) return;
    cnt.textContent = boxes.length;
    btn.disabled = boxes.length === 0;
    btn.style.opacity = boxes.length > 0 ? '1' : '0.45';
    btn.style.cursor  = boxes.length > 0 ? 'pointer' : 'default';
  }}

  function submitDeleteSelected() {{
    var boxes = document.querySelectorAll('input[name="conv_ids"]:checked');
    if (boxes.length === 0) return;
    if (!confirm('⚠️ Eliminar ' + boxes.length + ' conversación(es)\\n\\nEsta acción NO se puede deshacer.\\n¿Continuar?')) return;
    var form = document.getElementById('delete-selected-form');
    boxes.forEach(function(cb) {{
      var h = document.createElement('input');
      h.type = 'hidden'; h.name = 'conv_ids'; h.value = cb.value;
      form.appendChild(h);
    }});
    form.submit();
  }}
</script>
</body>
</html>"""


def _render_conversation_detail(conv, user, messages, last_ts_iso: str = "") -> str:
    """Vista completa de una conversación para análisis por psicólogos."""
    import html as _html
    color = CRISIS_COLOR.get(conv.crisis_level, "#6c757d")
    _cid = str(conv.id)
    delete_conv_btn = (
        f'<form method="post" action="/dashboard/conversation/{_cid}/delete" style="display:inline;"'
        f' onsubmit="return confirm(\'⚠️ Eliminar esta conversación y todos sus mensajes\\n\\nEsta acción NO se puede deshacer.\\n¿Continuar?\');">'
        f'<button type="submit" style="background:#3d1a1a;color:#f38ba8;border:1px solid #f38ba8;border-radius:8px;'
        f'padding:6px 14px;cursor:pointer;font-size:13px;font-weight:bold;white-space:nowrap;">🗑 Eliminar</button></form>'
        if settings.ALLOW_DELETE_CONVERSATIONS else ""
    )
    label = CRISIS_LABEL.get(conv.crisis_level, conv.crisis_level)
    display_name = user.telegram_username or user.phone_number or user.user_identifier
    started = conv.started_at.strftime("%d/%m/%Y %H:%M") if conv.started_at else "-"
    escalated_info = ""
    if conv.escalated_to_human and conv.escalation_timestamp:
        escalated_info = f'<div style="background:#3d1f1f;border:1px solid #f38ba8;border-radius:8px;padding:12px 16px;margin-bottom:16px;">🚨 <strong style="color:#f38ba8;">Conversación escalada</strong> — {conv.escalation_timestamp.strftime("%d/%m %H:%M")}</div>'

    # Panel de categorización y resolución
    cat_auto = conv.crisis_category_auto or ""
    cat_confirmed = conv.crisis_category or ""
    res_type = conv.resolution_type or ""
    res_notes = _html.escape(conv.resolution_notes or "")

    cat_opts = '<option value="">— Seleccionar —</option>' + "".join(
        f'<option value="{c}"{" selected" if c == (cat_confirmed or cat_auto) else ""}>{c.capitalize()}</option>'
        for c in _CRISIS_CATEGORIES
    )
    res_opts = '<option value="">— Seleccionar —</option>' + "".join(
        f'<option value="{r}"{" selected" if r == res_type else ""}>{r.capitalize()}</option>'
        for r in _RESOLUTION_TYPES
    )
    auto_badge = (
        f'<span style="background:#313244;color:#f9e2af;border-radius:6px;padding:2px 8px;'
        f'font-size:11px;margin-left:8px;">🤖 IA sugiere: <strong>{cat_auto}</strong></span>'
        if cat_auto and not cat_confirmed else ""
    )
    confirmed_badge = (
        f'<span style="background:#1e2e1e;color:#a6e3a1;border-radius:6px;padding:2px 8px;'
        f'font-size:11px;margin-left:8px;">✓ Confirmada</span>'
        if cat_confirmed else ""
    )
    categorization_panel = f"""
  <div style="background:#1e1e2e;border-radius:8px;padding:16px;margin-bottom:16px;border:1px solid #313244;">
    <div style="font-size:13px;font-weight:bold;color:#89b4fa;margin-bottom:12px;text-transform:uppercase;letter-spacing:1px;">
      Clasificación clínica {auto_badge}{confirmed_badge}
    </div>
    <form method="post" action="/dashboard/conversation/{_cid}/categorize">
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:12px;">
        <div>
          <label style="color:#888;font-size:11px;text-transform:uppercase;letter-spacing:1px;display:block;margin-bottom:4px;">Tipo de crisis</label>
          <select name="crisis_category" style="width:100%;background:#313244;border:1px solid #45475a;color:#cdd6f4;padding:7px 10px;border-radius:6px;font-size:13px;">{cat_opts}</select>
        </div>
        <div>
          <label style="color:#888;font-size:11px;text-transform:uppercase;letter-spacing:1px;display:block;margin-bottom:4px;">Resolución</label>
          <select name="resolution_type" style="width:100%;background:#313244;border:1px solid #45475a;color:#cdd6f4;padding:7px 10px;border-radius:6px;font-size:13px;">{res_opts}</select>
        </div>
      </div>
      <div style="margin-bottom:12px;">
        <label style="color:#888;font-size:11px;text-transform:uppercase;letter-spacing:1px;display:block;margin-bottom:4px;">Notas clínicas (opcional)</label>
        <textarea name="resolution_notes" rows="2"
          style="width:100%;background:#313244;border:1px solid #45475a;color:#cdd6f4;padding:8px 10px;border-radius:6px;font-size:13px;resize:vertical;"
          placeholder="Observaciones del profesional...">{res_notes}</textarea>
      </div>
      <button type="submit" style="background:#a6e3a1;color:#11111b;border:none;border-radius:6px;padding:7px 20px;cursor:pointer;font-size:13px;font-weight:bold;">Guardar clasificación</button>
    </form>
  </div>"""

    bubbles = ""
    for msg in messages:
        if msg.role == "system":
            continue
        is_user = msg.role == "user"
        meta = msg.extra_metadata or {}
        is_handoff = not is_user and meta.get("handoff")
        bg = "#1e1e2e" if is_user else ("#1e2e1e" if is_handoff else "#2a2a3e")
        align = "flex-start" if is_user else "flex-end"
        name_color = "#89dceb" if is_user else ("#a6e3a1" if is_handoff else "#cba6f7")
        role_label = display_name if is_user else (meta.get("psychologist_name", "Psicólogo/a") if is_handoff else "ChatVida")
        ts = msg.timestamp.astimezone().strftime("%H:%M") if msg.timestamp else ""
        crisis_tag = ""
        if msg.crisis_keywords:
            crisis_tag = f'<span style="color:#f38ba8;font-size:10px;margin-left:6px;">⚠ {", ".join(msg.crisis_keywords[:3])}</span>'
        safe_content = _html.escape(msg.content)
        bubbles += f"""
        <div style="display:flex;justify-content:{align};margin-bottom:12px;">
          <div style="max-width:75%;background:{bg};border-radius:12px;padding:12px 16px;
                      border:1px solid #313244;">
            <div style="display:flex;align-items:baseline;gap:8px;margin-bottom:6px;">
              <span style="color:{name_color};font-size:12px;font-weight:bold;">{role_label}</span>
              <span style="color:#585b70;font-size:11px;">{ts}</span>
              {crisis_tag}
            </div>
            <div style="color:#cdd6f4;font-size:14px;line-height:1.6;white-space:pre-wrap;">{safe_content}</div>
          </div>
        </div>"""

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <link rel="icon" type="image/svg+xml" href="/favicon.svg">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Conversación — ChatVida</title>
  <style>
    *{{box-sizing:border-box;margin:0;padding:0}}
    body{{background:#11111b;color:#cdd6f4;font-family:-apple-system,sans-serif;padding:24px;max-width:900px;margin:0 auto}}
    h1{{color:#cba6f7;margin-bottom:4px}}
  </style>
</head>
<body>
  <h1>Conversación</h1>
  <p style="color:#6c7086;font-size:13px;margin:8px 0 20px;">
    {display_name} · {user.channel} · Iniciada {started} · {len(messages)} mensajes
  </p>

  <div style="display:flex;gap:12px;margin-bottom:20px;flex-wrap:wrap;align-items:center;">
    <span style="background:{color};color:#fff;padding:4px 14px;border-radius:12px;font-size:13px;font-weight:bold;">{label}</span>
    <span style="color:#888;font-size:13px;">ID: <code style="color:#89b4fa;">{str(conv.id)}</code></span>
    {'<span style="color:#f38ba8;font-size:13px;font-weight:bold;">🚨 Escalada</span>' if conv.escalated_to_human else ''}
    {_handoff_button(conv)}
    <a href="/dashboard"
       style="margin-left:auto;background:#cba6f7;color:#11111b;text-decoration:none;
              font-size:13px;font-weight:bold;padding:6px 18px;border-radius:8px;
              white-space:nowrap;transition:background 0.15s;"
       onmouseover="this.style.background='#b48fef'"
       onmouseout="this.style.background='#cba6f7'">← Dashboard</a>
    {delete_conv_btn}
  </div>

  <div id="live-status" style="display:none;align-items:center;gap:6px;margin-bottom:12px;padding:6px 14px;
       background:#1e3a2a;border:1px solid #a6e3a1;border-radius:8px;font-size:12px;color:#a6e3a1;">
    <span id="live-dot" style="width:8px;height:8px;border-radius:50%;background:#a6e3a1;
          animation:pulse 1.5s infinite;display:inline-block;"></span>
    <span>EN VIVO — esperando mensajes nuevos...</span>
  </div>
  <style>@keyframes pulse{{0%,100%{{opacity:1}}50%{{opacity:.3}}}}</style>

  {escalated_info}

  {categorization_panel}

  <div id="messages-container" style="border:1px solid #313244;border-radius:12px;padding:20px;
              max-height:60vh;overflow-y:auto;
              scrollbar-width:thin;scrollbar-color:#45475a #1e1e2e;">
    {bubbles if bubbles else '<p style="color:#888;text-align:center;padding:40px;" id="empty-msg">Sin mensajes</p>'}
  </div>

  {'<div style="margin-top:16px;background:#1e1e2e;border:1px solid #45475a;border-radius:12px;padding:16px;"><div style="font-size:12px;color:#a6e3a1;font-weight:bold;margin-bottom:10px;text-transform:uppercase;letter-spacing:1px;">💬 Responder como profesional</div><form id="psych-send-form" onsubmit="sendMsg(event)" style="display:flex;gap:8px;align-items:flex-end;"><textarea id="psych-msg" rows="3" placeholder="Escribí tu respuesta a ' + display_name + '..." style="flex:1;background:#313244;border:1px solid #45475a;color:#cdd6f4;padding:10px 12px;border-radius:8px;font-size:14px;resize:vertical;font-family:inherit;"></textarea><button type="submit" style="background:#a6e3a1;color:#11111b;border:none;border-radius:8px;padding:10px 20px;font-size:13px;font-weight:bold;cursor:pointer;white-space:nowrap;">Enviar</button></form><div id="send-feedback" style="font-size:12px;margin-top:6px;color:#888;"></div></div>' if conv.human_handoff_chat_id else ''}

<script>
(function(){{
  var convId = {_json.dumps(str(conv.id))};
  var afterTs = {_json.dumps(last_ts_iso)};
  var displayName = {_json.dumps(display_name)};
  var container = document.getElementById('messages-container');
  var liveBar = document.getElementById('live-status');

  function esc(s) {{
    return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  }}

  function bubble(msg) {{
    var isUser = msg.role === 'user';
    var isHandoff = !isUser && msg.handoff;
    var align = isUser ? 'flex-start' : 'flex-end';
    var bg = isUser ? '#1e1e2e' : (isHandoff ? '#1e2e1e' : '#2a2a3e');
    var nc = isUser ? '#89dceb' : (isHandoff ? '#a6e3a1' : '#cba6f7');
    var name = isUser ? esc(displayName) : (isHandoff ? esc(msg.psychologist_name || 'Psicólogo/a') : 'ChatVida');
    var crisis = (msg.crisis_keywords && msg.crisis_keywords.length > 0)
      ? '<span style="color:#f38ba8;font-size:10px;margin-left:6px;">⚠ ' + esc(msg.crisis_keywords.slice(0,3).join(', ')) + '</span>'
      : '';
    return '<div style="display:flex;justify-content:' + align + ';margin-bottom:12px;" data-msg-id="' + esc(msg.id) + '">'
      + '<div style="max-width:75%;background:' + bg + ';border-radius:12px;padding:12px 16px;border:1px solid #313244;">'
      + '<div style="display:flex;align-items:baseline;gap:8px;margin-bottom:6px;">'
      + '<span style="color:' + nc + ';font-size:12px;font-weight:bold;">' + name + '</span>'
      + '<span style="color:#585b70;font-size:11px;">' + esc(msg.ts) + '</span>'
      + crisis + '</div>'
      + '<div style="color:#cdd6f4;font-size:14px;line-height:1.6;white-space:pre-wrap;">' + esc(msg.content) + '</div>'
      + '</div></div>';
  }}

  var url = '/dashboard/conversation/' + convId + '/events' + (afterTs ? '?after=' + encodeURIComponent(afterTs) : '');
  var es = new EventSource(url);

  es.onopen = function() {{
    liveBar.style.display = 'flex';
  }};

  es.onmessage = function(e) {{
    if (e.data === 'connected') {{ liveBar.style.display = 'flex'; return; }}
    try {{
      var msg = JSON.parse(e.data);
      if (msg.error) return;
      var empty = document.getElementById('empty-msg');
      if (empty) empty.remove();
      if (!container.querySelector('[data-msg-id="' + msg.id + '"]')) {{
        container.insertAdjacentHTML('beforeend', bubble(msg));
        container.scrollTop = container.scrollHeight;
      }}
    }} catch(err) {{}}
  }};

  es.onerror = function() {{
    liveBar.style.display = 'none';
  }};
}})();

function sendMsg(e) {{
  e.preventDefault();
  var txt = document.getElementById('psych-msg').value.trim();
  var fb = document.getElementById('send-feedback');
  if (!txt) return;
  fb.textContent = 'Enviando...';
  fb.style.color = '#888';
  fetch('/dashboard/conversation/' + {_json.dumps(str(conv.id))} + '/send', {{
    method: 'POST',
    headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{message: txt}})
  }}).then(function(r) {{ return r.json(); }}).then(function(d) {{
    if (d.ok) {{
      document.getElementById('psych-msg').value = '';
      fb.textContent = '✓ Enviado';
      fb.style.color = '#a6e3a1';
      setTimeout(function(){{ fb.textContent = ''; }}, 2000);
    }} else {{
      fb.textContent = '⚠ Error: ' + (d.error || 'desconocido');
      fb.style.color = '#f38ba8';
    }}
  }}).catch(function() {{
    fb.textContent = '⚠ Error de red';
    fb.style.color = '#f38ba8';
  }});
}}
</script>
</body>
</html>"""


@app.get("/dashboard/conversation/{conv_id}", response_class=HTMLResponse)
async def conversation_detail(
    conv_id: str,
    db: AsyncSession = Depends(get_db_dependency),
    _auth: None = Depends(_require_dashboard_auth),
):
    """Vista completa de una conversación para análisis clínico."""
    from uuid import UUID
    try:
        uid = UUID(conv_id)
    except ValueError:
        return HTMLResponse("<p>ID inválido</p>", status_code=400)

    conv_result = await db.execute(
        select(Conversation, User)
        .join(User, Conversation.user_id == User.id)
        .where(Conversation.id == uid)
    )
    row = conv_result.first()
    if not row:
        return HTMLResponse("<p>Conversación no encontrada</p>", status_code=404)

    conv, user = row
    msg_result = await db.execute(
        select(Message)
        .where(Message.conversation_id == uid)
        .order_by(Message.timestamp)
    )
    messages = list(msg_result.scalars().all())
    visible = [m for m in messages if m.role != "system"]
    last_ts_iso = visible[-1].timestamp.isoformat() if visible else datetime.now(timezone.utc).isoformat()
    return HTMLResponse(_render_conversation_detail(conv, user, messages, last_ts_iso))


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(
    tab: str = "crisis",
    filter_category: str = "",
    filter_resolution: str = "",
    filter_escalated: str = "",
    error: str = "",
    db: AsyncSession = Depends(get_db_dependency),
    _auth: None = Depends(_require_dashboard_auth),
):
    """Dashboard para psicólogos — conversaciones y gestión de profesionales."""
    from sqlalchemy import and_
    query = (
        select(Conversation, User)
        .join(User, Conversation.user_id == User.id)
        .where(Conversation.is_active == True)
    )
    if filter_category:
        query = query.where(
            (Conversation.crisis_category == filter_category) |
            (Conversation.crisis_category_auto == filter_category)
        )
    if filter_resolution:
        query = query.where(Conversation.resolution_type == filter_resolution)
    if filter_escalated == "1":
        query = query.where(Conversation.escalated_to_human == True)

    conv_result = await db.execute(
        query.order_by(Conversation.escalation_timestamp.desc().nullslast(), Conversation.started_at.desc())
        .limit(100)
    )
    rows = conv_result.all()

    psych_result = await db.execute(select(Psychologist).order_by(Psychologist.is_active.desc(), Psychologist.created_at))
    psychologists = list(psych_result.scalars().all())

    existing_chat_ids = {f"tg_{p.telegram_chat_id}" for p in psychologists}
    new_tg_result = await db.execute(
        select(User)
        .where(User.channel == "telegram")
        .order_by(User.created_at.desc())
        .limit(20)
    )
    new_tg_users = [u for u in new_tg_result.scalars().all() if u.user_identifier not in existing_chat_ids]

    total_escalated = sum(1 for r in rows if r[0].escalated_to_human)
    total_critical  = sum(1 for r in rows if r[0].crisis_level == "critical")
    total_high      = sum(1 for r in rows if r[0].crisis_level == "high")

    from core.llm_agent import llm_agent as _agent
    active_prompt = get_system_prompt_cache() or _agent._get_default_prompt()
    active_tab = tab if tab in ("crisis", "config") else "crisis"
    return HTMLResponse(_render_dashboard(
        rows, psychologists, total_critical, total_high, total_escalated,
        new_tg_users, get_tts_settings(), active_prompt, active_tab,
        filter_category, filter_resolution, filter_escalated, error=error,
    ))


@app.post("/dashboard/psychologists/add")
async def add_psychologist(
    name: str = Form(...),
    role: str = Form("Psicólogo"),
    telegram_chat_id: str = Form(...),
    db: AsyncSession = Depends(get_db_dependency),
    _auth: None = Depends(_require_dashboard_auth),
):
    """Agrega un nuevo profesional al equipo de guardia."""
    chat_id = telegram_chat_id.strip()
    existing = await db.execute(select(Psychologist).where(Psychologist.telegram_chat_id == chat_id))
    if existing.scalars().first():
        return RedirectResponse(f"/dashboard?tab=config&error=El+Chat+ID+{chat_id}+ya+está+registrado", status_code=303)
    p = Psychologist(name=name.strip(), role=role.strip(), telegram_chat_id=chat_id)
    db.add(p)
    await db.commit()
    return RedirectResponse("/dashboard?tab=config", status_code=303)


@app.post("/dashboard/psychologists/{psychologist_id}/toggle")
async def toggle_psychologist(
    psychologist_id: str,
    db: AsyncSession = Depends(get_db_dependency),
    _auth: None = Depends(_require_dashboard_auth),
):
    """Activa o desactiva un profesional."""
    from uuid import UUID
    result = await db.execute(select(Psychologist).where(Psychologist.id == UUID(psychologist_id)))
    p = result.scalar_one_or_none()
    if p:
        p.is_active = not p.is_active
        await db.commit()
    return RedirectResponse("/dashboard?tab=config", status_code=303)


@app.post("/dashboard/psychologists/{psychologist_id}/delete")
async def delete_psychologist(
    psychologist_id: str,
    db: AsyncSession = Depends(get_db_dependency),
    _auth: None = Depends(_require_dashboard_auth),
):
    """Elimina un profesional del equipo."""
    from uuid import UUID
    result = await db.execute(select(Psychologist).where(Psychologist.id == UUID(psychologist_id)))
    p = result.scalar_one_or_none()
    if p:
        await db.delete(p)
        await db.commit()
    return RedirectResponse("/dashboard?tab=config", status_code=303)


@app.post("/dashboard/prompt/save")
async def save_system_prompt(prompt: str = Form(...), _auth: None = Depends(_require_dashboard_auth)):
    """Guarda el prompt del sistema en DB y lo aplica en memoria inmediatamente."""
    async with get_async_db() as db:
        result = await db.execute(select(SystemSetting).where(SystemSetting.key == "system_prompt"))
        setting = result.scalar_one_or_none()
        if setting:
            setting.value = prompt
        else:
            db.add(SystemSetting(key="system_prompt", value=prompt))
        await db.commit()
    update_system_prompt_cache(prompt)
    return RedirectResponse("/dashboard?tab=config", status_code=303)


@app.post("/dashboard/prompt/restore")
async def restore_system_prompt(_auth: None = Depends(_require_dashboard_auth)):
    """Elimina el prompt personalizado y vuelve al default hardcodeado."""
    async with get_async_db() as db:
        result = await db.execute(select(SystemSetting).where(SystemSetting.key == "system_prompt"))
        setting = result.scalar_one_or_none()
        if setting:
            await db.delete(setting)
            await db.commit()
    update_system_prompt_cache(None)
    return RedirectResponse("/dashboard?tab=config", status_code=303)


@app.post("/dashboard/tts/settings")
async def save_tts_settings(
    voice: str = Form(...),
    rate:  str = Form(...),
    pitch: str = Form(...),
    _auth: None = Depends(_require_dashboard_auth),
):
    """Guarda configuración TTS en DB y actualiza en memoria (sin reiniciar)."""
    rate_str  = f"+{rate}%" if not rate.startswith(("-", "+")) else f"{rate}%"
    pitch_str = f"+{pitch}Hz" if not pitch.startswith(("-", "+")) else f"{pitch}Hz"

    async with get_async_db() as db:
        for key, value in [("tts_voice", voice), ("tts_rate", rate_str), ("tts_pitch", pitch_str)]:
            result = await db.execute(select(SystemSetting).where(SystemSetting.key == key))
            setting = result.scalar_one_or_none()
            if setting:
                setting.value = value
            else:
                db.add(SystemSetting(key=key, value=value))
        await db.commit()

    update_tts_settings(voice=voice, rate=rate_str, pitch=pitch_str)
    return RedirectResponse("/dashboard?tab=config", status_code=303)


@app.get("/dashboard/tts/test")
async def test_tts_voice(_auth: None = Depends(_require_dashboard_auth)):
    """Genera un audio de prueba con la configuración TTS actual."""
    from fastapi.responses import Response
    from core.tts import text_to_ogg
    sample = (
        "Hola, soy ChatVida. Estoy aquí para acompañarte. "
        "¿Cómo te sentís hoy?"
    )
    ogg_bytes = await text_to_ogg(sample)
    if not ogg_bytes:
        return JSONResponse({"error": "TTS no disponible"}, status_code=503)
    return Response(content=ogg_bytes, media_type="audio/ogg")


def _sql_is_select_only(sql: str) -> bool:
    """Valida que el SQL sea solo SELECT (Opción B de seguridad)."""
    import re
    clean = re.sub(r'--[^\n]*', '', sql)
    clean = re.sub(r'/\*.*?\*/', '', clean, flags=re.DOTALL)
    clean = clean.strip().upper()
    if clean.startswith('WITH'):
        return bool(re.search(r'\bSELECT\b', clean))
    return clean.startswith('SELECT')


@app.get("/dashboard/queries", response_class=HTMLResponse)
async def dashboard_queries(_auth: None = Depends(_require_dashboard_auth)):
    """Tab Consultas NL→SQL."""
    nav = _nav_bar("queries")
    return HTMLResponse(f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <link rel="icon" type="image/svg+xml" href="/favicon.svg">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>ChatVida — Consultas</title>
  <style>
    *{{box-sizing:border-box;margin:0;padding:0}}
    body{{background:#11111b;color:#cdd6f4;font-family:-apple-system,sans-serif;padding:24px;max-width:1100px;margin:0 auto}}
    h1{{color:#cba6f7;margin-bottom:4px}}
    .subtitle{{color:#6c7086;font-size:14px;margin-bottom:24px}}
    label{{color:#888;font-size:11px;text-transform:uppercase;letter-spacing:1px;display:block;margin-bottom:6px}}
    textarea{{width:100%;background:#1e1e2e;border:1px solid #45475a;color:#cdd6f4;padding:12px;
              border-radius:6px;font-family:monospace;font-size:13px;resize:vertical;line-height:1.5}}
    textarea:focus{{outline:none;border-color:#89b4fa}}
    .btn{{border:none;border-radius:6px;padding:8px 18px;cursor:pointer;font-size:13px;font-weight:bold;transition:opacity .15s}}
    .btn:disabled{{opacity:.4;cursor:default}}
    .btn-primary{{background:#89b4fa;color:#11111b}}
    .btn-success{{background:#a6e3a1;color:#11111b}}
    .btn-dl{{background:#313244;color:#cdd6f4;border:1px solid #45475a;font-size:12px;padding:6px 14px}}
    .btn-dl:hover{{background:#45475a}}
    table{{width:100%;border-collapse:collapse;font-size:13px}}
    th{{background:#313244;color:#89b4fa;padding:8px 10px;text-align:left;font-size:11px;
        text-transform:uppercase;letter-spacing:1px;position:sticky;top:0}}
    td{{padding:8px 10px;border-bottom:1px solid #1e1e2e;color:#cdd6f4;word-break:break-word;max-width:300px}}
    tr:hover td{{background:#1e1e2e}}
    .spinner{{display:inline-block;width:14px;height:14px;border:2px solid #45475a;
              border-top-color:#89b4fa;border-radius:50%;animation:spin .7s linear infinite;vertical-align:middle;margin-right:6px}}
    @keyframes spin{{to{{transform:rotate(360deg)}}}}
    .error-box{{background:#3d1a1a;border:1px solid #f38ba8;border-radius:6px;padding:12px 16px;color:#f38ba8;font-size:13px;margin-top:8px}}
    .hint-box{{background:#1e1e2e;border-radius:6px;padding:10px 14px;color:#6c7086;font-size:12px;line-height:1.8}}
  </style>
</head>
<body>
  <h1>ChatVida — Consultas a la Base de Datos</h1>
  <p class="subtitle">Preguntá en lenguaje natural · el sistema traduce a SQL · editá si es necesario · descargá los resultados</p>
  {nav}

  <div style="display:grid;grid-template-columns:1fr 1fr;gap:20px;margin-bottom:20px;">
    <div>
      <label>Pregunta en lenguaje natural</label>
      <textarea id="nl-input" rows="5"
        placeholder="Ej: ¿Cuántas conversaciones con ideación suicida tuvimos este mes?&#10;¿Cuál es el promedio de mensajes por conversación escalada?&#10;Mostrá los usuarios activos de la última semana"></textarea>
      <div style="display:flex;gap:10px;margin-top:10px;align-items:center;">
        <button class="btn btn-primary" id="translate-btn" onclick="translateQuery()">🔄 Traducir a SQL</button>
        <span id="translate-status" style="font-size:12px;color:#6c7086;"></span>
      </div>
    </div>
    <div>
      <label>SQL generado <span style="color:#6c7086;font-weight:normal;font-size:10px;">(podés editarlo antes de ejecutar)</span></label>
      <textarea id="sql-input" rows="5" placeholder="El SQL aparecerá aquí...&#10;También podés escribirlo directamente."></textarea>
      <div style="display:flex;gap:10px;margin-top:10px;align-items:center;">
        <button class="btn btn-success" id="execute-btn" onclick="executeQuery()">▶ Ejecutar</button>
        <span id="execute-status" style="font-size:12px;color:#6c7086;"></span>
      </div>
    </div>
  </div>

  <div class="hint-box" style="margin-bottom:20px;">
    <strong style="color:#cdd6f4;">Ejemplos de preguntas:</strong>
    ¿Cuántas conversaciones hubo por nivel de crisis? &nbsp;·&nbsp;
    Mostrá las últimas 10 conversaciones escaladas &nbsp;·&nbsp;
    ¿Qué porcentaje de conversaciones terminó en "crisis contenida"? &nbsp;·&nbsp;
    Promedio de mensajes por conversación este mes &nbsp;·&nbsp;
    Conversaciones con intervención del psicólogo la semana pasada
  </div>

  <div id="results-section" style="display:none;">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px;">
      <span id="results-count" style="color:#a6e3a1;font-size:13px;font-weight:bold;"></span>
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        <button class="btn btn-dl" onclick="downloadResults('json')">↓ JSON</button>
        <button class="btn btn-dl" onclick="downloadResults('csv')">↓ CSV</button>
        <button class="btn btn-dl" onclick="downloadResults('xlsx')">↓ XLSX</button>
        <button class="btn btn-dl" onclick="downloadResults('txt')">↓ TXT</button>
        <button class="btn btn-dl" onclick="downloadResults('md')">↓ MD</button>
        <button class="btn btn-dl" onclick="downloadResults('pdf')">↓ PDF</button>
        <button class="btn btn-dl" onclick="downloadResults('docx')">↓ DOCX</button>
      </div>
    </div>
    <div style="background:#1e1e2e;border-radius:8px;overflow:auto;max-height:55vh;border:1px solid #313244;">
      <table id="results-table"></table>
    </div>
    <form id="download-form" method="post" action="/dashboard/queries/download" target="_blank" style="display:none;">
      <input type="hidden" name="sql" id="download-sql">
      <input type="hidden" name="fmt" id="download-fmt">
    </form>
  </div>

  <div id="error-section" style="display:none;"></div>

<script>
var lastSql = '';

async function translateQuery() {{
  var nl = document.getElementById('nl-input').value.trim();
  if (!nl) return;
  var btn = document.getElementById('translate-btn');
  var st  = document.getElementById('translate-status');
  btn.disabled = true;
  st.innerHTML = '<span class="spinner"></span>Traduciendo...';
  try {{
    var r = await fetch('/dashboard/queries/translate', {{
      method: 'POST',
      headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify({{question: nl}})
    }});
    var data = await r.json();
    if (data.sql) {{
      document.getElementById('sql-input').value = data.sql;
      st.textContent = '✓ SQL generado';
    }} else {{
      st.textContent = 'Error: ' + (data.error || 'sin respuesta');
    }}
  }} catch(e) {{
    st.textContent = 'Error de red';
  }}
  btn.disabled = false;
}}

async function executeQuery() {{
  var sql = document.getElementById('sql-input').value.trim();
  if (!sql) return;
  var btn = document.getElementById('execute-btn');
  var st  = document.getElementById('execute-status');
  var res = document.getElementById('results-section');
  var err = document.getElementById('error-section');
  btn.disabled = true;
  st.innerHTML = '<span class="spinner"></span>Ejecutando...';
  res.style.display = 'none';
  err.style.display  = 'none';
  try {{
    var r = await fetch('/dashboard/queries/execute', {{
      method: 'POST',
      headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify({{sql: sql}})
    }});
    var data = await r.json();
    if (data.error) {{
      err.innerHTML = '<div class="error-box">⚠ ' + esc(data.error) + '</div>';
      err.style.display = 'block';
      st.textContent = '';
    }} else {{
      lastSql = sql;
      renderTable(data.columns, data.rows);
      document.getElementById('results-count').textContent = data.rows.length + ' fila(s) · ' + data.elapsed_ms + ' ms';
      res.style.display = 'block';
      st.textContent = '✓ ' + data.rows.length + ' resultado(s)';
    }}
  }} catch(e) {{
    err.innerHTML = '<div class="error-box">Error de red: ' + esc(String(e)) + '</div>';
    err.style.display = 'block';
    st.textContent = '';
  }}
  btn.disabled = false;
}}

function renderTable(cols, rows) {{
  var t = document.getElementById('results-table');
  var h = '<tr>' + cols.map(function(c) {{ return '<th>' + esc(c) + '</th>'; }}).join('') + '</tr>';
  var b = rows.map(function(row) {{
    return '<tr>' + row.map(function(v) {{
      return '<td>' + (v === null ? '<span style="color:#585b70">null</span>' : esc(String(v))) + '</td>';
    }}).join('') + '</tr>';
  }}).join('');
  t.innerHTML = '<thead>' + h + '</thead><tbody>' + b + '</tbody>';
}}

function downloadResults(fmt) {{
  if (!lastSql) return;
  document.getElementById('download-sql').value = lastSql;
  document.getElementById('download-fmt').value = fmt;
  document.getElementById('download-form').submit();
}}

function esc(s) {{
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}}

document.getElementById('nl-input').addEventListener('keydown', function(e) {{
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) translateQuery();
}});
document.getElementById('sql-input').addEventListener('keydown', function(e) {{
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) executeQuery();
}});
</script>
</body>
</html>""")


@app.post("/dashboard/queries/translate")
async def queries_translate(
    request: Request,
    _auth: None = Depends(_require_dashboard_auth),
):
    """Traduce lenguaje natural a SQL usando el LLM."""
    body = await request.json()
    question = (body.get("question") or "").strip()
    if not question:
        return JSONResponse({"error": "Pregunta vacía"}, status_code=400)
    agent = await get_llm_agent()
    sql = await agent.nl_to_sql(question)
    return JSONResponse({"sql": sql})


@app.post("/dashboard/queries/execute")
async def queries_execute(
    request: Request,
    _auth: None = Depends(_require_dashboard_auth),
):
    """Ejecuta un SELECT y devuelve los resultados como JSON."""
    import time as _time
    body = await request.json()
    sql = (body.get("sql") or "").strip()
    if not sql:
        return JSONResponse({"error": "SQL vacío"}, status_code=400)
    if not _sql_is_select_only(sql):
        return JSONResponse({"error": "Solo se permiten consultas SELECT. Por seguridad no se ejecutan INSERT, UPDATE, DELETE ni DROP."}, status_code=400)
    try:
        t0 = _time.monotonic()
        async with get_async_db() as db:
            from sqlalchemy import text
            result = await db.execute(text(sql))
            columns = list(result.keys())
            rows = [list(row) for row in result.fetchall()]
        elapsed_ms = round((_time.monotonic() - t0) * 1000)
        return JSONResponse({"columns": columns, "rows": rows, "elapsed_ms": elapsed_ms})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=400)


@app.post("/dashboard/queries/download")
async def queries_download(
    sql: str = Form(...),
    fmt: str = Form(...),
    _auth: None = Depends(_require_dashboard_auth),
):
    """Ejecuta el SQL y devuelve el archivo en el formato solicitado."""
    from fastapi.responses import Response, StreamingResponse as SR
    import csv, io, json as _json_mod

    if not _sql_is_select_only(sql):
        raise HTTPException(status_code=400, detail="Solo SELECT permitido")
    if fmt not in ("json", "csv", "xlsx", "txt", "md", "pdf", "docx"):
        raise HTTPException(status_code=400, detail="Formato no soportado")

    async with get_async_db() as db:
        from sqlalchemy import text
        result = await db.execute(text(sql))
        columns = list(result.keys())
        rows = [list(row) for row in result.fetchall()]

    if fmt == "json":
        data = _json_mod.dumps([dict(zip(columns, r)) for r in rows], ensure_ascii=False, indent=2, default=str)
        return Response(content=data, media_type="application/json",
                        headers={"Content-Disposition": "attachment; filename=consulta.json"})

    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(columns)
        w.writerows(rows)
        return Response(content=buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=consulta.csv"})

    if fmt == "txt":
        lines = ["\t".join(columns)]
        for r in rows:
            lines.append("\t".join("" if v is None else str(v) for v in r))
        return Response(content="\n".join(lines), media_type="text/plain; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=consulta.txt"})

    if fmt == "xlsx":
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Consulta"
        ws.append(columns)
        for r in rows:
            ws.append([None if v is None else v for v in r])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return Response(
            content=buf.read(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=consulta.xlsx"},
        )

    if fmt == "md":
        col_widths = [max(len(c), max((len(str(r[i])) for r in rows), default=0)) for i, c in enumerate(columns)]
        header = "| " + " | ".join(c.ljust(col_widths[i]) for i, c in enumerate(columns)) + " |"
        sep    = "| " + " | ".join("-" * col_widths[i] for i in range(len(columns))) + " |"
        body   = "\n".join(
            "| " + " | ".join(("" if v is None else str(v)).ljust(col_widths[i]) for i, v in enumerate(r)) + " |"
            for r in rows
        )
        md_text = f"# Consulta ChatVida\n\n{header}\n{sep}\n{body}\n\n_{len(rows)} fila(s)_\n"
        return Response(content=md_text, media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=consulta.md"})

    if fmt == "pdf":
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib import colors
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        from reportlab.lib.units import cm

        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                                leftMargin=1.5*cm, rightMargin=1.5*cm,
                                topMargin=1.5*cm, bottomMargin=1.5*cm)
        styles = getSampleStyleSheet()
        elements = [
            Paragraph("Consulta ChatVida", styles["Title"]),
            Spacer(1, 0.4*cm),
        ]

        table_data = [columns] + [[("" if v is None else str(v)) for v in r] for r in rows]
        t = Table(table_data, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND",   (0, 0), (-1, 0),  colors.HexColor("#1e3a5f")),
            ("TEXTCOLOR",    (0, 0), (-1, 0),  colors.white),
            ("FONTSIZE",     (0, 0), (-1, 0),  9),
            ("FONTSIZE",     (0, 1), (-1, -1), 8),
            ("ROWBACKGROUNDS",(0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f5f5")]),
            ("GRID",         (0, 0), (-1, -1), 0.3, colors.HexColor("#cccccc")),
            ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
            ("WORDWRAP",     (0, 0), (-1, -1), True),
        ]))
        elements.append(t)
        elements.append(Spacer(1, 0.3*cm))
        elements.append(Paragraph(f"{len(rows)} fila(s)", styles["Normal"]))
        doc.build(elements)
        buf.seek(0)
        return Response(content=buf.read(), media_type="application/pdf",
                        headers={"Content-Disposition": "attachment; filename=consulta.pdf"})

    if fmt == "docx":
        from docx import Document
        from docx.shared import Pt, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        document = Document()
        document.add_heading("Consulta ChatVida", level=1)

        table = document.add_table(rows=1 + len(rows), cols=len(columns))
        table.style = "Light List Accent 1"

        hdr = table.rows[0].cells
        for i, col in enumerate(columns):
            hdr[i].text = col
            run = hdr[i].paragraphs[0].runs[0]
            run.bold = True
            run.font.size = Pt(9)

        for ri, row in enumerate(rows):
            cells = table.rows[ri + 1].cells
            for ci, val in enumerate(row):
                cells[ci].text = "" if val is None else str(val)
                cells[ci].paragraphs[0].runs[0].font.size = Pt(8)

        document.add_paragraph(f"{len(rows)} fila(s)")
        buf = io.BytesIO()
        document.save(buf)
        buf.seek(0)
        return Response(
            content=buf.read(),
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": "attachment; filename=consulta.docx"},
        )


@app.get("/dashboard/metrics", response_class=HTMLResponse)
async def dashboard_metrics(
    days: int = 7,
    db: AsyncSession = Depends(get_db_dependency),
    _auth: None = Depends(_require_dashboard_auth),
):
    """Dashboard de métricas — Fase 5."""
    if days not in (0, 7, 30):
        days = 7
    data = await _compute_metrics(db, days)
    return HTMLResponse(_render_metrics_page(data, days))


# ============================================================================
# Handoff dashboard — tomar/liberar chat desde la web
# ============================================================================

def _handoff_button(conv) -> str:
    """Botón Tomar / Liberar chat según estado actual de la conversación."""
    conv_id = str(conv.id)
    if conv.human_handoff_chat_id:
        psych = _html_escape(conv.handoff_psychologist_name or "Profesional")
        return (
            f'<span style="color:#a6e3a1;font-size:12px;">🟢 Chat con {psych}</span>'
            f'<form method="post" action="/dashboard/conversation/{conv_id}/liberar" style="display:inline;">'
            f'<button style="background:#f38ba8;color:#11111b;border:none;border-radius:8px;'
            f'padding:5px 14px;font-size:12px;font-weight:bold;cursor:pointer;">Liberar chat</button>'
            f'</form>'
        )
    return (
        f'<form method="post" action="/dashboard/conversation/{conv_id}/takechat" style="display:inline;">'
        f'<button style="background:#a6e3a1;color:#11111b;border:none;border-radius:8px;'
        f'padding:5px 14px;font-size:12px;font-weight:bold;cursor:pointer;">🤝 Tomar el chat</button>'
        f'</form>'
    )


def _html_escape(s: str) -> str:
    import html as _h
    return _h.escape(s)


@app.post("/dashboard/conversation/{conv_id}/takechat", response_class=HTMLResponse)
async def dashboard_takechat(
    conv_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db_dependency),
    _auth: None = Depends(_require_dashboard_auth),
):
    """Toma el chat desde el dashboard (sin Telegram). Usa el chat_id -1 como marcador de dashboard."""
    from uuid import UUID
    try:
        uid = UUID(conv_id)
    except ValueError:
        return HTMLResponse("<p>ID inválido</p>", status_code=400)

    result = await db.execute(
        select(Conversation, User)
        .join(User, Conversation.user_id == User.id)
        .where(Conversation.id == uid)
    )
    row = result.first()
    if not row:
        return HTMLResponse("<p>No encontrada</p>", status_code=404)

    conv, user = row
    if not conv.human_handoff_chat_id:
        conv.human_handoff_chat_id = -1  # dashboard marker
        conv.handoff_psychologist_name = "Dashboard (web)"
        await db.commit()

        # Notificar al usuario vía Telegram si corresponde
        if user.channel == "telegram" and user.telegram_user_id:
            try:
                from integrations.telegram import get_telegram_bot
                bot = await get_telegram_bot()
                if bot.application:
                    await bot.application.bot.send_message(
                        chat_id=user.telegram_user_id,
                        text="👨‍⚕️ Un profesional se ha unido para acompañarte. Estás hablando ahora con un profesional. 💙",
                    )
            except Exception as e:
                app_logger.error(f"Error notificando handoff desde dashboard: {e}")

    return RedirectResponse(f"/dashboard/conversation/{conv_id}", status_code=303)


@app.post("/dashboard/conversation/{conv_id}/liberar", response_class=HTMLResponse)
async def dashboard_liberar(
    conv_id: str,
    db: AsyncSession = Depends(get_db_dependency),
    _auth: None = Depends(_require_dashboard_auth),
):
    """Libera el handoff desde el dashboard."""
    from uuid import UUID
    try:
        uid = UUID(conv_id)
    except ValueError:
        return HTMLResponse("<p>ID inválido</p>", status_code=400)

    result = await db.execute(
        select(Conversation, User)
        .join(User, Conversation.user_id == User.id)
        .where(Conversation.id == uid)
    )
    row = result.first()
    if not row:
        return HTMLResponse("<p>No encontrada</p>", status_code=404)

    conv, user = row
    if conv.human_handoff_chat_id:
        # Limpiar relay en memoria si existe
        from integrations.telegram import _active_relays
        _active_relays.pop(conv.human_handoff_chat_id, None)

        conv.human_handoff_chat_id = None
        conv.handoff_psychologist_name = None
        await db.commit()

        if user.channel == "telegram" and user.telegram_user_id:
            try:
                from integrations.telegram import get_telegram_bot
                bot = await get_telegram_bot()
                if bot.application:
                    await bot.application.bot.send_message(
                        chat_id=user.telegram_user_id,
                        text="La sesión con el profesional ha finalizado. Seguís conectado/a conmigo, ChatVida. 💙\n¿Cómo te sentís ahora?",
                    )
            except Exception as e:
                app_logger.error(f"Error notificando fin handoff desde dashboard: {e}")

    return RedirectResponse(f"/dashboard/conversation/{conv_id}", status_code=303)


# ============================================================================
# Endpoints de borrado — SOLO disponibles cuando ALLOW_DELETE_CONVERSATIONS=true
# ============================================================================

@app.post("/dashboard/conversations/delete-selected")
async def delete_selected_conversations(
    conv_ids: list[str] = Form(default=[]),
    db: AsyncSession = Depends(get_db_dependency),
    _auth: None = Depends(_require_dashboard_auth),
):
    """Elimina las conversaciones seleccionadas y sus mensajes. Solo disponible en modo pruebas."""
    if not settings.ALLOW_DELETE_CONVERSATIONS:
        raise HTTPException(status_code=403, detail="Borrado de conversaciones no habilitado")

    from uuid import UUID
    from sqlalchemy import delete as sql_delete
    deleted = 0
    for cid in conv_ids:
        try:
            uid = UUID(cid)
        except ValueError:
            continue
        await db.execute(sql_delete(Message).where(Message.conversation_id == uid))
        result = await db.execute(select(Conversation).where(Conversation.id == uid))
        conv = result.scalar_one_or_none()
        if conv:
            await db.delete(conv)
            deleted += 1
    await db.commit()
    app_logger.warning(f"⚠️  {deleted} conversaciones eliminadas desde el dashboard (selección)")
    return RedirectResponse("/dashboard", status_code=303)


@app.post("/dashboard/conversations/delete-all")
async def delete_all_conversations(
    db: AsyncSession = Depends(get_db_dependency),
    _auth: None = Depends(_require_dashboard_auth),
):
    """Elimina TODAS las conversaciones y sus mensajes. Solo disponible en modo pruebas."""
    if not settings.ALLOW_DELETE_CONVERSATIONS:
        raise HTTPException(status_code=403, detail="Borrado de conversaciones no habilitado")

    from sqlalchemy import delete as sql_delete
    await db.execute(sql_delete(Message))
    await db.execute(sql_delete(Conversation))
    await db.execute(sql_delete(User))
    await db.commit()
    app_logger.warning("⚠️  BORRADO MASIVO: todas las conversaciones eliminadas desde el dashboard")
    return RedirectResponse("/dashboard", status_code=303)


@app.post("/dashboard/conversation/{conv_id}/categorize")
async def categorize_conversation(
    conv_id: str,
    crisis_category: str = Form(default=""),
    resolution_type: str = Form(default=""),
    resolution_notes: str = Form(default=""),
    db: AsyncSession = Depends(get_db_dependency),
    _auth: None = Depends(_require_dashboard_auth),
):
    """Guarda la categorización clínica manual de una conversación."""
    from uuid import UUID
    try:
        uid = UUID(conv_id)
    except ValueError:
        return HTMLResponse("<p>ID inválido</p>", status_code=400)

    result = await db.execute(select(Conversation).where(Conversation.id == uid))
    conv = result.scalar_one_or_none()
    if conv:
        if crisis_category:
            conv.crisis_category = crisis_category
        if resolution_type:
            conv.resolution_type = resolution_type
        conv.resolution_notes = resolution_notes.strip() or None
        await db.commit()
        app_logger.info(f"Conversación {conv_id} categorizada: {crisis_category} / {resolution_type}")
    return RedirectResponse(f"/dashboard/conversation/{conv_id}", status_code=303)


@app.post("/dashboard/conversation/{conv_id}/send")
async def dashboard_send_message(
    conv_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db_dependency),
    _auth: None = Depends(_require_dashboard_auth),
):
    """Envía un mensaje del profesional (dashboard) al usuario en crisis vía Telegram."""
    from uuid import UUID
    try:
        uid = UUID(conv_id)
    except ValueError:
        return JSONResponse({"ok": False, "error": "ID inválido"}, status_code=400)

    body = await request.json()
    text = (body.get("message") or "").strip()
    if not text:
        return JSONResponse({"ok": False, "error": "Mensaje vacío"})

    result = await db.execute(
        select(Conversation, User)
        .join(User, Conversation.user_id == User.id)
        .where(Conversation.id == uid)
    )
    row = result.first()
    if not row:
        return JSONResponse({"ok": False, "error": "Conversación no encontrada"}, status_code=404)

    conv, user = row

    # Enviar mensaje vía Telegram si el usuario es del canal telegram
    if user.channel == "telegram" and user.telegram_user_id:
        try:
            from integrations.telegram import get_telegram_bot
            bot = await get_telegram_bot()
            if bot.application:
                await bot.application.bot.send_message(
                    chat_id=user.telegram_user_id,
                    text=f"👨‍⚕️ *{conv.handoff_psychologist_name or 'Profesional'}:*\n{text}",
                    parse_mode="Markdown",
                )
        except Exception as e:
            app_logger.error(f"Error enviando mensaje desde dashboard: {e}")
            return JSONResponse({"ok": False, "error": str(e)})

    # Guardar en DB como mensaje de handoff
    from database.models import Message as DBMessage
    msg = DBMessage(
        conversation_id=conv.id,
        user_id=user.id,
        role="assistant",
        content=text,
        channel=user.channel,
        extra_metadata={"handoff": True, "psychologist_name": conv.handoff_psychologist_name or "Profesional"},
    )
    db.add(msg)
    await db.commit()

    return JSONResponse({"ok": True})


@app.post("/dashboard/conversation/{conv_id}/delete")
async def delete_conversation(
    conv_id: str,
    db: AsyncSession = Depends(get_db_dependency),
    _auth: None = Depends(_require_dashboard_auth),
):
    """Elimina una conversación y sus mensajes. Solo disponible en modo pruebas."""
    if not settings.ALLOW_DELETE_CONVERSATIONS:
        raise HTTPException(status_code=403, detail="Borrado de conversaciones no habilitado")

    from uuid import UUID
    from sqlalchemy import delete as sql_delete
    try:
        uid = UUID(conv_id)
    except ValueError:
        return HTMLResponse("<p>ID inválido</p>", status_code=400)

    await db.execute(sql_delete(Message).where(Message.conversation_id == uid))
    result = await db.execute(select(Conversation).where(Conversation.id == uid))
    conv = result.scalar_one_or_none()
    if conv:
        await db.delete(conv)
    await db.commit()
    app_logger.warning(f"⚠️  Conversación {conv_id} eliminada desde el dashboard")
    return RedirectResponse("/dashboard", status_code=303)


# ============================================================================
# SSE — actualizaciones en tiempo real para vista de conversación
# ============================================================================

@app.get("/dashboard/conversation/{conv_id}/events")
async def conversation_events(
    conv_id: str,
    after: str = None,
    _auth: None = Depends(_require_dashboard_auth),
):
    """SSE stream — emite mensajes nuevos de la conversación en tiempo real."""
    from uuid import UUID

    try:
        uid = UUID(conv_id)
    except ValueError:
        return HTMLResponse("<p>ID inválido</p>", status_code=400)

    try:
        last_ts = datetime.fromisoformat(after) if after else datetime.now(timezone.utc)
    except Exception:
        last_ts = datetime.now(timezone.utc)

    async def event_generator():
        nonlocal last_ts
        yield "data: connected\n\n"
        while True:
            try:
                await asyncio.sleep(2)
                payloads = []
                new_last_ts = last_ts
                async with get_async_db() as db:
                    result = await db.execute(
                        select(Message)
                        .where(Message.conversation_id == uid)
                        .where(Message.timestamp > last_ts)
                        .order_by(Message.timestamp)
                    )
                    for msg in result.scalars():
                        if msg.role == "system":
                            continue
                        meta = msg.extra_metadata or {}
                        payloads.append(_json.dumps({
                            "id": str(msg.id),
                            "role": msg.role,
                            "content": msg.content,
                            "ts": msg.timestamp.astimezone().strftime("%H:%M") if msg.timestamp else "",
                            "crisis_keywords": msg.crisis_keywords or [],
                            "handoff": bool(meta.get("handoff")),
                            "psychologist_name": meta.get("psychologist_name", ""),
                        }))
                        new_last_ts = msg.timestamp
                for payload in payloads:
                    yield f"data: {payload}\n\n"
                last_ts = new_last_ts
            except asyncio.CancelledError:
                return
            except Exception as _sse_err:
                app_logger.error(f"SSE error en conv {conv_id}: {_sse_err}")

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ============================================================================
# Error handlers
# ============================================================================

@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    """Handler global de excepciones"""
    app_logger.error(f"Error no manejado: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "detail": str(exc) if settings.DEBUG else "An unexpected error occurred"
        }
    )


if __name__ == "__main__":
    import uvicorn

    # Para desarrollo local
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level=settings.LOG_LEVEL.lower()
    )
