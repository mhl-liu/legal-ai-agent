
"""
API Key 管理

负责 API Key 的创建、验证、吊销和使用统计。
API Key 用于 A2A/MCP 外部系统调用。

存储方式：
- Key 明文仅在创建时返回一次
- 数据库中存储 SHA256 哈希
- 前缀用于展示和日志

使用示例：
    # 外部系统调用时在 Header 中携带
    curl -H "X-API-Key: lak_xxxxx" http://localhost:8000/a2a
"""
import hashlib
import uuid
from typing import Optional, List
from datetime import datetime, timedelta

from app.auth.models import APIKeyInDB, APIKeyScope, CreateAPIKeyRequest, APIKeyResponse
from app.auth.password import generate_api_key
from app.core.logger import get_logger

logger = get_logger("auth.api_key")


# ============================================================
# API Key 存储（内存版，生产环境替换为 PostgreSQL）
# ============================================================

# 内存存储（开发用）
_api_keys_store: dict[str, APIKeyInDB] = {}


class APIKeyManager:
    """
    API Key 管理器

    职责：
    1. 创建 Key（生成随机 Key + 哈希存储）
    2. 验证 Key（哈希比对 + 过期检查 + 权限检查）
    3. 吊销 Key
    4. 使用统计
    """

    async def create_key(
        self,
        owner_id: str,
        request: CreateAPIKeyRequest,
    ) -> tuple[APIKeyResponse, str]:
        """
        创建 API Key

        Args:
            owner_id: 所属用户 ID
            request: 创建请求

        Returns:
            (response, full_key)
            full_key 仅此一次返回，之后无法再获取
        """
        # 生成 Key
        full_key, key_hash, key_prefix = generate_api_key()

        # 计算过期时间
        expires_at = None
        if request.expires_in_days:
            expires_at = datetime.now() + timedelta(days=request.expires_in_days)

        # 创建记录
        key_id = str(uuid.uuid4())
        key_record = APIKeyInDB(
            id=key_id,
            name=request.name,
            key_hash=key_hash,
            key_prefix=key_prefix,
            owner_id=owner_id,
            scopes=request.scopes,
            is_active=True,
            expires_at=expires_at,
            rate_limit=request.rate_limit,
        )

        # 存储
        _api_keys_store[key_id] = key_record

        logger.info(f"API Key 已创建: {key_prefix} (owner={owner_id}, scopes={request.scopes})")

        # 构建响应
        response = APIKeyResponse(
            id=key_id,
            name=request.name,
            key=full_key,  # 仅创建时返回
            key_prefix=key_prefix,
            scopes=request.scopes,
            is_active=True,
            expires_at=expires_at,
            created_at=key_record.created_at,
            last_used_at=None,
            usage_count=0,
            rate_limit=request.rate_limit,
        )

        return response, full_key

    async def verify_key(
        self,
        raw_key: str,
        required_scope: Optional[APIKeyScope] = None,
    ) -> Optional[APIKeyInDB]:
        """
        验证 API Key

        检查：
        1. Key 是否存在（哈希比对）
        2. Key 是否激活
        3. Key 是否过期
        4. Key 是否有所需权限

        Args:
            raw_key: 原始 Key 字符串
            required_scope: 需要的权限范围

        Returns:
            验证通过返回 APIKeyInDB，否则返回 None
        """
        # 计算哈希
        key_hash = hashlib.sha256(raw_key.encode()).hexdigest()

        # 查找匹配的 Key
        key_record = None
        for record in _api_keys_store.values():
            if record.key_hash == key_hash:
                key_record = record
                break

        if not key_record:
            logger.warning(f"API Key 验证失败: Key 不存在")
            return None

        # 检查是否激活
        if not key_record.is_active:
            logger.warning(f"API Key 验证失败: Key 已停用 ({key_record.key_prefix})")
            return None

        # 检查是否过期
        if key_record.expires_at and datetime.now() > key_record.expires_at:
            logger.warning(f"API Key 验证失败: Key 已过期 ({key_record.key_prefix})")
            return None

        # 检查权限
        if required_scope and required_scope != APIKeyScope.READ_ONLY:
            if APIKeyScope.FULL not in key_record.scopes and required_scope not in key_record.scopes:
                logger.warning(
                    f"API Key 权限不足: {key_record.key_prefix} "
                    f"需要 {required_scope}，拥有 {key_record.scopes}"
                )
                return None

        # 更新使用统计
        key_record.last_used_at = datetime.now()
        key_record.usage_count += 1

        return key_record

    async def revoke_key(self, key_id: str, owner_id: str) -> bool:
        """
        吊销 API Key

        Args:
            key_id: Key ID
            owner_id: 所属用户 ID（权限校验）

        Returns:
            是否成功
        """
        key_record = _api_keys_store.get(key_id)
        if not key_record:
            return False

        if key_record.owner_id != owner_id:
            logger.warning(f"API Key 吊销失败: 权限不足 (key={key_id}, caller={owner_id})")
            return False

        key_record.is_active = False
        logger.info(f"API Key 已吊销: {key_record.key_prefix}")
        return True

    async def list_keys(self, owner_id: str) -> List[APIKeyResponse]:
        """列出用户的所有 API Key"""
        keys = []
        for record in _api_keys_store.values():
            if record.owner_id == owner_id:
                keys.append(APIKeyResponse(
                    id=record.id,
                    name=record.name,
                    key=None,  # 不返回完整 Key
                    key_prefix=record.key_prefix,
                    scopes=record.scopes,
                    is_active=record.is_active,
                    expires_at=record.expires_at,
                    created_at=record.created_at,
                    last_used_at=record.last_used_at,
                    usage_count=record.usage_count,
                    rate_limit=record.rate_limit,
                ))
        return keys

    async def get_key_stats(self, key_id: str) -> Optional[dict]:
        """获取 Key 使用统计"""
        record = _api_keys_store.get(key_id)
        if not record:
            return None

        return {
            "id": record.id,
            "name": record.name,
            "key_prefix": record.key_prefix,
            "usage_count": record.usage_count,
            "last_used_at": record.last_used_at.isoformat() if record.last_used_at else None,
            "is_active": record.is_active,
            "expires_at": record.expires_at.isoformat() if record.expires_at else None,
        }


# 全局实例
api_key_manager = APIKeyManager()
