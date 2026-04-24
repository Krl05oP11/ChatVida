#!/bin/bash

# ChatVida - Script de Arranque
# Inicia todos los servicios de forma segura y ordenada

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
echo -e "${BLUE}  ChatVida - Iniciando Sistema${NC}"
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

# 1. Verificar que Docker esté corriendo
print_info "Verificando Docker..."
if ! docker info > /dev/null 2>&1; then
    print_error "Docker no está corriendo. Por favor inicia Docker primero."
    exit 1
fi
print_status "Docker está activo"

# 2. Verificar que docker-compose esté instalado
if ! command -v docker-compose &> /dev/null; then
    print_error "docker-compose no está instalado"
    exit 1
fi
print_status "docker-compose encontrado"

# 3. Verificar archivo .env
if [ ! -f ".env" ]; then
    print_error "Archivo .env no encontrado"
    exit 1
fi
print_status "Archivo .env encontrado"

# 4. Limpiar sesiones previas (contenedores zombies)
echo ""
print_info "Verificando sesiones previas..."

ZOMBIE_CONTAINERS=$(docker ps -a --filter "name=chatvida" --format "{{.Names}}" 2>/dev/null || true)

if [ ! -z "$ZOMBIE_CONTAINERS" ]; then
    print_warning "Encontrados contenedores de sesiones anteriores"
    echo "$ZOMBIE_CONTAINERS"

    read -p "¿Deseas limpiar estos contenedores? (s/n): " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Ss]$ ]]; then
        print_info "Limpiando contenedores previos..."
        docker-compose down 2>/dev/null || true

        # Forzar eliminación si quedan contenedores
        for container in $ZOMBIE_CONTAINERS; do
            docker rm -f "$container" 2>/dev/null || true
        done

        print_status "Contenedores previos eliminados"
    else
        print_error "No se puede continuar con contenedores previos activos"
        exit 1
    fi
fi

# 5. Verificar y crear directorios necesarios
echo ""
print_info "Verificando directorios..."

DIRS=(
    "data/postgres"
    "data/redis"
    "data/logs"
    "data/evolution"
    "data/evolution/store"
)

for dir in "${DIRS[@]}"; do
    if [ ! -d "$dir" ]; then
        print_warning "Creando directorio: $dir"
        mkdir -p "$dir"
    fi
done

print_status "Todos los directorios existen"

# 6. Verificar permisos de directorios
print_info "Verificando permisos..."

# Directorios que necesitan permisos especiales
chmod 777 data/logs 2>/dev/null || true
chmod 777 data/evolution 2>/dev/null || true
chmod 777 data/evolution/store 2>/dev/null || true

print_status "Permisos configurados"

# 7. Verificar que Ollama esté corriendo (si está configurado localmente)
echo ""
print_info "Verificando Ollama..."
if systemctl is-active --quiet ollama 2>/dev/null; then
    print_status "Ollama está activo"
else
    print_warning "Ollama no está activo o no está instalado localmente"
    print_info "Si usas Ollama local, inícialo con: sudo systemctl start ollama"
fi

# 8. Iniciar servicios
echo ""
print_info "Iniciando servicios de ChatVida..."
echo ""

# Iniciar en modo detached
docker-compose up -d

echo ""
print_info "Esperando que los servicios estén listos..."

# Esperar a que los servicios estén healthy
MAX_WAIT=60
ELAPSED=0

while [ $ELAPSED -lt $MAX_WAIT ]; do
    HEALTHY=$(docker-compose ps | grep -c "Up (healthy)" || true)
    TOTAL_EXPECTED=3  # postgres, redis, app

    if [ "$HEALTHY" -ge "$TOTAL_EXPECTED" ]; then
        break
    fi

    sleep 2
    ELAPSED=$((ELAPSED + 2))
    echo -n "."
done

echo ""

# 9. Verificar estado de servicios
echo ""
print_info "Estado de servicios:"
echo ""

docker-compose ps

echo ""

# 10. Verificar cada servicio individualmente
SERVICES=("postgres" "redis" "evolution-api" "app")
ALL_OK=true

for service in "${SERVICES[@]}"; do
    STATUS=$(docker-compose ps "$service" 2>/dev/null | grep -E "Up|healthy" || echo "error")

    if [[ $STATUS == *"Up"* ]]; then
        print_status "chatvida_${service}: Activo"
    else
        print_error "chatvida_${service}: Error"
        ALL_OK=false
    fi
done

# 11. Verificar endpoints HTTP
echo ""
print_info "Verificando endpoints..."

sleep 3  # Dar tiempo para que la app esté lista

# Health check de la aplicación
if curl -s -f http://localhost:18000/health > /dev/null 2>&1; then
    print_status "API Principal (http://localhost:18000): Respondiendo"
else
    print_warning "API Principal: No responde aún (puede tardar unos segundos más)"
fi

# Evolution API
if curl -s -f http://localhost:18080/ > /dev/null 2>&1; then
    print_status "Evolution API (http://localhost:18080): Respondiendo"
else
    print_warning "Evolution API: No responde aún"
fi

# 12. Mostrar información de acceso
echo ""
echo -e "${BLUE}================================${NC}"
echo -e "${GREEN}  ChatVida iniciado exitosamente${NC}"
echo -e "${BLUE}================================${NC}"
echo ""
echo "📱 Servicios disponibles:"
echo ""
echo "  • API Principal:        http://localhost:18000"
echo "  • Health Check:         http://localhost:18000/health"
echo "  • Evolution API:        http://localhost:18080"
echo "  • Evolution Manager:    http://localhost:18080/manager"
echo "  • PostgreSQL:           localhost:15432"
echo "  • Redis:                localhost:16379"
echo ""
echo "📋 Comandos útiles:"
echo ""
echo "  • Ver logs:             docker-compose logs -f"
echo "  • Ver logs de app:      docker-compose logs -f app"
echo "  • Ver estado:           docker-compose ps"
echo "  • Detener:              ./stop.sh"
echo ""

# 13. Verificar integración de Telegram
echo "🤖 Integraciones:"
echo ""

if docker-compose logs app 2>/dev/null | grep -q "Bot de Telegram iniciado"; then
    print_status "Telegram: Activo"
else
    print_warning "Telegram: Verificar logs"
fi

if docker-compose logs app 2>/dev/null | grep -q "Cliente de WhatsApp iniciado"; then
    print_status "WhatsApp: Activo (requiere escaneo QR - ver WHATSAPP_SETUP.md)"
else
    print_warning "WhatsApp: Verificar logs"
fi

echo ""

# 14. Warnings finales
if [ "$ALL_OK" = false ]; then
    echo ""
    print_warning "Algunos servicios tuvieron problemas al iniciar"
    print_info "Revisa los logs con: docker-compose logs"
    exit 1
fi

print_status "¡Todo listo! ChatVida está funcionando correctamente"
echo ""
