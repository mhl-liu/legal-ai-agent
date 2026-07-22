"""
企业级法律智能客服 - FastAPI 主入口
"""
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core import get_logger
from app.core.config import settings
from app.api.routes import router as api_router
from app.api.websocket import router as ws_router
from app.auth import auth_router
from app.services.redis_service import redis_service
from app.services.db_service import db_service
from app.services.milvus_service import milvus_service
logger = get_logger("main")

@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    await redis_service.connect()
    await db_service.connect()
    await milvus_service.connect()

    # 尝试从 Redis 加载 BM25 索引（避免重启后丢失）
    try:
        from app.rag.bm25_store import ensure_loaded
        loaded = await ensure_loaded(redis_service.client)
        if loaded:
            print("✓ BM25 索引已从 Redis 恢复")
        else:
            print("⚠ BM25 索引未就绪（请运行 scripts/index_laws.py 初始化）")
    except Exception as e:
        print(f"⚠ BM25 索引加载失败: {e}")

    print("✅ All services connected successfully")
    yield
    await redis_service.disconnect()
    await db_service.disconnect()
    await milvus_service.disconnect()
    print("🔌 All services disconnected")



app = FastAPI(
    title="法律智能客服 API",
    description="企业级法律智能客服 Multi-Agent 系统",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api")  # 认证路由: /api/auth/register, /api/auth/login, ...
app.include_router(ws_router)  # WebSocket router already has /ws path in websocket.py


@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "legal-ai-agent", "version": "0.1.0"}








"""
main.py 追加内容

在现有 main.py 中添加以下内容来注册 A2A 路由：
"""

# ===== 在 import 区域追加 =====
from app.a2a import a2a_router

# ===== 在 app 创建后追加 =====
# 注册 A2A 协议路由
app.include_router(a2a_router)

# ===== 完整的 main.py 示例 =====
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.a2a import a2a_router
from app.core.database import init_db_pool, close_db_pool
from app.core.logger import get_logger

logger = get_logger("main")

app = FastAPI(
    title="Legal AI Agent",
    version="1.0.0",
    description="企业级法律智能客服 Multi-Agent 系统",
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(api_router)
app.include_router(a2a_router)  # ← A2A 协议


@app.on_event("startup")
async def startup():
    await init_db_pool()
    logger.info("✓ Legal AI Agent 启动完成")
    logger.info("  A2A Agent Card: GET /.well-known/agent.json")
    logger.info("  A2A Endpoint:   POST /a2a")


@app.on_event("shutdown")
async def shutdown():
    await close_db_pool()


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": "legal-ai-agent",
        "version": "1.0.0",
        "a2a_enabled": True,
    }
