"""
用户存储

内存版实现（开发用），生产环境替换为 PostgreSQL。
提供用户的 CRUD 操作。
"""
import uuid
from typing import Optional
from datetime import datetime

from app.auth.models import UserInDB, UserRole, RegisterRequest
from app.auth.password import hash_password, verify_password
from app.core.logger import get_logger

logger = get_logger("auth.user_store")

# 内存存储
_users_store: dict[str, UserInDB] = {}
_username_index: dict[str, str] = {}  # username -> user_id


# ============================================================
# 初始化默认管理员
# ============================================================

def init_default_admin():
    """创建默认管理员账户"""
    admin_id = "admin-001"
    if admin_id not in _users_store:
        admin = UserInDB(
            id=admin_id,
            username="admin",
            email="admin@legal-ai.local",
            hashed_password=hash_password("admin123456"),
            role=UserRole.ADMIN,
            is_active=True,
        )
        _users_store[admin_id] = admin
        _username_index["admin"] = admin_id
        logger.info("✓ 默认管理员已创建 (admin / admin123456)")


# 启动时创建
init_default_admin()


# ============================================================
# CRUD 操作
# ============================================================

async def create_user(request: RegisterRequest, role: UserRole = UserRole.USER) -> UserInDB:
    """创建用户"""
    # 检查用户名是否已存在
    if request.username in _username_index:
        raise ValueError(f"用户名已存在: {request.username}")

    user_id = str(uuid.uuid4())
    user = UserInDB(
        id=user_id,
        username=request.username,
        email=request.email,
        hashed_password=hash_password(request.password),
        role=role,
        is_active=True,
    )

    _users_store[user_id] = user
    _username_index[request.username] = user_id

    logger.info(f"用户已创建: {request.username} (role={role})")
    return user


async def get_user_by_id(user_id: str) -> Optional[UserInDB]:
    """通过 ID 获取用户"""
    return _users_store.get(user_id)


async def get_user_by_username(username: str) -> Optional[UserInDB]:
    """通过用户名获取用户"""
    user_id = _username_index.get(username)
    if user_id:
        return _users_store.get(user_id)
    return None


async def authenticate_user(username: str, password: str) -> Optional[UserInDB]:
    """
    验证用户登录

    Returns:
        验证通过返回用户，否则返回 None
    """
    user = await get_user_by_username(username)
    if not user:
        return None

    if not user.is_active:
        return None

    if not verify_password(password, user.hashed_password):
        return None

    # 更新最后登录时间
    user.last_login = datetime.now()
    return user


async def update_password(user_id: str, new_password: str) -> bool:
    """更新密码"""
    user = _users_store.get(user_id)
    if not user:
        return False

    user.hashed_password = hash_password(new_password)
    user.updated_at = datetime.now()
    return True


async def list_users() -> list[UserInDB]:
    """列出所有用户"""
    return list(_users_store.values())


async def deactivate_user(user_id: str) -> bool:
    """停用用户"""
    user = _users_store.get(user_id)
    if not user:
        return False

    user.is_active = False
    user.updated_at = datetime.now()
    logger.info(f"用户已停用: {user.username}")
    return True