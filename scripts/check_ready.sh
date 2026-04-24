#!/bin/bash

# ChatVida - Script de verificación pre-inicio
# Verifica que todos los prerequisitos estén listos

echo "======================================"
echo "  ChatVida - Verificación de Sistema  "
echo "======================================"
echo ""

ERRORS=0
WARNINGS=0

# Colores
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Función para checks
check_ok() {
    echo -e "${GREEN}✓${NC} $1"
}

check_error() {
    echo -e "${RED}✗${NC} $1"
    ((ERRORS++))
}

check_warning() {
    echo -e "${YELLOW}⚠${NC} $1"
    ((WARNINGS++))
}

# 1. Verificar Docker
echo "📦 Verificando Docker..."
if command -v docker &> /dev/null; then
    check_ok "Docker instalado: $(docker --version | cut -d' ' -f3)"
else
    check_error "Docker no está instalado"
fi

# 2. Verificar Docker Compose
if command -v docker-compose &> /dev/null; then
    check_ok "Docker Compose instalado: $(docker-compose --version | cut -d' ' -f4)"
else
    check_error "Docker Compose no está instalado"
fi

# 3. Verificar Ollama
echo ""
echo "🤖 Verificando Ollama..."
if command -v ollama &> /dev/null; then
    check_ok "Ollama instalado: $(ollama --version 2>&1 | head -n1)"

    # Verificar que Ollama esté corriendo
    if curl -s http://localhost:11434/api/tags > /dev/null 2>&1; then
        check_ok "Ollama está corriendo"

        # Verificar modelos disponibles
        MODELS=$(curl -s http://localhost:11434/api/tags | grep -o '"name":"[^"]*"' | cut -d'"' -f4)
        if [ ! -z "$MODELS" ]; then
            check_ok "Modelos disponibles: $MODELS"

            # Verificar si llama3.2 está disponible
            if echo "$MODELS" | grep -q "llama3.2"; then
                check_ok "Modelo llama3.2 encontrado"
            else
                check_warning "Modelo llama3.2 no encontrado. Ejecuta: ollama pull llama3.2"
            fi
        else
            check_warning "No hay modelos descargados"
        fi
    else
        check_error "Ollama no está corriendo. Ejecuta: ollama serve"
    fi
else
    check_error "Ollama no está instalado"
fi

# 4. Verificar archivo .env
echo ""
echo "⚙️  Verificando configuración..."
if [ -f ".env" ]; then
    check_ok "Archivo .env existe"

    # Verificar variables críticas
    if grep -q "TELEGRAM_BOT_TOKEN=.*[0-9]" .env; then
        check_ok "TELEGRAM_BOT_TOKEN configurado"
    else
        check_warning "TELEGRAM_BOT_TOKEN no configurado o vacío"
    fi

    if grep -q "SECRET_KEY=CHANGE_THIS" .env; then
        check_warning "SECRET_KEY no ha sido cambiada (OK para desarrollo)"
    fi

    if grep -q "POSTGRES_PASSWORD=chatvida_secure_password" .env; then
        check_warning "POSTGRES_PASSWORD usa valor por defecto (OK para desarrollo)"
    fi
else
    check_error "Archivo .env no existe. Copia .env.example a .env"
fi

# 5. Verificar estructura de directorios
echo ""
echo "📁 Verificando estructura..."
REQUIRED_DIRS=("app" "docs" "data" "scripts")
for dir in "${REQUIRED_DIRS[@]}"; do
    if [ -d "$dir" ]; then
        check_ok "Directorio $dir/ existe"
    else
        check_error "Directorio $dir/ no existe"
    fi
done

# 6. Verificar archivos Python críticos
echo ""
echo "🐍 Verificando código Python..."
REQUIRED_FILES=(
    "app/main.py"
    "app/config.py"
    "app/core/llm_agent.py"
    "app/core/context_manager.py"
    "app/integrations/telegram.py"
)
for file in "${REQUIRED_FILES[@]}"; do
    if [ -f "$file" ]; then
        check_ok "$file existe"
    else
        check_error "$file no existe"
    fi
done

# 7. Verificar puertos disponibles
echo ""
echo "🔌 Verificando puertos..."
check_port() {
    PORT=$1
    NAME=$2
    if lsof -i :$PORT > /dev/null 2>&1; then
        check_warning "Puerto $PORT ($NAME) ya está en uso"
    else
        check_ok "Puerto $PORT ($NAME) disponible"
    fi
}

check_port 5432 "PostgreSQL"
check_port 6379 "Redis"
check_port 8000 "FastAPI"

# Resumen
echo ""
echo "======================================"
echo "  Resumen de Verificación"
echo "======================================"
echo ""

if [ $ERRORS -eq 0 ] && [ $WARNINGS -eq 0 ]; then
    echo -e "${GREEN}✓ Sistema listo para iniciar${NC}"
    echo ""
    echo "Para iniciar ChatVida:"
    echo "  docker-compose up -d"
    echo ""
    echo "Para ver logs:"
    echo "  docker-compose logs -f"
    exit 0
elif [ $ERRORS -eq 0 ]; then
    echo -e "${YELLOW}⚠ Sistema casi listo${NC}"
    echo "  Advertencias: $WARNINGS"
    echo ""
    echo "Puedes continuar, pero revisa las advertencias."
    echo ""
    echo "Para iniciar ChatVida:"
    echo "  docker-compose up -d"
    exit 0
else
    echo -e "${RED}✗ Sistema NO está listo${NC}"
    echo "  Errores: $ERRORS"
    echo "  Advertencias: $WARNINGS"
    echo ""
    echo "Por favor, corrige los errores antes de continuar."
    echo "Consulta: docs/QUICKSTART.md"
    exit 1
fi
