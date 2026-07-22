"""
WebSocket 端点 - 全阶段完整实现

核心：集成 GraphExecutor 流式执行 + 多轮对话状态管理 + Human-in-the-Loop

流程：
  intake → scoring → human_confirm
    → statute_retrieval → statute_confirm
    → case_search → case_confirm
    → document_generation → document_scoring → document_confirm
    → complete

消息协议:
Client → Server:
    {"type": "message", "content": "用户消息"}
    {"type": "confirm", "action": "approve|reject", "data": {...}}
    {"type": "feedback", "rating": 5, "comment": "..."}
    {"type": "ping"}

Server → Client:
    {"type": "connected", "session_id": "...", "phase": "...", "message": "..."}
    {"type": "processing", "phase": "...", "message": "..."}
    {"type": "stream_start", "phase": "..."}
    {"type": "stream", "content": "..."}
    {"type": "stream_end", "phase": "...", "metadata": {...}}
    {"type": "phase_update", "from": "...", "to": "...", "data": {...}}
    {"type": "confirm_request", "phase": "...", "data": {...}}
    {"type": "complete", "summary": {...}}
    {"type": "error", "message": "...", "recoverable": true}
    {"type": "pong"}
"""
import json
import uuid
import asyncio
from datetime import datetime
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from typing import Dict, Optional, List

from app.core.logging import get_logger
from app.core.tracing import tracer
from app.agents.graph import get_graph_executor
from app.agents.state import AgentPhase

logger = get_logger("websocket")


router = APIRouter()

# 导入 websocket_notifier 并设置 manager
from app.api import websocket_notifier


# ============================================================
# 连接管理器
# ============================================================

class ConnectionManager:
    """WebSocket 连接管理器"""

    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
        self.session_states: Dict[str, dict] = {}
        # 每个会话正在执行的 Graph 后台任务（保证接收循环不被阻塞）
        self.tasks: Dict[str, "asyncio.Task"] = {}

    async def connect(self, websocket: WebSocket, session_id: str):
        await websocket.accept()
        self.active_connections[session_id] = websocket
        logger.info("WebSocket 连接", session_id=session_id)

    def disconnect(self, session_id: str):
        self.active_connections.pop(session_id, None)
        # 取消该会话仍在执行的后台任务，避免向已断开的连接推送
        task = self.tasks.pop(session_id, None)
        if task and not task.done():
            task.cancel()
        logger.info("WebSocket 断开", session_id=session_id)

    def is_processing(self, session_id: str) -> bool:
        """该会话是否有正在执行的 Graph 任务"""
        task = self.tasks.get(session_id)
        return task is not None and not task.done()

    async def send_json(self, session_id: str, data: dict):
        ws = self.active_connections.get(session_id)
        if ws:
            try:
                await ws.send_json(data)
            except Exception as e:
                logger.warning(f"发送消息失败: {e}", session_id=session_id)

    def is_connected(self, session_id: str) -> bool:
        return session_id in self.active_connections


manager = ConnectionManager()

# 设置 websocket_notifier 的全局 manager 引用
websocket_notifier.set_manager(manager)


# ============================================================
# WebSocket 端点
# ============================================================

@router.websocket("/ws/{session_id}")
async def websocket_chat(websocket: WebSocket, session_id: str = None):
    """
    WebSocket 对话端点 - 全阶段实现
    """
    session_id = session_id or str(uuid.uuid4())
    user_id = f"user_{session_id[:8]}"  # 简化版，生产环境从 JWT 获取

    await manager.connect(websocket, session_id)

    # 初始化/恢复会话状态
    graph_state = await _init_or_recover_state(session_id, user_id)
    manager.session_states[session_id] = graph_state

    try:
        # 发送连接确认
        current_phase = graph_state.get("current_phase", "intake")
        quality_warning = graph_state.get("quality_warning") or ""
        await websocket.send_json({
            "type": "connected",
            "session_id": session_id,
            "phase": current_phase,
            "message": _get_welcome_message(current_phase),
            "quality_warning": quality_warning,
        })

        # 主消息循环
        while True:
            data = await websocket.receive_text()
            message = json.loads(data)
            msg_type = message.get("type", "message")

            if msg_type == "message":
                await _handle_message(websocket, session_id, user_id, message, graph_state)

            elif msg_type == "confirm":
                await _handle_confirm(websocket, session_id, user_id, message, graph_state)

            elif msg_type == "feedback":
                await _handle_feedback(websocket, session_id, user_id, message, graph_state)

            elif msg_type == "toggle_plan":
                await _handle_toggle_plan(websocket, session_id, message, graph_state)

            elif msg_type == "ping":
                await websocket.send_json({"type": "pong"})

            else:
                await websocket.send_json({
                    "type": "error",
                    "message": f"未知消息类型: {msg_type}",
                    "recoverable": True,
                })

    except WebSocketDisconnect:
        manager.disconnect(session_id)
        # 保存状态以便断线重连
        await _persist_state(session_id, graph_state)

    except Exception as e:
        logger.error("WebSocket 异常", session_id=session_id, error=str(e))
        try:
            await websocket.send_json({
                "type": "error",
                "message": "服务器内部错误，请重试",
                "recoverable": True,
            })
        except:
            pass
        manager.disconnect(session_id)


