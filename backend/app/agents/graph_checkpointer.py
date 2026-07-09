"""
LangGraph PostgreSQL Checkpointer

使用 langgraph-checkpoint-postgres 实现持久化状态
"""
import os
from typing import Optional
from langgraph.checkpoint.postgres import PostgresSaver

from app.core.logging import get_logger

logger = get_logger("agents.checkpointer")

_checkpointer: Optional[PostgresSaver] = None


async def get_checkpointer() -> PostgresSaver:
    """
    获取 PostgreSQL Checkpointer 实例（单例）
    
    使用 langgraph-checkpoint-postgres 库，自动创建 checkpoints 表
    """
    global _checkpointer
    
    if _checkpointer is None:
        # 获取数据库连接字符串（需要同步连接，不是 asyncpg）
        database_url = os.getenv("DATABASE_URL", "postgresql://legal_ai:legal_ai_dev@postgres:5432/legal_ai_db")
        
        # 如果是 asyncpg URL，转换为 psycopg2 格式
        if "+asyncpg" in database_url:
            database_url = database_url.replace("+asyncpg", "")
        
        try:
            # 创建 checkpointer（同步方式）
            from psycopg_pool import ConnectionPool
            
            # PostgresSaver 使用 psycopg3，需要创建连接池
            pool = ConnectionPool(database_url, min_size=1, max_size=10)
            
            _checkpointer = PostgresSaver(pool)
            
            # 创建 checkpoints 表（如果不存在）
            _checkpointer.setup()
            
            logger.info("✓ PostgreSQL Checkpointer initialized")
            
        except Exception as e:
            logger.error(f"Failed to initialize PostgreSQL Checkpointer: {e}")
            # Fallback to MemorySaver for development
            from langgraph.checkpoint.memory import MemorySaver
            logger.warning("Falling back to MemorySaver (data will not persist)")
            _checkpointer = MemorySaver()
    
    return _checkpointer


async def close_checkpointer():
    """关闭 checkpointer 连接"""
    global _checkpointer
    if _checkpointer:
        # PostgresSaver 的连接池会自动清理
        _checkpointer = None
        logger.info("PostgreSQL Checkpointer closed")