"""


"""
在 main.py 的 startup 事件中追加以下内容：
"""

# ===== 在文件顶部追加 import =====
from app.memory.manager import get_memory_manager


# ===== 在 @app.on_event("startup") 中追加 =====
@app.on_event("startup")
async def startup():
    logger.info("=" * 50)
    logger.info("  Legal AI Agent 启动")
    logger.info("=" * 50)

    # 初始化 Memory
    memory = await get_memory_manager()
    stats = await memory.get_stats()
    logger.info(f"  Memory: {stats}")

    logger.info(f"  认证: {'禁用' if os.getenv('AUTH_DISABLED') == 'true' else '启用'}")
    logger.info(f"  A2A:  GET /.well-known/agent.json")
    logger.info(f"  Docs: GET /docs")
    logger.info("=" * 50)


# ===== 在 @app.on_event("shutdown") 中追加 =====
@app.on_event("shutdown")
async def shutdown():
    memory = await get_memory_manager()
    await memory.close()
    logger.info("Legal AI Agent 关闭")


# ===== 追加 Memory 相关 API 路由 =====
from app.auth.dependencies import require_user, require_admin, AuthContext
from fastapi import Depends


@app.get("/api/memory/stats")
async def memory_stats(auth: AuthContext = Depends(require_user)):
    """获取记忆系统状态"""
    memory = await get_memory_manager()
    return await memory.get_stats()


@app.get("/api/memory/history")
async def memory_history(
    limit: int = 10,
    auth: AuthContext = Depends(require_user),
):
    """获取我的历史咨询"""
    memory = await get_memory_manager()
    summaries = await memory.get_user_history(auth.user_id, limit)
    return {
        "total": len(summaries),
        "summaries": [
            {
                "id": s.id,
                "summary": s.summary,
                "case_type": s.case_type.value,
                "legal_issues": s.legal_issues,
                "importance": s.importance.value,
                "created_at": s.created_at.isoformat(),
            }
            for s in summaries
        ],
    }


@app.get("/api/memory/preference")
async def memory_preference(auth: AuthContext = Depends(require_user)):
    """获取我的偏好"""
    memory = await get_memory_manager()
    pref = await memory.get_user_preference(auth.user_id)
    if not pref:
        return {"message": "暂无偏好记录"}
    return pref.model_dump()


@app.delete("/api/memory/my-data")
async def delete_my_memory(auth: AuthContext = Depends(require_user)):
    """删除我的所有记忆数据（隐私合规）"""
    memory = await get_memory_manager()
    result = await memory.delete_user_memory(auth.user_id)
    return {"message": "记忆数据已清除", **result}























# """
# Legal AI Agent - FastAPI 入口
# """
# import os
# import uuid
# import time
# from fastapi import FastAPI, Request
# from fastapi.middleware.cors import CORSMiddleware
# from contextlib import asynccontextmanager
# import redis.asyncio as aioredis
#
# from app.core.config import settings
# from app.core.logging import get_logger, set_context, clear_context
# from app.core.tracing import tracer
# from app.api.routes import router as routes
# from app.api.websocket import router as ws_router
# from app.api.session_routes import router as session_router
# from app.api.memeory_routes import router as memory_router
#
# logger = get_logger("main")
#
#
# @asynccontextmanager
# async def lifespan(app: FastAPI):
#     """应用生命周期管理"""
#     logger.info("应用启动", environment=settings.environment)
#     logger.info("LLM 配置", provider=settings.llm_default_provider, model=settings.groq_model)
#     logger.info("数据库", url=settings.database_url.split("@")[-1])  # 不打印密码
#
#     # 测试 Redis 连接
#     try:
#         redis_client = aioredis.from_url(settings.redis_url)
#         await redis_client.ping()
#         app.state.redis = redis_client
#         logger.info("Redis 连接成功")
#     except Exception as e:
#         logger.error("Redis 连接失败", error=str(e))
#         app.state.redis = None
#
#     yield
#
#     # 关闭
#     if app.state.redis:
#         await app.state.redis.close()
#     logger.info("应用关闭")
#
#
# app = FastAPI(
#     title="Legal AI Agent",
#     description="企业级法律智能客服 Multi-Agent 系统",
#     version="1.0.0",
#     lifespan=lifespan,
# )
#
# # === 2. 注册路由（在 app 创建后）===
# app.include_router(memory_router)
#
#
# # === 注册路由 ===
# app.include_router(ws_router)           # WebSocket: /ws/{session_id}
# app.include_router(session_router)      # REST: /api/sessions/...
# app.include_router(memory_router)       # REST: /api/memory/...
# app.include_router(routes)
#
#
#
# app.add_middleware(
#     CORSMiddleware,
#     allow_origins=["*"],
#     allow_credentials=True,
#     allow_methods=["*"],
#     allow_headers=["*"],
# )
#
#
# # ============================================================
# # 请求追踪中间件
# # ============================================================
# @app.middleware("http")
# async def tracing_middleware(request: Request, call_next):
#     """为每个请求生成 Trace ID，注入日志上下文"""
#     # 生成或提取 Trace ID
#     trace_id = request.headers.get("X-Trace-ID", str(uuid.uuid4()))
#     request_id = str(uuid.uuid4())[:8]
#
#     # 设置日志上下文
#     set_context(trace_id=trace_id)
#
#     # 创建 OTel Span
#     with tracer.start_as_current_span(
#         f"{request.method} {request.url.path}",
#         attributes={
#             "http.method": request.method,
#             "http.url": str(request.url),
#             "http.trace_id": trace_id,
#         },
#     ):
#         start_time = time.time()
#
#         # 执行请求
#         response = await call_next(request)
#
#         # 记录请求日志
#         duration_ms = (time.time() - start_time) * 1000
#         logger.info(
#             "HTTP 请求",
#             method=request.method,
#             path=request.url.path,
#             status=response.status_code,
#             duration_ms=round(duration_ms, 1),
#         )
#
#         # 响应头中返回 Trace ID（方便前端调试）
#         response.headers["X-Trace-ID"] = trace_id
#
#     # 清除上下文
#     clear_context()
#
#     return response
#
#
# # ============================================================
# # 路由
# # ============================================================
# @app.get("/health")
# async def health_check():
#     """健康检查端点"""
#     return {
#         "status": "healthy",
#         "service": "legal-ai-agent",
#         "version": "1.0.0",
#         "environment": settings.environment,
#     }
#
#
# @app.get("/")
# async def root():
#     """根路径"""
#     return {
#         "message": "Legal AI Agent API",
#         "docs": "/docs",
#         "health": "/health",
#     }
# # ===== 在 @app.on_event("startup") 中追加 =====
# @app.on_event("startup")
# async def startup():
#     logger.info("=" * 50)
#     logger.info("  Legal AI Agent 启动")
#     logger.info("=" * 50)
#
#     # 初始化 Memory
#     try:
#         from app.memory import get_memory_manager
#         manager = await get_memory_manager()
#         logger.info("✓ Memory Manager 初始化完成")
#     except Exception as e:
#         logger.warning(f"Memory 初始化失败（降级运行）: {e}")
#
#
#     logger.info(f"  认证: {'禁用' if os.getenv('AUTH_DISABLED') == 'true' else '启用'}")
#     logger.info(f"  A2A:  GET /.well-known/agent.json")
#     logger.info(f"  Docs: GET /docs")
#     logger.info("=" * 50)
#
#
# # === 4. 关闭事件中清理 ===
# @app.on_event("shutdown")
# async def shutdown_event():
#     """应用关闭时清理"""
#     try:
#         from app.memory.manager import _memory_manager
#         if _memory_manager:
#             await _memory_manager.close()
#     except Exception:
#         pass
