# Documento Fundacional — ChatVida × Gemma 4
## Sistema de Apoyo Emocional y Prevención de Crisis Suicida con IA Local

**Versión:** 1.0  
**Fecha:** Abril 2026  
**Autores:** Carlos Ponce — Schaller & Ponce, Soluciones Educativas con IA  
**Contexto:** Desarrollo para The Gemma 4 Good Hackathon (Kaggle / Google DeepMind)

---

## 1. El Problema

### 1.1 La crisis de salud mental en América Latina

El suicidio es la segunda causa de muerte entre jóvenes de 15 a 29 años en Argentina y
en gran parte de América Latina. Según datos de la OPS, la región concentra el 12% de
los suicidios mundiales a pesar de representar solo el 8% de la población global.

Detrás de cada estadística hay una brecha enorme: **la distancia entre el momento en que
una persona necesita ayuda y el momento en que la recibe**. Esta brecha existe por:

- **Horarios limitados** de los servicios de crisis (muchos operan solo de 8 a 20 hs)
- **Estigma social** que impide hablar del tema con familiares o amigos
- **Barreras geográficas** — comunidades rurales sin centros de salud mental cercanos
- **Barreras económicas** — la consulta psicológica privada es inaccesible para gran parte de la población
- **Ausencia de privacidad** — el miedo a ser juzgado o internado inhibe la búsqueda de ayuda

### 1.2 Por qué los chatbots pueden ayudar (y por qué hay dudas)

La investigación sobre chatbots para salud mental es prometedora pero no concluyente.
Hay siete papers de investigación que respaldan el proyecto, y la evidencia actual señala:

**A favor:**
- Los chatbots reducen la barrera de entrada: es más fácil escribirle a una "máquina" que
  llamar a una línea de crisis o ir a una guardia
- Disponibilidad 24/7 sin horarios, sin esperas, sin costo
- El anonimato percibido facilita la apertura emocional
- En estudios controlados, chatbots como Woebot mostraron reducción significativa de
  síntomas de ansiedad y depresión en 2 semanas

**En contra:**
- Riesgo de dar respuestas inadecuadas en crisis severas
- No pueden reemplazar el juicio clínico de un profesional
- Posible efecto de "sustitución" que demore la búsqueda de ayuda real

**Nuestra posición:** ChatVida no pretende ser un terapeuta. Es **el primer contacto**,
el puente que existe a las 3 de la mañana cuando no hay nadie más disponible, y que
siempre deriva a profesionales cuando la situación lo requiere.

---

## 2. La Solución: ChatVida × Gemma 4

### 2.1 Qué es ChatVida

ChatVida es un sistema de apoyo emocional conversacional que:

1. **Escucha activamente** sin juzgar, disponible 24 horas al día, 7 días a la semana
2. **Detecta niveles de crisis** en tiempo real (ninguno / bajo / medio / alto / crítico)
3. **Responde con empatía genuina** calibrada según el nivel de riesgo detectado
4. **Escala a profesionales** automáticamente cuando el riesgo es alto o crítico
5. **Funciona donde se necesita** — WhatsApp y Telegram, los canales que ya usa la gente
6. **Protege la privacidad** — todos los datos se procesan localmente, nunca en la nube

### 2.2 Por qué Gemma 4 es la pieza central

La elección de Gemma 4 no es circunstancial. Es una decisión arquitectónica con
implicaciones éticas y técnicas profundas:

**Privacidad por diseño:**
Gemma 4 es un modelo de código abierto que corre completamente en servidores locales
mediante Ollama. Ningún mensaje de un usuario en crisis sale del servidor donde está
instalado el sistema. Esto es fundamental en un contexto de salud mental, donde la
confidencialidad no es solo una buena práctica — es un requisito ético y legal.

**Capacidad multimodal nativa:**
Gemma 4 procesa texto e imágenes sin configuraciones adicionales. Esto permite que
los usuarios compartan contexto visual (una imagen que los afecta, un texto que
los preocupa) y que el sistema comprenda mejor su estado emocional.

**Funcionamiento en el borde (edge):**
Los modelos E2B y E4B de la familia Gemma 4 pueden correr en hardware modesto,
incluyendo servidores sin GPU de alta gama. Esto hace que ChatVida sea desplegable
en municipios, hospitales rurales, universidades y ONGs sin infraestructura costosa.

**Razonamiento avanzado:**
Gemma 4 incorpora capacidades de razonamiento mejoradas, lo que se traduce en
respuestas más coherentes, contextualmente apropiadas y sensibles a los matices
emocionales de conversaciones difíciles.

**Acceso y auditoría:**
Al ser open-source, el modelo puede ser auditado. Las instituciones que adopten
ChatVida pueden verificar exactamente cómo responde el sistema en distintos
escenarios, algo imposible con modelos propietarios en la nube.

### 2.3 Arquitectura del sistema

