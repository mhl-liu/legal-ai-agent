"""
Redis 服务封装 - 精确缓存 + 语义缓存 + Token 统计
"""
import json
from typing import Optional, Any
import redis.asyncio as aioredis
from app.core.config import settings


class RedisService:
    def __init__(self):
        self.client: Optional[aioredis.Redis] = None

    async def connect(self):
        self.client = aioredis.from_url(
            settings.redis_url, encoding="utf-8", decode_responses=True,
        )
        await self.client.ping()
        print("  ✅ Redis connected")

    async def disconnect(self):
        if self.client:
            await self.client.close()

    async def get_cache(self, key: str) -> Optional[str]:
        return await self.client.get(f"cache:{key}")

    async def set_cache(self, key: str, value: Any, ttl: int = 604800):
        data = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
        await self.client.set(f"cache:{key}", data, ex=ttl)

    async def get_session(self, session_id: str) -> Optional[dict]:
        data = await self.client.get(f"session:{session_id}")
        return json.loads(data) if data else None

    async def set_session(self, session_id: str, state: dict, ttl: int = 86400):
        await self.client.set(
            f"session:{session_id}",
            json.dumps(state, ensure_ascii=False), ex=ttl,
        )

    async def incr_token_count(self, agent_name: str, tokens: int):
        await self.client.incrby(f"tokens:{agent_name}", tokens)

    async def get_token_stats(self) -> dict:
        keys = await self.client.keys("tokens:*")
        stats = {}
        for key in keys:
            agent = key.replace("tokens:", "")
            count = await self.client.get(key)
            stats[agent] = int(count) if count else 0
        return stats


redis_service = RedisService()