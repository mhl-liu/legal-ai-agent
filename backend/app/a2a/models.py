"""
A2A 协议消息模型

定义 Agent 间通信的标准消息格式，遵循 Google A2A Protocol。

核心概念：
- Task: 一次完整的交互任务
- Message: 任务中的消息（用户/Agent）
- Artifact: 任务产出物（文书、文件等）
- TaskState: 任务状态机

任务状态流转：
    submitted → working → input_required → working → completed
                  ↓                                      ↓
                failed                                 canceled
"""
from typing import List, Optional, Dict, Any, Literal
from pydantic import BaseModel, Field
from datetime import datetime
from enum import Enum
import uuid


# ============================================================
# 枚举定义
# ============================================================

class TaskState(str, Enum):
    """任务状态"""
    SUBMITTED = "submitted"           # 已提交，等待处理
    WORKING = "working"               # 处理中
    INPUT_REQUIRED = "input_required"  # 需要用户输入（Human-in-the-Loop）
    COMPLETED = "completed"           # 已完成
    FAILED = "failed"                 # 失败
    CANCELED = "canceled"             # 已取消


class MessageRole(str, Enum):
    """消息角色"""
    USER = "user"
    AGENT = "agent"


class PartType(str, Enum):
    """消息内容类型"""
    TEXT = "text"
    FILE = "file"
    DATA = "data"


# ============================================================
# 消息内容部分
# ============================================================

class TextPart(BaseModel):
    """文本内容"""
    type: Literal["text"] = "text"
    text: str


class FilePart(BaseModel):
    """文件内容"""
    type: Literal["file"] = "file"
    file: Dict[str, Any]  # {"name": "xxx.pdf", "mime_type": "...", "data": "base64..."}


class DataPart(BaseModel):
    """结构化数据"""
    type: Literal["data"] = "data"
    data: Dict[str, Any]


# ============================================================
# 核心消息模型
# ============================================================

class Message(BaseModel):
    """A2A 消息"""
    role: MessageRole
    parts: List[Dict[str, Any]]  # TextPart | FilePart | DataPart
    metadata: Optional[Dict[str, Any]] = None
    timestamp: str = Field(default_factory=lambda: datetime.now().isoformat())


class Artifact(BaseModel):
    """
    任务产出物

    例如：生成的法律意见书、检索到的法条列表等
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    description: Optional[str] = None
    parts: List[Dict[str, Any]]  # 内容
    metadata: Optional[Dict[str, Any]] = None
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())


class TaskStatus(BaseModel):
    """任务状态"""
    state: TaskState
    message: Optional[str] = None
    timestamp: str = Field(default_factory=lambda: datetime.now().isoformat())


class Task(BaseModel):
    """
    A2A 任务

    一次完整的 Agent 交互，包含：
    - 消息历史
    - 当前状态
    - 产出物
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: Optional[str] = None
    status: TaskStatus = TaskStatus(state=TaskState.SUBMITTED)
    messages: List[Message] = []
    artifacts: List[Artifact] = []
    metadata: Optional[Dict[str, Any]] = None
    history: List[TaskStatus] = []  # 状态变更历史
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now().isoformat())


# ============================================================
# A2A 请求/响应模型
# ============================================================

class SendTaskRequest(BaseModel):
    """
    发送任务请求

    调用方发送此请求来创建新任务或继续已有任务
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    method: Literal["tasks/send"] = "tasks/send"
    params: Dict[str, Any]
    # params 结构：
    # {
    #     "id": "task-id (可选，续接已有任务)",
    #     "skill_id": "statute_retrieval",
    #     "message": Message,
    #     "metadata": {...}
    # }


class SendTaskResponse(BaseModel):
    """发送任务响应"""
    id: str
    result: Task
    error: Optional[Dict[str, Any]] = None


class GetTaskRequest(BaseModel):
    """查询任务状态"""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    method: Literal["tasks/get"] = "tasks/get"
    params: Dict[str, str]  # {"id": "task-id"}


class GetTaskResponse(BaseModel):
    """查询任务响应"""
    id: str
    result: Task
    error: Optional[Dict[str, Any]] = None


class CancelTaskRequest(BaseModel):
    """取消任务"""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    method: Literal["tasks/cancel"] = "tasks/cancel"
    params: Dict[str, str]  # {"id": "task-id"}


class SendTaskStreamingRequest(BaseModel):
    """流式任务请求（SSE）"""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    method: Literal["tasks/sendSubscribe"] = "tasks/sendSubscribe"
    params: Dict[str, Any]


class TaskStatusUpdateEvent(BaseModel):
    """任务状态更新事件（SSE 推送）"""
    id: str
    status: TaskStatus
    final: bool = False  # 是否为最终状态


class TaskArtifactUpdateEvent(BaseModel):
    """任务产出物更新事件（SSE 推送）"""
    id: str
    artifact: Artifact


# ============================================================
# 辅助函数
# ============================================================

def create_text_message(role: MessageRole, text: str, metadata: Dict = None) -> Message:
    """快速创建文本消息"""
    return Message(
        role=role,
        parts=[{"type": "text", "text": text}],
        metadata=metadata,
    )


def create_data_message(role: MessageRole, data: Dict, text: str = "") -> Message:
    """快速创建结构化数据消息"""
    parts = []
    if text:
        parts.append({"type": "text", "text": text})
    parts.append({"type": "data", "data": data})
    return Message(role=role, parts=parts)


def create_artifact(name: str, content: str, mime_type: str = "text/plain") -> Artifact:
    """快速创建产出物"""
    return Artifact(
        name=name,
        parts=[{"type": "text", "text": content}],
        metadata={"mime_type": mime_type},
    )