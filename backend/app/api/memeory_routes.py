"""
Memory API 路由

提供：
- 用户历史查询
- 用户偏好查询
- 用户画像查询
- 记忆系统状态
- 用户数据删除（隐私合规）
"""
from fastapi import APIRouter, Depends, HTTPException
from typing import Optional

from app.core.logging import get_logger

logger = get_logger("api.memory")
router = APIRouter(prefix="/api/memory", tags=["memory"])


async def _get_manager():
    """获取 Memory Manager"""
    from app.memory import get_memory_manager
    return await get_memory_manager()


@router.get("/health")
async def memory_health():
    """记忆系统健康检查"""
    try:
        manager = await _get_manager()
        stats = await manager.get_stats()
        return {"status": "healthy", **stats}
    except Exception as e:
        return {"status": "degraded", "error": str(e)}


@router.get("/history/{user_id}")
async def get_user_history(user_id: str, limit: int = 10):
    """获取用户历史咨询"""
    manager = await _get_manager()
    history = await manager.get_user_history(user_id, limit)
    return {
        "user_id": user_id,
        "total": len(history),
        "consultations": [
            {
                "id": h.id,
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


@router.get("/preference/{user_id}")
async def get_user_preference(user_id: str):
    """获取用户偏好"""
    manager = await _get_manager()
    pref = await manager.get_user_preference(user_id)
    if not pref:
        return {"user_id": user_id, "preference": None}
    return {
        "user_id": user_id,
        "preference": {
            "document_style": pref.document_style,
            "language_level": pref.language_level,
            "preferred_case_types": pref.preferred_case_types,
            "total_consultations": pref.total_consultations,
            "avg_satisfaction": pref.avg_satisfaction,
            "last_consultation": pref.last_consultation.isoformat() if pref.last_consultation else None,
        },
    }


@router.get("/profile/{user_id}")
async def get_user_profile(user_id: str):
    """获取用户画像"""
    manager = await _get_manager()
    profile = await manager.get_user_profile(user_id)
    if not profile:
        return {"user_id": user_id, "profile": None}
    return {
        "user_id": user_id,
        "profile": {
            "summary": profile.to_prompt_string() if hasattr(profile, 'to_prompt_string') else str(profile),
        },
    }


@router.get("/context/{session_id}")
async def get_memory_context(session_id: str, user_id: str, query: str = ""):
    """获取融合记忆上下文（调试用）"""
    manager = await _get_manager()
    context = await manager.get_context(
        session_id=session_id,
        user_id=user_id,
        current_query=query,
    )
    return {
        "session_id": session_id,
        "memory_sources": context.memory_sources,
        "current_messages_count": len(context.current_messages),
        "relevant_history_count": len(context.relevant_history),
        "has_preference": context.user_preference is not None,
        "has_profile": bool(context.user_profile_summary),
        "has_pattern": context.pattern_recommendation is not None,
        "prompt_string_preview": context.to_prompt_string()[:500],
    }


@router.delete("/user/{user_id}")
async def delete_user_memory(user_id: str):
    """
    删除用户所有记忆（隐私合规 / GDPR）

    ⚠️ 不可逆操作
    """
    manager = await _get_manager()
    result = await manager.delete_user_memory(user_id)
    logger.info(f"用户记忆已删除: user={user_id}")
    return {
        "user_id": user_id,
        "deleted": True,
        **result,
    }
