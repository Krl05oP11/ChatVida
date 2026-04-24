"""
ChatVida - Aplicación principal FastAPI
Sistema de asistencia para prevención de crisis
"""

from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, HTMLResponse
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
        ("crisis",  "/dashboard",         "🔴 Conversaciones"),
        ("metrics", "/dashboard/metrics", "📊 Métricas"),
    ]
    items = "".join(
        f'<a href="{href}" style="margin-right:24px;font-size:15px;text-decoration:none;'
        + ('color:#cba6f7;border-bottom:2px solid #cba6f7;padding-bottom:6px;"'
           if key == active else 'color:#6c7086;"')
        + f'>{label}</a>'
        for key, href, label in links
    )
    return f'<div style="margin-bottom:24px;border-bottom:1px solid #313244;padding-bottom:12px;">{items}</div>'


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


def _render_dashboard(rows, psychologists, total_critical, total_high, total_escalated, new_tg_users=None, tts_settings=None, system_prompt=None):
    rows_sorted = sorted(rows, key=lambda r: CRISIS_ORDER.get(r[0].crisis_level, 4))

    cards = ""
    for conv, user in rows_sorted:
        color = CRISIS_COLOR.get(conv.crisis_level, "#6c757d")
        label = CRISIS_LABEL.get(conv.crisis_level, conv.crisis_level)
        escalated_badge = '<span style="margin-left:8px;color:#ff6b6b;font-size:12px;font-weight:bold;">🚨 Escalada</span>' if conv.escalated_to_human else ""
        started = conv.started_at.strftime("%d/%m %H:%M") if conv.started_at else "-"
        display_name = user.telegram_username or user.phone_number or user.user_identifier
        cards += f"""
        <div style="border-left:5px solid {color};background:#1e1e2e;border-radius:8px;padding:16px;margin-bottom:12px;">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <div>
              <span style="background:{color};color:#fff;padding:2px 10px;border-radius:12px;font-size:12px;font-weight:bold;">{label}</span>
              {escalated_badge}
            </div>
            <span style="color:#888;font-size:12px;">{started}</span>
          </div>
          <div style="margin-top:10px;">
            <strong style="color:#cdd6f4;">{display_name}</strong>
            <span style="color:#888;font-size:12px;margin-left:8px;">({user.channel})</span>
          </div>
          <div style="color:#888;font-size:12px;margin-top:4px;">{conv.message_count} mensajes · ID {str(conv.id)[:8]}</div>
        </div>"""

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
          <td style="padding:10px 8px;">
            <span style="color:{status_color};font-size:12px;font-weight:bold;">{status_label}</span>
          </td>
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

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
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
  <h1>ChatVida — Dashboard de Crisis</h1>
  <p class="subtitle">Actualización automática cada 30 segundos · {len(rows)} conversaciones activas</p>

  {_nav_bar("crisis")}

  <div class="stats">
    <div class="stat"><div class="stat-n" style="color:#dc3545;">{total_critical}</div><div class="stat-l">Críticas</div></div>
    <div class="stat"><div class="stat-n" style="color:#fd7e14;">{total_high}</div><div class="stat-l">Altas</div></div>
    <div class="stat"><div class="stat-n" style="color:#ff6b6b;">{total_escalated}</div><div class="stat-l">Escaladas</div></div>
    <div class="stat"><div class="stat-n" style="color:#a6e3a1;">{len(rows)}</div><div class="stat-l">Activas total</div></div>
    <div class="stat"><div class="stat-n" style="color:#89b4fa;">{sum(1 for p in psychologists if p.is_active)}</div><div class="stat-l">Profesionales activos</div></div>
  </div>

  <h2>Conversaciones activas</h2>
  <div>
    {cards if cards else '<p style="color:#888;text-align:center;padding:40px;">No hay conversaciones activas</p>'}
  </div>

  <h2>Equipo de profesionales</h2>
  <table>
    <thead>
      <tr>
        <th>Nombre</th><th>Rol</th><th>Telegram Chat ID</th><th>Estado</th><th>Acciones</th>
      </tr>
    </thead>
    <tbody>
      {psych_rows if psych_rows else '<tr><td colspan="5" style="padding:20px;text-align:center;color:#888;">Sin profesionales configurados</td></tr>'}
    </tbody>
  </table>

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

  {_render_new_tg_users(new_tg_users or [])}

<script>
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
</script>
</body>
</html>"""


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(db: AsyncSession = Depends(get_db_dependency), _auth: None = Depends(_require_dashboard_auth)):
    """Dashboard para psicólogos — conversaciones y gestión de profesionales."""
    conv_result = await db.execute(
        select(Conversation, User)
        .join(User, Conversation.user_id == User.id)
        .where(Conversation.is_active == True)
        .order_by(Conversation.escalation_timestamp.desc().nullslast(), Conversation.started_at.desc())
        .limit(50)
    )
    rows = conv_result.all()

    psych_result = await db.execute(select(Psychologist).order_by(Psychologist.is_active.desc(), Psychologist.created_at))
    psychologists = list(psych_result.scalars().all())

    # Usuarios de Telegram recientes que aún no están en la tabla de psicólogos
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
    return HTMLResponse(_render_dashboard(
        rows, psychologists, total_critical, total_high, total_escalated,
        new_tg_users, get_tts_settings(), active_prompt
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
    p = Psychologist(name=name.strip(), role=role.strip(), telegram_chat_id=telegram_chat_id.strip())
    db.add(p)
    await db.commit()
    return RedirectResponse("/dashboard", status_code=303)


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
    return RedirectResponse("/dashboard", status_code=303)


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
    return RedirectResponse("/dashboard", status_code=303)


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
    return RedirectResponse("/dashboard", status_code=303)


@app.post("/dashboard/prompt/restore")
async def restore_system_prompt(_auth: None = Depends(_require_dashboard_auth)):
    """Elimina el prompt personalizado y vuelve al default hardcodeado."""
    async with get_async_db() as db:
        result = await db.execute(select(SystemSetting).where(SystemSetting.key == "system_prompt"))
        setting = result.scalar_one_or_none()
        if setting:
            await db.delete(setting)
            await db.commit()
    update_system_prompt_cache(None)  # vaciar cache → llm_agent usa _get_default_prompt()
    return RedirectResponse("/dashboard", status_code=303)


@app.post("/dashboard/tts/settings")
async def save_tts_settings(
    voice: str = Form(...),
    rate:  str = Form(...),
    pitch: str = Form(...),
    _auth: None = Depends(_require_dashboard_auth),
):
    """Guarda configuración TTS en DB y actualiza en memoria (sin reiniciar)."""
    # edge-tts exige signo explícito: "+2%" no "2%"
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
    return RedirectResponse("/dashboard", status_code=303)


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