# ============================================================
# 消息处理器
# ============================================================

async def _handle_message(
    websocket: WebSocket,
    session_id: str,
    user_id: str,
    message: dict,
    graph_state: dict,
):
    """处理用户普通消息"""
    user_content = message.get("content", "").strip()
    if not user_content:
        return

    current_phase = graph_state.get("current_phase", "intake")

    # 防止同一会话并发执行 Graph（共享 checkpoint thread_id，会互相踩踏）
    if manager.is_processing(session_id):
        await websocket.send_json({
            "type": "error",
            "message": "上一条消息仍在处理中，请稍候…",
            "recoverable": True,
        })
        return

    # 推送处理状态
    await websocket.send_json({
        "type": "processing",
        "phase": current_phase,
        "message": _get_processing_message(current_phase),
    })

    # 将 Graph 执行放到后台任务中运行，使接收循环保持空闲，
    # 从而能持续响应协议层/应用层 ping，避免长耗时阶段被 keepalive 断开。
    task = asyncio.create_task(
        _run_graph_task(websocket, session_id, user_id, user_content, graph_state)
    )
    manager.tasks[session_id] = task


async def _run_graph_task(
    websocket: WebSocket,
    session_id: str,
    user_id: str,
    user_content: str,
    graph_state: dict,
):
    """
    后台执行 Graph 并推送结果。

    独立于 WebSocket 接收循环运行，因此即使本阶段耗时较长，
    事件循环仍可服务 ping/pong 与其他 I/O。
    """
    current_phase = graph_state.get("current_phase", "intake")
    try:
        executor = get_graph_executor()

        with tracer.start_as_current_span("ws.handle_message") as span:
            span.set_attribute("ws.session_id", session_id)
            span.set_attribute("ws.phase", current_phase)
            span.set_attribute("ws.user_input_length", len(user_content))

            # 判断是首次还是续跑
            if not graph_state.get("messages"):
                # 首次：初始化并运行
                graph_state["messages"] = [{"role": "user", "content": user_content, "timestamp": datetime.now().isoformat()}]
                graph_state["raw_case_description"] = user_content
                result = await executor.run(graph_state, session_id)
            else:
                # 续跑：追加消息后继续
                result = await executor.resume(graph_state, user_content, session_id)

        # 更新本地状态
        graph_state.update(result)
        manager.session_states[session_id] = graph_state

        # 处理结果
        await _process_graph_result(websocket, session_id, user_id, graph_state)

    except asyncio.CancelledError:
        # 连接断开时任务被取消：不再推送，直接退出
        logger.info("Graph 任务被取消（连接断开）", session_id=session_id)
        raise
    except Exception as e:
        error_msg = str(e) or repr(e)
        logger.error(
            "Graph 执行失败",
            session_id=session_id,
            error=error_msg,
            exc_info=True,
        )
        if manager.is_connected(session_id):
            try:
                await websocket.send_json({
                    "type": "error",
                    "message": f"AI 处理出错: {error_msg[:200]}",
                    "recoverable": True,
                })
            except Exception:
                pass
    finally:
        # 清理任务引用（避免误判为仍在处理）
        if manager.tasks.get(session_id) is asyncio.current_task():
            manager.tasks.pop(session_id, None)


