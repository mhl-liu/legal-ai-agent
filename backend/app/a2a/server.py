
"""
A2A Server - HTTP 端点

实现 A2A 协议的服务端，处理来自其他 Agent 的请求。

端点：
    GET  /.well-known/agent.json    → Agent Card（服务发现）
    POST /a2a                       → 任务处理（JSON-RPC 风格）
    GET  /a2a/tasks/{task_id}       → 查询任务状态
    POST /a2a/tasks/{task_id}/cancel → 取消任务
    GET  /a2a/stream/{task_id}      → SSE 流式订阅

使用方式：
    在 main.py 中注册路由：
        from app.a2a.server import a2a_router
        app.include_router(a2a_router)
"""
import asyncio
import json
import uuid
from typing import Dict, Optional
from datetime import datetime

from fastapi import APIRouter, Request, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse, StreamingResponse

from app.a2a.agent_card import get_agent_card
from app.a2a.models import (
    Task, TaskState, TaskStatus, Message, MessageRole,
    Artifact, SendTaskRequest, SendTaskResponse,
    GetTaskResponse, TaskStatusUpdateEvent, TaskArtifactUpdateEvent,
    create_text_message, create_data_message, create_artifact,
)
from app.a2a.task_executor import TaskExecutor
from app.core.logger import get_logger

logger = get_logger("a2a.server")

# ============================================================
# 路由
# ============================================================

a2a_router = APIRouter(tags=["A2A Protocol"])

# 内存中的任务存储（生产环境应该用 Redis/PostgreSQL）
_tasks: Dict[str, Task] = {}
_task_events: Dict[str, asyncio.Queue] = {}  # SSE 事件队列

# 任务执行器
_executor = TaskExecutor()


# ============================================================
# Agent Card 端点（服务发现）
# ============================================================

@a2a_router.get("/.well-known/agent.json")
async def get_agent_card_endpoint(request: Request):
    """
    返回 Agent Card

    其他 Agent 通过此端点发现本 Agent 的能力和交互方式。
    """
    base_url = str(request.base_url).rstrip("/")
    card = get_agent_card(base_url=base_url)
    return JSONResponse(content=card.model_dump())


# ============================================================
# 任务处理端点（核心）
# ============================================================

@a2a_router.post("/a2a")
async def handle_a2a_request(request: Request, background_tasks: BackgroundTasks):
    """
    A2A 主端点 - JSON-RPC 风格

    支持的 method：
    - tasks/send: 发送/创建任务
    - tasks/get: 查询任务
    - tasks/cancel: 取消任务
    - tasks/sendSubscribe: 流式任务（返回 SSE）
    """
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    method = body.get("method", "")
    params = body.get("params", {})
    request_id = body.get("id", str(uuid.uuid4()))

    logger.info(f"A2A 请求: method={method}, request_id={request_id}")

    # 路由到对应处理器
    if method == "tasks/send":
        return await _handle_send_task(request_id, params, background_tasks)
    elif method == "tasks/get":
        return await _handle_get_task(request_id, params)
    elif method == "tasks/cancel":
        return await _handle_cancel_task(request_id, params)
    elif method == "tasks/sendSubscribe":
        return await _handle_send_subscribe(request_id, params, background_tasks)
    else:
        return JSONResponse(
            status_code=400,
            content={
                "id": request_id,
                "error": {"code": -32601, "message": f"Unknown method: {method}"},
            },
        )


# ============================================================
# tasks/send 处理
# ============================================================

