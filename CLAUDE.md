# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Key Commands

```bash
# Start everything (app + Coqui TTS)
~/bin/start-chatvida.sh

# Stop everything and free VRAM
~/bin/stop-chatvida.sh

# After editing Python files in app/ — MUST build before recreate
docker compose build app && docker compose up -d --force-recreate app

# View live logs
docker compose logs -f app

# Check running containers
docker compose ps
```

Dashboard: `http://localhost:18000/dashboard` — HTTP Basic Auth, user: `admin`, password: value of `SECRET_KEY` in `.env`.

## Architecture

All code lives in `app/`. The container mounts `./app:/app` so Python edits are live **but require a container restart** (uvicorn doesn't auto-reload in production mode). Always rebuild the image when changing `requirements.txt` or `Dockerfile`.

### Request flow

```
Telegram message
  → integrations/telegram.py (python-telegram-bot, polling)
    → core/llm_agent.py::generate_response_unified()   ← single LLM call for both
        crisis detection (CRISIS_LEVEL: tag) + response
    → core/escalation.py::EscalationManager            ← notifies psychologists via Telegram if high/critical
    → core/tts.py                                       ← Coqui XTTS (host:5002) → OGG voice reply
    → database/ (PostgreSQL persistence)
    → Redis (context cache, TTL 1h)
```

### Key architectural decisions

**Single LLM call (`generate_response_unified`):** The model appends `CRISIS_LEVEL: <level>` at the end of its response; the code strips it before sending to the user. This saves ~20-30s vs two separate calls.

**TTS layering:** Coqui XTTS v2 runs as a systemd user service on the host at port 5002 (`coqui-tts.service`). If unreachable, `core/tts.py` falls back to `edge-tts`. TTS generation runs in `asyncio.create_task` parallel to DB writes.

**System prompt hot-reload:** `core/llm_agent.py` holds a module-level `_prompt_cache`. The dashboard's `/dashboard/prompt/save` writes to `system_settings` in PostgreSQL and calls `update_system_prompt_cache()` — no restart needed.

**Dashboard is server-rendered HTML** in `main.py` via `_render_dashboard()` and `_render_metrics_page()`. No frontend framework — pure f-strings with inline CSS (Catppuccin Mocha theme). Chart.js loaded from CDN for the metrics tab.

### Service map

| Service | Host port | Container port | Purpose |
|---------|-----------|----------------|---------|
| FastAPI app | 127.0.0.1:18000 | 8000 | Main app + dashboard |
| PostgreSQL | 15432 | 5432 | Conversation/user persistence |
| Redis | 16379 | 6379 | Context cache (TTL 1h) |
| Evolution API | 18080 | 8080 | WhatsApp (deferred — Baileys incompatible) |
| Coqui TTS | 5002 (host only) | — | Voice synthesis, systemd user service |
| Ollama | 11434 (host) | — | `gemma4:e4b` inference, RTX 5070 Ti |

### Database models (`app/database/models.py`)

- `User` — one per Telegram/WhatsApp identifier, `channel` ∈ {telegram, whatsapp, email}
- `Conversation` — session per user, holds `crisis_level`, `escalated_to_human`, `sentiment_analysis`
- `Message` — individual messages with `role` ∈ {user, assistant, system}, `sentiment_score`, `crisis_keywords`
- `Psychologist` — on-call professionals, managed from dashboard, notified via Telegram
- `SystemSetting` — key/value store for hot-reloadable config (system_prompt, tts_voice, tts_rate, tts_pitch)
- `ResearchMetric` — optional float metrics per conversation for research/Kaggle

### Environment

Critical `.env` vars: `SECRET_KEY`, `TELEGRAM_BOT_TOKEN`, `LLM_MODEL` (default `gemma4:e4b`).  
`HF_HUB_DISABLE_XET=1` and `WHISPER_MODEL_SIZE=base` are hardcoded in `docker-compose.yml` — Whisper fails without the XET flag.

Ollama is accessed from Docker via `http://host.docker.internal:11434`. UFW must allow 11434 from `172.16.0.0/12`.

## Coqui TTS service (host, not Docker)

```bash
systemctl --user start coqui-tts.service
journalctl --user -u coqui-tts.service -f
# Source: ~/Projects/coqui-tts-service/server.py
# Venv: ~/Projects/coqui-tts-service/.venv/ (Python 3.11 via pyenv)
```

`torch.load(weights_only=False)` patch is applied in `server.py` — required for TTS 0.22.0. `transformers==4.39.3` pinned in that venv (newer versions break TTS).