async def _handle_confirm(
    websocket: WebSocket,
    session_id: str,
    user_id: str,
    message: dict,
    graph_state: dict,
):
    """
    处理用户确认/拒绝操作

    Client 发送:
    {"type": "confirm", "action": "approve", "data": {}}
    {"type": "confirm", "action": "reject", "data": {"modification": "修改意见"}}
    {"type": "confirm", "action": "remove", "data": {"indices": [1, 3]}}
    {"type": "confirm", "action": "add", "data": {"queries": ["补充关键词"]}}
    """
    action = message.get("action", "")
    data = message.get("data", {})
    current_phase = graph_state.get("current_phase", "")

    logger.info(
        "收到确认操作",
        session_id=session_id,
        phase=current_phase,
        action=action,
    )

    # 根据当前阶段和操作，构造用户消息
    if action == "approve":
        user_content = "确认"
    elif action == "reject":
        modification = data.get("modification", "")
        user_content = f"修改：{modification}" if modification else "不满意，请重新处理"
    elif action == "remove":
        indices = data.get("indices", [])
        user_content = f"排除 {','.join(str(i) for i in indices)}"
    elif action == "add":
        queries = data.get("queries", [])
        user_content = f"补充 {'，'.join(queries)}"
    elif action == "skip":
        user_content = "跳过"
    elif action == "change_type":
        new_type = data.get("document_type", "")
        user_content = f"换成{new_type}"
    else:
        user_content = action

    # 当作普通消息处理（Graph 节点会根据内容判断意图）
    await _handle_message(
        websocket, session_id, user_id,
        {"content": user_content},
        graph_state,
    )


async def _handle_feedback(
    websocket: WebSocket,
    session_id: str,
    user_id: str,
    message: dict,
    graph_state: dict,
):
    """处理用户反馈（会话结束后的满意度评分）"""
    rating = message.get("rating", 0)
    comment = message.get("comment", "")

    logger.info("收到用户反馈", session_id=session_id, rating=rating)

    await websocket.send_json({
        "type": "feedback_received",
        "message": "感谢您的反馈！",
    })


# ============================================================
# 动态修改执行计划
# ============================================================

_ALLOWED_TOGGLE_PHASES = {
    "intake",
    "human_confirm",
    "statute_confirm",
    "case_confirm",
    "document_confirm",
}


async def _handle_toggle_plan(
    websocket: WebSocket,
    session_id: str,
    message: dict,
    graph_state: dict,
):
    """处理前端动态修改执行计划（node_groups toggle）

    安全约束：
    - graph 不处于执行中（manager.is_processing 为 False）
    - 当前 phase 处于允许修改的窗口：
      * intake（未启动或追问中，无已完成 stage）
      * 4 个 HITL 确认点（graph 停在 END，checkpoint 已写入）
    """
    current_phase = graph_state.get("current_phase", "intake")

    if current_phase not in _ALLOWED_TOGGLE_PHASES:
        await websocket.send_json({
            "type": "error",
            "message": (
                f"当前阶段 [{current_phase}] 不允许修改执行计划，"
                "请等待当前阶段完成后重试。"
            ),
            "recoverable": True,
        })
        return

    if manager.is_processing(session_id):
        await websocket.send_json({
            "type": "error",
            "message": "正在处理中，请稍候后再修改执行计划",
            "recoverable": True,
        })
        return

    node_groups = message.get("node_groups", [])
    if not node_groups:
        await websocket.send_json({
            "type": "error",
            "message": "node_groups 不能为空",
            "recoverable": True,
        })
        return

    from app.agents.plan import (
        node_groups_to_plan,
        validate_node_groups,
        merge_node_status,
        initial_node_status,
    )

    new_plan = node_groups_to_plan(node_groups)
    warning = validate_node_groups(node_groups)

    current_node_status = graph_state.get("node_status", {})
    merged_status = merge_node_status(current_node_status, new_plan)

    graph_state["session_plan"] = new_plan
    graph_state["node_status"] = merged_status
    graph_state["quality_warning"] = warning or None

    manager.session_states[session_id] = graph_state

    await _persist_plan_update(session_id, new_plan, merged_status, warning)

    await websocket.send_json({
        "type": "plan_updated",
        "plan": new_plan,
        "node_status": merged_status,
        "quality_warning": warning,
    })

    if warning:
        await websocket.send_json({
            "type": "quality_warning",
            "message": warning,
        })

    logger.info(
        "执行计划已更新",
        session_id=session_id,
        new_plan=new_plan,
        warning=warning,
    )


