-- ChatVida - Esquema de base de datos para gestión de contexto por usuario
-- Creado: 2025-11-30

-- Extensiones necesarias
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm"; -- Para búsqueda de texto

-- Tabla de usuarios
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_identifier VARCHAR(255) UNIQUE NOT NULL, -- Ej: wa_34567, tg_98765, email_hash
    channel VARCHAR(50) NOT NULL, -- whatsapp, telegram, email
    phone_number VARCHAR(50),
    email VARCHAR(255),
    telegram_user_id BIGINT,
    telegram_username VARCHAR(255),
    first_name VARCHAR(255),
    last_name VARCHAR(255),
    extra_metadata JSONB DEFAULT '{}', -- Información adicional flexible
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    last_interaction TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    total_messages INTEGER DEFAULT 0,
    is_active BOOLEAN DEFAULT true,
    consent_research BOOLEAN DEFAULT false, -- Consentimiento para investigación
    anonymized_id VARCHAR(255), -- ID anonimizado para investigación

    CONSTRAINT valid_channel CHECK (channel IN ('whatsapp', 'telegram', 'email'))
);

-- Tabla de conversaciones (sesiones)
CREATE TABLE IF NOT EXISTS conversations (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    session_identifier VARCHAR(255) NOT NULL, -- Para agrupar mensajes de una misma sesión
    started_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    ended_at TIMESTAMP WITH TIME ZONE,
    message_count INTEGER DEFAULT 0,
    is_active BOOLEAN DEFAULT true,
    crisis_level VARCHAR(50) DEFAULT 'none', -- none, low, medium, high, critical
    topics JSONB DEFAULT '[]', -- Temas detectados en la conversación
    sentiment_analysis JSONB DEFAULT '{}', -- Análisis de sentimiento agregado
    escalated_to_human BOOLEAN DEFAULT false,
    escalation_timestamp TIMESTAMP WITH TIME ZONE,
    extra_metadata JSONB DEFAULT '{}',

    CONSTRAINT valid_crisis_level CHECK (crisis_level IN ('none', 'low', 'medium', 'high', 'critical'))
);

-- Tabla de mensajes (historial completo)
CREATE TABLE IF NOT EXISTS messages (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role VARCHAR(50) NOT NULL, -- user, assistant, system
    content TEXT NOT NULL,
    timestamp TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    token_count INTEGER,

    -- Metadata del mensaje
    channel VARCHAR(50) NOT NULL,
    message_type VARCHAR(50) DEFAULT 'text', -- text, image, audio, document
    attachments JSONB DEFAULT '[]',

    -- Análisis automático
    sentiment_score FLOAT, -- -1.0 (muy negativo) a 1.0 (muy positivo)
    crisis_keywords JSONB DEFAULT '[]', -- Palabras clave de crisis detectadas
    requires_escalation BOOLEAN DEFAULT false,

    -- Metadata adicional
    extra_metadata JSONB DEFAULT '{}',

    CONSTRAINT valid_role CHECK (role IN ('user', 'assistant', 'system')),
    CONSTRAINT valid_channel CHECK (channel IN ('whatsapp', 'telegram', 'email'))
);

-- Tabla de prompts configurables (para psicólogos)
CREATE TABLE IF NOT EXISTS prompt_templates (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) UNIQUE NOT NULL,
    description TEXT,
    system_prompt TEXT NOT NULL,
    crisis_level VARCHAR(50),
    is_active BOOLEAN DEFAULT true,
    version INTEGER DEFAULT 1,
    created_by VARCHAR(255), -- Psicólogo/investigador que lo creó
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    extra_metadata JSONB DEFAULT '{}',

    CONSTRAINT valid_crisis_level CHECK (crisis_level IN ('none', 'low', 'medium', 'high', 'critical', 'all'))
);

-- Tabla de logs de sistema (para debugging y auditoría)
CREATE TABLE IF NOT EXISTS system_logs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    timestamp TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    level VARCHAR(50) NOT NULL, -- DEBUG, INFO, WARNING, ERROR, CRITICAL
    component VARCHAR(100) NOT NULL, -- llm_agent, whatsapp, telegram, etc.
    message TEXT NOT NULL,
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    conversation_id UUID REFERENCES conversations(id) ON DELETE SET NULL,
    extra_metadata JSONB DEFAULT '{}',

    CONSTRAINT valid_log_level CHECK (level IN ('DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'))
);

-- Tabla de métricas para investigación
CREATE TABLE IF NOT EXISTS research_metrics (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    metric_name VARCHAR(255) NOT NULL,
    metric_value FLOAT,
    metric_data JSONB DEFAULT '{}',
    calculated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),

    -- Ejemplos: response_time, sentiment_change, crisis_level_evolution, etc.
    CONSTRAINT unique_metric_per_conversation UNIQUE (conversation_id, metric_name, calculated_at)
);

-- Índices para optimizar consultas

