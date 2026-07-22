"""
WebSocket 通知助手 - Phase 3

提供集中式的 WebSocket 推送通知功能，供 Agent 节点调用。

核心功能：
1. send_phase_change - 阶段切换通知
2. send_awaiting_confirm - 等待确认通知
3. send_message - 普通消息推送
4. send_error - 错误消息推送
"""
from typing import Dict, Optional, Any, List
from app.core.logging import get_logger

logger = get_logger("websocket_notifier")

# 全局 ConnectionManager 引用（由 websocket.py 设置）
_manager = None


def set_manager(manager):
    """
    设置全局 ConnectionManager 引用  
    
    由 websocket.py 在模块初始化时调用
    """
    global _manager
    _manager = manager


async def send_phase_change(
    session_id: str,
    from_phase: str,
    to_phase: str,
    data: Optional[Dict[str, Any]] = None
):
    """
    发送阶段切换通知
    
    Args:
        session_id: 会话 ID
        from_phase: 原阶段
        to_phase: 新阶段
        data: 附加数据
    """
    if not _manager or not _manager.is_connected(session_id):
        logger.debug(f"WebSocket 未连接，跳过 phase_change 通知: {session_id}")
        return
    
    try:
        await _manager.send_json(session_id, {
            "type": "phase_change",
            "from": from_phase,
            "to": to_phase,
            "data": data or {},
        })
        logger.info(
            "发送阶段切换通知",
            session_id=session_id,
            from_phase=from_phase,
            to_phase=to_phase,
        )
    except Exception as e:
        logger.warning(f"发送 phase_change 失败: {e}", session_id=session_id)


async def send_awaiting_confirm(
    session_id: str,
    phase: str,
    data: Dict[str, Any],
):
    """
    发送等待确认通知
    
    Args:
        session_id: 会话 ID
        phase: 当前阶段
        data: 确认数据（包含 actions, message 等）
    """
    if not _manager or not _manager.is_connected(session_id):
        logger.debug(f"WebSocket 未连接，跳过 awaiting_confirm 通知: {session_id}")
        return
    
    try:
        await _manager.send_json(session_id, {
            "type": "awaiting_confirm",
            "phase": phase,
            "data": data,
        })
        logger.info(
            "发送等待确认通知",
            session_id=session_id,
            phase=phase,
        )
    except Exception as e:
        logger.warning(f"发送 awaiting_confirm 失败: {e}", session_id=session_id)


async def send_message(
    session_id: str,
    content: str,
    phase: str,
    metadata: Optional[Dict[str, Any]] = None,
):
    """
    发送普通消息通知
    
    Args:
        session_id: 会话 ID
        content: 消息内容
        phase: 当前阶段
        metadata: 元数据
    """
    if not _manager or not _manager.is_connected(session_id):
        logger.debug(f"WebSocket 未连接，跳过 message 通知: {session_id}")
        return

    # 防御性守卫（Bug 3）：绝不广播空内容，避免前端收到 content_length=0 而挂起。
    if not content or not content.strip():
        logger.warning(f"跳过空消息广播: {session_id}")
        return

    try:
        await _manager.send_json(session_id, {
            "type": "message",
            "content": content,
            "phase": phase,
            "metadata": metadata or {},
        })
        logger.debug(
            "发送消息通知",
            session_id=session_id,
            phase=phase,
            content_length=len(content),
        )
    except Exception as e:
        logger.warning(f"发送 message 失败: {e}", session_id=session_id)


async def send_error(
    session_id: str,
    message: str,
    recoverable: bool = True,
):
    """
    发送错误通知
    
    Args:
        session_id: 会话 ID
        message: 错误消息
        recoverable: 是否可恢复
    """
    if not _manager or not _manager.is_connected(session_id):
        logger.debug(f"WebSocket 未连接，跳过 error 通知: {session_id}")
        return
    
    try:
        await _manager.send_json(session_id, {
            "type": "error",
            "message": message,
            "recoverable": recoverable,
        })
        logger.warning(
            "发送错误通知",
            session_id=session_id,
            error=message,
        )
    except Exception as e:
        logger.warning(f"发送 error 失败: {e}", session_id=session_id)


async def send_processing(
    session_id: str,
    phase: str,
    message: str,
):
    """
    发送处理中通知
    """
    if not _manager or not _manager.is_connected(session_id):
        logger.debug(f"WebSocket 未连接，跳过 processing 通知: {session_id}")
        return
    
    try:
        await _manager.send_json(session_id, {
            "type": "processing",
            "phase": phase,
            "message": message,
        })
        logger.debug(
            "发送处理中通知",
            session_id=session_id,
            phase=phase,
            message=message,
        )
    except Exception as e:
        logger.warning(f"发送 processing 失败: {e}", session_id=session_id)


async def send_plan_updated(
    session_id: str,
    plan: List[str],
    node_status: Dict[str, str],
    quality_warning: str,
):
    """
    发送执行计划更新通知（运行时 toggle_plan 后推送）
    """
    if not _manager or not _manager.is_connected(session_id):
        return
    
    try:
        await _manager.send_json(session_id, {
            "type": "plan_updated",
            "plan": plan,
            "node_status": node_status,
            "quality_warning": quality_warning,
        })
        logger.info(
            "发送计划更新通知",
            session_id=session_id,
            plan=plan,
        )
    except Exception as e:
        logger.warning(f"发送 plan_updated 失败: {e}", session_id=session_id)


async def send_quality_warning(
    session_id: str,
    warning: str,
):
    """
    发送质量提示通知（软警告，不阻止执行）
    """
    if not _manager or not _manager.is_connected(session_id):
        return
    
    try:
        await _manager.send_json(session_id, {
            "type": "quality_warning",
            "message": warning,
        })
        logger.info(
            "发送质量提示",
            session_id=session_id,
            warning=warning,
        )
    except Exception as e:
        logger.warning(f"发送 quality_warning 失败: {e}", session_id=session_id)