async def _persist_plan_update(
    session_id: str,
    plan: List[str],
    node_status: Dict[str, str],
    warning: str,
):
    """将更新后的 plan 持久化到数据库"""
    try:
        from app.core.database import get_db_session
        from app.models import Session
        from sqlalchemy import select

        async with get_db_session() as db:
            result = await db.execute(
                select(Session).where(Session.session_id == session_id)
            )
            session = result.scalar_one_or_none()
            if session:
                meta = session.session_meta or {}
                meta["session_plan"] = plan
                meta["node_status"] = node_status
                meta["quality_warning"] = warning
                session.session_meta = meta
                await db.commit()
                logger.debug("plan 已持久化", session_id=session_id)
    except Exception as e:
        logger.warning(f"plan 持久化失败: {e}", session_id=session_id)


# ============================================================
# Graph 结果处理
# ============================================================

async def _process_graph_result(
    websocket: WebSocket,
    session_id: str,
    user_id: str,
    state: dict,
):
    """
    处理 Graph 执行结果，推送给前端

    根据 next_action 决定：
    - wait_user_input → 流式输出回复，等待用户
    - human_confirm → 发送确认请求
    - proceed_to_xxx → 发送阶段切换通知
    - end → 发送完成消息
    """
    current_phase = state.get("current_phase", "intake")
    next_action = state.get("next_action", "")
    messages = state.get("messages", [])

    # 提取最新的 assistant 回复
    agent_reply = _extract_latest_reply(messages)

    # 根据 next_action 处理
    if next_action == "end":
        # 会话完成
        await _stream_response(websocket, agent_reply, current_phase)
        await websocket.send_json({
            "type": "complete",
            "summary": state.get("session_summary", {}),
        })

    elif next_action == "wait_user_input":
        # 需要用户输入（追问、确认等）
        await _stream_response(websocket, agent_reply, current_phase)

        # 如果是确认阶段，额外发送确认请求
        if current_phase in ("human_confirm", "statute_confirm", "case_confirm", "document_confirm"):
            await _send_confirm_request(websocket, state)

    elif next_action in ("proceed_to_complete", "proceed_to_case_search", "proceed_to_document"):
        # 阶段切换
        new_phase = _get_next_phase(next_action)
        old_phase = current_phase

        if agent_reply:
            await _stream_response(websocket, agent_reply, old_phase)

        await websocket.send_json({
            "type": "phase_update",
            "from": old_phase,
            "to": new_phase,
            "data": _get_phase_update_data(state, new_phase),
        })

    elif next_action in ("retry_document", "retry_statute", "retry_case_search"):
        # 重试（自动进行，不需要用户操作）
        if agent_reply:
            await _stream_response(websocket, agent_reply, current_phase)

    elif next_action == "scoring":
        # 评分中（自动进行）
        if agent_reply:
            await _stream_response(websocket, agent_reply, current_phase)

    elif next_action == "error":
        await websocket.send_json({
            "type": "error",
            "message": state.get("error", "处理出错"),
            "recoverable": True,
        })

    else:
        # 默认：流式输出
        if agent_reply:
            await _stream_response(websocket, agent_reply, current_phase)


async def _send_confirm_request(websocket: WebSocket, state: dict):
    """发送确认请求给前端"""
    current_phase = state.get("current_phase", "")

    if current_phase == "human_confirm":
        # 案情确认（phase 必须是 human_confirm，前端据此渲染案情摘要面板；
        # 之前误写成 case_confirm，导致前端用「案例表格」渲染案情数据）
        await websocket.send_json({
            "type": "confirm_request",
            "phase": "human_confirm",
            "data": {
                "structured_case": state.get("structured_case", {}),
                "professional_description": state.get("professional_description", ""),
                "intake_score": state.get("intake_score", 0),
                "actions": ["approve", "reject"],
                "message": "请确认以上案情摘要是否准确",
            },
        })

    elif current_phase == "statute_confirm":
        # 法条确认
        await websocket.send_json({
            "type": "confirm_request",
            "phase": "statute_confirm",
            "data": {
                "statutes": state.get("retrieved_statutes", []),
                "total": len(state.get("retrieved_statutes", [])),
                "actions": ["approve", "remove", "add", "skip"],
                "message": "请确认检索到的法条",
            },
        })

    elif current_phase == "case_confirm":
        # 案例确认
        await websocket.send_json({
            "type": "confirm_request",
            "phase": "case_confirm",
            "data": {
                "cases": state.get("retrieved_cases", []),
                "total": len(state.get("retrieved_cases", [])),
                "actions": ["approve", "remove", "add", "skip"],
                "message": "请确认参考案例",
            },
        })

    elif current_phase == "document_confirm":
        # 文书确认
        await websocket.send_json({
            "type": "confirm_request",
            "phase": "document_confirm",
            "data": {
                "document": state.get("legal_document", {}),
                "doc_score": state.get("document_score", 0),
                "document_type": state.get("document_type", ""),
                "actions": ["approve", "reject", "change_type"],
                "message": "请确认生成的法律文书",
            },
        })


