# Configuración de WhatsApp para ChatVida

## Estado Actual

✅ **Evolution API está instalado y corriendo**
✅ **Integración de Python completa**
✅ **Webhooks configurados**
✅ **Base de datos creada**

**Instancia creada**: `chatvida_whatsapp`

---

## Pasos para Conectar WhatsApp (Cuando tengas el celular listo)

### 1. Verificar que los servicios estén corriendo

```bash
cd ~/Projects/ChatVida
docker-compose ps
```

Deberías ver todos los servicios en estado `Up`:
- chatvida_app
- chatvida_evolution_api
- chatvida_postgres
- chatvida_redis

### 2. Abrir el Panel de Administración de Evolution API

Abre en tu navegador:

```
http://localhost:18080/manager
```

O accede desde la red local usando la IP de tu máquina:

```
http://TU_IP:18080/manager
```

### 3. Configurar la API Key

En el panel, cuando te lo pida, ingresa la API Key:

```
chatvida_secure_api_key_2025_CHANGE_THIS
```

(Esta es la API key configurada en el archivo `.env`)

### 4. Encontrar la instancia de WhatsApp

En el panel verás la instancia: **chatvida_whatsapp**

Haz clic en ella para ver sus detalles.

### 5. Conectar con el Código QR

1. Dentro de la instancia, busca el botón **"Connect"** o **"Conectar"**
2. Se generará un código QR
3. En tu teléfono:
   - Abre **WhatsApp**
   - Ve a **Configuración** (⚙️)
   - Toca **Dispositivos vinculados**
   - Toca **Vincular un dispositivo**
   - Escanea el código QR que aparece en el navegador

### 6. Esperar la Conexión

Una vez escaneado el QR:
- Evolution API se conectará automáticamente
- Verás el estado cambiar a **"open"** o **"connected"**
- En los logs de ChatVida verás: `✅ WhatsApp conectado y listo`

### 7. Verificar la Conexión

Puedes verificar el estado con:

```bash
curl http://localhost:18000/api/whatsapp/status
```

Deberías ver una respuesta JSON con el estado de conexión.

### 8. Probar el Bot

Envía un mensaje de WhatsApp al número conectado:

```
Hola ChatVida
```

El bot debería responder automáticamente.

---

## Solución de Problemas

### Si el QR no aparece

1. Reinicia Evolution API:
   ```bash
   cd ~/Projects/ChatVida
   docker-compose restart evolution-api
   ```

2. Espera 30 segundos y vuelve a intentar.

### Si la conexión falla

1. Verifica los logs:
   ```bash
   docker-compose logs evolution-api
   docker-compose logs app
   ```

2. Asegúrate de que tu teléfono tenga buena conexión a Internet.

### Si el bot no responde a mensajes

1. Verifica que el webhook esté configurado:
   ```bash
   curl http://localhost:18080/instance/fetchInstances \
     -H "apikey: chatvida_secure_api_key_2025_CHANGE_THIS"
   ```

2. Revisa los logs de la aplicación:
   ```bash
   docker-compose logs -f app
   ```

---

## Endpoints Útiles

Una vez conectado, puedes usar estos endpoints:

### Ver estado de conexión

```bash
curl http://localhost:18000/api/whatsapp/status
```

### Obtener código QR (si está disponible)

```bash
curl http://localhost:18000/api/whatsapp/qr
```

### Enviar mensaje de prueba (desde la terminal)

```bash
curl -X POST http://localhost:18080/message/sendText/chatvida_whatsapp \
  -H "apikey: chatvida_secure_api_key_2025_CHANGE_THIS" \
  -H "Content-Type: application/json" \
  -d '{
    "number": "5491112345678@s.whatsapp.net",
    "text": "Mensaje de prueba desde ChatVida"
  }'
```

(Reemplaza `5491112345678` con el número de destino en formato internacional sin +)

---

## Importante

- ⚠️ El teléfono NO necesita estar conectado 24/7, solo se conecta una vez cada 14 días
- ⚠️ Los mensajes se sincronizan automáticamente incluso si el teléfono está apagado
- ⚠️ No cierres sesión de WhatsApp en el teléfono, solo vincula el dispositivo
- ✅ El bot funciona independientemente del estado del teléfono

---

## Configuración Avanzada

Si necesitas cambiar la configuración de Evolution API, edita:

```bash
nano ~/Projects/ChatVida/docker-compose.yml
```

Y luego reinicia los servicios:

```bash
cd ~/Projects/ChatVida
docker-compose down
docker-compose up -d
```

---

## Documentación Oficial

- Evolution API: https://doc.evolution-api.com/
- Baileys: https://baileys.wiki/

---

**Última actualización**: Diciembre 2, 2025
