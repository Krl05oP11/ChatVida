# Scripts de ChatVida

Este documento describe los scripts de gestión de ChatVida.

## Scripts Disponibles

### 🚀 `start.sh` - Iniciar ChatVida

Inicia todos los servicios de ChatVida de forma segura y ordenada.

**Uso:**
```bash
./start.sh
```

**Qué hace:**
1. ✅ Verifica que Docker esté corriendo
2. ✅ Verifica la existencia de archivos necesarios (.env, docker-compose.yml)
3. ✅ Detecta y limpia contenedores zombies de sesiones anteriores
4. ✅ Crea directorios necesarios si no existen
5. ✅ Configura permisos correctos
6. ✅ Verifica que Ollama esté activo (si está instalado localmente)
7. ✅ Inicia todos los servicios (PostgreSQL, Redis, Evolution API, ChatVida App)
8. ✅ Espera a que los servicios estén healthy
9. ✅ Verifica endpoints HTTP
10. ✅ Muestra resumen completo con URLs de acceso
11. ✅ Verifica estado de integraciones (Telegram, WhatsApp, LLM)

**Salida:**
```
================================
  ChatVida - Iniciando Sistema
================================

✓ Docker está activo
✓ docker-compose encontrado
✓ Archivo .env encontrado
...
✓ ¡Todo listo! ChatVida está funcionando correctamente

📱 Servicios disponibles:
  • API Principal:        http://localhost:18000
  • Health Check:         http://localhost:18000/health
  • Evolution API:        http://localhost:18080
  • Evolution Manager:    http://localhost:18080/manager
  • PostgreSQL:           localhost:15432
  • Redis:                localhost:16379
```

---

### 🛑 `stop.sh` - Detener ChatVida

Detiene todos los servicios de forma segura y verifica limpieza completa.

**Uso:**
```bash
./stop.sh
```

**Qué hace:**
1. ✅ Verifica servicios activos
2. ✅ Pregunta si deseas guardar logs antes de cerrar
3. ✅ Detiene servicios gracefully (con timeout de 30 segundos)
4. ✅ Fuerza cierre si algún servicio no responde
5. ✅ Verifica que no queden contenedores residuales
6. ✅ Limpia redes de Docker
7. ✅ Verifica que puertos estén liberados
8. ✅ Muestra resumen de datos preservados
9. ✅ Confirma cierre completo

**Preguntas interactivas:**
- "¿Deseas guardar los logs antes de cerrar? (s/n)"
- "¿Deseas eliminar estos contenedores? (s/n)" (si hay contenedores detenidos)
- "¿Deseas forzar su eliminación? (s/n)" (si quedan contenedores después del cierre)

**Salida:**
```
================================
  ChatVida - Deteniendo Sistema
================================

ℹ Verificando servicios activos...
✓ Servicios detenidos correctamente
✓ No quedan contenedores de ChatVida
✓ Todos los puertos liberados

📊 Resumen:
ℹ Datos almacenados: 296K
ℹ Base de datos PostgreSQL: Preservada
ℹ Sesión de WhatsApp: Preservada
ℹ Archivos de log: 2

✓ ✅ Sistema completamente detenido
```

**Datos Preservados:**
- ✅ Base de datos PostgreSQL (`data/postgres/`)
- ✅ Sesión de WhatsApp (`data/evolution/`)
- ✅ Datos de Redis (`data/redis/`)
- ✅ Logs de aplicación (`data/logs/`)

---

### 📊 `status.sh` - Ver Estado del Sistema

Muestra el estado completo de ChatVida sin detenerlo ni iniciarlo.

**Uso:**
```bash
./status.sh
```

**Qué muestra:**
1. **Estado de Docker** - Verifica que Docker esté activo
2. **Contenedores** - Lista todos los contenedores de ChatVida con su estado
3. **Servicios** - Estado detallado (running, healthy, unhealthy, etc.)
4. **Endpoints HTTP** - Verifica que APIs respondan
5. **Puertos** - Verifica qué puertos están en uso
6. **Integraciones** - Estado de Telegram, WhatsApp, LLM/Ollama
7. **Uso de Recursos** - CPU y memoria de cada contenedor
8. **Almacenamiento** - Tamaño de datos en disco
9. **Logs Recientes** - Últimas 5 líneas de logs
10. **Resumen** - Cuántos servicios están activos