# ============================================================
# 流式输出
# ============================================================

async def _stream_response(websocket: WebSocket, text: str, phase: str):
    """
    流式输出回复（模拟打字效果）

    后续可替换为真正的 LLM streaming
    """
    if not text:
        return

    # 流开始
    await websocket.send_json({
        "type": "stream_start",
        "phase": phase,
    })

    # 逐段发送
    chunk_size = 4
    for i in range(0, len(text), chunk_size):
        chunk = text[i:i + chunk_size]
        await websocket.send_json({
            "type": "stream",
            "content": chunk,
        })
        await asyncio.sleep(0.02)  # 20ms 间隔

    # 流结束
    await websocket.send_json({
        "type": "stream_end",
        "phase": phase,
        "metadata": {
            "content_length": len(text),
            "timestamp": datetime.now().isoformat(),
        },
    })


# ============================================================
# 辅助函数
# ============================================================

async def _init_or_recover_state(session_id: str, user_id: str) -> dict:
    """初始化或恢复会话状态"""
    # 尝试从数据库恢复会话状态
    try:
        from app.core.database import get_db_session
        from app.models import Session, Message
        from sqlalchemy import select
        
        async with get_db_session() as db:
            # 查询会话
            result = await db.execute(
                select(Session).where(Session.session_id == session_id)
            )
            session = result.scalar_one_or_none()
            
            if session:
                # 查询消息历史
                messages_result = await db.execute(
                    select(Message)
                    .where(Message.session_id == session_id)
                    .order_by(Message.created_at.asc())
                )
                messages = messages_result.scalars().all()

                # 从会话元数据恢复用户勾选的执行计划（唯一事实来源）
                # 注意：plan 在创建时已经过 node_groups_to_plan() / normalize_plan() 规范化，
                # 这里直接使用存储值，不再二次 normalize（避免把 case_summary 强制加回）。
                from app.agents.plan import initial_node_status
                meta = session.session_meta or {}
                plan = meta.get("session_plan") or []
                if not plan:
                    from app.agents.plan import normalize_plan
                    plan = normalize_plan(None)

                logger.info("从数据库恢复会话状态", session_id=session_id, plan=plan)
                return {
                    "session_id": session_id,
                    "user_id": str(session.user_id),
                    "messages": [{"role": m.role, "content": m.content} for m in messages],
                    "current_phase": session.current_phase,
                    "intake_score": float(session.intake_score),
                    "document_score": float(session.document_score),
                    "structured_case": None,
                    "session_plan": plan,
                    "node_status": initial_node_status(plan),
                    "quality_warning": meta.get("quality_warning"),
                    "token_usage": {},
                    "total_cost": 0,
                }
    except Exception as e:
        logger.debug(f"数据库状态恢复跳过: {e}")

    # 新会话（无 DB 记录时的兜底）：默认全选计划
    from app.agents.plan import normalize_plan, initial_node_status
    plan = normalize_plan(None)
    return {
        "session_id": session_id,
        "user_id": user_id,
        "messages": [],
        "current_phase": "intake",
        "raw_case_description": "",
        "structured_case": None,
        "intake_score": 0,
        "intake_round": 0,
        "intake_max_rounds": 3,
        "session_plan": plan,
        "node_status": initial_node_status(plan),
        "token_usage": {},
        "total_cost": 0,
    }


