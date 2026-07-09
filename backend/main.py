"""
企业级法律智能客服 - FastAPI 主入口

Phase 3: WebSocket Real-Time Push 已启用
"""
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# 导入路由
from app.api.routes import router as api_router
from app.api.websocket import router as ws_router

# 导入配置和日志
from app.core.logging import get_logger

logger = get_logger("main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    logger.info("=" * 60)
    logger.info("  Legal AI Agent 启动")
    logger.info("=" * 60)
    logger.info("  Phase 1: ✅ Data Persistence (PostgreSQL)")
    logger.info("  Phase 2: ✅ REST API (5 endpoints)")
    logger.info("  Phase 3: ✅ WebSocket Real-Time Push")
    logger.info("=" * 60)
    yield
    logger.info("Legal AI Agent 关闭")


app = FastAPI(
    title="法律智能客服 API",
    description="企业级法律智能客服 Multi-Agent 系统",
    version="0.3.0",
    lifespan=lifespan,
)

# CORS 配置
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Phase 5 将限制为具体域名
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(api_router, prefix="/api/v1")
app.include_router(ws_router)  # WebSocket 路由


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "legal-ai-agent",
        "version": "0.3.0",
        "phases": {
            "phase1_persistence": "✅",
            "phase2_rest_api": "✅",
            "phase3_websocket": "✅",
        }
    }