async def _handle_send_task(
    request_id: str,
    params: Dict,
    background_tasks: BackgroundTasks,
) -> JSONResponse:
    """
    处理 tasks/send 请求

    params:
        id: 任务 ID（可选，不传则创建新任务）
        skill_id: 要调用的技能
        message: 用户消息
        metadata: 附加信息
    """
    task_id = params.get("id", str(uuid.uuid4()))
    skill_id = params.get("skill_id", "full_pipeline")
    message_data = params.get("message", {})
    metadata = params.get("metadata", {})

    # 获取或创建任务
    if task_id in _tasks:
        task = _tasks[task_id]
    else:
        task = Task(
            id=task_id,
            metadata={"skill_id": skill_id, **metadata},
        )
        _tasks[task_id] = task
        _task_events[task_id] = asyncio.Queue()

    # 添加用户消息
    if message_data:
        user_message = Message(
            role=MessageRole.USER,
            parts=message_data.get("parts", [{"type": "text", "text": str(message_data)}]),
            metadata=message_data.get("metadata"),
        )
        task.messages.append(user_message)

    # 更新状态为 working
    _update_task_status(task, TaskState.WORKING, "任务处理中...")

    # 后台执行任务
    background_tasks.add_task(_execute_task, task, skill_id)

    return JSONResponse(content={
        "id": request_id,
        "result": task.model_dump(),
    })


# ============================================================
# tasks/get 处理
# ============================================================

async def _handle_get_task(request_id: str, params: Dict) -> JSONResponse:
    """查询任务状态"""
    task_id = params.get("id", "")

    if task_id not in _tasks:
        return JSONResponse(
            status_code=404,
            content={
                "id": request_id,
                "error": {"code": -32602, "message": f"Task not found: {task_id}"},
            },
        )

    task = _tasks[task_id]
    return JSONResponse(content={
        "id": request_id,
        "result": task.model_dump(),
    })


# ============================================================
# tasks/cancel 处理
# ============================================================

async def _handle_cancel_task(request_id: str, params: Dict) -> JSONResponse:
    """取消任务"""
    task_id = params.get("id", "")

    if task_id not in _tasks:
        return JSONResponse(
            status_code=404,
            content={
                "id": request_id,
                "error": {"code": -32602, "message": f"Task not found: {task_id}"},
            },
        )

    task = _tasks[task_id]
    _update_task_status(task, TaskState.CANCELED, "任务已取消")

    return JSONResponse(content={
        "id": request_id,
        "result": task.model_dump(),
    })


# ============================================================
# tasks/sendSubscribe 处理（SSE 流式）
# ============================================================

