# ChatVida - Guía de Inicio Rápido

Esta guía te ayudará a poner en marcha ChatVida en minutos.

## Prerrequisitos

- ✅ Docker y Docker Compose instalados
- ✅ Ollama instalado y corriendo
- ✅ Python 3.11+
- ⏳ Bot de Telegram (para testing inmediato)
- ⏳ Teléfono móvil con WhatsApp (para integración completa)

## Paso 1: Configurar variables de entorno

```bash
cd /home/carlos/Projects/ChatVida

# El archivo .env ya existe, solo necesitas editarlo
nano .env
```

**Variables CRÍTICAS que debes configurar:**

```bash
# PostgreSQL (opcional cambiar en desarrollo)
POSTGRES_PASSWORD=chatvida_secure_password

# Ollama (verificar que apunte a tu instalación)
OLLAMA_HOST=http://host.docker.internal:11434

# Telegram Bot Token (REQUERIDO para testing)
TELEGRAM_BOT_TOKEN=tu_token_aquí

# Secret Key (cambiar en producción)
SECRET_KEY=genera_una_clave_aleatoria_aquí
```

### Cómo obtener un Token de Bot de Telegram

1. Abre Telegram y busca **@BotFather**
2. Envía `/newbot`
3. Sigue las instrucciones (nombre y username del bot)
4. BotFather te dará un token como: `1234567890:ABCdefGHIjklMNOpqrsTUVwxyz`
5. Copia ese token en `.env` → `TELEGRAM_BOT_TOKEN=tu_token_aquí`

## Paso 2: Verificar que Ollama esté corriendo

```bash
# Verificar que Ollama está activo
curl http://localhost:11434/api/tags

# Descargar modelo si no lo tienes (elegir UNO)
ollama pull llama3.2        # Recomendado para empezar (más rápido)
# ollama pull mistral         # Alternativa
# ollama pull llama3.1:70b-instruct-q4_K_M  # Para producción (más lento pero mejor)
```

## Paso 3: Iniciar servicios con Docker

```bash
cd /home/carlos/Projects/ChatVida

# Iniciar todos los servicios en background
docker-compose up -d

# Ver logs en tiempo real
docker-compose logs -f

# Solo ver logs de la app
docker-compose logs -f app
```

**Servicios que se inician:**
- PostgreSQL (puerto 5432)
- Redis (puerto 6379)
- App FastAPI (puerto 8000)
- pgAdmin [opcional] (puerto 5050) - Solo con `--profile dev`

## Paso 4: Verificar que todo funcione

### 4.1 Health Check

```bash
curl http://localhost:8000/health | jq
```

Deberías ver:
```json
{
  "status": "healthy",
  "checks": {
    "database": "ok",
    "llm": "ok",
    "context_manager": "ok"
  }
}
```

### 4.2 Test API directo

```bash
curl -X POST "http://localhost:8000/api/test/message" \
  -H "Content-Type: application/json" \
  -d '{
    "user_message": "Hola, me siento un poco triste hoy",
    "user_identifier": "test_user",
    "channel": "api"
  }' | jq
```

## Paso 5: Probar con Telegram

### 5.1 Asegúrate de haber configurado el token en .env

### 5.2 Reinicia la app si ya estaba corriendo

```bash
docker-compose restart app
```

### 5.3 Busca tu bot en Telegram

1. Abre Telegram
2. Busca el username que le diste a tu bot (ej: `@ChatVidaBot`)
3. Envía `/start`
4. ¡Empieza a chatear!

### Comandos disponibles en Telegram

- `/start` - Inicia la conversación
- `/help` - Muestra ayuda
- `/new` - Comienza una nueva conversación (limpia contexto)
- `/stats` - Muestra tus estadísticas

## Paso 6: Monitorear el sistema

### Ver logs en tiempo real

```bash
# Todos los servicios
docker-compose logs -f

# Solo la aplicación
docker-compose logs -f app

# Solo PostgreSQL
docker-compose logs -f postgres
```

