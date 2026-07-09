
"""
A2A (Agent-to-Agent) 协议模块

实现 Google A2A Protocol，使本 Agent 可以被其他 Agent 发现和调用。

模块结构：
    app/a2a/
    ├── __init__.py          # 本文件
    ├── agent_card.py        # Agent Card（服务发现）
    ├── models.py            # A2A 协议消息模型
    ├── server.py            # A2A Server（HTTP 端点）
    └── task_executor.py     # 任务执行器（对接内部 Graph）

注册方式（在 main.py 中）：
    from app.a2a import a2a_router
    app.include_router(a2a_router)

服务发现：
    GET /.well-known/agent.json

任务交互：
    POST /a2a  (JSON-RPC)
    GET  /a2a/tasks/{task_id}
    GET  /a2a/stream/{task_id}  (SSE)
"""
from app.a2a.server import a2a_router
from app.a2a.agent_card import get_agent_card, AgentCard
from app.a2a.models import (
    Task, TaskState, TaskStatus, Message, MessageRole,
    Artifact, SendTaskRequest, SendTaskResponse,
    create_text_message, create_data_message, create_artifact,
)
from app.a2a.task_executor import TaskExecutor

__all__ = [
    "a2a_router",
    "get_agent_card",
    "AgentCard",
    "Task",
    "TaskState",
    "TaskStatus",
    "Message",
    "MessageRole",
    "Artifact",
    "TaskExecutor",
    "SendTaskRequest",
    "SendTaskResponse",
    "create_text_message",
    "create_data_message",
    "create_artifact",
]
