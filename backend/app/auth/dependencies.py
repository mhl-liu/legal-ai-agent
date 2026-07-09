"""
FastAPI 鉴权依赖注入

提供多种鉴权方式，通过 Depends() 注入到路由中：

1. require_user: 要求 JWT Token（前端用户）
2. require_api_key: 要求 API Key（外部系统）
3. require_auth: 两者任一即可
4. require_admin: 要求管理员角色
5. get_current_user_optional: 可选认证（未登录也能访问）

使用示例：
    from app.auth.dependencies import require_user, require_api_key, require_auth

    # 仅登录用户
    @app.get("/me")
    async def get_me(user = Depends(require_user)):
        return user

    # 仅 API Key
    @app.post("/a2a")
    async def a2a(caller = Depends(require_api_key)):
        return caller

    # 两者任一
    @app.get("/statutes")
    async def search(auth = Depends(require_auth)):
        return auth
"""
from typing import Optional
from fastapi import Depends, HTTPException, Header, Request, WebSocket
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from app.auth.jwt_handler import verify_access_token
from app.auth.api_key import api_key_manager
from app.auth.models import UserRole, APIKeyScope, UserInDB, APIKeyInDB
from app.auth.user_store import get_user_by_id
from app.core.logger import get_logger

logger = get_logger("auth.dependencies")

# HTTP Bearer scheme（Swagger UI 自动显示锁图标）
bearer_scheme = HTTPBearer(auto_error=False)


# ============================================================
# 认证上下文
# ============================================================

class AuthContext:
    """
    认证上下文

    统一封装 JWT 用户和 API Key 调用者的信息
    """

    def __init__(
        self,
        user_id: str,
        username: str,
        role: UserRole,
        auth_type: str,  # "jwt" | "api_key"
        scopes: list = None,
        api_key_name: str = None,
    ):
        self.user_id = user_id
        self.username = username
        self.role = role
        self.auth_type = auth_type
        self.scopes = scopes or []
        self.api_key_name = api_key_name

    def has_scope(self, scope: APIKeyScope) -> bool:
        """检查是否有指定权限"""
        if self.auth_type == "jwt":
            return True  # JWT 用户默认有全部权限
        return APIKeyScope.FULL in self.scopes or scope in self.scopes

    @property
    def is_admin(self) -> bool:
        return self.role == UserRole.ADMIN


# ============================================================
# JWT 认证
# ============================================================

async def _extract_jwt_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> Optional[AuthContext]:
    """从 Bearer Token 中提取用户"""
    if not credentials:
        return None

    token = credentials.credentials
    payload = verify_access_token(token)

    if not payload:
        return None

    return AuthContext(
        user_id=payload["sub"],
        username=payload.get("username", ""),
        role=UserRole(payload.get("role", "user")),
        auth_type="jwt",
    )


# ============================================================
# API Key 认证
# ============================================================

async def _extract_api_key(
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
) -> Optional[AuthContext]:
    """从 X-API-Key Header 中提取调用者"""
    if not x_api_key:
        return None

    key_record = await api_key_manager.verify_key(x_api_key)
    if not key_record:
        return None

    # 获取 Key 所属用户信息
    owner = await get_user_by_id(key_record.owner_id)
    username = owner.username if owner else "api_caller"

    return AuthContext(
        user_id=key_record.owner_id,
        username=username,
        role=UserRole.API_CALLER,
        auth_type="api_key",
        scopes=key_record.scopes,
        api_key_name=key_record.name,
    )


# ============================================================
# 公开依赖（在路由中使用）
# ============================================================

async def require_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> AuthContext:
    """
    要求 JWT 认证（前端用户）

    用法：
        @app.get("/me")
        async def get_me(user: AuthContext = Depends(require_user)):
            return {"user_id": user.user_id}
    """
    auth = await _extract_jwt_user(credentials)
    if not auth:
        raise HTTPException(
            status_code=401,
            detail="未登录或 Token 已过期",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return auth


async def require_api_key(
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
) -> AuthContext:
    """
    要求 API Key 认证（外部系统）

    用法：
        @app.post("/a2a")
        async def a2a(caller: AuthContext = Depends(require_api_key)):
            return {"caller": caller.api_key_name}
    """
    auth = await _extract_api_key(x_api_key)
    if not auth:
        raise HTTPException(
            status_code=401,
            detail="API Key 无效或已过期",
        )
    return auth


async def require_auth(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
) -> AuthContext:
    """
    要求认证（JWT 或 API Key 任一）

    优先级：JWT > API Key

    用法：
        @app.get("/statutes")
        async def search(auth: AuthContext = Depends(require_auth)):
            return {"auth_type": auth.auth_type}
    """
    # 优先尝试 JWT
    jwt_auth = await _extract_jwt_user(credentials)
    if jwt_auth:
        return jwt_auth

    # 再尝试 API Key
    api_auth = await _extract_api_key(x_api_key)
    if api_auth:
        return api_auth

    raise HTTPException(
        status_code=401,
        detail="请提供有效的 Token 或 API Key",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def require_admin(
    auth: AuthContext = Depends(require_user),
) -> AuthContext:
    """
    要求管理员权限

    用法：
        @app.delete("/users/{user_id}")
        async def delete_user(admin: AuthContext = Depends(require_admin)):
            ...
    """
    if not auth.is_admin:
        raise HTTPException(
            status_code=403,
            detail="需要管理员权限",
        )
    return auth


async def get_current_user_optional(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
) -> Optional[AuthContext]:
    """
    可选认证（未登录也能访问，但登录后有更多功能）

    用法：
        @app.get("/public")
        async def public(auth: Optional[AuthContext] = Depends(get_current_user_optional)):
            if auth:
                return {"message": f"Hello {auth.username}"}
            return {"message": "Hello guest"}
    """
    jwt_auth = await _extract_jwt_user(credentials)
    if jwt_auth:
        return jwt_auth

    api_auth = await _extract_api_key(x_api_key)
    if api_auth:
        return api_auth

    return None


# ============================================================
# WebSocket 认证
# ============================================================

async def authenticate_websocket(websocket: WebSocket) -> Optional[AuthContext]:
    """
    WebSocket 连接认证

    支持两种方式：
    1. Query 参数: ws://host/ws/chat/session?token=xxx
    2. 子协议: Sec-WebSocket-Protocol: bearer, <token>

    用法：
        @app.websocket("/ws/chat/{session_id}")
        async def ws_chat(websocket: WebSocket, session_id: str):
            auth = await authenticate_websocket(websocket)
            if not auth:
                await websocket.close(code=4001, reason="Unauthorized")
                return
            await websocket.accept()
    """
    # 方式 1: Query 参数
    token = websocket.query_params.get("token")
    if token:
        payload = verify_access_token(token)
        if payload:
            return AuthContext(
                user_id=payload["sub"],
                username=payload.get("username", ""),
                role=UserRole(payload.get("role", "user")),
                auth_type="jwt",
            )

    # 方式 2: API Key in query
    api_key = websocket.query_params.get("api_key")
    if api_key:
        key_record = await api_key_manager.verify_key(api_key)
        if key_record:
            return AuthContext(
                user_id=key_record.owner_id,
                username="api_caller",
                role=UserRole.API_CALLER,
                auth_type="api_key",
                scopes=key_record.scopes,
            )

    # 开发模式：允许无认证（通过环境变量控制）
    import os
    if os.getenv("AUTH_DISABLED", "false").lower() == "true":
        return AuthContext(
            user_id="dev_user",
            username="developer",
            role=UserRole.ADMIN,
            auth_type="jwt",
        )

    return None