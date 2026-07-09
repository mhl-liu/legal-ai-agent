
"""
JWT Token 处理

- Access Token: 短期（30分钟），用于 API 调用
- Refresh Token: 长期（7天），用于刷新 Access Token

使用 PyJWT 库（轻量级）
"""
import os
import jwt
import uuid
from typing import Optional, Dict, Any
from datetime import datetime, timedelta

from app.core.logger import get_logger

logger = get_logger("auth.jwt")

# ============================================================
# 配置
# ============================================================

JWT_SECRET = os.getenv("JWT_SECRET", "your-super-secret-key-change-in-production")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7"))


# ============================================================
# Token 生成
# ============================================================

def create_access_token(
    user_id: str,
    username: str,
    role: str,
    extra_claims: Dict[str, Any] = None,
) -> str:
    """
    创建 Access Token

    Payload:
        sub: user_id
        username: 用户名
        role: 角色
        type: "access"
        exp: 过期时间
        iat: 签发时间
        jti: Token ID（用于黑名单）
    """
    now = datetime.utcnow()
    expire = now + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)

    payload = {
        "sub": user_id,
        "username": username,
        "role": role,
        "type": "access",
        "exp": expire,
        "iat": now,
        "jti": str(uuid.uuid4()),
    }

    if extra_claims:
        payload.update(extra_claims)

    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
    return token


def create_refresh_token(user_id: str) -> str:
    """
    创建 Refresh Token

    Payload 更简洁，仅包含必要信息
    """
    now = datetime.utcnow()
    expire = now + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)

    payload = {
        "sub": user_id,
        "type": "refresh",
        "exp": expire,
        "iat": now,
        "jti": str(uuid.uuid4()),
    }

    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
    return token


# ============================================================
# Token 验证
# ============================================================

def decode_token(token: str) -> Optional[Dict[str, Any]]:
    """
    解码并验证 Token

    Returns:
        解码后的 payload，验证失败返回 None
    """
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return payload
    except jwt.ExpiredSignatureError:
        logger.warning("Token 已过期")
        return None
    except jwt.InvalidTokenError as e:
        logger.warning(f"Token 无效: {e}")
        return None


def verify_access_token(token: str) -> Optional[Dict[str, Any]]:
    """验证 Access Token"""
    payload = decode_token(token)
    if payload and payload.get("type") == "access":
        return payload
    return None


def verify_refresh_token(token: str) -> Optional[Dict[str, Any]]:
    """验证 Refresh Token"""
    payload = decode_token(token)
    if payload and payload.get("type") == "refresh":
        return payload
    return None


# ============================================================
# Token 工具
# ============================================================

def get_token_expiry() -> Dict[str, int]:
    """获取 Token 过期时间配置"""
    return {
        "access_token_expire_seconds": ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        "refresh_token_expire_seconds": REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    }
