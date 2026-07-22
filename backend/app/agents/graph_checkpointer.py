"""
LangGraph PostgreSQL Async Checkpointer

使用 AsyncConnectionPool + AsyncPostgresSaver，确保连接池生命周期与应用
一致，并解决 DDL 在事务块中执行失败导致 checkpoint 表未创建的问题。
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

from app.core.logging import get_logger

logger = get_logger("agents.checkpointer")

_checkpointer = None
_pool = None


async def get_checkpointer():
    global _checkpointer, _pool

    if _checkpointer is not None:
        return _checkpointer

    database_url = os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://legal_ai:legal_ai_dev@postgres:5432/legal_ai_db",
    )
    if "+asyncpg" in database_url:
        database_url = database_url.replace("+asyncpg", "")

    try:
        from psycopg_pool import AsyncConnectionPool
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

        _pool = AsyncConnectionPool(
            database_url,
            min_size=1,
            max_size=10,
            open=False,
            autocommit=True,
        )
        await _pool.open()
        _checkpointer = AsyncPostgresSaver(_pool)

        await _run_setup(_checkpointer)

        logger.info("✓ PostgreSQL Async Checkpointer initialized")
        return _checkpointer

    except Exception as e:
        logger.error(f"Failed to initialize PostgreSQL Checkpointer: {e}")
        from langgraph.checkpoint.memory import MemorySaver

        logger.warning("Falling back to MemorySaver (data will not persist)")
        _checkpointer = MemorySaver()
        return _checkpointer


async def _run_setup(checkpointer) -> None:
    """运行 checkpointer setup，失败时尝试手动建表。"""
    try:
        await checkpointer.setup()
        return
    except Exception as e:
        err_msg = str(e)
        if "cannot run inside a transaction block" in err_msg:
            logger.warning(
                "Checkpointer setup DDL blocked by transaction, "
                "attempting manual table creation with autocommit"
            )
        else:
            logger.warning(f"Checkpointer setup failed: {err_msg}, attempting manual migration")

    await _manual_migrate(checkpointer)


@asynccontextmanager
async def _get_conn(checkpointer) -> AsyncIterator:
    """从 checkpointer 的连接池获取裸连接（已设 autocommit）。"""
    from psycopg import AsyncConnection
    from psycopg_pool import AsyncConnectionPool

    raw_conn = checkpointer.conn
    if isinstance(raw_conn, AsyncConnectionPool):
        async with raw_conn.connection() as conn:
            conn: AsyncConnection
            await conn.set_autocommit(True)
            yield conn
    else:
        raw_conn: AsyncConnection
        await raw_conn.set_autocommit(True)
        yield raw_conn


async def _manual_migrate(checkpointer) -> None:
    """手动运行 LangGraph checkpoint 建表 SQL，绕过事务块限制。"""
    try:
        async with _get_conn(checkpointer) as conn:
            for migration in checkpointer.MIGRATIONS:
                try:
                    await conn.execute(migration)
                except Exception as e:
                    if "already exists" not in str(e).lower():
                        logger.warning(f"Migration SQL failed (may be benign): {e}")

        logger.info("Checkpoint tables ensured via manual migration")
    except Exception as e:
        logger.error(f"Manual checkpoint migration failed: {e}")
        raise


async def close_checkpointer():
    global _checkpointer, _pool

    if _pool is not None:
        try:
            _pool.close()
        except Exception:
            pass
        _pool = None

    _checkpointer = None
    logger.info("PostgreSQL Checkpointer closed")
