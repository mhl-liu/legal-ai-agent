"""
短期记忆 - Redis 存储

职责：
1. 存储当前会话的对话消息
2. 存储当前会话的中间状态（案情、法条、文书等）
3. 自动过期（TTL 2小时）
4. 支持消息窗口滑动（超过 N 条时裁剪旧消息）

Redis Key 设计：
    session:{session_id}:messages    → List[MemoryMessage] (JSON)
    session:{session_id}:state       → SessionMemory (JSON)
    session:{session_id}:lock        → 分布式锁（防并发写入）
"""
import json
import os
from typing import Optional, List
from datetime import datetime

import redis.asyncio as aioredis

from app.memory.models import MemoryMessage, SessionMemory, MessageRole
from app.core.logger import get_logger

logger = get_logger("memory.short_term")

# ============================================================
# 配置
# ============================================================

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/1")
SESSION_TTL = int(os.getenv("SESSION_MEMORY_TTL", "7200"))  # 2小时
MAX_MESSAGES = int(os.getenv("MAX_SESSION_MESSAGES", "50"))  # 最多保留50条
MESSAGE_WINDOW = int(os.getenv("MESSAGE_WINDOW", "20"))  # 传给 LLM 的窗口大小


class ShortTermMemory:
    """
    短期记忆

    基于 Redis 的会话级记忆，自动过期。
    """

    def __init__(self):
        self._redis: Optional[aioredis.Redis] = None

    async def initialize(self):
        """初始化 Redis 连接"""
        try:
            self._redis = aioredis.from_url(
                REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
            )
            await self._redis.ping()
            logger.info(f"✓ 短期记忆 Redis 连接成功")
        except Exception as e:
            logger.warning(f"⚠ Redis 连接失败，使用内存回退: {e}")
            self._redis = None
            self._fallback_store: dict = {}

    async def close(self):
        """关闭连接"""
        if self._redis:
            await self._redis.close()

    # ============================================================
    # 消息操作
    # ============================================================

    async def add_message(
        self,
        session_id: str,
        user_id: str,
        role: MessageRole,
        content: str,
        metadata: dict = None,
    ) -> MemoryMessage:
        """
        添加一条消息到会话

        自动处理：
        - 超过 MAX_MESSAGES 时裁剪旧消息
        - 刷新 TTL
        """
        message = MemoryMessage(
            role=role,
            content=content,
            timestamp=datetime.now(),
            metadata=metadata or {},
        )

        key = f"session:{session_id}:messages"

        if self._redis:
            # Redis 存储
            await self._redis.rpush(key, message.model_dump_json())

            # 裁剪（保留最新 MAX_MESSAGES 条）
            length = await self._redis.llen(key)
            if length > MAX_MESSAGES:
                await self._redis.ltrim(key, length - MAX_MESSAGES, -1)

            # 刷新 TTL
            await self._redis.expire(key, SESSION_TTL)
        else:
            # 内存回退
            if key not in self._fallback_store:
                self._fallback_store[key] = []
            self._fallback_store[key].append(message.model_dump_json())
            if len(self._fallback_store[key]) > MAX_MESSAGES:
                self._fallback_store[key] = self._fallback_store[key][-MAX_MESSAGES:]

        return message

    async def get_messages(
        self,
        session_id: str,
        limit: int = None,
    ) -> List[MemoryMessage]:
        """
        获取会话消息

        Args:
            session_id: 会话 ID
            limit: 返回最近 N 条（默认 MESSAGE_WINDOW）
        """
        limit = limit or MESSAGE_WINDOW
        key = f"session:{session_id}:messages"

        if self._redis:
            # 获取最近 limit 条
            raw_messages = await self._redis.lrange(key, -limit, -1)
        else:
            raw_messages = self._fallback_store.get(key, [])[-limit:]

        messages = []
        for raw in raw_messages:
            try:
                msg = MemoryMessage.model_validate_json(raw)
                messages.append(msg)
            except Exception as e:
                logger.warning(f"解析消息失败: {e}")

        return messages

    async def get_message_count(self, session_id: str) -> int:
        """获取消息总数"""
        key = f"session:{session_id}:messages"
        if self._redis:
            return await self._redis.llen(key)
        return len(self._fallback_store.get(key, []))

    # ============================================================
    # 会话状态操作
    # ============================================================

    async def save_state(self, session_id: str, state: SessionMemory):
        """保存会话状态"""
        key = f"session:{session_id}:state"

        state.updated_at = datetime.now()
        state.message_count = await self.get_message_count(session_id)

        if self._redis:
            await self._redis.set(key, state.model_dump_json(), ex=SESSION_TTL)
        else:
            self._fallback_store[key] = state.model_dump_json()

    async def get_state(self, session_id: str) -> Optional[SessionMemory]:
        """获取会话状态"""
        key = f"session:{session_id}:state"

        if self._redis:
            raw = await self._redis.get(key)
        else:
            raw = self._fallback_store.get(key)

        if raw:
            try:
                return SessionMemory.model_validate_json(raw)
            except Exception as e:
                logger.warning(f"解析会话状态失败: {e}")

        return None

    async def update_state_field(self, session_id: str, field: str, value: any):
        """更新会话状态的单个字段"""
        state = await self.get_state(session_id)
        if not state:
            state = SessionMemory(session_id=session_id, user_id="")

        setattr(state, field, value)
        await self.save_state(session_id, state)

    # ============================================================
    # 会话管理
    # ============================================================

    async def session_exists(self, session_id: str) -> bool:
        """检查会话是否存在"""
        key = f"session:{session_id}:messages"
        if self._redis:
            return await self._redis.exists(key) > 0
        return key in self._fallback_store

    async def delete_session(self, session_id: str):
        """删除会话（归档后清理）"""
        keys = [
            f"session:{session_id}:messages",
            f"session:{session_id}:state",
        ]

        if self._redis:
            await self._redis.delete(*keys)
        else:
            for key in keys:
                self._fallback_store.pop(key, None)

        logger.info(f"会话已清理: {session_id}")

    async def extend_ttl(self, session_id: str, extra_seconds: int = 3600):
        """延长会话 TTL（用户活跃时）"""
        if self._redis:
            keys = [
                f"session:{session_id}:messages",
                f"session:{session_id}:state",
            ]
            for key in keys:
                await self._redis.expire(key, SESSION_TTL + extra_seconds)

    async def get_all_session_data(self, session_id: str) -> dict:
        """
        获取会话的全部数据（归档用）

        Returns:
            {"messages": [...], "state": {...}}
        """
        messages = await self.get_messages(session_id, limit=MAX_MESSAGES)
        state = await self.get_state(session_id)

        return {
            "messages": [m.model_dump() for m in messages],
            "state": state.model_dump() if state else None,
        }