```
Usuario (Telegram / WhatsApp)
        │
        ▼
┌───────────────────────────────────────┐
│  Capa de Integración (Python)         │
│  • python-telegram-bot                │
│  • Evolution API (WhatsApp/Baileys)   │
└───────────────┬───────────────────────┘
                │
                ▼
┌───────────────────────────────────────┐
│  Core de ChatVida (FastAPI)           │
│  • Gestión de contexto (Redis)        │
│  • Detección semántica de crisis      │
│  • Orquestación de respuestas         │
│  • Motor de escalado a humanos        │
└───────┬───────────────────┬───────────┘
        │                   │
        ▼                   ▼
┌───────────────┐   ┌───────────────────┐
│  Gemma 4      │   │  PostgreSQL 16    │
│  (via Ollama) │   │  • Usuarios       │
│  LOCAL        │   │  • Conversaciones │
│  sin nube     │   │  • Mensajes       │
└───────────────┘   │  • Métricas       │
                    │  • Audit log      │
                    └───────────────────┘
                            │
                            ▼
                ┌───────────────────────┐
                │  Dashboard Psicólogos │
                │  • Alertas crisis     │
                │  • Intervención       │
                │  • Métricas           │
                └───────────────────────┘
```

**Todos los componentes corren en el mismo servidor local. Ningún dato sale.**

---

## 3. Marco Ético

### 3.1 Principios fundamentales

ChatVida fue diseñado desde el primer día con ética como restricción de diseño, no
como consideración posterior. Los principios que guían cada decisión son:

**1. No hacer daño (primum non nocere)**
El sistema nunca dará consejos que puedan aumentar el riesgo. En caso de duda,
siempre deriva. El sistema está diseñado para pecar de exceso de cautela.

**2. Transparencia**
El usuario siempre sabe que está hablando con un sistema de IA. ChatVida nunca
se hace pasar por un humano ni por un profesional de salud mental.

**3. Complementariedad, no sustitución**
ChatVida es un primer contacto y un puente. Su función es acompañar hasta que
un profesional pueda intervenir, nunca reemplazar esa intervención.

**4. Privacidad como derecho**
La confidencialidad en salud mental no es un feature opcional. Es la condición
que hace posible que una persona en crisis hable. Sin privacidad, no hay confianza.
Sin confianza, no hay ayuda.

**5. Autonomía del usuario**
El usuario puede terminar la conversación en cualquier momento, solicitar que sus
datos sean eliminados, y optar por no participar en estadísticas de investigación.

**6. Supervisión humana permanente**
Ninguna crisis crítica es manejada únicamente por la IA. El sistema siempre alerta
a un profesional cuando el riesgo es alto o crítico. La IA no toma decisiones clínicas.

### 3.2 Límites explícitos del sistema

ChatVida **no puede** y **no debe**:
- Diagnosticar condiciones de salud mental
- Prescribir o recomendar medicamentos
- Reemplazar tratamiento psicológico o psiquiátrico
- Actuar como único recurso en una crisis activa
- Garantizar respuestas correctas en el 100% de los casos

Estas limitaciones se comunican al usuario al inicio de cada conversación.

### 3.3 Protocolo de crisis

| Nivel de crisis | Acción del sistema |
|----------------|-------------------|
| **Ninguno / Bajo** | Respuesta empática estándar, escucha activa |
| **Medio** | Respuesta empática + mención de recursos profesionales |
| **Alto** | Respuesta empática + números de crisis prominentes + alerta al psicólogo de guardia (30 min) |
| **Crítico** | Respuesta de emergencia + números de emergencia + alerta inmediata al psicólogo + registro en sistema |

### 3.4 Líneas de crisis integradas (Argentina)

- **Centro de Asistencia al Suicida (CAS):** 135 (gratuito, 24hs)
- **SAME:** 107
- **Emergencias:** 911
- **WhatsApp CAS:** +54 9 11 5275-1135

*Las líneas se adaptan a la región del usuario cuando es identificable.*

---

## 4. Privacidad y Protección de Datos

### 4.1 Marco legal aplicable

ChatVida fue diseñado en estricta conformidad con la **Ley Nacional 25.326 de Protección
de los Datos Personales de la República Argentina** (sancionada el 4 de octubre de 2000,
promulgada el 30 de octubre de 2000) y sus normas reglamentarias.

Los principios de la ley que guían el diseño del sistema:

**Art. 4 — Calidad de los datos:**
- Los datos se recolectan con finalidad explícita (apoyo emocional e investigación)
- No se recolectan datos innecesarios para la finalidad declarada
- Los datos se conservan solo por el tiempo necesario

**Art. 5 — Consentimiento:**
- El usuario consiente explícitamente al iniciar la conversación
- El consentimiento incluye la posibilidad de que datos anonimizados sean
  utilizados para investigación sobre efectividad de chatbots en salud mental
- El consentimiento es revocable en cualquier momento

**Art. 6 — Datos sensibles:**
Los datos de salud son datos sensibles según el Art. 2 de la ley. Se aplican las
máximas protecciones:
- Procesamiento estrictamente local (sin transferencia a terceros)
- Acceso restringido a personal autorizado (psicólogos del equipo)
- Registros de auditoría de todos los accesos