async def _persist_state(session_id: str, state: dict):
    """持久化状态（断线时保存）"""
    try:
        from app.core.database import get_db_session
        from app.models import Session
        from sqlalchemy import select
        
        async with get_db_session() as db:
            # 更新会话状态
            result = await db.execute(
                select(Session).where(Session.session_id == session_id)
            )
            session = result.scalar_one_or_none()
            
            if session:
                session.current_phase = state.get("current_phase", "intake")
                session.intake_score = int(state.get("intake_score", 0))
                session.document_score = float(state.get("document_score", 0.0))
                await db.commit()
                logger.info("会话状态已持久化", session_id=session_id)

    except Exception as e:
        logger.warning(f"状态持久化失败: {e}")


def _extract_latest_reply(messages: list) -> str:
    """提取最新的 assistant 回复"""
    if not messages:
        return ""
    # 从后往前找最新的 assistant 消息
    for msg in reversed(messages):
        if isinstance(msg, dict) and msg.get("role") == "assistant":
            return msg.get("content", "")
    return ""


def _get_welcome_message(phase: str) -> str:
    """获取欢迎消息"""
    if phase == "intake":
        return (
            "您好！我是法律智能客服。请详细描述您遇到的法律问题，"
            "我会帮您整理案情并提供专业分析。\n\n"
            "💡 提示：描述越详细，分析越准确。建议包含：\n"
            "• 事情经过（时间、地点、经过）\n"
            "• 涉及人员（对方是谁、什么关系）\n"
            "• 您的诉求（希望怎么解决）"
        )
    else:
        phase_names = {
            "human_confirm": "案情确认",
            "statute_retrieval": "法条检索",
            "statute_confirm": "法条确认",
            "case_search": "案例检索",
            "case_confirm": "案例确认",
            "document_generation": "文书生成",
            "document_confirm": "文书确认",
        }
        name = phase_names.get(phase, phase)
        return f"欢迎回来！您的会话正在 [{name}] 阶段，请继续操作。"


def _get_processing_message(phase: str) -> str:
    """获取处理中提示"""
    messages = {
        "intake": "正在分析您的案情...",
        "scoring": "正在评估案情完整度...",
        "human_confirm": "正在处理您的确认...",
        "statute_retrieval": "正在检索相关法条...",
        "statute_confirm": "正在处理法条确认...",
        "case_search": "正在检索相关案例...",
        "case_confirm": "正在处理案例确认...",
        "document_generation": "正在生成法律文书...",
        "document_scoring": "正在评估文书质量...",
        "document_confirm": "正在处理文书确认...",
        "completed": "正在生成咨询总结...",
    }
    return messages.get(phase, "处理中...")


def _get_next_phase(next_action: str) -> str:
    """从 next_action 推断下一阶段"""
    mapping = {
        "proceed_to_complete": "completed",
        "proceed_to_case_search": "case_search",
        "proceed_to_document": "document_generation",
        "proceed_to_statute": "statute_retrieval",
    }
    return mapping.get(next_action, "unknown")


def _get_phase_update_data(state: dict, new_phase: str) -> dict:
    """获取阶段切换时的附加数据"""
    data = {"message": f"进入 {new_phase} 阶段"}

    if new_phase == "statute_retrieval":
        data["intake_score"] = state.get("intake_score", 0)
        data["message"] = f"✅ 案情确认完成（评分：{state.get('intake_score', 0):.0f}/100），开始检索法条..."

    elif new_phase == "case_search":
        data["statutes_count"] = len(state.get("retrieved_statutes", []))
        data["message"] = f"✅ 法条确认完成（{data['statutes_count']} 条），开始检索案例..."

    elif new_phase == "document_generation":
        data["cases_count"] = len(state.get("retrieved_cases", []))
        data["message"] = f"✅ 案例确认完成（{data['cases_count']} 个），开始生成文书..."

    elif new_phase == "completed":
        data["message"] = "✅ 文书确认完成，正在生成咨询总结..."

    return data

































