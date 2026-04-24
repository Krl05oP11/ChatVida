#!/bin/bash

# ChatVida - Script de Cierre
# Detiene todos los servicios de forma segura y verifica que no queden procesos

set -e  # Salir si hay algún error

# Colores para output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Directorio del proyecto
PROJECT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$PROJECT_DIR"

echo -e "${BLUE}================================${NC}"
echo -e "${BLUE}  ChatVida - Deteniendo Sistema${NC}"
echo -e "${BLUE}================================${NC}"
echo ""

# Función para imprimir con formato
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

# 1. Verificar si hay servicios corriendo
print_info "Verificando servicios activos..."

RUNNING_CONTAINERS=$(docker ps --filter "name=chatvida" --format "{{.Names}}" 2>/dev/null || true)

if [ -z "$RUNNING_CONTAINERS" ]; then
    print_warning "No hay servicios de ChatVida activos"

    # Verificar contenedores detenidos
    STOPPED_CONTAINERS=$(docker ps -a --filter "name=chatvida" --format "{{.Names}}" 2>/dev/null || true)

    if [ ! -z "$STOPPED_CONTAINERS" ]; then
        print_info "Encontrados contenedores detenidos:"
        echo "$STOPPED_CONTAINERS"
        echo ""

        read -p "¿Deseas eliminar estos contenedores? (s/n): " -n 1 -r
        echo
        if [[ $REPLY =~ ^[Ss]$ ]]; then
            print_info "Eliminando contenedores..."
            for container in $STOPPED_CONTAINERS; do
                docker rm -f "$container" 2>/dev/null || true
            done
            print_status "Contenedores eliminados"
        fi
    else
        print_status "No hay contenedores de ChatVida"
    fi

    exit 0
fi

echo "Servicios activos:"
echo "$RUNNING_CONTAINERS"
echo ""

# 2. Preguntar si se desea guardar los logs antes de cerrar
read -p "¿Deseas guardar los logs antes de cerrar? (s/n): " -n 1 -r
echo

if [[ $REPLY =~ ^[Ss]$ ]]; then
    TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
    LOG_DIR="logs_backup_$TIMESTAMP"

    print_info "Guardando logs en: $LOG_DIR"
    mkdir -p "$LOG_DIR"

    for service in app evolution-api postgres redis; do
        print_info "Guardando logs de $service..."
        docker-compose logs "$service" > "$LOG_DIR/${service}.log" 2>&1 || true
    done

    print_status "Logs guardados en: $LOG_DIR"
    echo ""
fi

# 3. Detener servicios gracefully
print_info "Deteniendo servicios de ChatVida..."
echo ""

# Intentar detener con docker-compose primero
if docker-compose down --timeout 30; then
    print_status "Servicios detenidos correctamente"
else
    print_warning "Algunos servicios no respondieron, forzando cierre..."

    # Forzar cierre si es necesario
    for container in $RUNNING_CONTAINERS; do
        print_info "Deteniendo forzadamente: $container"
        docker stop -t 10 "$container" 2>/dev/null || true
        docker rm -f "$container" 2>/dev/null || true
    done

    print_status "Cierre forzado completado"
fi

echo ""

# 4. Verificar que no queden contenedores
print_info "Verificando que no queden procesos..."

REMAINING=$(docker ps -a --filter "name=chatvida" --format "{{.Names}}" 2>/dev/null || true)

if [ ! -z "$REMAINING" ]; then
    print_warning "Aún quedan contenedores:"
    echo "$REMAINING"
    echo ""

    read -p "¿Deseas forzar su eliminación? (s/n): " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Ss]$ ]]; then
        for container in $REMAINING; do
            docker rm -f "$container" 2>/dev/null || true
        done
        print_status "Contenedores restantes eliminados"
    else
        print_warning "Contenedores no eliminados. Elimínalos manualmente si es necesario"
    fi
else
    print_status "No quedan contenedores de ChatVida"
fi

# 5. Verificar red de Docker
print_info "Verificando red de Docker..."

CHATVIDA_NETWORK=$(docker network ls --filter "name=chatvida" --format "{{.Name}}" 2>/dev/null || true)

if [ ! -z "$CHATVIDA_NETWORK" ]; then
    print_info "Eliminando red: $CHATVIDA_NETWORK"
    docker network rm "$CHATVIDA_NETWORK" 2>/dev/null || true
    print_status "Red eliminada"
else
    print_status "No hay redes de ChatVida"
fi

# 6. Verificar puertos liberados
echo ""
print_info "Verificando puertos..."

PORTS=(18000 18080 15432 16379)
PORTS_IN_USE=()

for port in "${PORTS[@]}"; do
    if netstat -tuln 2>/dev/null | grep -q ":$port " || ss -tuln 2>/dev/null | grep -q ":$port "; then
        PORTS_IN_USE+=($port)
    fi
done

if [ ${#PORTS_IN_USE[@]} -eq 0 ]; then
    print_status "Todos los puertos liberados"
else
    print_warning "Los siguientes puertos aún están en uso:"
    for port in "${PORTS_IN_USE[@]}"; do
        echo "  - Puerto $port"

        # Mostrar qué proceso usa el puerto
        PID=$(netstat -tulnp 2>/dev/null | grep ":$port " | awk '{print $7}' | cut -d'/' -f1 || \
              ss -tulnp 2>/dev/null | grep ":$port " | grep -oP 'pid=\K[0-9]+' || echo "")

        if [ ! -z "$PID" ]; then
            PROCESS=$(ps -p $PID -o comm= 2>/dev/null || echo "desconocido")
            echo "    Proceso: $PROCESS (PID: $PID)"
        fi
    done
    echo ""
    print_info "Estos puertos podrían estar en uso por otros procesos"
fi

# 7. Resumen final
echo ""
echo -e "${BLUE}================================${NC}"
echo -e "${GREEN}  ChatVida detenido correctamente${NC}"
echo -e "${BLUE}================================${NC}"
echo ""
echo "📊 Resumen:"
echo ""

# Contar archivos y directorios
if [ -d "data" ]; then
    DATA_SIZE=$(du -sh data 2>/dev/null | cut -f1 || echo "0")
    print_info "Datos almacenados: $DATA_SIZE"
fi

if [ -d "data/postgres" ]; then
    print_info "Base de datos PostgreSQL: Preservada"
fi

if [ -d "data/evolution" ]; then
    print_info "Sesión de WhatsApp: Preservada"
fi

if [ -d "data/logs" ]; then
    LOG_FILES=$(ls -1 data/logs/*.log 2>/dev/null | wc -l || echo "0")
    print_info "Archivos de log: $LOG_FILES"
fi

echo ""
print_info "Los datos y configuraciones se han preservado"
print_info "Para volver a iniciar: ./start.sh"
echo ""

# 8. Verificación final
FINAL_CHECK=$(docker ps --filter "name=chatvida" --format "{{.Names}}" 2>/dev/null | wc -l)

if [ "$FINAL_CHECK" -eq 0 ]; then
    print_status "✅ Sistema completamente detenido"
    echo ""
    exit 0
else
    print_error "⚠️ Algunos contenedores podrían seguir activos"
    print_info "Ejecuta: docker ps | grep chatvida"
    echo ""
    exit 1
fi
