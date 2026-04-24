# ChatVida × Gemma 4 — Plan de Fases
## Kaggle: The Gemma 4 Good Hackathon | Deadline: 18 de mayo de 2026

---

## Contexto

ChatVida es un sistema de apoyo emocional y prevención de crisis suicida que opera vía
Telegram y WhatsApp. Este plan describe la adaptación del sistema existente para incorporar
Gemma 4 como modelo central, con foco en privacidad, funcionamiento local (sin nube) y
escalado a profesionales de salud mental.

---

## Fase 0 — Fundación y setup (Gemma 4)

**Objetivo:** Tener Gemma 4 corriendo localmente y validar que responde con la
calidad empática necesaria para un chatbot de crisis.

**Tareas:**
- [ ] `ollama pull gemma4:e12b` — descargar modelo
- [ ] Probar respuestas de Gemma 4 con el prompt actual de ChatVida
- [ ] Comparar calidad empática: Gemma 4 vs llama3.1:8b actual
- [ ] Ajustar temperatura y parámetros de generación para contexto de crisis
- [ ] Actualizar `.env` de ChatVida: `LLM_MODEL=gemma4:e12b`
- [ ] Verificar que el sistema completo (Telegram → Ollama → respuesta) funciona con Gemma 4
- [ ] Documentar hallazgos sobre comportamiento del modelo

**Entregable:** ChatVida corriendo con Gemma 4, conversación de prueba documentada.

---

## Fase 1 — Corrección de WhatsApp

**Objetivo:** Tener el canal WhatsApp completamente funcional (bug fixes conocidos).

**Tareas:**
- [ ] Corregir bug en `_process_message()`: dependencia de DB incorrecta
- [ ] Corregir llamada a `context_manager.get_context()` → `get_context_for_llm()`
- [ ] Corregir parámetros de `llm_agent.generate_response()` en whatsapp.py
- [ ] Probar flujo completo Telegram → mismo que WhatsApp (misma lógica)
- [ ] Vincular teléfono físico con Evolution API (escanear QR)
- [ ] Prueba end-to-end: mensaje WhatsApp → respuesta con Gemma 4

**Entregable:** ChatVida multicanal operativo (Telegram + WhatsApp).

---

## Fase 2 — Detección semántica de crisis con Gemma 4

**Objetivo:** Reemplazar la detección de crisis por keywords con análisis semántico
real usando Gemma 4, mejorando significativamente la precisión.

**Tareas:**
- [ ] Diseñar prompt de clasificación de crisis (nivel none/low/medium/high/critical)
- [ ] Implementar `semantic_crisis_detection()` en `llm_agent.py`
- [ ] Crear set de prueba con 50 mensajes etiquetados (junto al psicólogo colaborador)
- [ ] Validar precisión del clasificador vs keywords actuales
- [ ] Integrar clasificación semántica en el flujo principal
- [ ] Mantener keywords como fallback rápido (si LLM no responde en <2s)

**Entregable:** Clasificador de crisis semántico con métricas de precisión documentadas.

---

## Fase 3 — Escalado a profesionales de salud mental

**Objetivo:** Implementar el sistema de notificación y transferencia a humanos cuando
se detecta crisis alta o crítica. Este es el feature más importante éticamente.

**Tareas:**
- [ ] Definir protocolo de escalado con el psicólogo colaborador (quién recibe, cuándo, cómo)
- [ ] Implementar `EscalationManager` en nuevo archivo `app/core/escalation.py`
- [ ] Notificación inmediata a psicólogo de guardia vía Telegram cuando crisis="critical"
- [ ] Notificación de seguimiento cuando crisis="high" (dentro de 30 minutos)
- [ ] Dashboard web básico para psicólogos:
  - Lista de conversaciones activas con nivel de crisis
  - Alertas visuales y sonoras para crisis críticas
  - Vista de historial de conversación en tiempo real
  - Botón "Tomar control" para intervención directa
