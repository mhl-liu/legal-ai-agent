"""
会话管理 REST API

提供：
- 创建会话
- 获取会话列表
- 获取会话详情/历史
- 删除会话
"""
import uuid
from datetime import datetime
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional, List

from app.core.logging import get_logger

logger = get_logger("api.session")
router = APIRouter(prefix="/api/sessions", tags=["sessions"])


class CreateSessionRequest(BaseModel):
    user_id: Optional[str] = None


class CreateSessionResponse(BaseModel):
    session_id: str
    user_id: str
    ws_url: str
    created_at: str


@router.post("/", response_model=CreateSessionResponse)
async def create_session(request: CreateSessionRequest = None):
    """创建新会话，返回 WebSocket 连接地址"""
    session_id = str(uuid.uuid4())
    user_id = request.user_id if request and request.user_id else f"user_{session_id[:8]}"

    # 初始化 Memory
    try:
        from app.memory import get_memory_manager
        manager = await get_memory_manager()
        from app.memory.models import SessionMemory
        state = SessionMemory(session_id=session_id, user_id=user_id)
        await manager.save_state(session_id, state)
    except Exception as e:
        logger.warning(f"会话初始化 Memory 失败: {e}")

    return CreateSessionResponse(
        session_id=session_id,
        user_id=user_id,
        ws_url=f"/ws/{session_id}",
        created_at=datetime.now().isoformat(),
    )


@router.get("/{session_id}")
async def get_session(session_id: str):
    """获取会话详情"""
    try:
        from app.memory import get_memory_manager
        manager = await get_memory_manager()

        state = await manager.get_state(session_id)
        if not state:
            raise HTTPException(status_code=404, detail="会话不存在")

        messages = await manager.get_messages(session_id)

        return {
            "session_id": session_id,
            "user_id": state.user_id,
            "current_phase": state.current_phase,
            "messages_count": len(messages),
            "messages": [
                {
                    "role": m.role.value,
                    "content": m.content,
                    "timestamp": m.timestamp.isoformat(),
                }
                for m in messages[-20:]  # 最近 20 条
            ],
            "has_case": state.structured_case is not None,
            "has_statutes": len(state.retrieved_statutes) > 0,
            "has_document": state.legal_document is not None,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/user/{user_id}")
async def get_user_sessions(user_id: str, limit: int = 20):
    """获取用户的历史会话列表"""
    try:
        from app.memory import get_memory_manager
        manager = await get_memory_manager()

        history = await manager.get_user_history(user_id, limit)

        return {
            "user_id": user_id,
            "total": len(history),
            "sessions": [
                {
                    "session_id": h.session_id,
                    "summary": h.summary,
                    "case_type": h.case_type.value,
                    "importance": h.importance.value,
                    "tags": h.tags,
                    "created_at": h.created_at.isoformat(),
                }
                for h in history
            ],
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/{session_id}")
async def delete_session(session_id: str):
    """删除会话"""
    try:
        from app.memory import get_memory_manager
        manager = await get_memory_manager()
        await manager.short_term.delete_session(session_id)
        return {"deleted": True, "session_id": session_id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))