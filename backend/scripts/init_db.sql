
-- ============================================================
-- Legal AI Agent - 数据库初始化脚本
--
-- 使用方式：
--   docker-compose -f docker-compose.dev.yml exec postgres \
--     psql -U postgres -d legal_ai -f /docker-entrypoint-initdb.d/init_db.sql
--
-- 或者在容器启动时自动执行（放在 initdb 目录下）
-- ============================================================

-- 创建数据库（如果不存在）
-- CREATE DATABASE legal_ai;

-- ============================================================
-- 1. 会话表
-- ============================================================

CREATE TABLE IF NOT EXISTS sessions (
    session_id      VARCHAR(64) PRIMARY KEY,
    user_id         VARCHAR(64) NOT NULL DEFAULT 'anonymous',
    created_at      TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMP NOT NULL DEFAULT NOW(),
    status          VARCHAR(20) NOT NULL DEFAULT 'active',  -- active, completed, error, expired
    current_phase   VARCHAR(50) DEFAULT 'intake',
    intake_score    REAL DEFAULT 0,
    document_score  REAL DEFAULT 0,
    auto_mode       BOOLEAN DEFAULT FALSE,
    metadata        JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX idx_sessions_user_id ON sessions(user_id);
CREATE INDEX idx_sessions_status ON sessions(status);
CREATE INDEX idx_sessions_created_at ON sessions(created_at DESC);

-- ============================================================
-- 2. 消息历史表
-- ============================================================

CREATE TABLE IF NOT EXISTS messages (
    id              BIGSERIAL PRIMARY KEY,
    session_id      VARCHAR(64) NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
    role            VARCHAR(20) NOT NULL,  -- user, assistant, system
    content         TEXT NOT NULL,
    phase           VARCHAR(50),           -- 消息所属阶段
    created_at      TIMESTAMP NOT NULL DEFAULT NOW(),
    metadata        JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX idx_messages_session_id ON messages(session_id);
CREATE INDEX idx_messages_created_at ON messages(created_at);

-- ============================================================
-- 3. Traces 表（链路追踪）
-- ============================================================

CREATE TABLE IF NOT EXISTS traces (
    trace_id            VARCHAR(64) PRIMARY KEY,
    session_id          VARCHAR(64) NOT NULL,
    user_id             VARCHAR(64) DEFAULT 'anonymous',
    start_time          TIMESTAMP NOT NULL,
    end_time            TIMESTAMP,
    duration_ms         REAL,
    status              VARCHAR(20) NOT NULL DEFAULT 'running',  -- running, success, error
    total_tokens        INTEGER DEFAULT 0,
    total_cost          REAL DEFAULT 0,
    total_llm_calls     INTEGER DEFAULT 0,
    total_retrieval_calls INTEGER DEFAULT 0,
    nodes_executed      JSONB DEFAULT '[]'::jsonb,
    user_input          TEXT DEFAULT '',
    final_output        TEXT DEFAULT '',
    created_at          TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_traces_session_id ON traces(session_id);
CREATE INDEX idx_traces_start_time ON traces(start_time DESC);
CREATE INDEX idx_traces_status ON traces(status);

-- ============================================================
-- 4. Spans 表（节点级追踪）
-- ============================================================

CREATE TABLE IF NOT EXISTS spans (
    span_id             VARCHAR(64) PRIMARY KEY,
    trace_id            VARCHAR(64) NOT NULL REFERENCES traces(trace_id) ON DELETE CASCADE,
    parent_span_id      VARCHAR(64),
    name                VARCHAR(100) NOT NULL,
    kind                VARCHAR(20) NOT NULL,  -- agent, llm, retrieval, tool, generation, human
    status              VARCHAR(20) NOT NULL DEFAULT 'running',
    start_time          TIMESTAMP NOT NULL,
    end_time            TIMESTAMP,
    duration_ms         REAL,
    -- LLM 专用
    model               VARCHAR(100),
    prompt_tokens       INTEGER DEFAULT 0,
    completion_tokens   INTEGER DEFAULT 0,
    total_tokens        INTEGER DEFAULT 0,
    cost                REAL DEFAULT 0,
    -- 检索专用
    query               TEXT,
    results_count       INTEGER DEFAULT 0,
    -- 数据
    input_data          JSONB,
    output_data         JSONB,
    metadata            JSONB DEFAULT '{}'::jsonb,
    -- 错误
    error               TEXT,
    error_type          VARCHAR(100),
    created_at          TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_spans_trace_id ON spans(trace_id);
CREATE INDEX idx_spans_name ON spans(name);
CREATE INDEX idx_spans_kind ON spans(kind);
CREATE INDEX idx_spans_start_time ON spans(start_time DESC);

-- ============================================================
-- 5. 文书记录表
-- ============================================================

CREATE TABLE IF NOT EXISTS documents (
    id              BIGSERIAL PRIMARY KEY,
    session_id      VARCHAR(64) NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
    doc_type        VARCHAR(50) NOT NULL DEFAULT 'legal_opinion',  -- legal_opinion, complaint, defense
    content         TEXT NOT NULL,
    summary         TEXT,
    score           REAL DEFAULT 0,
    feedback        TEXT,
    version         INTEGER DEFAULT 1,
    is_final        BOOLEAN DEFAULT FALSE,
    created_at      TIMESTAMP NOT NULL DEFAULT NOW(),
    metadata        JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX idx_documents_session_id ON documents(session_id);
CREATE INDEX idx_documents_is_final ON documents(is_final);

-- ============================================================
-- 6. Token 消耗统计表（按天聚合）
-- ============================================================

CREATE TABLE IF NOT EXISTS token_usage_daily (
    id              BIGSERIAL PRIMARY KEY,
    date            DATE NOT NULL,
    user_id         VARCHAR(64) NOT NULL DEFAULT 'anonymous',
    model           VARCHAR(100) NOT NULL,
    node            VARCHAR(50) NOT NULL,
    prompt_tokens   BIGINT DEFAULT 0,
    completion_tokens BIGINT DEFAULT 0,
    total_tokens    BIGINT DEFAULT 0,
    call_count      INTEGER DEFAULT 0,
    total_cost      REAL DEFAULT 0,
    UNIQUE(date, user_id, model, node)
);

CREATE INDEX idx_token_usage_date ON token_usage_daily(date DESC);
CREATE INDEX idx_token_usage_user ON token_usage_daily(user_id);

-- ============================================================
-- 7. 反馈表（用户对结果的评价）
-- ============================================================

CREATE TABLE IF NOT EXISTS feedback (
    id              BIGSERIAL PRIMARY KEY,
    session_id      VARCHAR(64) NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
    rating          INTEGER CHECK (rating >= 1 AND rating <= 5),
    comment         TEXT,
    phase           VARCHAR(50),  -- 对哪个阶段的反馈
    created_at      TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_feedback_session_id ON feedback(session_id);

-- ============================================================
-- 辅助函数
-- ============================================================

-- 自动更新 updated_at
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ language 'plpgsql';

CREATE TRIGGER update_sessions_updated_at
    BEFORE UPDATE ON sessions
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- ============================================================
-- 初始化完成
-- ============================================================

-- 插入一条测试数据验证
INSERT INTO sessions (session_id, user_id, status, current_phase)
VALUES ('test-init', 'system', 'completed', 'init')
ON CONFLICT (session_id) DO NOTHING;

SELECT 'Database initialized successfully!' AS result;
