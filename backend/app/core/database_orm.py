"""
SQLAlchemy ORM 数据库连接

使用 SQLAlchemy async ORM + asyncpg

配置通过环境变量：
    DATABASE_URL=postgresql+asyncpg://legal_ai:legal_ai_dev@localhost:5433/legal_ai_db
"""
import os
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.pool import NullPool

from app.core.logger import get_logger

logger = get_logger("core.database_orm")

# 全局引擎和会话工厂
_engine = None
_async_session_maker = None


def get_database_url() -> str:
    """
    获取数据库连接字符串
    
    优先从环境变量 DATABASE_URL 读取，否则使用默认值
    """
    database_url = os.getenv(
        "DATABASE_URL", 
        "postgresql+asyncpg://legal_ai:legal_ai_dev@localhost:5433/legal_ai_db"
    )
    # 确保使用 asyncpg 驱动
    if "postgresql://" in database_url and "+asyncpg" not in database_url:
        database_url = database_url.replace("postgresql://", "postgresql+asyncpg://")
    return database_url


def init_db_engine():
    """初始化 SQLAlchemy 引擎和会话工厂"""
    global _engine, _async_session_maker
    
    if _engine is not None:
        return _engine
    
    database_url = get_database_url()
    
    _engine = create_async_engine(
        database_url,
        echo=False,  # 设置为 True 可以看到 SQL 日志
        pool_pre_ping=True,
        poolclass=NullPool,  # 使用 NullPool 避免连接池问题
    )
    
    _async_session_maker = async_sessionmaker(
        _engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    
    logger.info(f"✓ SQLAlchemy ORM 引擎已创建")
    return _engine


async def close_db_engine():
    """关闭 SQLAlchemy 引擎"""
    global _engine, _async_session_maker
    if _engine:
        await _engine.dispose()
        _engine = None
        _async_session_maker = None
        logger.info("SQLAlchemy ORM 引擎已关闭")


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """
    获取数据库会话（依赖注入）
    
    Usage:
        from fastapi import Depends
        from app.core.database_orm import get_db_session
        
        @app.get("/users")
        async def get_users(db: AsyncSession = Depends(get_db_session)):
            result = await db.execute(select(User))
            users = result.scalars().all()
            return users
    """
    if _async_session_maker is None:
        init_db_engine()
    
    async with _async_session_maker() as session:
        try:
            yield session
        finally:
            await session.close()


def get_engine():
    """获取 SQLAlchemy 引擎（用于 LangGraph checkpointer）"""
    if _engine is None:
        init_db_engine()
    return _engine
