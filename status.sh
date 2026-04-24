#!/bin/bash

# ChatVida - Script de Verificación de Estado
# Muestra el estado actual de todos los servicios

# Colores para output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Directorio del proyecto
PROJECT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$PROJECT_DIR"

# Función para imprimir con formato
print_header() {
    echo -e "${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo -e "${CYAN}  $1${NC}"
    echo -e "${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo ""
}

print_status() {
    echo -e "${GREEN}✓${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}⚠${NC} $1"
}

print_error() {
    echo -e "${RED}✗${NC} $1"
}

print_info() {
    echo -e "${BLUE}ℹ${NC} $1"
}

clear

print_header "ChatVida - Estado del Sistema"

# 1. Verificar Docker
if ! docker info > /dev/null 2>&1; then
    print_error "Docker no está corriendo"
    exit 1
fi
print_status "Docker: Activo"
echo ""

# 2. Estado de contenedores
print_header "Contenedores Docker"

RUNNING=$(docker ps --filter "name=chatvida" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}" 2>/dev/null)

if [ -z "$RUNNING" ] || [ "$(echo "$RUNNING" | wc -l)" -eq 1 ]; then
    print_warning "No hay contenedores de ChatVida activos"
    echo ""

    # Verificar contenedores detenidos
    STOPPED=$(docker ps -a --filter "name=chatvida" --format "{{.Names}}" 2>/dev/null)
    if [ ! -z "$STOPPED" ]; then
        print_info "Contenedores detenidos encontrados:"
        echo "$STOPPED"
    fi
else
    echo "$RUNNING"
fi

echo ""

# 3. Estado detallado de servicios
print_header "Estado de Servicios"

SERVICES=("app" "evolution-api" "postgres" "redis")

for service in "${SERVICES[@]}"; do
    CONTAINER_NAME="chatvida_${service}"

    # Verificar si el contenedor existe
    if docker ps -a --format "{{.Names}}" | grep -q "^${CONTAINER_NAME}$"; then
        # Obtener estado
        STATUS=$(docker inspect --format="{{.State.Status}}" "$CONTAINER_NAME" 2>/dev/null)
        HEALTH=$(docker inspect --format="{{.State.Health.Status}}" "$CONTAINER_NAME" 2>/dev/null)

        if [ "$STATUS" == "running" ]; then
            if [ "$HEALTH" == "healthy" ]; then
                print_status "$service: Running & Healthy"
            elif [ "$HEALTH" == "starting" ]; then
                print_warning "$service: Running (iniciando...)"
            elif [ "$HEALTH" == "unhealthy" ]; then
                print_error "$service: Running pero Unhealthy"
            else
                print_status "$service: Running"
            fi
        elif [ "$STATUS" == "exited" ]; then
            EXIT_CODE=$(docker inspect --format="{{.State.ExitCode}}" "$CONTAINER_NAME" 2>/dev/null)
            print_error "$service: Detenido (código: $EXIT_CODE)"
        elif [ "$STATUS" == "restarting" ]; then
            print_warning "$service: Reiniciando..."
        else
            print_warning "$service: $STATUS"
        fi
    else
        print_info "$service: No existe"
    fi
done

echo ""

# 4. Verificar endpoints HTTP
print_header "Endpoints HTTP"

