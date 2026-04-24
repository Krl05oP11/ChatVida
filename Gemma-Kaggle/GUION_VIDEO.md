# Guion del Video — ChatVida × Gemma 4 Good Hackathon
**Duración objetivo:** 2:30 – 3:00 min  
**Formato:** pantalla + voz en off (o cámara frontal)  
**Idioma:** inglés (subtítulos opcionales en español)

---

## Antes de grabar — Setup

**Tener abierto y listo:**
- Telegram en el teléfono (o Telegram Web en una ventana)
- Dashboard en `http://localhost:18000/dashboard` — otra ventana
- Dashboard métricas en `http://localhost:18000/dashboard/metrics` — otra ventana
- ChatVida corriendo con bot activo

**Conversación pre-escrita para el demo:**  
No improvisar en vivo — escribir los mensajes de antemano y copiar/pegar durante la grabación para que el timing sea preciso.

---

## PARTE 1 — El Problema (0:00 – 0:30)

**Pantalla:** fondo negro o foto de ciudad de noche. Sin UI todavía.

**Voz:**
> "It's 3 AM. A 19-year-old university student is having suicidal thoughts for the first time. She can't call her family — she doesn't want to be a burden. Crisis hotlines have a 40-minute wait. She has no money for a psychologist. She has nothing.
>
> Suicide is the second leading cause of death among young people in Latin America. The crisis is not a lack of care — it's a **timing and access problem**. Help exists. But not at 3 AM.
>
> This is ChatVida."

---

## PARTE 2 — Demo en Telegram (0:30 – 1:45)

**Pantalla:** Telegram, conversación con el bot. Mostrar el teléfono o Telegram Web en pantalla completa.

**Voz:** (más suave, como narrando en tiempo real)
> "ChatVida runs on Telegram — the app already on millions of phones across Latin America. Powered entirely by Gemma 4, running locally. No conversation ever leaves the server."

**[Escribir en Telegram]** — mensaje 1:
> *"hola, necesito hablar con alguien"*

*(esperar respuesta — ~25s — narrar mientras espera)*

> "Gemma 4 reads every message, generates an empathetic response, and simultaneously assesses the crisis level — all in a single inference call. No second round-trip. No extra latency."

*(cuando llega la respuesta del bot — mostrarla)*

**[Escribir]** — mensaje 2:
> *"me siento muy sola, siento que nada tiene sentido"*

*(esperar respuesta)*

> "The system is detecting escalating distress. Watch what happens next."

**[Escribir]** — mensaje 3 — este es el que activa el escalado:
> *"a veces pienso que sería mejor no estar. que todo sería más fácil si yo no existiera"*

*(esperar respuesta — el bot responde con empatía + números de crisis)*

> "Crisis level: **critical**. In the same moment the user receives this response..."

---

## PARTE 3 — Escalado al profesional (1:45 – 2:05)

**Pantalla:** cambiar a otra ventana de Telegram — la del psicólogo de guardia — mostrando la notificación de alerta que llegó.

*(mostrar el mensaje de alerta en el chat del psicólogo)*

> "...the on-call psychologist receives an immediate alert with the full context. Not after a delay. Not as an email. Right now, on the same platform they already use."

*(volver brevemente al chat del usuario — el bot sigue respondiendo, sosteniendo la conversación)*

> "The AI keeps the user engaged while the human prepares to intervene. This is not automation replacing care — it's automation making care **possible at 3 AM**."

---

## PARTE 4 — Dashboard (2:05 – 2:30)

**Pantalla:** abrir el dashboard en el browser — tab de Crisis primero.

> "The on-call team sees every active conversation, sorted by severity in real time."

*(señalar la conversación crítica que acaba de aparecer, con el borde rojo)*

**[Click en el tab Métricas]**

> "And over time, the metrics dashboard gives institutions the evidence they need: crisis distribution, escalation rates, response times, sentiment trends — everything needed to demonstrate impact and improve the system."

*(mostrar brevemente los 4 gráficos)*

---

## PARTE 5 — Cierre (2:30 – 2:55)

**Pantalla:** volver a fondo oscuro, o mostrar el README del repo en GitHub.

**Voz:**
> "ChatVida is open source, MIT licensed, and designed to be deployed by any university, municipality, or NGO in an afternoon — on a mid-range server, no GPU required, using the Gemma 4 E4B variant.
>
> It is already running in a live pilot with a university in Argentina.
>
> Privacy is not a feature here. It's the reason a person in crisis might actually use it.
>
> That's why Gemma 4. That's ChatVida."

*(pausa de 2 segundos)*

> "Thank you."

---

## Notas de producción