async def _handle_send_subscribe(
    request_id: str,
    params: Dict,
    background_tasks: BackgroundTasks,
) -> StreamingResponse:
    """
    流式任务 - 通过 SSE 推送状态更新和产出物

    客户端通过 EventSource 订阅：
        const es = new EventSource('/a2a/stream/task-id');
        es.onmessage = (e) => console.log(JSON.parse(e.data));
    """
    task_id = params.get("id", str(uuid.uuid4()))
    skill_id = params.get("skill_id", "full_pipeline")
    message_data = params.get("message", {})
    metadata = params.get("metadata", {})

    # 创建任务
    task = Task(
        id=task_id,
        metadata={"skill_id": skill_id, **metadata},
    )
    _tasks[task_id] = task
    _task_events[task_id] = asyncio.Queue()

    # 添加用户消息
    if message_data:
        user_message = Message(
            role=MessageRole.USER,
            parts=message_data.get("parts", [{"type": "text", "text": str(message_data)}]),
        )
        task.messages.append(user_message)

    # 更新状态
    _update_task_status(task, TaskState.WORKING, "任务处理中...")

    # 后台执行
    background_tasks.add_task(_execute_task, task, skill_id)

    # 返回 SSE 流
    return StreamingResponse(
        _sse_generator(task_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@a2a_router.get("/a2a/stream/{task_id}")
async def stream_task_events(task_id: str):
    """SSE 端点 - 订阅任务事件"""
    if task_id not in _tasks:
        raise HTTPException(status_code=404, detail=f"Task not found: {task_id}")

    return StreamingResponse(
        _sse_generator(task_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )


# ============================================================
# REST 风格端点（补充）
# ============================================================

@a2a_router.get("/a2a/tasks/{task_id}")
async def get_task_rest(task_id: str):
    """REST 风格查询任务"""
    if task_id not in _tasks:
        raise HTTPException(status_code=404, detail=f"Task not found: {task_id}")
    return _tasks[task_id].model_dump()


@a2a_router.post("/a2a/tasks/{task_id}/cancel")
async def cancel_task_rest(task_id: str):
    """REST 风格取消任务"""
    if task_id not in _tasks:
        raise HTTPException(status_code=404, detail=f"Task not found: {task_id}")

    task = _tasks[task_id]
    _update_task_status(task, TaskState.CANCELED, "任务已取消")
    return task.model_dump()


@a2a_router.get("/a2a/tasks")
async def list_tasks(limit: int = 20, status: Optional[str] = None):
    """列出所有任务"""
    tasks = list(_tasks.values())

    if status:
        tasks = [t for t in tasks if t.status.state.value == status]

    # 按时间倒序
    tasks.sort(key=lambda t: t.updated_at, reverse=True)

    return {
        "total": len(tasks),
        "tasks": [t.model_dump() for t in tasks[:limit]],
    }


# ============================================================
# 内部辅助函数
# ============================================================

def _update_task_status(task: Task, state: TaskState, message: str = ""):
    """更新任务状态"""
    new_status = TaskStatus(state=state, message=message)
    task.history.append(task.status)
    task.status = new_status
    task.updated_at = datetime.now().isoformat()

    # 推送 SSE 事件
    if task.id in _task_events:
        event = TaskStatusUpdateEvent(
            id=task.id,
            status=new_status,
            final=state in [TaskState.COMPLETED, TaskState.FAILED, TaskState.CANCELED],
        )
        try:
            _task_events[task.id].put_nowait(event.model_dump())
        except asyncio.QueueFull:
            pass

    logger.info(f"Task {task.id}: {state.value} - {message}")


def _add_artifact(task: Task, artifact: Artifact):
    """添加产出物"""
    task.artifacts.append(artifact)
    task.updated_at = datetime.now().isoformat()

    # 推送 SSE 事件
    if task.id in _task_events:
        event = TaskArtifactUpdateEvent(id=task.id, artifact=artifact)
        try:
            _task_events[task.id].put_nowait(event.model_dump())
        except asyncio.QueueFull:
            pass


async def _execute_task(task: Task, skill_id: str):
    """
    后台执行任务

    根据 skill_id 路由到对应的执行逻辑
    """
    try:
        result = await _executor.execute(task, skill_id)

        # 添加 Agent 回复消息
        if result.get("message"):
            agent_message = create_text_message(
                role=MessageRole.AGENT,
                text=result["message"],
            )
            task.messages.append(agent_message)

        # 添加产出物
        if result.get("artifacts"):
            for art_data in result["artifacts"]:
                artifact = create_artifact(
                    name=art_data["name"],
                    content=art_data["content"],
                    mime_type=art_data.get("mime_type", "text/plain"),
                )
                _add_artifact(task, artifact)

        # 判断是否需要用户输入
        if result.get("needs_input"):
            _update_task_status(
                task, TaskState.INPUT_REQUIRED,
                result.get("input_prompt", "需要补充信息"),
            )
        else:
            _update_task_status(task, TaskState.COMPLETED, "任务完成")

    except Exception as e:
        logger.error(f"Task {task.id} 执行失败: {e}")
        _update_task_status(task, TaskState.FAILED, f"执行失败: {str(e)}")


async def _sse_generator(task_id: str):
    """SSE 事件生成器"""
    queue = _task_events.get(task_id)
    if not queue:
        yield f"data: {json.dumps({'error': 'Task not found'})}"
        return

    while True:
        try:
            event = await asyncio.wait_for(queue.get(), timeout=30)
            yield f"data: {json.dumps(event, ensure_ascii=False)}"

            # 如果是最终状态，结束流
            if event.get("final"):
                break
        except asyncio.TimeoutError:
            # 心跳
            yield f": heartbeat"
        except Exception:
            break
