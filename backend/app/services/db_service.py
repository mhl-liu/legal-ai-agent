"""
PostgreSQL 异步连接管理
"""
from typing import Optional
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy import text
from app.core.config import settings


class DatabaseService:
    def __init__(self):
        self.engine = None
        self.session_factory = None

    async def connect(self):
        self.engine = create_async_engine(
            settings.database_url,
            pool_size=20, max_overflow=10,
            pool_pre_ping=True, echo=settings.app_debug,
        )
        self.session_factory = async_sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False,
        )
        async with self.engine.begin() as conn:
            await conn.execute(text("SELECT 1"))
        print("  ✅ PostgreSQL connected")

    async def disconnect(self):
        if self.engine:
            await self.engine.dispose()

    def get_session(self) -> AsyncSession:
        return self.session_factory()


db_service = DatabaseService()