- [ ] Registro de auditoría: quién intervino, cuándo, resultado

**Entregable:** Sistema de escalado funcional, probado con el psicólogo colaborador.

---

## Fase 4 — Multimodalidad con Gemma 4

**Objetivo:** Aprovechar la capacidad multimodal nativa de Gemma 4 para enriquecer
la interacción y la detección de estado emocional.

**Tareas:**
- [x] Habilitar recepción de imágenes en Telegram
- [x] Implementar análisis de imágenes con Gemma 4 (`generate_response_with_image`)
- [x] Crisis detection sobre el caption de la imagen
- [ ] Voz (requiere `whisper` en Ollama — pendiente instalación): `ollama pull whisper` + handler `filters.VOICE`
- [ ] WhatsApp imágenes (bloqueado por issue Baileys, ver Fase 1)

**Entregable:** ChatVida multimodal — texto ✅ + imagen ✅ + voz (pendiente Whisper).

---

## Fase 5 — Métricas de investigación e impacto

**Objetivo:** Construir el sistema de métricas que permita demostrar el impacto real
del proyecto, tanto para el hackathon como para futuras publicaciones académicas.

**Tareas:**
- [ ] Dashboard de métricas para investigadores/administradores:
  - Conversaciones por canal y período
  - Distribución de niveles de crisis
  - Tiempo de respuesta promedio
  - Tasa de escalados a humanos
  - Evolución del sentimiento durante la conversación
- [ ] Exportación de datos anonimizados para investigación (CSV/JSON)
- [ ] Comparativa de calidad de respuestas: antes (llama3.1) vs después (Gemma 4)
- [ ] Integración con tabla `research_metrics` ya existente en la BD

**Entregable:** Dashboard de métricas funcional con datos reales de prueba.

---

## Fase 6 — Preparación de la submission para Kaggle

**Objetivo:** Empaquetar todo el trabajo en una presentación ganadora.

**Tareas:**
- [ ] Grabar video de presentación (2-3 minutos):
  - Problema: la crisis suicida en América Latina, barreras de acceso a ayuda
  - Solución: ChatVida, cómo funciona, por qué Gemma 4 es clave
  - Demo en vivo: conversación real en Telegram y/o WhatsApp
  - Impacto: datos del piloto, próximos pasos
- [ ] Redactar writeup técnico en Kaggle:
  - Arquitectura del sistema
  - Por qué Gemma 4 (privacidad, edge, multimodalidad)
  - Marco ético y cumplimiento legal (Ley 25.326)
  - Resultados de la fase de prueba
  - Limitaciones honestas y trabajo futuro
- [ ] Publicar repositorio en GitHub (versión pública, sin datos de usuarios)
- [ ] Preparar demo en vivo accesible para los jueces
- [ ] Revisar checklist de submission de Kaggle

**Entregable:** Submission completa enviada antes del 18 de mayo de 2026.

---

## Hitos clave

| Hito | Descripción |
|------|-------------|
| Gemma 4 operativo | Fase 0 completa — ChatVida responde con Gemma 4 |
| MVP completo | Fases 1-3 completas — multicanal + escalado a humanos |
| ChatVida avanzado | Fases 4-5 completas — multimodal + métricas |
| Submission Kaggle | Fase 6 completa — antes del 18 de mayo de 2026 |

---

## Stack tecnológico objetivo

| Componente | Tecnología |
|------------|------------|
| LLM principal | Gemma 4 E12B via Ollama (local, sin nube) |
| Backend | FastAPI (Python 3.11) |
| Base de datos | PostgreSQL 16 + Redis 7 |
| Canal 1 | Telegram (python-telegram-bot) |
| Canal 2 | WhatsApp (Evolution API + Baileys) |
| Contenedores | Docker Compose |
| Escalado a humanos | Telegram bot para psicólogos + dashboard web |
| Métricas | PostgreSQL + dashboard FastAPI/Jinja2 |