**Salida (ejemplo):**
```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  ChatVida - Estado del Sistema
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

✓ Docker: Activo

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Contenedores Docker
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

NAMES                    STATUS                    PORTS
chatvida_app             Up (healthy)             0.0.0.0:18000->8000/tcp
chatvida_evolution_api   Up (health: starting)    0.0.0.0:18080->8080/tcp
chatvida_postgres        Up (healthy)             0.0.0.0:15432->5432/tcp
chatvida_redis           Up (healthy)             0.0.0.0:16379->6379/tcp

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Estado de Servicios
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

✓ app: Running & Healthy
✓ evolution-api: Running
✓ postgres: Running & Healthy
✓ redis: Running & Healthy

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Uso de Recursos
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Contenedor              CPU %    MEM USAGE / LIMIT     MEM %
───────────────────────────────────────────────────────────
chatvida_app             0.12%    110.8MiB / 124.9GiB  0.09%
chatvida_evolution_api   0.02%    83.58MiB / 124.9GiB  0.07%
chatvida_postgres        0.01%    28.82MiB / 124.9GiB  0.02%
chatvida_redis           0.23%    3.555MiB / 124.9GiB  0.00%

✓ ✅ Todos los servicios están activos (4/4)
```

---

## Flujo de Trabajo Típico

### Inicio del Día

```bash
cd ~/Projects/ChatVida
./start.sh
```

Espera a que veas:
```
✅ ¡Todo listo! ChatVida está funcionando correctamente
```

### Durante el Día

Ver estado en cualquier momento:
```bash
./status.sh
```

Ver logs en tiempo real:
```bash
docker-compose logs -f
```

Ver logs solo de la app:
```bash
docker-compose logs -f app
```

### Fin del Día

```bash
./stop.sh
```

Cuando pregunte si deseas guardar logs:
- `s` = Sí, crear backup de logs
- `n` = No, solo detener

---

## Solución de Problemas

### Script de arranque falla

1. **Verificar Docker:**
   ```bash
   docker info
   ```

2. **Verificar archivo .env:**
   ```bash
   ls -la ~/Projects/ChatVida/.env
   ```

3. **Limpiar todo manualmente:**
   ```bash
   cd ~/Projects/ChatVida
   docker-compose down
   docker ps -a | grep chatvida | awk '{print $1}' | xargs docker rm -f
   ./start.sh
   ```

### Servicios no inician correctamente

```bash
./status.sh  # Ver qué servicio falla
docker-compose logs <servicio>  # Ver logs del servicio
```

Ejemplo:
```bash
docker-compose logs evolution-api
docker-compose logs app
```

### Contenedores zombies

Si `./start.sh` detecta contenedores previos y te pregunta si deseas limpiarlos, responde `s` (sí).

Si prefieres limpiar manualmente:
```bash
docker-compose down
docker ps -a | grep chatvida
docker rm -f <container_id>
```

### Puertos en uso

Si algún puerto ya está en uso por otro proceso:

```bash
# Ver qué proceso usa el puerto
sudo netstat -tulnp | grep :18000
# o
sudo ss -tulnp | grep :18000

# Detener el proceso
sudo kill <PID>
```

### Permisos de directorios

Si hay errores de permisos:
```bash
cd ~/Projects/ChatVida
chmod 777 data/logs
chmod 777 data/evolution
chmod 777 data/evolution/store
./start.sh
```

---

## Comandos Útiles

### Ver todos los contenedores de ChatVida

```bash
docker ps | grep chatvida
```

### Ver logs de todos los servicios

```bash
docker-compose logs
```

### Ver logs en tiempo real

```bash
docker-compose logs -f
```

### Reiniciar un servicio específico

```bash
docker-compose restart app
docker-compose restart evolution-api
```

### Entrar a un contenedor

```bash
docker exec -it chatvida_app bash
docker exec -it chatvida_postgres psql -U chatvida_user -d chatvida
```

### Ver bases de datos

```bash
docker exec -it chatvida_postgres psql -U chatvida_user -d chatvida -c "\dt"
```

### Verificar health check

```bash
curl http://localhost:18000/health | python3 -m json.tool
```

---

## Notas Importantes

⚠️ **Datos Persistentes:**
- Los scripts **NO** eliminan datos
- Base de datos, logs y sesiones se preservan
- Para limpiar todo: `rm -rf data/`

⚠️ **Orden de Inicio:**
- PostgreSQL y Redis inician primero
- Evolution API espera a PostgreSQL
- ChatVida App espera a todos

⚠️ **Tiempo de Inicio:**
- Primer arranque: ~30-40 segundos
- Arranques subsecuentes: ~20-30 segundos
- Evolution API puede tardar más en estar healthy

⚠️ **Logs:**
- Se guardan en `data/logs/`
- Rotan automáticamente
- No se eliminan con `./stop.sh`

---

## Mantenimiento

### Backup de datos

```bash
cd ~/Projects/ChatVida
tar -czf backup_$(date +%Y%m%d).tar.gz data/
```

### Limpiar logs antiguos

```bash
rm data/logs/*.log.*
```

### Ver tamaño de datos

```bash
du -sh data/
du -sh data/postgres/
du -sh data/evolution/
```

---

**Última actualización**: Diciembre 2, 2025