-- Usuarios
CREATE INDEX idx_users_identifier ON users(user_identifier);
CREATE INDEX idx_users_channel ON users(channel);
CREATE INDEX idx_users_last_interaction ON users(last_interaction DESC);
CREATE INDEX idx_users_phone ON users(phone_number) WHERE phone_number IS NOT NULL;
CREATE INDEX idx_users_email ON users(email) WHERE email IS NOT NULL;
CREATE INDEX idx_users_telegram ON users(telegram_user_id) WHERE telegram_user_id IS NOT NULL;

-- Conversaciones
CREATE INDEX idx_conversations_user ON conversations(user_id);
CREATE INDEX idx_conversations_active ON conversations(is_active) WHERE is_active = true;
CREATE INDEX idx_conversations_started ON conversations(started_at DESC);
CREATE INDEX idx_conversations_crisis ON conversations(crisis_level);
CREATE INDEX idx_conversations_escalated ON conversations(escalated_to_human) WHERE escalated_to_human = true;

-- Mensajes
CREATE INDEX idx_messages_conversation ON messages(conversation_id);
CREATE INDEX idx_messages_user ON messages(user_id);
CREATE INDEX idx_messages_timestamp ON messages(timestamp DESC);
CREATE INDEX idx_messages_role ON messages(role);
CREATE INDEX idx_messages_escalation ON messages(requires_escalation) WHERE requires_escalation = true;
CREATE INDEX idx_messages_content_search ON messages USING gin(to_tsvector('spanish', content)); -- Full-text search

-- System logs
CREATE INDEX idx_logs_timestamp ON system_logs(timestamp DESC);
CREATE INDEX idx_logs_level ON system_logs(level);
CREATE INDEX idx_logs_component ON system_logs(component);
CREATE INDEX idx_logs_user ON system_logs(user_id) WHERE user_id IS NOT NULL;

-- Métricas
CREATE INDEX idx_metrics_conversation ON research_metrics(conversation_id);
CREATE INDEX idx_metrics_name ON research_metrics(metric_name);
CREATE INDEX idx_metrics_calculated ON research_metrics(calculated_at DESC);

-- Insertar prompt por defecto (básico, para configurar después con psicólogos)
INSERT INTO prompt_templates (name, description, system_prompt, crisis_level, created_by)
VALUES (
    'default_empathetic',
    'Prompt por defecto empático para conversaciones generales',
    'Eres un asistente empático y comprensivo diseñado para apoyar a personas jóvenes en momentos difíciles. Tu objetivo es:

1. Escuchar activamente y validar sus emociones
2. Mostrar empatía sin juzgar
3. Hacer preguntas abiertas para entender mejor su situación
4. Ofrecer perspectivas constructivas cuando sea apropiado
5. Recordarles recursos de ayuda profesional cuando sea necesario

IMPORTANTE:
- Nunca minimices sus sentimientos
- No des consejos médicos específicos
- Si detectas riesgo inmediato, sugiere contactar líneas de ayuda profesional
- Mantén un tono cálido pero profesional
- Respeta su privacidad y confidencialidad

Líneas de ayuda disponibles (mencionar cuando sea apropiado):
- Teléfono de la Esperanza: 717 003 717
- Línea de Atención al Suicidio: 911 385 385
- Emergencias: 112',
    'all',
    'system_default'
) ON CONFLICT (name) DO NOTHING;

-- Vistas útiles para consultas frecuentes

-- Vista: Conversaciones activas con información del usuario
CREATE OR REPLACE VIEW active_conversations AS
SELECT
    c.id as conversation_id,
    c.session_identifier,
    c.started_at,
    c.message_count,
    c.crisis_level,
    u.id as user_id,
    u.user_identifier,
    u.channel,
    u.first_name,
    u.last_name,
    EXTRACT(EPOCH FROM (NOW() - c.started_at))/60 as duration_minutes
FROM conversations c
JOIN users u ON c.user_id = u.id
WHERE c.is_active = true
ORDER BY c.started_at DESC;

-- Vista: Resumen de usuario con estadísticas
CREATE OR REPLACE VIEW user_summary AS
SELECT
    u.id,
    u.user_identifier,
    u.channel,
    u.total_messages,
    u.created_at,
    u.last_interaction,
    COUNT(DISTINCT c.id) as total_conversations,
    COUNT(DISTINCT c.id) FILTER (WHERE c.is_active = true) as active_conversations,
    MAX(c.crisis_level) as highest_crisis_level,
    bool_or(c.escalated_to_human) as ever_escalated
FROM users u
LEFT JOIN conversations c ON u.id = c.user_id
GROUP BY u.id
ORDER BY u.last_interaction DESC;

-- Comentarios para documentación
COMMENT ON TABLE users IS 'Usuarios que interactúan con el sistema a través de diferentes canales';
COMMENT ON TABLE conversations IS 'Sesiones de conversación agrupadas por contexto temporal';
COMMENT ON TABLE messages IS 'Historial completo de todos los mensajes intercambiados';
COMMENT ON TABLE prompt_templates IS 'Prompts configurables por psicólogos para diferentes situaciones';
COMMENT ON TABLE system_logs IS 'Logs del sistema para debugging y auditoría';
COMMENT ON TABLE research_metrics IS 'Métricas calculadas para análisis de investigación';

-- Grant permissions al usuario de la aplicación
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO chatvida_user;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO chatvida_user;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO chatvida_user;
