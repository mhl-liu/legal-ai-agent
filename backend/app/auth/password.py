
"""
密码哈希工具

使用 bcrypt 进行密码哈希和验证
"""
import hashlib
import secrets
from typing import Tuple


def hash_password(password: str) -> str:
    """
    哈希密码

    使用 PBKDF2-SHA256（不依赖 bcrypt 库，减少依赖）
    """
    salt = secrets.token_hex(16)
    key = hashlib.pbkdf2_hmac(
        'sha256',
        password.encode('utf-8'),
        salt.encode('utf-8'),
        iterations=100000,
    )
    return f"{salt}:{key.hex()}"


def verify_password(password: str, hashed: str) -> bool:
    """验证密码"""
    try:
        salt, key_hex = hashed.split(":")
        key = hashlib.pbkdf2_hmac(
            'sha256',
            password.encode('utf-8'),
            salt.encode('utf-8'),
            iterations=100000,
        )
        return key.hex() == key_hex
    except (ValueError, AttributeError):
        return False


def generate_api_key() -> Tuple[str, str, str]:
    """
    生成 API Key

    Returns:
        (full_key, key_hash, key_prefix)
        - full_key: 完整 Key（仅创建时返回给用户）
        - key_hash: 哈希值（存数据库）
        - key_prefix: 前缀（用于展示）
    """
    # 格式: lak_<32字符随机串>（lak = Legal AI Key）
    random_part = secrets.token_urlsafe(32)
    full_key = f"lak_{random_part}"

    # 哈希存储
    key_hash = hashlib.sha256(full_key.encode()).hexdigest()

    # 前缀用于展示
    key_prefix = f"lak_{random_part[:8]}..."

    return full_key, key_hash, key_prefix
