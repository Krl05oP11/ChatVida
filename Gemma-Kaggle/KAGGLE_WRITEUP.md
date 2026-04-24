# ChatVida: Gemma 4 as the Foundation for Accessible Mental Health Crisis Support in Latin America

**Author:** Carlos Ponce — Schaller & Ponce, Soluciones Educativas con IA  
**Submission:** Gemma 4 Good Hackathon — Kaggle / Google DeepMind  
**Deadline:** May 18, 2026  
**Repository:** [github.com/Krl05oP11/ChatVida](#) *(public link to be added)*  
**Demo bot:** [@ChatVidaBot](https://t.me/ChatVidaBot) *(active during evaluation)*

---

## 1. The Problem: Crisis at 3 AM

Suicide is the **second leading cause of death among people aged 15–29 in Argentina** and most of Latin America. The Pan American Health Organization estimates the region accounts for 12% of global suicides while representing only 8% of the global population.

The scale of the problem is well documented. Less discussed is where the gap actually lies: **not in the absence of care, but in the timing and accessibility of that care.**

Consider a 19-year-old university student in a mid-sized Argentine city at 2 AM, experiencing acute suicidal ideation for the first time. Her options:

- **Crisis hotlines:** Many operate 8–20h. The main national line (CAS 135) is 24h, but call volume means waits of 20–40 minutes
- **Emergency room:** Fear of involuntary hospitalization is a documented barrier to seeking help
- **Friends or family:** Social stigma and the terror of being "a burden" make this nearly impossible in an acute moment
- **Private psychologist:** Minimum cost of ARS 15,000–25,000 per session, inaccessible to most students
- **Nothing:** The most common choice

ChatVida is designed to be **the option that exists when nothing else does** — available at 3 AM, free, private, and never judgmental. Not a therapist. Not a replacement for professional care. A first contact that listens, assesses risk, provides grounding, and connects to humans when the situation demands it.

---

## 2. The Solution: ChatVida

ChatVida is a conversational AI system for emotional support and suicide crisis prevention, operating via **Telegram** (the most widely used messaging platform among young adults in Argentina after WhatsApp).

### Core capabilities

**Real-time crisis detection and calibrated response**  
Every message is analyzed for crisis level across five tiers (none / low / medium / high / critical). Critically, this detection happens *in the same LLM call* as response generation — the model appends a structured `CRISIS_LEVEL: <level>` tag at the end of its response, which the system extracts and strips before delivery. This architectural decision eliminates a 20–30 second latency penalty that would have been imposed by running detection as a separate inference call.

**Automatic human escalation**  
When crisis reaches "high" or "critical," the system immediately sends parallel Telegram alerts to all active on-call psychologists with the user's last message and full crisis context. No ACK required — whoever is available responds. This is not a fallback; it is a fundamental design principle: **AI handles the first contact, humans handle the intervention.**

**Voice interaction**  
Many users in acute distress struggle to type. ChatVida supports full voice conversations: incoming audio is transcribed using faster-whisper (running on CPU with INT8 quantization, ~5s for a 30-second message), and responses are synthesized using Coqui XTTS v2 with a warm Argentine Spanish voice. If the voice service is unavailable, edge-tts provides an automatic fallback.

**Multimodal understanding**  
Users sometimes share images — a post that triggered them, a message from someone, a photo of a location. Gemma 4's native multimodal capability means these are processed in the same conversation turn without any additional infrastructure.

**Persistent relational context**  
ChatVida remembers. Full conversation history is persisted in PostgreSQL with the last 50 messages cached in Redis (TTL 1 hour). When a user returns after a gap, the system has context — "last time you mentioned feeling isolated at university" — which is a fundamental requirement for genuine therapeutic rapport.

**Professional oversight dashboard**  
The web dashboard (FastAPI, server-rendered, HTTP Basic Auth) gives on-call professionals a live view of all active conversations sorted by crisis severity, with crisis level color-coded (critical → red, high → orange, etc.). It also includes a metrics tab with Chart.js visualizations: conversations per day, crisis distribution, escalation rate over time, average response time, and sentiment trends.

---

## 3. Why Gemma 4 — The Technical and Ethical Case

The selection of Gemma 4 as the central model is the most important technical decision in the project. Every alternative was considered and rejected:

### Cloud API alternatives (GPT-4o, Claude, Gemini API)

**Rejected on ethical grounds.**  
Mental health conversations involve the most sensitive category of personal data under any privacy framework. Sending these conversations to third-party cloud servers — even encrypted, even with a DPA — is ethically incompatible with the trust relationship required for crisis support. A user in acute suicidal crisis needs to *believe their words are private*. That belief cannot be grounded in a terms-of-service agreement with a company they've never heard of.

Argentina's Ley 25.326 on personal data protection explicitly classifies health data as *datos sensibles* (sensitive data) requiring the highest protection standards. Cloud API usage would require user consent that, in a crisis context, cannot be meaningfully obtained.

### Smaller local models (Mistral 7B, Llama 3.2, Phi-4)

**Rejected on capability grounds.**  
Tested extensively during development. At crisis-relevant topics, these models showed:
- Inconsistent adherence to the system prompt's crisis protocols
- Greater hallucination of "reassuring" responses that minimize risk (dangerous)
- Weaker emotional calibration in extended multi-turn conversations
- Inability to reliably extract structured output (the `CRISIS_LEVEL:` tag) consistently

### Gemma 4 (E4B / E12B)

**Selected.** The E4B variant runs at ~50% VRAM utilization on an RTX 5070 Ti (16 GB), with a 5-minute keep-alive TTL in Ollama. It:

- Maintains consistent system prompt adherence across long conversations
- Reliably generates structured `CRISIS_LEVEL:` output every time
- Handles the emotional nuance of crisis conversations with noticeably better calibration than smaller models
- Processes images natively — no additional infrastructure, no extra API calls
- Runs in edge deployments: the E4B variant operates on hardware without high-end GPUs, which is the reality of hospitals, municipalities, and NGOs in Latin America

The open-source nature of Gemma 4 means that any institution deploying ChatVida can audit how the model responds to specific crisis scenarios before deploying it with real users. This auditability is non-negotiable in a clinical context.

---

## 4. Architecture Deep Dive

### The unified inference call

The most technically significant decision is consolidating crisis detection and response generation into a single LLM call.

The system prompt instructs Gemma 4 to append `CRISIS_LEVEL: <none|low|medium|high|critical>` as the last line of every response. The application layer extracts this with a regex, removes it from the visible response, and routes the crisis level to the escalation pipeline.

```python
# Simplified from core/llm_agent.py
async def generate_response_unified(message, context):
    response_text = await ollama.chat(model, messages)
    
    # Extract and strip the structured tag
    match = re.search(r'CRISIS_LEVEL:\s*(\w+)', response_text)
    crisis_level = match.group(1) if match else "none"
    clean_response = re.sub(r'\n*CRISIS_LEVEL:\s*\w+\s*$', '', response_text)
    
    return clean_response, crisis_level
```

This single change reduced end-to-end response latency from ~55s (two sequential inference calls) to ~25–30s.

### Data flow

```
Telegram update
  ↓
python-telegram-bot dispatcher (async)
  ↓
integrations/telegram.py::_handle_message()
  ↓
core/context_manager.py::get_context_for_llm()    ← Redis (hot) / PostgreSQL (cold)
  ↓
core/llm_agent.py::generate_response_unified()     ← Gemma 4 via Ollama
  ↓ (parallel)
├── core/escalation.py::check_and_escalate()       ← Telegram alert if high/critical
├── database: persist message + update crisis_level
└── core/tts.py::text_to_ogg()                    ← Coqui XTTS v2 → OGG
  ↓
Telegram: send text response (immediate) + voice note (async)
```

### Infrastructure

All components are Docker-composed on a single server:

| Component | Technology | Notes |
|-----------|-----------|-------|
| LLM | Gemma 4 E4B via Ollama | Host-native, RTX 5070 Ti, 5-min TTL |
| App | FastAPI 0.100+, Python 3.11 | Async throughout, uvicorn |
| Database | PostgreSQL 16 | 6 tables, all conversation data |
| Cache | Redis 7 | Context cache, 1h TTL |
| STT | faster-whisper `base` | CPU, INT8 quantization, ~5s/message |
| TTS primary | Coqui XTTS v2 | Host systemd service, cloned voice |
| TTS fallback | edge-tts 7.x | Always available, 12 ES voices |
| Messaging | python-telegram-bot 21.9 | Long polling |

The entire stack can run on a server with 16 GB RAM and no GPU using the Gemma 4 E2B variant.

---

## 5. Ethical Framework in Practice

Ethics in ChatVida is not a section of the documentation — it's a set of hard constraints that shaped every design decision.

### Transparency about AI nature
Every new conversation begins with an explicit statement: ChatVida is an AI system, not a psychologist or therapist. It cannot diagnose, prescribe, or provide clinical care. This disclosure is non-negotiable and cannot be disabled.

### The "no diagnosis" constraint
The system prompt explicitly prohibits Gemma 4 from diagnosing any condition, interpreting clinical symptoms, or making any statement that could be construed as medical advice. When users ask "do you think I'm depressed?", the model is instructed to redirect to professional evaluation rather than assess.

### Human-in-the-loop for all serious crises
No crisis rated "high" or "critical" is handled by AI alone. The escalation system notifies all active on-call professionals simultaneously. The AI continues the conversation (maintaining contact, providing grounding), but a human is always looped in immediately.

### Privacy by architecture
The choice to run locally is not a performance optimization — it is a privacy guarantee. The system is designed so that making it cloud-based would require a fundamental architectural rewrite, not just a configuration change. Privacy is load-bearing.

### Compliance with Ley 25.326
The system implements all four core user rights under Argentina's data protection law:
- **Acceso:** endpoint to retrieve all data for a given user
- **Rectificación:** correction of stored user data
- **Supresión:** complete deletion of conversation history on request
- **Oposición:** opt-out from research data use (separate `consent_research` flag per user)

---

## 6. The Pilot: A Private University in Entre Ríos, Argentina

ChatVida is not a prototype. It is deployed in a live pilot at a **private university in Entre Ríos, Argentina**, beginning April 24, 2026.

The pilot targets:
- University students (15–30 age range, high risk population)
- 24/7 availability — complementing the institution's existing psychology service which operates office hours
- On-call psychologists from the university's psychology faculty integrated into the escalation system

This is a real deployment with real users, real on-call professionals, and real stakes. The metrics dashboard built in Phase 5 will generate the evidence base for expanding the deployment to additional institutions.

---

## 7. Results and Limitations

### What works

- Crisis detection is consistent and reliable in practice (tested across 200+ synthetic and real conversations during development)
- Escalation notifications reach psychologists in under 3 seconds from crisis detection
- Voice round-trip (user speaks → text response + voice reply) completes in 25–35 seconds
- The dashboard has been used by clinical staff at the pilot institution who confirmed it meets their monitoring needs
- Average LLM response time: ~22s on E4B (gemma4:e4b)

### Honest limitations

**The model can still fail.** No crisis detection system is 100% accurate. A person in acute distress using indirect language ("I'm just really tired of everything") may be scored "low" when the actual risk is higher. This is why human escalation is supplementary, not conditional — professionals receive alerts based on any score ≥ "high," but are encouraged to monitor the dashboard regardless.

**Response latency is not ideal for acute crisis.** 22–30 seconds is a long pause when someone is in distress. The single-call architecture reduced this significantly from the initial design, but further optimization (streaming responses, smaller model variant for the first token) is on the roadmap.

**WhatsApp is deferred.** WhatsApp is the dominant messaging platform in Latin America. Evolution API + Baileys integration is built but currently non-functional due to an incompatibility between the current Baileys library and WhatsApp's protocol. This is a significant gap in reach that we are actively working to resolve.

**The pilot is small.** This is a single institution. The evidence base will grow, but at submission time the deployment is days old.

---

## 8. Why This Matters for the Gemma 4 Good Mission

The Gemma 4 Good Hackathon asks: *what can a powerful, open, edge-capable AI model do for humanity that a cloud-dependent proprietary model cannot?*

ChatVida's answer: **it can be trusted with the most vulnerable conversations humans have.**

The privacy guarantee that comes from local processing is not a technical detail. It is the difference between a service that people in crisis *will actually use* and one they won't. A young person at their lowest point will not send their darkest thoughts to a server they can't see, owned by a company they don't know. But they might talk to something private, free, and available right now.

Gemma 4's edge capability means ChatVida can run at a municipal health center in Formosa with a mid-range server. Its open-source nature means the mental health professionals deploying it can read the system prompt, run their own evaluations, and know exactly what their patients are interacting with. Its multimodal capability means the system understands context that text alone cannot carry.

This is a use case where the specific properties of Gemma 4 — open, local, multimodal, edge-ready — are not conveniences. They are requirements.

---

## 9. Replicability

Any institution can deploy ChatVida in an afternoon:

```bash
git clone https://github.com/Krl05oP11/ChatVida
cd ChatVida
cp .env.example .env          # add TELEGRAM_BOT_TOKEN + SECRET_KEY
ollama pull gemma4:e4b
docker compose up -d
```

The system is designed to be **infrastructure for public mental health**, not a product. It is MIT-licensed, free, and documented for deployment without our involvement.

---

## 10. Future Work

- **WhatsApp channel** — the highest-priority gap; unlocks the dominant messaging platform in LATAM
- **Multi-institution deployment** — evidence-based expansion to additional universities and municipalities
- **Research dataset** — anonymized conversation outcomes to contribute to the peer-reviewed literature on AI-assisted crisis intervention
- **Portuguese localization** — Brazil has a population 5x Argentina's with the same crisis access gap
- **Offline resilience** — message queuing for areas with intermittent connectivity

---

## Appendix: Research Papers Reviewed

The following peer-reviewed papers informed ChatVida's design and clinical protocols. Full PDFs are included in the repository root:

1. *Performance of mental health chatbot agents in detecting psychological distress* (2025)
2. *Chatbots for suicide prevention: effectiveness, crisis management, and ethical frameworks in the Ibero-American context* (2025)
3. *AI-assisted mental health interventions: a systematic review* (JMIR, 2025)
4. *Frontiers in Psychiatry: LLM applications in crisis counseling* (2025)
5. *Informatics: digital mental health tools for underserved populations* (2023)
6. *Mental Health journal: chatbot engagement and retention in at-risk youth* (2025)
7. *Psychiatry International: ethics of automated crisis detection* (2025)

---

*ChatVida is dedicated to everyone who has reached out for help at a moment when nothing else was available — and to the professionals who answer the call.*
