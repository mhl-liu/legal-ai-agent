
"""
认证鉴权模块

支持两种认证方式：
1. JWT Token：用户登录后获取，用于前端 WebSocket 和 API 调用
2. API Key：用于 A2A/MCP 外部系统调用

模块结构：
    app/auth/
    ├── __init__.py          # 本文件
    ├── models.py            # 用户/API Key 数据模型
    ├── jwt_handler.py       # JWT 生成/验证
    ├── api_key.py           # API Key 管理
    ├── dependencies.py      # FastAPI 依赖注入（鉴权中间件）
    ├── router.py            # 认证相关 API 路由
    └── password.py          # 密码哈希

使用方式：
    from app.auth import auth_router, require_user, require_api_key

    app.include_router(auth_router)

    @app.get("/protected")
    async def protected(user = Depends(require_user)):
        return {"user": user.username}
"""
from app.auth.router import auth_router
from app.auth.dependencies import (
    require_user,
    require_api_key,
    require_auth,
    get_current_user_optional,
)

__all__ = [
    "auth_router",
    "require_user",
    "require_api_key",
    "require_auth",
    "get_current_user_optional",
]