**Art. 9 — Seguridad de los datos:**
- Cifrado en reposo (PostgreSQL con cifrado de disco)
- Cifrado en tránsito (HTTPS/TLS en todas las comunicaciones)
- Autenticación obligatoria para acceso al dashboard
- Backups cifrados

**Art. 14 y 15 — Derechos del titular:**
El usuario puede ejercer en cualquier momento:
- **Acceso:** solicitar qué datos tiene el sistema sobre él
- **Rectificación:** corregir datos incorrectos
- **Supresión:** solicitar el borrado completo de su historial
- **Oposición:** oponerse al uso de sus datos para investigación

### 4.2 Arquitectura de privacidad

**Anonimización desde el diseño:**

Los mensajes se almacenan con un identificador anonimizado (hash SHA-256 del
identificador original). El vínculo entre el hash y la identidad real del usuario
(número de Telegram o teléfono) se mantiene en una tabla separada con acceso
más restringido, permitiendo que los datos de investigación sean completamente
desvinculados de la identidad.

```
Usuario real           →  Hash SHA-256  →  Datos de conversación
tg_8591829566          →  a7f3c9...     →  mensajes, crisis_level, sentiment
wa_+5491112345678      →  b2d8e1...     →  mensajes, crisis_level, sentiment
```

**Minimización de datos:**
- No se almacena información personal más allá de lo estrictamente necesario
- El nombre del usuario en Telegram es opcional y no se utiliza en análisis
- Las imágenes compartidas no se almacenan (solo el análisis textual de su contenido)

**Retención de datos:**
- Conversaciones activas: se conservan indefinidamente mientras el usuario no solicite supresión
- Logs del sistema: 90 días
- Datos de investigación anonimizados: indefinido (sin vínculo a identidad)

**Responsable del tratamiento:**
Carlos Ponce — Schaller & Ponce  
soporte@schaller-ponce.com.ar  
Argentina

---

## 5. Impacto Esperado

### 5.1 Población objetivo

- **Primaria:** Jóvenes de 15-30 años en Argentina con acceso a Telegram o WhatsApp
- **Secundaria:** Comunidades universitarias (estudiantes y docentes)
- **Terciaria:** Municipios y organizaciones de salud pública que quieran implementar
  el sistema en sus propios servidores (gratuito, open-source)

### 5.2 Métricas de éxito

| Métrica | Descripción |
|---------|-------------|
| Tasa de retención | Usuarios que vuelven después de la primera conversación |
| Tiempo hasta escalado | Cuánto tarda el sistema en alertar a un profesional en crisis crítica |
| Tasa de escalado | % de conversaciones que requieren intervención humana |
| Sentimiento al cierre | Diferencia de sentimiento entre inicio y fin de conversación |
| Satisfacción declarada | Encuesta opcional al cierre de conversación |

### 5.3 Escalabilidad del modelo

El diseño de ChatVida permite que cualquier municipio, universidad u ONG lo despliegue
en su propio servidor con un servidor de gama media (16 GB RAM, sin GPU). Los pasos son:

1. Clonar el repositorio
2. Configurar `.env` con el bot de Telegram/WhatsApp propio
3. `docker compose up -d`
4. `ollama pull gemma4:e4b` (modelo liviano para hardware básico)

Esto convierte a ChatVida en infraestructura pública replicable, no en un servicio
centralizado que depende de nuestra disponibilidad.

---

## 6. Equipo y Colaboraciones

**Desarrollo técnico:** Carlos Ponce — Schaller & Ponce  
**Validación clínica:** [Psicólogo colaborador — UAP] *(nombre a confirmar)*  
**Institución piloto:** Universidad Adventista del Plata (UAP)  
**Municipio:** [Municipio de la localidad] *(gestión en curso)*

---

## 7. Relación con el Hackathon Gemma 4 Good

ChatVida responde directamente a la categoría **"Future of Education & Health"** del
hackathon, con elementos de **"Digital Equity"** y **"Safety & Trust"**:

| Criterio del hackathon | Cómo lo cumple ChatVida |
|------------------------|------------------------|
| Usa Gemma 4 de forma significativa | LLM central para empatía, detección de crisis y análisis multimodal |
| Impacto real y medible | Piloto activo con universidad y municipio reales |
| Funciona en bajo recurso / sin nube | Ollama local, edge-ready con modelos E2B/E4B |
| Historia poderosa | El suicidio juvenil es una crisis silenciosa con solución tecnológica accesible |
| Ejecución técnica sólida | Sistema funcional con 2.200+ líneas de código, PostgreSQL, Redis, multi-canal |
| Consideraciones éticas | Marco legal, escalado a humanos, transparencia, no-sustitución |

---

## 8. Repositorio y Recursos

- **Código:** GitHub (repositorio a publicar antes del 18 de mayo de 2026)
- **Demo:** Bot de Telegram `@ChatVidaBot` (activo durante la evaluación)
- **Documentación:** Este documento + writeup técnico en Kaggle
- **Video:** Presentación de 2-3 minutos (a grabar en Fase 6)

---

*"A cualquier hora, en cualquier crisis, ChatVida está a tu lado."*
