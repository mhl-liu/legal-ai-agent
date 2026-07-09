
"""
认证 API 路由

端点：
    POST /auth/register          → 用户注册
    POST /auth/login             → 用户登录（返回 JWT）
    POST /auth/refresh           → 刷新 Token
    GET  /auth/me                → 获取当前用户信息
    PUT  /auth/password          → 修改密码

    POST /auth/api-keys          → 创建 API Key
    GET  /auth/api-keys          → 列出我的 API Key
    DELETE /auth/api-keys/{id}   → 吊销 API Key
    GET  /auth/api-keys/{id}/stats → API Key 使用统计

    GET  /auth/users             → [管理员] 列出所有用户
    PUT  /auth/users/{id}/deactivate → [管理员] 停用用户
"""
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from datetime import datetime

from app.auth.models import (
    RegisterRequest, LoginRequest, ChangePasswordRequest,
    CreateAPIKeyRequest, TokenResponse, UserResponse,
    APIKeyResponse, APIKeyListResponse,
)
from app.auth.jwt_handler import (
    create_access_token, create_refresh_token,
    verify_refresh_token, get_token_expiry,
)
from app.auth.api_key import api_key_manager
from app.auth.user_store import (
    create_user, authenticate_user, get_user_by_id,
    update_password, list_users, deactivate_user,
)
from app.auth.dependencies import (
    require_user, require_admin, AuthContext,
)
from app.auth.password import verify_password
from app.core.logger import get_logger

logger = get_logger("auth.router")

auth_router = APIRouter(prefix="/auth", tags=["Authentication"])


# ============================================================
# 用户注册/登录
# ============================================================

@auth_router.post("/register", response_model=UserResponse)
async def register(request: RegisterRequest):
    """
    用户注册

    - username: 3-50 字符
    - password: 8-128 字符
    - email: 可选
    """
    try:
        user = await create_user(request)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))

    return UserResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
        last_login=user.last_login,
    )


@auth_router.post("/login", response_model=TokenResponse)
async def login(request: LoginRequest):
    """
    用户登录

    成功返回 access_token + refresh_token
    """
    user = await authenticate_user(request.username, request.password)
    if not user:
        raise HTTPException(
            status_code=401,
            detail="用户名或密码错误",
        )

    # 生成 Token
    access_token = create_access_token(
        user_id=user.id,
        username=user.username,
        role=user.role.value,
    )
    refresh_token = create_refresh_token(user_id=user.id)
    expiry = get_token_expiry()

    logger.info(f"用户登录: {user.username}")

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=expiry["access_token_expire_seconds"],
        user=UserResponse(
            id=user.id,
            username=user.username,
            email=user.email,
            role=user.role,
            is_active=user.is_active,
            created_at=user.created_at,
            last_login=user.last_login,
        ),
    )


@auth_router.post("/refresh", response_model=dict)
async def refresh_token(request: Request):
    """
    刷新 Token

    Body: {"refresh_token": "xxx"}
    返回新的 access_token
    """
    body = await request.json()
    token = body.get("refresh_token", "")

    payload = verify_refresh_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Refresh Token 无效或已过期")

    user_id = payload["sub"]
    user = await get_user_by_id(user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="用户不存在或已停用")

    # 生成新的 Access Token
    new_access_token = create_access_token(
        user_id=user.id,
        username=user.username,
        role=user.role.value,
    )
    expiry = get_token_expiry()

    return {
        "access_token": new_access_token,
        "token_type": "bearer",
        "expires_in": expiry["access_token_expire_seconds"],
    }


# ============================================================
# 用户信息
# ============================================================

@auth_router.get("/me", response_model=UserResponse)
async def get_me(auth: AuthContext = Depends(require_user)):
    """获取当前登录用户信息"""
    user = await get_user_by_id(auth.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")

    return UserResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
        last_login=user.last_login,
    )


@auth_router.put("/password")
async def change_password(
    request: ChangePasswordRequest,
    auth: AuthContext = Depends(require_user),
):
    """修改密码"""
    user = await get_user_by_id(auth.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")

    # 验证旧密码
    if not verify_password(request.old_password, user.hashed_password):
        raise HTTPException(status_code=400, detail="旧密码错误")

    # 更新密码
    await update_password(auth.user_id, request.new_password)

    logger.info(f"用户修改密码: {auth.username}")
    return {"message": "密码修改成功"}


# ============================================================
# API Key 管理
# ============================================================

@auth_router.post("/api-keys", response_model=APIKeyResponse)
async def create_api_key(
    request: CreateAPIKeyRequest,
    auth: AuthContext = Depends(require_user),
):
    """
    创建 API Key

    ⚠️ 完整 Key 仅在此响应中返回一次，请妥善保存！

    参数：
    - name: Key 名称（如 "生产环境-CRM系统"）
    - scopes: 权限范围
    - expires_in_days: 过期天数（null = 永不过期）
    - rate_limit: 每分钟请求上限
    """
    response, full_key = await api_key_manager.create_key(auth.user_id, request)

    logger.info(f"API Key 已创建: {response.key_prefix} (user={auth.username})")
    return response


@auth_router.get("/api-keys", response_model=APIKeyListResponse)
async def list_api_keys(auth: AuthContext = Depends(require_user)):
    """列出我的所有 API Key"""
    keys = await api_key_manager.list_keys(auth.user_id)
    return APIKeyListResponse(total=len(keys), keys=keys)


@auth_router.delete("/api-keys/{key_id}")
async def revoke_api_key(
    key_id: str,
    auth: AuthContext = Depends(require_user),
):
    """吊销 API Key"""
    success = await api_key_manager.revoke_key(key_id, auth.user_id)
    if not success:
        raise HTTPException(status_code=404, detail="API Key 不存在或无权操作")

    return {"message": "API Key 已吊销"}


@auth_router.get("/api-keys/{key_id}/stats")
async def get_api_key_stats(
    key_id: str,
    auth: AuthContext = Depends(require_user),
):
    """获取 API Key 使用统计"""
    stats = await api_key_manager.get_key_stats(key_id)
    if not stats:
        raise HTTPException(status_code=404, detail="API Key 不存在")

    return stats


# ============================================================
# 管理员接口
# ============================================================

@auth_router.get("/users", response_model=list)
async def admin_list_users(admin: AuthContext = Depends(require_admin)):
    """[管理员] 列出所有用户"""
    users = await list_users()
    return [
        UserResponse(
            id=u.id,
            username=u.username,
            email=u.email,
            role=u.role,
            is_active=u.is_active,
            created_at=u.created_at,
            last_login=u.last_login,
        )
        for u in users
    ]


@auth_router.put("/users/{user_id}/deactivate")
async def admin_deactivate_user(
    user_id: str,
    admin: AuthContext = Depends(require_admin),
):
    """[管理员] 停用用户"""
    if user_id == admin.user_id:
        raise HTTPException(status_code=400, detail="不能停用自己")

    success = await deactivate_user(user_id)
    if not success:
        raise HTTPException(status_code=404, detail="用户不存在")

    return {"message": "用户已停用"}
