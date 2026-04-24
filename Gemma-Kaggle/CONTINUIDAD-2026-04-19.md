# Documento de Continuidad — ChatVida × Gemma 4
## Sesión: 19 de abril de 2026

---

## Estado al cierre de sesión

### Contexto general
- Inscriptos en **The Gemma 4 Good Hackathon** (Kaggle / Google DeepMind)
- Premio: $200.000 USD | Deadline: **18 de mayo de 2026**
- Categoría elegida: **Health & Sciences / Future of Education**
- Solo 94 equipos inscriptos al momento de la inscripción — baja competencia

---

## Trabajo realizado hoy

### 1. Exploración y decisión estratégica
- Analizamos todas las competencias activas en Kaggle con premio en dinero
- Elegimos el Gemma 4 Good Hackathon por alineación con nuestro stack y baja competencia
- Decidimos presentar **ChatVida** (proyecto existente) adaptado para Gemma 4
- Exploramos el proyecto ChatVida existente en `~/Projects/ChatVida/` con un subagente

### 2. Estructura creada en Gemma-Kaggle/
```
~/Projects/ChatVida/Gemma-Kaggle/
├── PLAN-DE-FASES.md                        ← roadmap completo en 6 fases
├── DOCUMENTO FUNDACIONAL CHATVIDA GEMMA.md ← descripción completa del proyecto
└── CONTINUIDAD-2026-04-19.md               ← este archivo
```

### 3. Limpieza de modelos Ollama
Eliminados 15 modelos en desuso (~280 GB liberados). Quedan:
- `gemma4:26b` — modelo principal ChatVida (NUEVO)
- `qwen2.5:14b-16k` — modelo SAIPA (no tocar)
- `llama3.1:8b-16k` — modelo anterior ChatVida (fallback)
- `mxbai-embed-large`, `nomic-embed-text`, `bge-large` — embeddings SAIPA (no tocar)
- `minimax-m2.7:cloud`, `AgentricAi/AgentricAI_TLM` — sin uso claro, conservados

### 4. Actualización de Ollama
- Versión anterior: 0.4.4 (incompatible con Gemma 4)
- Versión actual: **0.21.0** (instalada vía install.sh)

### 5. Descarga de Gemma 4
- Modelo: `gemma4:26b` (17 GB)
- Estado: ✅ instalado y funcionando
- VRAM al 95% con este modelo — monitorear en producción

### 6. Fase 0 completada
**Archivos modificados:**

`~/Projects/ChatVida/.env`
- `LLM_MODEL` cambiado de `llama3.1:8b-16k` → `gemma4:26b`

`~/Projects/ChatVida/app/core/llm_agent.py`
- Método `_get_default_prompt()` reescrito completamente
- Nuevo prompt define el rol correcto de ChatVida:
  - Acompañante empático, no terapeuta
  - Primer contacto y puente hacia profesionales
  - Respuestas concisas (2-3 párrafos máximo)
  - Derivación automática ante crisis alta/crítica
  - Líneas de emergencia argentinas: CAS 135, SAME 107, Emergencias 911

### 7. Validación de Gemma 4 con el nuevo prompt
- Respuesta probada: concisa, empática, sin alarmismo ✅
- Tiempo de respuesta: lento por VRAM al 95% — mejorar con precarga del modelo

---

## Decisiones de diseño tomadas

| Decisión | Detalle |
|----------|---------|
| Rol de ChatVida | Acompañante + bumper, no terapeuta. Siempre deriva a humano en crisis |
| Modelo LLM | `gemma4:26b` — mejor calidad; fallback `gemma4:e4b` para hardware limitado |
| Escalado a humanos | Psicólogo dentro del sistema recibe alerta. CAS/emergencias como red de seguridad |
| Idioma de respuesta | Automático según el idioma del usuario (ES/EN/PT mínimo) |
| Líneas de crisis | Argentinas: CAS 135, SAME 107, 911, WhatsApp CAS +54 9 11 5275-1135 |
| Privacidad | Datos locales, nunca en la nube, cumplimiento Ley 25.326 |

---

## Próxima sesión — por dónde continuar

### Fase 1 — Corrección bugs WhatsApp (prioridad alta)

Hay 3 bugs identificados en `~/Projects/ChatVida/app/integrations/whatsapp.py`:

**Bug 1** — `_process_message()` línea ~280:
```python
# INCORRECTO:
async for db in get_db_dependency():
# CORRECTO:
async with get_db_dependency() as db:  # o equivalente async
```

**Bug 2** — Método inexistente en context_manager, línea ~306:
```python
# INCORRECTO:
context = await context_manager.get_context()
# CORRECTO:
context = await context_manager.get_context_for_llm()
```

**Bug 3** — Parámetros incorrectos en llamada a LLM, línea ~312:
```python
# INCORRECTO:
response = await llm_agent.generate_response(
    user_message=message_text,
    context=context,
    user_id=user.id,
    channel="whatsapp"
)
# CORRECTO (según firma real de generate_response):
response = await llm_agent.generate_response(
    db=db,
    messages=context,
    crisis_level=crisis_level
)
```

Después de corregir los bugs: vincular teléfono físico con Evolution API escaneando QR en `http://localhost:18080`.

### Fase 2 — Detección semántica de crisis
Reemplazar detección por keywords con llamada a Gemma 4 para clasificación semántica.
Ver detalles en `PLAN-DE-FASES.md`.

### Fase 3 — Escalado a profesionales
Implementar `EscalationManager` y dashboard para psicólogos.
La infraestructura en BD ya existe (campos `escalated_to_human`, `escalation_timestamp`).

---

## Archivos clave del proyecto ChatVida

```
~/Projects/ChatVida/
├── .env                              ← configuración (LLM_MODEL=gemma4:26b ✅)
├── docker-compose.yml                ← servicios: app, postgres, redis, evolution-api
├── app/
│   ├── main.py                       ← FastAPI app, endpoints
│   ├── config.py                     ← settings centralizados
│   ├── core/
│   │   ├── llm_agent.py              ← LLM, prompt, detección de crisis (MODIFICADO ✅)
│   │   └── context_manager.py        ← gestión de contexto Redis + PostgreSQL
│   ├── integrations/
│   │   ├── telegram.py               ← ✅ OPERATIVO
│   │   └── whatsapp.py               ← ⚠️ 3 bugs a corregir (ver arriba)
│   └── database/
│       └── models.py                 ← 6 tablas: users, conversations, messages, etc.
└── Gemma-Kaggle/                     ← carpeta de este proyecto
    ├── PLAN-DE-FASES.md
    ├── DOCUMENTO FUNDACIONAL CHATVIDA GEMMA.md
    └── CONTINUIDAD-2026-04-19.md     ← este archivo
```

---

## Comandos útiles para retomar

```bash
# Ver estado de los servicios
cd ~/Projects/ChatVida && ./status.sh

# Levantar todo
cd ~/Projects/ChatVida && ./start.sh

# Ver logs en tiempo real
docker logs chatvida-app -f --tail 50

# Probar Gemma 4 directamente
curl -s http://localhost:11434/api/generate \
  -d '{"model":"gemma4:26b","stream":false,"prompt":"Hola, ¿cómo estás?"}' \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['response'])"

# Ver modelos Ollama disponibles
ollama list
```

---

*Próxima sesión: arrancar por Fase 1 — corregir bugs de WhatsApp.*