#
# """
# WebSocket 端点 - Phase 1 完整实现
# 核心：集成 Agent Graph 流式执行 + 多轮对话状态管理
# """
# import json
# import uuid
# import asyncio
# from fastapi import APIRouter, WebSocket, WebSocketDisconnect
# from typing import Dict
#
# from app.agents.nodes.intake import intake_node, intake_scoring_node
# from app.services.redis_service import redis_service
#
# router = APIRouter()
#
#
# class ConnectionManager:
#     """WebSocket 连接管理器"""
#
#     def __init__(self):
#         self.active_connections: Dict[str, WebSocket] = {}
#         self.session_states: Dict[str, dict] = {}
#
#     async def connect(self, websocket: WebSocket, session_id: str):
#         await websocket.accept()
#         self.active_connections[session_id] = websocket
#
#     def disconnect(self, session_id: str):
#         self.active_connections.pop(session_id, None)
#
#     async def send_json(self, session_id: str, data: dict):
#         ws = self.active_connections.get(session_id)
#         if ws:
#             await ws.send_json(data)
#
#
# manager = ConnectionManager()
#
#
# @router.websocket("/chat/{session_id}")
# async def websocket_chat(websocket: WebSocket, session_id: str = None):
#     """
#     WebSocket 对话端点 - Phase 1 完整实现
#
#     多轮对话流程：
#     1. 用户发送案情描述
#     2. Agent 分析 → 追问（流式输出）
#     3. 用户补充 → Agent 再分析
#     4. 循环直到要素完整 → 专业化改写 → 评分
#     5. 评分通过 → 通知前端进入下一阶段
#
#     消息协议:
#     Client → Server:
#         {"type": "message", "content": "用户消息"}
#         {"type": "feedback", "action": "approve|reject|terminate"}
#         {"type": "ping"}
#
#     Server → Client:
#         {"type": "connected", "session_id": "...", "message": "..."}
#         {"type": "processing", "phase": "...", "message": "..."}
#         {"type": "stream_start", "phase": "..."}
#         {"type": "stream", "content": "..."}
#         {"type": "stream_end", "phase": "...", "intake_score": 0, ...}
#         {"type": "phase_update", "phase": "...", "data": {...}}
#         {"type": "error", "message": "..."}
#         {"type": "pong"}
#     """
#     session_id = session_id or str(uuid.uuid4())
#     await manager.connect(websocket, session_id)
#
#     # 初始化/恢复会话状态
#     session_state = await redis_service.get_session(session_id)
#     if not session_state:
#         session_state = {
#             "session_id": session_id,
#             "messages": [],
#             "structured_case": {},
#             "intake_retry_count": 0,
#             "phase": "intake",
#             "raw_case_description": "",
#         }
#
#     manager.session_states[session_id] = session_state
#
#     try:
#         # 发送连接确认
#         await websocket.send_json({
#             "type": "connected",
#             "session_id": session_id,
#             "message": (
#                 "您好！我是法律智能客服。请详细描述您遇到的法律问题，"
#                 "我会帮您整理案情并提供专业分析。"
#
#
#                 "💡 提示：描述越详细，分析越准确。建议包含："
#
#                 "• 事情经过（时间、地点、经过）"
#
#                 "• 涉及人员（对方是谁、什么关系）"
#
#                 "• 您的诉求（希望怎么解决）"
#             ),
#         })
#
#         while True:
#             data = await websocket.receive_text()
#             message = json.loads(data)
#             msg_type = message.get("type", "message")
#
#             if msg_type == "message":
#                 user_content = message.get("content", "").strip()
#                 if not user_content:
#                     continue
#
#                 # 记录用户消息
#                 session_state["messages"].append({
#                     "role": "user",
#                     "content": user_content,
#                 })
#
#                 # 第一条消息记录为原始案情描述
#                 user_msgs = [m for m in session_state["messages"] if m["role"] == "user"]
#                 if len(user_msgs) == 1:
#                     session_state["raw_case_description"] = user_content
#
#                 # 推送处理状态
#                 await websocket.send_json({
#                     "type": "processing",
#                     "phase": "intake",
#                     "message": "正在分析您的案情...",
#                 })
#
#                 # ===== 调用 Agent 处理 =====
#                 try:
#                     result = await _run_intake_agent(session_state)
#                 except Exception as e:
#                     await websocket.send_json({
#                         "type": "error",
#                         "message": f"AI 处理出错: {str(e)}",
#                     })
#                     continue
#
#                 # 更新会话状态
#                 session_state["structured_case"] = result.get("structured_case", {})
#                 session_state["intake_retry_count"] = result.get("intake_retry_count", 0)
#
#                 # 获取 Agent 回复
#                 agent_reply = _extract_reply(result)
#
#                 # 流式输出回复
#                 await _stream_response(websocket, agent_reply, result)
#
#                 # 记录 AI 回复
#                 session_state["messages"].append({
#                     "role": "assistant",
#                     "content": agent_reply,
#                 })
#
#                 # 持久化到 Redis
#                 await redis_service.set_session(session_id, session_state)
#
#                 # 检查是否评分通过 → 进入下一阶段
#                 intake_score = result.get("intake_score", 0)
#                 professional_desc = result.get("professional_description", "")
#
#                 if intake_score >= 80 and professional_desc:
#                     session_state["phase"] = "statute"
#                     await redis_service.set_session(session_id, session_state)
#
#                     await websocket.send_json({
#                         "type": "phase_update",
#                         "phase": "statute",
#                         "data": {
#                             "intake_score": intake_score,
#                             "professional_description": professional_desc,
#                             "message": (
#                                 f"✅ 案情采集完成（评分：{intake_score:.0f}/100）"
#
#                                 "即将进入法条检索阶段..."
#                             ),
#                         },
#                     })
#
#             elif msg_type == "feedback":
#                 action = message.get("action", "")
#                 await websocket.send_json({
#                     "type": "feedback_received",
#                     "action": action,
#                     "message": f"已收到反馈: {action}",
#                 })
#
#             elif msg_type == "ping":
#                 await websocket.send_json({"type": "pong"})
#
#     except WebSocketDisconnect:
#         manager.disconnect(session_id)
#     except Exception as e:
#         try:
#             await websocket.send_json({"type": "error", "message": str(e)})
#         except:
#             pass
#         manager.disconnect(session_id)
#
#
# async def _run_intake_agent(session_state: dict) -> dict:
#     """
#     执行案情采集 Agent
#
#     Phase 1 策略：单步执行模式
#     - 每次用户输入 → intake_node → 判断是否完整
#     - 完整 → intake_scoring_node → 评分
#     - 不完整 → 返回追问
#     """
#     # 构建 Graph State
#     graph_state = {
#         "session_id": session_state["session_id"],
#         "user_id": "user",
#         "messages": session_state["messages"],
#         "current_phase": "intake",
#         "raw_case_description": session_state.get("raw_case_description", ""),
#         "structured_case": session_state.get("structured_case"),
#         "professional_description": "",
#         "intake_score": 0,
#         "intake_retry_count": session_state.get("intake_retry_count", 0),
#         "token_usage": {},
#         "total_cost": 0,
#         "should_continue": True,
#     }
#
#     # Step 1: 案情分析 + 追问/改写
#     intake_result = await intake_node(graph_state)
#     graph_state.update(intake_result)
#
#     # Step 2: 如果有专业化描述，进行评分
#     if graph_state.get("professional_description"):
#         scoring_result = await intake_scoring_node(graph_state)
#         graph_state.update(scoring_result)
#
#     return graph_state
#
#
# def _extract_reply(result: dict) -> str:
#     """从 Agent 结果中提取回复文本"""
#     if result.get("messages"):
#         for msg in result["messages"]:
#             if isinstance(msg, dict) and msg.get("role") == "assistant":
#                 return msg["content"]
#     return result.get("professional_description", "处理中，请稍候...")
#
#
# async def _stream_response(websocket: WebSocket, text: str, result: dict):
#     """
#     流式输出回复
#
#     将完整文本按 chunk 发送，模拟打字效果
#     后续 Phase 可替换为真正的 LLM stream（yield token）
#     """
#     phase = result.get("current_phase", "intake")
#     if hasattr(phase, "value"):
#         phase = phase.value
#
#     # 流开始
#     await websocket.send_json({
#         "type": "stream_start",
#         "phase": phase,
#     })
#
#     # 逐段发送
#     chunk_size = 4
#     for i in range(0, len(text), chunk_size):
#         chunk = text[i:i + chunk_size]
#         await websocket.send_json({
#             "type": "stream",
#             "content": chunk,
#         })
#         await asyncio.sleep(0.025)  # 25ms 间隔
#
#     # 流结束
#     await websocket.send_json({
#         "type": "stream_end",
#         "phase": phase,
#         "intake_score": result.get("intake_score", 0),
#         "token_usage": result.get("token_usage", {}),
#         "total_cost": result.get("total_cost", 0),
#     })
#
