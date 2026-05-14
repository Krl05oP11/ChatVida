# ChatVida — AI-Powered Crisis Support for Latin America

> *"A cualquier hora, en cualquier crisis, ChatVida está a tu lado."*  
> *"Any hour, any crisis, ChatVida is by your side."*

[![Gemma 4](https://img.shields.io/badge/Powered%20by-Gemma%204-4285F4?logo=google&logoColor=white)](https://ai.google.dev/gemma)
[![Kaggle Hackathon](https://img.shields.io/badge/Gemma%204%20Good-Hackathon-20BEFF?logo=kaggle&logoColor=white)](https://www.kaggle.com/competitions/gemma-4-good)
[![License: MIT](https://img.shields.io/badge/License-MIT-a6e3a1.svg)](LICENSE)
[![Python 3.11](https://img.shields.io/badge/Python-3.11-89b4fa.svg)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-cba6f7.svg)](https://fastapi.tiangolo.com)

ChatVida is an emotional support and suicide crisis prevention chatbot that runs **entirely on local hardware** using **Gemma 4 via Ollama**. No conversation data ever leaves the server. Deployed via Telegram, it detects crisis levels in real time, responds with empathy calibrated to risk severity, and automatically alerts on-call mental health professionals when intervention is needed.

Built for the **Gemma 4 Good Hackathon** by Kaggle and Google DeepMind.

---

## The Problem

Suicide is the **second leading cause of death** among people aged 15–29 in Argentina and across Latin America. The OPS estimates the region accounts for 12% of global suicides despite representing only 8% of the world population.

The gap is not a lack of care — it's a **timing and access problem**:

- Crisis hotlines operate limited hours; crises don't
- Psychological care is financially inaccessible for most of the population
- Geographic isolation leaves rural communities without mental health services nearby
- Social stigma keeps people from asking family or friends for help
- Fear of judgment or hospitalization suppresses help-seeking

ChatVida exists at **3 AM**, when nothing else is available.

---

## Why Gemma 4 Is the Central Piece

The choice of Gemma 4 is not incidental — it's an architectural and ethical decision:

| Property | Why It Matters for ChatVida |
|----------|----------------------------|
| **Fully local via Ollama** | Mental health conversations never leave the server. Privacy is not a feature — it's the condition that makes people willing to open up. |
| **Native multimodal** | Users can share images for context (a distressing photo, a text that worries them). Gemma 4 processes text + images in a single call. |
| **Edge-ready (E2B / E4B variants)** | The E4B model runs on modest hardware without a high-end GPU, making ChatVida deployable at universities, municipalities, and NGOs without costly infrastructure. |
| **Open source & auditable** | Institutions adopting ChatVida can audit exactly how the model responds across crisis scenarios — impossible with proprietary cloud APIs. |
| **Advanced reasoning** | More coherent, contextually appropriate responses in emotionally nuanced conversations. |

---

## Features

- **Real-time crisis detection** — 5 levels (none / low / medium / high / critical), detected in a single LLM call alongside response generation, saving 20–30s of latency
- **Automatic escalation** — immediate parallel Telegram alerts to all active on-call psychologists when crisis is high or critical
- **Voice messages** — incoming voice transcribed with Whisper (faster-whisper, CPU), response synthesized with Coqui XTTS v2 (cloned voice) or edge-tts fallback
- **Image understanding** — photos sent by users are analyzed by Gemma 4 natively
- **Persistent context** — full conversation history in PostgreSQL, active context cached in Redis (TTL 1h)
- **Professional dashboard** — web UI for on-call psychologists: active crisis conversations sorted by severity, team management, system prompt editor, voice configuration
- **Metrics dashboard** — conversations per day, crisis distribution, escalation rate, avg response time, sentiment trend (Chart.js)
- **Complete local stack** — Gemma 4 + PostgreSQL + Redis + app, all Docker-composed

---

## Architecture

```
User (Telegram)
      │
      ▼
┌─────────────────────────────────┐
│  python-telegram-bot (polling)  │
└───────────────┬─────────────────┘
                │
                ▼
┌───────────────────────────────────────────────────┐
│  ChatVida Core (FastAPI / Python 3.11)            │
│                                                   │
│  generate_response_unified()                      │
│  ┌─────────────────────────────────────────────┐  │
│  │  Gemma 4 via Ollama (local, no cloud)       │  │
│  │  Single call → response + CRISIS_LEVEL tag  │  │
│  └─────────────────────────────────────────────┘  │
│                                                   │
│  EscalationManager ──→ Telegram (psychologists)   │
│  VoiceTranscriber  ←── Whisper base (CPU, int8)   │
│  TTS               ──→ Coqui XTTS v2 (host:5002)  │
│                         └─ edge-tts fallback       │
└────────────┬──────────────────────────────────────┘
             │
      ┌──────┴───────┐
      ▼              ▼
PostgreSQL 16     Redis 7
(conversations,   (context cache,
 users, metrics)   TTL 1 hour)
             │
             ▼
  ┌──────────────────────┐
  │  Dashboard (web UI)  │
  │  Crisis monitor      │
  │  Metrics / Charts    │
  └──────────────────────┘
```

**All components run on the same local server. No data leaves.**

---

## Screenshots

**Clinical dashboard — conversation detail with active escalation**

![ChatVida dashboard — escalated conversation detail](docs/ChatVida01.png)

*Crisis inbox sorted by severity · real-time SSE feed · psychologist handoff controls · clinical classification panel*

---

## Quick Start

### Prerequisites

- Docker + Docker Compose
- [Ollama](https://ollama.com) running on the host
- A Telegram Bot Token ([@BotFather](https://t.me/botfather))

### 1. Pull the model

```bash
ollama pull gemma4:e4b       # ~3.3 GB — recommended for most hardware
# ollama pull gemma4:12b     # higher quality, needs ~10 GB VRAM
```

### 2. Configure

```bash
cp .env.example .env
# Required: TELEGRAM_BOT_TOKEN, SECRET_KEY
# Optional: adjust LLM_MODEL, LOG_LEVEL
```

### 3. Start

```bash
docker compose up -d
```

### 4. Verify

```bash
docker compose ps
# Dashboard → http://localhost:18000/dashboard
# User: admin | Password: value of SECRET_KEY in .env
```

The bot is live. Send `/start` to your Telegram bot.

---

## Service Map

| Service | Host Port | Purpose |
|---------|-----------|---------|
| FastAPI app | `127.0.0.1:18000` | Main app + dashboard (localhost only) |
| PostgreSQL 16 | `15432` | Conversation and user persistence |
| Redis 7 | `16379` | Context cache |
| Ollama | `11434` (host) | Gemma 4 inference |
| Coqui TTS *(optional)* | `5002` (host) | Voice cloning with XTTS v2 |
| Evolution API *(deferred)* | `18080` | WhatsApp — container runs but reports unhealthy; WhatsApp channel is deferred pending Baileys compatibility fix (see Roadmap). Does not affect bot functionality. |

---

## Crisis Response Protocol

| Level | Trigger | System Action |
|-------|---------|---------------|
| **None / Low** | General emotional distress | Empathetic response, active listening |
| **Medium** | Mild crisis indicators | Empathetic response + professional resources |
| **High** | Clear crisis signals | Response + crisis hotlines + immediate alert to all on-call psychologists |
| **Critical** | Active suicidal ideation | Emergency response + hotlines + immediate alert + full audit log |

Crisis hotlines embedded (Argentina):  
📞 **CAS 135** (free, 24h) · **SAME 107** · **Emergency 911**

---

## Ethical Framework

ChatVida was designed with ethics as a hard constraint, not an afterthought:

- **No impersonation** — users always know they are talking to an AI system
- **Complementarity, not replacement** — ChatVida is a first contact and bridge, never a substitute for clinical judgment
- **Human oversight always** — no critical crisis is handled by AI alone; a human professional is always alerted
- **Privacy by design** — all processing is local; confidentiality is the foundation of trust in mental health support
- **User autonomy** — users can end the conversation, request data deletion, or opt out of research at any time
- **Transparent limitations** — the system communicates what it cannot do at the start of every conversation

Designed in compliance with **Argentina's Ley 25.326** (Personal Data Protection Act).

---

## Project Structure

```
ChatVida/
├── app/
│   ├── main.py              # FastAPI app, all dashboard routes
│   ├── config.py            # Pydantic settings from .env
│   ├── core/
│   │   ├── llm_agent.py     # Gemma 4 via Ollama, unified crisis+response call
│   │   ├── context_manager.py  # Redis cache + PostgreSQL persistence
│   │   ├── escalation.py    # Psychologist alerting
│   │   ├── tts.py           # Coqui XTTS v2 + edge-tts fallback
│   │   └── voice_transcriber.py  # faster-whisper STT
│   ├── database/
│   │   ├── models.py        # SQLAlchemy models
│   │   └── session.py       # Async engine + session factory
│   └── integrations/
│       └── telegram.py      # python-telegram-bot handler
├── Gemma-Kaggle/            # Hackathon documentation
├── docker-compose.yml
└── CLAUDE.md                # AI assistant context file
```

---

## Research Foundation

ChatVida is grounded in peer-reviewed research on AI-assisted mental health support:

- Chatbots like Woebot showed significant reductions in anxiety and depression symptoms in controlled studies
- The "low barrier to entry" effect: users disclose more to a perceived AI than to humans due to reduced fear of judgment
- Evidence supports chatbots as **first contact** tools that increase engagement with professional services, not as replacements

Ten peer-reviewed papers reviewed during development are included in the repository root under `Papers investigaciones ChatBots/`.

---

## Roadmap

- [ ] WhatsApp channel (Evolution API integration — currently blocked by Baileys/WA compatibility)
- [ ] Multi-language support (Portuguese for Brazil)
- [ ] Automated sentiment-based conversation quality scoring
- [ ] Anonymized research dataset export for institutional partners
- [ ] Offline mode for areas with intermittent connectivity

---

## Team

**Technical development:** Carlos Ponce — [Schaller & Ponce, Soluciones Educativas con IA](https://schaller-ponce.com.ar)  
**Pilot institution:** A private university in Entre Ríos, Argentina  
**Clinical validation:** In progress with the pilot institution's psychology faculty

---

## License

MIT License — free to deploy, adapt, and distribute. If you deploy ChatVida at your institution, we'd love to hear about it.

---

*Submission for the [Gemma 4 Good Hackathon](https://www.kaggle.com/competitions/gemma-4-good) — Kaggle / Google DeepMind, May 2026.*