# API Principal
if curl -s -f http://localhost:18000/health > /dev/null 2>&1; then
    API_RESPONSE=$(curl -s http://localhost:18000/health | python3 -m json.tool 2>/dev/null || echo "{}")
    print_status "API Principal (http://localhost:18000): ✓ Respondiendo"

    # Mostrar estado de health check
    if echo "$API_RESPONSE" | grep -q '"status"'; then
        API_STATUS=$(echo "$API_RESPONSE" | grep '"status"' | cut -d'"' -f4)
        echo "    Estado: $API_STATUS"
    fi
else
    print_error "API Principal (http://localhost:18000): ✗ No responde"
fi

# Evolution API
if curl -s -f http://localhost:18080/ > /dev/null 2>&1; then
    print_status "Evolution API (http://localhost:18080): ✓ Respondiendo"
else
    print_error "Evolution API (http://localhost:18080): ✗ No responde"
fi

echo ""

# 5. Estado de puertos
print_header "Puertos en Uso"

PORTS=(
    "18000:API Principal"
    "18080:Evolution API"
    "15432:PostgreSQL"
    "16379:Redis"
)

for port_info in "${PORTS[@]}"; do
    PORT=$(echo "$port_info" | cut -d':' -f1)
    DESC=$(echo "$port_info" | cut -d':' -f2)

    if netstat -tuln 2>/dev/null | grep -q ":$PORT " || ss -tuln 2>/dev/null | grep -q ":$PORT "; then
        print_status "$DESC (puerto $PORT): En uso"
    else
        print_error "$DESC (puerto $PORT): Libre"
    fi
done

echo ""

# 6. Integración de WhatsApp
print_header "Integraciones"

if docker ps --format "{{.Names}}" | grep -q "chatvida_app"; then
    # Telegram
    if docker logs chatvida_app 2>&1 | tail -100 | grep -q "Bot de Telegram iniciado"; then
        print_status "Telegram: ✓ Activo"
    else
        print_warning "Telegram: Estado desconocido"
    fi

    # WhatsApp
    if docker logs chatvida_app 2>&1 | tail -100 | grep -q "Cliente de WhatsApp iniciado"; then
        WHATSAPP_CONNECTED=$(docker logs chatvida_app 2>&1 | tail -100 | grep "WhatsApp conectado" || echo "")

        if [ ! -z "$WHATSAPP_CONNECTED" ]; then
            print_status "WhatsApp: ✓ Conectado y listo"
        else
            print_warning "WhatsApp: Activo (requiere escaneo QR)"
            print_info "    Ver: http://localhost:18080/manager"
        fi
    else
        print_warning "WhatsApp: Estado desconocido"
    fi

    # LLM/Ollama
    if docker logs chatvida_app 2>&1 | tail -100 | grep -q "LLM Agent inicializado"; then
        print_status "LLM Agent: ✓ Inicializado"

        # Verificar conexión con Ollama
        OLLAMA_ERROR=$(docker logs chatvida_app 2>&1 | tail -100 | grep "Error conectando con Ollama" || echo "")
        if [ ! -z "$OLLAMA_ERROR" ]; then
            print_warning "    Ollama: Problemas de conexión"
        fi
    else
        print_warning "LLM Agent: Estado desconocido"
    fi
else
    print_info "Aplicación no está corriendo"
fi

echo ""

# 7. Uso de recursos
print_header "Uso de Recursos"

if docker ps --filter "name=chatvida" --format "{{.Names}}" | head -1 > /dev/null 2>&1; then
    echo "Contenedor              CPU %    MEM USAGE / LIMIT     MEM %"
    echo "───────────────────────────────────────────────────────────────"
    docker stats --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}" \
        $(docker ps --filter "name=chatvida" --format "{{.Names}}")
else
    print_info "No hay contenedores activos para mostrar recursos"
fi

echo ""

# 8. Espacio en disco
print_header "Almacenamiento"

if [ -d "data" ]; then
    DATA_SIZE=$(du -sh data 2>/dev/null | cut -f1)
    print_info "Datos totales: $DATA_SIZE"

    if [ -d "data/postgres" ]; then
        PG_SIZE=$(du -sh data/postgres 2>/dev/null | cut -f1)
        echo "  • PostgreSQL: $PG_SIZE"
    fi

    if [ -d "data/redis" ]; then
        REDIS_SIZE=$(du -sh data/redis 2>/dev/null | cut -f1)
        echo "  • Redis: $REDIS_SIZE"
    fi

    if [ -d "data/evolution" ]; then
        EVO_SIZE=$(du -sh data/evolution 2>/dev/null | cut -f1)
        echo "  • Evolution (WhatsApp): $EVO_SIZE"
    fi

    if [ -d "data/logs" ]; then
        LOG_SIZE=$(du -sh data/logs 2>/dev/null | cut -f1)
        LOG_COUNT=$(ls -1 data/logs/*.log 2>/dev/null | wc -l)
        echo "  • Logs: $LOG_SIZE ($LOG_COUNT archivos)"
    fi
fi

echo ""

# 9. Logs recientes
print_header "Últimos Logs (últimas 5 líneas)"

if docker ps --filter "name=chatvida_app" --format "{{.Names}}" > /dev/null 2>&1; then
    echo ""
    docker logs chatvida_app --tail 5 2>&1 | sed 's/^/  /'
else
    print_info "Aplicación no está corriendo"
fi

echo ""

# 10. Resumen final
print_header "Resumen"

RUNNING_COUNT=$(docker ps --filter "name=chatvida" --format "{{.Names}}" | wc -l)
TOTAL_EXPECTED=4

if [ "$RUNNING_COUNT" -eq "$TOTAL_EXPECTED" ]; then
    print_status "✅ Todos los servicios están activos ($RUNNING_COUNT/$TOTAL_EXPECTED)"
elif [ "$RUNNING_COUNT" -gt 0 ]; then
    print_warning "⚠️  Servicios parcialmente activos ($RUNNING_COUNT/$TOTAL_EXPECTED)"
else
    print_info "ℹ️  Sistema detenido"
fi

echo ""
print_info "Para más detalles: docker-compose logs -f"
echo ""