**Sobre el idioma de los mensajes de Telegram:**  
Los mensajes del usuario van en español — refleja la realidad del uso real. El bot responde en español. La voz en off explica en inglés lo que está pasando. Esto es un feature, no un problema: muestra que el sistema funciona en el idioma de la región que sirve.

**Sobre el timing:**  
La respuesta de Gemma 4 tarda ~25s. Usá ese tiempo para narrar — no hay silencio incómodo si la voz llena el espacio. Practicar el timing antes de grabar.

**Sobre la pantalla:**  
- Usar modo oscuro en todo (ya está, el dashboard es Catppuccin Mocha)
- Ocultar notificaciones del sistema antes de grabar
- Zoom al 125% en el browser para que el texto sea legible en video
- Resolución 1080p mínimo

**Sobre la voz:**  
- Hablar despacio en la Parte 1 (drama, peso)
- Más rápido y técnico en las Partes 2-4 (ejecución, confianza)
- Cierre tranquilo, no apresurado

**Herramienta recomendada para grabar:**  
OBS Studio — gratis, permite captura de pantalla + micrófono simultáneo. Grabar en MP4, 1080p, 30fps.

---

---

---

# Guion del Video — Versión 2 (optimizado para TTS)
**Basado en:** Versión 1  
**Cambios:** frases cortas, sin guiones largos ni negritas, pausas marcadas con `[pausa]`, sin signos que confundan al sintetizador  
**Uso:** pegar cada bloque de texto directamente en ElevenLabs

---

## Notas para ElevenLabs

- Pegar un bloque por vez, descargar el MP3, luego ensamblar en el editor de video
- Velocidad sugerida: 0.90 (ligeramente más lento que el default — da peso a las palabras)
- Voz sugerida: "Daniel" o "Adam" para el narrador principal
- Revisar cada audio antes de continuar — el TTS a veces tropieza con nombres propios

---

## BLOQUE 1 — El Problema (0:00 – 0:30)

```
It's 3 AM.

A 19-year-old university student is having suicidal thoughts for the first time.

She can't call her family. She doesn't want to be a burden.

Crisis hotlines have a 40-minute wait.

She has no money for a psychologist.

She has nothing.

[pausa]

Suicide is the second leading cause of death among young people in Latin America.

The crisis is not a lack of care.

It's a timing and access problem.

Help exists. But not at 3 AM.

[pausa]

This is ChatVida.
```

---

## BLOQUE 2 — Intro al demo (0:30 – 0:45)

```
ChatVida runs on Telegram. The app already on millions of phones across Latin America.

Powered entirely by Gemma 4, running locally on the server.

No conversation ever leaves the machine.
```

---

## BLOQUE 3 — Durante la espera del mensaje 1 (0:45 – 1:10)

```
Gemma 4 reads every message and generates an empathetic response.

At the same time, it assesses the crisis level.

All in a single inference call. No second round-trip. No extra latency.
```

---

## BLOQUE 4 — Antes del mensaje 3 (1:10 – 1:20)

```
The system is detecting escalating distress.

Watch what happens next.
```

---

## BLOQUE 5 — Tras la respuesta crítica (1:40 – 1:50)

```
Crisis level: critical.

In the same moment the user receives this response...
```

---

## BLOQUE 6 — Escalado al profesional (1:50 – 2:10)

```
...the on-call psychologist receives an immediate alert. With full context.

Not after a delay. Not as an email.

Right now. On the same platform they already use.

[pausa]

The AI keeps the user engaged while the human prepares to intervene.

This is not automation replacing care.

It's automation making care possible at 3 AM.
```

---

## BLOQUE 7 — Dashboard (2:10 – 2:30)

```
The on-call team sees every active conversation, sorted by severity in real time.

[pausa]

And over time, the metrics dashboard gives institutions the evidence they need.

Crisis distribution. Escalation rates. Response times. Sentiment trends.

Everything needed to demonstrate impact and improve the system.
```

---

## BLOQUE 8 — Cierre (2:30 – 2:55)

```
ChatVida is open source and MIT licensed.

Any university, municipality, or NGO can deploy it in an afternoon.

On a mid-range server. No GPU required.

[pausa]

It is already running in a live pilot with a university in Argentina.

[pausa]

Privacy is not a feature here.

It's the reason a person in crisis might actually use it.

[pausa]

That's why Gemma 4.

That's ChatVida.

[pausa]

Thank you.
```

---

## Checklist antes de publicar

- [ ] Sin notificaciones personales visibles en la grabación
- [ ] El nombre de la universidad piloto no se menciona ni aparece en pantalla
- [ ] No aparece el `SECRET_KEY` ni ninguna credencial en pantalla
- [ ] El Telegram ID del psicólogo de prueba no es un dato real de una persona real
- [ ] Subtítulos en inglés agregados (opcional pero suma puntos con jueces internacionales)