### Ver base de datos (pgAdmin)

```bash
# Iniciar con perfil de desarrollo
docker-compose --profile dev up -d pgadmin

# Acceder en navegador
firefox http://localhost:5050
```

**Credenciales pgAdmin:**
- Email: `admin@chatvida.local` (o el que configuraste en .env)
- Password: `admin` (o el que configuraste en .env)

**Conexión a PostgreSQL desde pgAdmin:**
- Host: `postgres`
- Port: `5432`
- Database: `chatvida`
- Username: `chatvida_user`
- Password: el configurado en `.env`

### Ver métricas y estado

```bash
# Estado de contenedores
docker-compose ps

# Uso de recursos
docker stats

# Entrar al contenedor de la app
docker-compose exec app bash
```

## Comandos útiles

### Detener servicios

```bash
docker-compose down
```

### Detener y eliminar volúmenes (¡CUIDADO! Borra la BD)

```bash
docker-compose down -v
```

### Reiniciar solo la app

```bash
docker-compose restart app
```

### Ver logs de errores

```bash
# Logs de la aplicación
docker-compose exec app cat /app/logs/errors.log

# O desde el host
cat /home/carlos/Projects/ChatVida/data/logs/errors.log
```

### Reconstruir la imagen si cambias código

```bash
docker-compose up -d --build app
```

## Solución de problemas comunes

### Error: "Cannot connect to PostgreSQL"

```bash
# Verificar que PostgreSQL esté corriendo
docker-compose ps postgres

# Ver logs de PostgreSQL
docker-compose logs postgres

# Reiniciar PostgreSQL
docker-compose restart postgres
```

### Error: "Cannot connect to Ollama"

```bash
# Verificar que Ollama esté corriendo en el host
curl http://localhost:11434/api/tags

# Si no responde, iniciar Ollama
ollama serve

# Verificar modelo descargado
ollama list
```

### Error: "TELEGRAM_BOT_TOKEN not configured"

```bash
# Editar .env y agregar el token
nano .env

# Reiniciar app
docker-compose restart app
```

### El bot de Telegram no responde

```bash
# Ver logs de la app
docker-compose logs -f app

# Buscar errores relacionados con "telegram"
docker-compose logs app | grep -i telegram

# Verificar que el token sea correcto
docker-compose exec app env | grep TELEGRAM
```

### Limpiar y empezar de cero

```bash
# Detener todo
docker-compose down

# Eliminar volúmenes (borra BD)
docker-compose down -v

# Limpiar logs
rm -rf /home/carlos/Projects/ChatVida/data/logs/*

# Iniciar de nuevo
docker-compose up -d
```

## Próximos pasos

### Para mañana (con teléfono preparado):

1. Cargar teléfono y SIM prepago
2. Instalar WhatsApp y verificar número
3. Configurar integración de WhatsApp (ver `docs/WHATSAPP_SETUP.md`)

### Configuración avanzada:

1. Ajustar prompts del sistema con psicólogos
2. Configurar detección de crisis más sofisticada
3. Implementar sistema de escalamiento a humanos
4. Configurar integración con Email

### Optimización:

1. Ajustar parámetros del LLM (temperature, max_tokens)
2. Cambiar a modelo más grande si es necesario
3. Optimizar cache de Redis
4. Configurar backups de PostgreSQL

## Recursos adicionales

- [Documentación completa](../README.md)
- [Logs de sesiones de desarrollo](./session_logs/)
- [Arquitectura del sistema](./architecture.md)

## Soporte

Si encuentras problemas, revisa:
1. Logs de Docker: `docker-compose logs -f`
2. Logs de la aplicación: `data/logs/chatvida.log`
3. Logs de errores: `data/logs/errors.log`

---

**¡Listo!** 🎉 ChatVida debería estar funcionando.

Prueba enviando un mensaje a tu bot de Telegram para verificar que todo funcione correctamente.
