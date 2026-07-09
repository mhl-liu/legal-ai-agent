"""
PostgreSQL 异步数据库连接

使用 asyncpg + 连接池

配置通过环境变量：
    POSTGRES_HOST=localhost
    POSTGRES_PORT=5433
    POSTGRES_USER=postgres
    POSTGRES_PASSWORD=legal_ai_2024
    POSTGRES_DB=legal_ai
"""
import os
import asyncpg
from typing import Optional, AsyncGenerator
from contextlib import asynccontextmanager

from app.core.logger import get_logger

logger = get_logger("core.database")

# 全局连接池
_pool: Optional[asyncpg.Pool] = None


def _get_dsn() -> str:
    """构建数据库连接字符串"""
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5433")
    user = os.getenv("POSTGRES_USER", "postgres")
    password = os.getenv("POSTGRES_PASSWORD", "legal_ai_2024")
    db = os.getenv("POSTGRES_DB", "legal_ai")
    return f"postgresql://{user}:{password}@{host}:{port}/{db}"


async def init_db_pool(min_size: int = 2, max_size: int = 10):
    """初始化数据库连接池"""
    global _pool
    if _pool is not None:
        return

    dsn = _get_dsn()
    try:
        _pool = await asyncpg.create_pool(
            dsn=dsn,
            min_size=min_size,
            max_size=max_size,
            command_timeout=30,
        )
        logger.info(f"✓ PostgreSQL 连接池已创建 (min={min_size}, max={max_size})")
    except Exception as e:
        logger.error(f"❌ PostgreSQL 连接失败: {e}")
        raise


async def close_db_pool():
    """关闭连接池"""
    global _pool
    if _pool:
        await _pool.close()
        _pool = None
        logger.info("PostgreSQL 连接池已关闭")


@asynccontextmanager
async def get_db_connection() -> AsyncGenerator[asyncpg.Connection, None]:
    """获取数据库连接（上下文管理器）"""
    global _pool
    if _pool is None:
        await init_db_pool()

    async with _pool.acquire() as conn:
        yield conn


@asynccontextmanager
async def get_db_transaction() -> AsyncGenerator[asyncpg.Connection, None]:
    """获取带事务的数据库连接"""
    async with get_db_connection() as conn:
        async with conn.transaction():
            yield conn


# ===== 便捷查询方法 =====

async def execute(query: str, *args):
    """执行 SQL（INSERT/UPDATE/DELETE）"""
    async with get_db_connection() as conn:
        return await conn.execute(query, *args)


async def fetch_one(query: str, *args) -> Optional[dict]:
    """查询单条记录"""
    async with get_db_connection() as conn:
        row = await conn.fetchrow(query, *args)
        return dict(row) if row else None


async def fetch_all(query: str, *args) -> list:
    """查询多条记录"""
    async with get_db_connection() as conn:
        rows = await conn.fetch(query, *args)
        return [dict(row) for row in rows]


# ===== 会话持久化 =====

async def save_session(session_id: str, user_id: str, phase: str, **kwargs):
    """保存/更新会话"""
    import json
    metadata = json.dumps(kwargs.get("metadata", {}))

    await execute(
        """
        INSERT INTO sessions (session_id, user_id, current_phase, intake_score, document_score, metadata)
        VALUES ($1, $2, $3, $4, $5, $6::jsonb)
        ON CONFLICT (session_id) DO UPDATE SET
            current_phase = EXCLUDED.current_phase,
            intake_score = EXCLUDED.intake_score,
            document_score = EXCLUDED.document_score,
            metadata = EXCLUDED.metadata,
            updated_at = NOW()
        """,
        session_id,
        user_id,
        phase,
        kwargs.get("intake_score", 0),
        kwargs.get("document_score", 0),
        metadata,
    )


async def save_message(session_id: str, role: str, content: str, phase: str = ""):
    """保存消息"""
    await execute(
        """
        INSERT INTO messages (session_id, role, content, phase)
        VALUES ($1, $2, $3, $4)
        """,
        session_id, role, content, phase,
    )


async def save_document(session_id: str, content: str, doc_type: str, score: float, version: int):
    """保存生成的文书"""
    await execute(
        """
        INSERT INTO documents (session_id, doc_type, content, score, version)
        VALUES ($1, $2, $3, $4, $5)
        """,
        session_id, doc_type, content, score, version,
    )


async def get_session_history(session_id: str) -> list:
    """获取会话消息历史"""
    return await fetch_all(
        "SELECT role, content, phase, created_at FROM messages WHERE session_id = $1 ORDER BY created_at",
        session_id,
    )


# ===== SQLAlchemy Session Management (Phase 2) =====

from contextlib import asynccontextmanager
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker

_async_engine = None
_async_session_maker = None


def get_async_engine():
    """获取 SQLAlchemy async engine"""
    global _async_engine
    if _async_engine is None:
        database_url = os.getenv("DATABASE_URL", "postgresql+asyncpg://legal_ai:legal_ai_dev@postgres:5432/legal_ai_db")
        _async_engine = create_async_engine(database_url, echo=False, pool_pre_ping=True)
    return _async_engine


def get_session_maker():
    """获取 SQLAlchemy session maker"""
    global _async_session_maker
    if _async_session_maker is None:
        engine = get_async_engine()
        _async_session_maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return _async_session_maker


@asynccontextmanager
async def get_db_session() -> AsyncSession:
    """获取数据库 session（用于 API 路由）"""
    session_maker = get_session_maker()
    async with session_maker() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()