# Phase 3: WebSocket Real-Time Push - Implementation Details

## 实现概述

Phase 3 在 Phase 1（数据持久化）和 Phase 2（REST API）的基础上，增加了 WebSocket 实时推送功能，为前端提供即时的状态更新和交互通知。

**设计原则：**
1. **非侵入式：** WebSocket 是可选的增强功能，不破坏现有 REST API
2. **优雅降级：** 通知函数静默失败，不影响核心业务逻辑
3. **向下兼容：** 完全兼容 Phase 1 & 2 的数据库模式和 API
4. **集中管理：** 使用 `websocket_notifier.py` 统一管理通知逻辑

---

## 架构设计

### 1. 整体架构

```
┌─────────────────┐         WebSocket          ┌──────────────────┐
│                 │ ◄──────────────────────────►│                  │
│  Frontend       │                             │  Backend         │
│  (Vue.js)       │         REST API            │  (FastAPI)       │
│                 │ ◄──────────────────────────►│                  │
└─────────────────┘                             └──────────────────┘
        │                                                 │
        │                                                 │
        ├─ WebSocket Client                              ├─ WebSocket Router
        │  · 连接管理                                     │  · ConnectionManager
        │  · 事件监听                                     │  · websocket.py
        │  · 重连机制                                     │
        │                                                 ├─ WebSocket Notifier
        └─ HTTP Client                                    │  · websocket_notifier.py
           · 会话管理                                     │  · 通知函数
           · 消息发送                                     │
                                                          ├─ Agent Nodes
                                                          │  · intake.py
                                                          │  · scoring.py
                                                          │  · human_confirm.py
                                                          │  · document_generation.py
                                                          │
                                                          └─ Database
                                                             · PostgreSQL
                                                             · Session/Message 模型
```

### 2. 模块职责

| 模块 | 职责 | 依赖 |
|------|------|------|
| `websocket.py` | WebSocket 端点、连接管理、消息路由 | `ConnectionManager`, `GraphExecutor` |
| `websocket_notifier.py` | 通知助手（供 Agent 节点调用） | `ConnectionManager` |
| Agent Nodes | 业务逻辑执行、调用通知函数 | `websocket_notifier` |
| `ConnectionManager` | WebSocket 连接池、消息发送 | 无 |

---

## 核心组件实现

### 1. ConnectionManager（连接管理器）

**位置：** `app/api/websocket.py`

**功能：**
- 管理所有活跃的 WebSocket 连接
- 维护会话状态（内存 + PostgreSQL）
- 提供 `send_json` 方法供通知函数调用

**实现：**
```python
class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}  # session_id → WebSocket
        self.session_states: Dict[str, dict] = {}           # session_id → state

    async def connect(self, websocket: WebSocket, session_id: str):
        """接受 WebSocket 连接"""
        await websocket.accept()
        self.active_connections[session_id] = websocket

    def disconnect(self, session_id: str):
        """断开连接"""
        self.active_connections.pop(session_id, None)

    async def send_json(self, session_id: str, data: dict):
        """发送 JSON 消息到指定会话"""
        ws = self.active_connections.get(session_id)
        if ws:
            try:
                await ws.send_json(data)
            except Exception as e:
                logger.warning(f"发送消息失败: {e}")

    def is_connected(self, session_id: str) -> bool:
        """检查会话是否已连接"""
        return session_id in self.active_connections
```

**全局实例：**
```python
manager = ConnectionManager()

# 设置到 websocket_notifier 模块
from app.api import websocket_notifier
websocket_notifier.set_manager(manager)
```

---

### 2. websocket_notifier（通知助手）

**位置：** `app/api/websocket_notifier.py`

**设计目的：**
- 解耦业务逻辑和 WebSocket 通信
- Agent 节点无需直接操作 WebSocket
- 集中处理通知失败（静默降级）

**核心函数：**

#### 2.1 `send_phase_change` - 阶段切换通知

```python
async def send_phase_change(
    session_id: str,
    from_phase: str,
    to_phase: str,
    data: Optional[Dict[str, Any]] = None
):
    """
    发送阶段切换通知
    
    触发时机：
    - intake → human_confirm
    - human_confirm → statute_retrieval
    - scoring 完成 → 下一阶段
    """
    if not _manager or not _manager.is_connected(session_id):
        logger.debug(f"WebSocket 未连接，跳过通知")
        return
    
    await _manager.send_json(session_id, {
        "type": "phase_change",
        "from": from_phase,
        "to": to_phase,
        "data": data or {},
    })
```

**使用示例（在 Agent 节点中）：**
```python
from app.api import websocket_notifier

# Intake 节点结束后
await websocket_notifier.send_phase_change(
    session_id=state["session_id"],
    from_phase="intake",
    to_phase="human_confirm",
    data={"intake_score": 85}
)
```

#### 2.2 `send_awaiting_confirm` - 等待确认通知

```python
async def send_awaiting_confirm(
    session_id: str,
    phase: str,
    data: Dict[str, Any],
):
    """
    发送等待确认通知（HITL）
    
    触发时机：
    - human_confirm 节点等待用户确认
    - statute_confirm 等待法条确认
    - case_confirm 等待案例确认
    - document_confirm 等待文书确认
    """
    if not _manager or not _manager.is_connected(session_id):
        logger.debug(f"WebSocket 未连接，跳过通知")
        return
    
    await _manager.send_json(session_id, {
        "type": "awaiting_confirm",
        "phase": phase,
        "data": data,
    })
```

**使用示例：**
```python
# Human_confirm 节点
await websocket_notifier.send_awaiting_confirm(
    session_id=state["session_id"],
    phase="human_confirm",
    data={
        "structured_case": state["structured_case"],
        "actions": ["approve", "reject"],
        "message": "请确认以上案情摘要是否准确"
    }
)
```

#### 2.3 `send_message` - 普通消息推送

```python
async def send_message(
    session_id: str,
    content: str,
    phase: str,
    metadata: Optional[Dict[str, Any]] = None,
):
    """
    发送普通消息推送
    
    触发时机：
    - Intake 节点生成追问
    - Document_generation 节点文书生成完成
    - 任何需要实时推送文本内容的场景
    """
    if not _manager or not _manager.is_connected(session_id):
        logger.debug(f"WebSocket 未连接，跳过通知")
        return
    
    await _manager.send_json(session_id, {
        "type": "message",
        "content": content,
        "phase": phase,
        "metadata": metadata or {},
    })
```

#### 2.4 `send_processing` - 处理中通知

```python
async def send_processing(
    session_id: str,
    phase: str,
    message: str,
):
    """
    发送处理中通知
    
    触发时机：
    - Document_generation 节点开始生成文书
    - 任何耗时操作开始前
    """
    # 实现类似 send_message
```

#### 2.5 `send_error` - 错误通知

```python
async def send_error(
    session_id: str,
    message: str,
    recoverable: bool = True,
):
    """
    发送错误通知
    
    触发时机：
    - Agent 执行失败
    - LLM 调用超时
    - 数据库操作异常
    """
    # 实现类似 send_message
```

---

### 3. Agent 节点集成

#### 3.1 Intake 节点

**文件：** `app/agents/nodes/intake.py`

**集成点：**
1. **追问时推送消息：**
```python
# 生成追问后
followup_question = llm_response["content"]

# 推送追问消息
await websocket_notifier.send_message(
    session_id=state["session_id"],
    content=followup_question,
    phase="intake",
)
```

2. **进入确认阶段推送阶段切换：**
```python
# Intake 完成，进入 human_confirm
await websocket_notifier.send_phase_change(
    session_id=state["session_id"],
    from_phase="intake",
    to_phase="human_confirm",
    data={"intake_score": state["intake_score"]}
)
```

#### 3.2 Scoring 节点

**文件：** `app/agents/nodes/scoring.py`

**集成点：**
```python
# 评分完成后
await websocket_notifier.send_phase_change(
    session_id=state["session_id"],
    from_phase="scoring",
    to_phase="human_confirm",
    data={
        "intake_score": intake_score,
        "professional_description": state["professional_description"]
    }
)
```

#### 3.3 Human_confirm 节点

**文件：** `app/agents/nodes/human_confirm.py`

**集成点：**
1. **等待确认时：**
```python
# 发送等待确认通知
await websocket_notifier.send_awaiting_confirm(
    session_id=state["session_id"],
    phase="human_confirm",
    data={
        "structured_case": state["structured_case"],
        "professional_description": state["professional_description"],
        "intake_score": state["intake_score"],
        "actions": ["approve", "reject"],
        "message": "请确认以上案情摘要是否准确"
    }
)
```

2. **用户确认后：**
```python
# 用户确认，进入下一阶段
await websocket_notifier.send_phase_change(
    session_id=state["session_id"],
    from_phase="human_confirm",
    to_phase="statute_retrieval",
    data={}
)
```

#### 3.4 Document_generation 节点

**文件：** `app/agents/nodes/document_generation.py`

**集成点：**
1. **开始生成文书：**
```python
# 推送处理中通知
await websocket_notifier.send_processing(
    session_id=state["session_id"],
    phase="document_generation",
    message="正在生成法律文书..."
)
```

2. **文书生成完成：**
```python
# 推送文书内容
await websocket_notifier.send_message(
    session_id=state["session_id"],
    content=f"文书已生成，类型：{document_type}",
    phase="document_generation",
    metadata={"document_type": document_type}
)

# 进入评分阶段
await websocket_notifier.send_phase_change(
    session_id=state["session_id"],
    from_phase="document_generation",
    to_phase="document_scoring",
    data={"document_type": document_type}
)
```

---

### 4. WebSocket 端点

**文件：** `app/api/websocket.py`

**路由：** `@router.websocket("/ws/{session_id}")`

**主要流程：**

```python
@router.websocket("/ws/{session_id}")
async def websocket_chat(websocket: WebSocket, session_id: str):
    # 1. 接受连接
    await manager.connect(websocket, session_id)
    
    # 2. 初始化/恢复会话状态
    graph_state = await _init_or_recover_state(session_id, user_id)
    manager.session_states[session_id] = graph_state
    
    # 3. 发送连接确认
    await websocket.send_json({
        "type": "connected",
        "session_id": session_id,
        "phase": current_phase,
        "message": _get_welcome_message(current_phase),
    })
    
    # 4. 消息循环
    while True:
        data = await websocket.receive_text()
        message = json.loads(data)
        msg_type = message.get("type", "message")
        
        if msg_type == "message":
            await _handle_message(websocket, session_id, user_id, message, graph_state)
        elif msg_type == "confirm":
            await _handle_confirm(websocket, session_id, user_id, message, graph_state)
        elif msg_type == "ping":
            await websocket.send_json({"type": "pong"})
    
    # 5. 断开连接时持久化状态
    except WebSocketDisconnect:
        manager.disconnect(session_id)
        await _persist_state(session_id, graph_state)
```

**消息处理器：**

```python
async def _handle_message(
    websocket: WebSocket,
    session_id: str,
    user_id: str,
    message: dict,
    graph_state: dict,
):
    """处理用户普通消息"""
    user_content = message.get("content", "").strip()
    
    # 推送处理状态
    await websocket.send_json({
        "type": "processing",
        "phase": current_phase,
        "message": _get_processing_message(current_phase),
    })
    
    # 调用 GraphExecutor
    executor = get_graph_executor()
    
    if not graph_state.get("messages"):
        # 首次运行
        result = await executor.run(graph_state, session_id)
    else:
        # 续跑
        result = await executor.resume(graph_state, user_content, session_id)
    
    # 更新状态
    graph_state.update(result)
    manager.session_states[session_id] = graph_state
    
    # 处理结果（流式输出、阶段切换等）
    await _process_graph_result(websocket, session_id, user_id, graph_state)
```

**确认处理器：**

```python
async def _handle_confirm(
    websocket: WebSocket,
    session_id: str,
    user_id: str,
    message: dict,
    graph_state: dict,
):
    """处理用户确认操作"""
    action = message.get("action", "")  # approve, reject, remove, add, skip
    data = message.get("data", {})
    
    # 根据操作构造用户消息
    if action == "approve":
        user_content = "确认"
    elif action == "reject":
        modification = data.get("modification", "")
        user_content = f"修改：{modification}"
    # ... 其他操作
    
    # 当作普通消息处理（Graph 节点会根据内容判断意图）
    await _handle_message(websocket, session_id, user_id, {"content": user_content}, graph_state)
```

---

### 5. 流式输出

**实现：** `_stream_response` 函数

**功能：** 模拟打字效果，逐字推送 Agent 回复

```python
async def _stream_response(websocket: WebSocket, text: str, phase: str):
    # 1. 流开始
    await websocket.send_json({"type": "stream_start", "phase": phase})
    
    # 2. 逐段发送
    chunk_size = 4
    for i in range(0, len(text), chunk_size):
        chunk = text[i:i + chunk_size]
        await websocket.send_json({"type": "stream", "content": chunk})
        await asyncio.sleep(0.02)  # 20ms 间隔
    
    # 3. 流结束
    await websocket.send_json({
        "type": "stream_end",
        "phase": phase,
        "metadata": {"content_length": len(text), ...}
    })
```

**后续优化：** 替换为真正的 LLM streaming（OpenAI `stream=True`）

---

### 6. 状态持久化

#### 6.1 初始化/恢复状态

```python
async def _init_or_recover_state(session_id: str, user_id: str) -> dict:
    """从 PostgreSQL 恢复会话状态"""
    try:
        from app.core.database import get_db_session
        from app.models import Session, Message
        
        async with get_db_session() as db:
            # 查询会话
            session = await db.get(Session, session_id)
            
            if session:
                # 查询消息历史
                messages = await db.execute(
                    select(Message)
                    .where(Message.session_id == session_id)
                    .order_by(Message.created_at.asc())
                )
                
                return {
                    "session_id": session_id,
                    "user_id": str(session.user_id),
                    "messages": [{"role": m.role, "content": m.content} for m in messages],
                    "current_phase": session.current_phase,
                    # ... 其他字段
                }
    except Exception as e:
        logger.debug(f"数据库状态恢复跳过: {e}")
    
    # 新会话
    return {"session_id": session_id, "messages": [], ...}
```

#### 6.2 持久化状态

```python
async def _persist_state(session_id: str, state: dict):
    """断线时保存状态到 PostgreSQL"""
    try:
        async with get_db_session() as db:
            session = await db.get(Session, session_id)
            
            if session:
                session.current_phase = state.get("current_phase")
                session.intake_score = state.get("intake_score")
                session.document_score = state.get("document_score")
                await db.commit()
    except Exception as e:
        logger.warning(f"状态持久化失败: {e}")
```

---

## 错误处理

### 1. WebSocket 断开

**策略：** 客户端重连（3 次重试）

```python
# 服务器端
except WebSocketDisconnect:
    manager.disconnect(session_id)
    await _persist_state(session_id, graph_state)  # 保存状态
```

**客户端实现：** 见 `PHASE3_README.md` 中的重连机制示例

### 2. 通知发送失败

**策略：** 静默降级，记录日志但不抛出异常

```python
async def send_json(self, session_id: str, data: dict):
    ws = self.active_connections.get(session_id)
    if ws:
        try:
            await ws.send_json(data)
        except Exception as e:
            logger.warning(f"发送消息失败: {e}")  # 仅记录，不抛出
```

### 3. Agent 执行异常

**策略：** 发送 `error` 事件给前端

```python
try:
    result = await executor.run(graph_state, session_id)
except Exception as e:
    logger.error("Graph 执行失败", error=str(e))
    await websocket.send_json({
        "type": "error",
        "message": f"AI 处理出错: {str(e)[:100]}",
        "recoverable": True,
    })
```

---

## 性能优化

### 1. 连接管理

- **内存字典：** `active_connections` 和 `session_states` 存储在内存中，访问速度快
- **状态持久化：** 仅在断开连接时写入数据库，减少 I/O

### 2. 消息发送

- **异步发送：** 使用 `asyncio.create_task` 并行发送多个通知
- **失败静默：** 发送失败不阻塞主流程

### 3. 流式输出

- **小块传输：** 每 4 个字符一个 chunk，平衡流畅度和网络开销
- **间隔控制：** 20ms 间隔，模拟人类打字速度

---

## 测试验证

### 1. 单元测试

**覆盖范围：**
- ConnectionManager 连接/断开/发送
- websocket_notifier 各函数（模拟 manager）
- 消息处理器（_handle_message、_handle_confirm）

### 2. 集成测试

**测试脚本：** `test_phase3.py`

**测试用例：**
1. 创建会话（REST API）
2. WebSocket 连接/断开
3. 发送用户消息并接收实时事件
4. 发送确认动作
5. Ping-Pong 心跳
6. 重连机制（3 次重试）

**运行方式：**
```bash
docker-compose exec backend python test_phase3.py
```

### 3. 手动测试

使用 `wscat` 工具：
```bash
npm install -g wscat
wscat -c ws://localhost:8000/ws/{session_id}
```

---

## 与 Phase 1 & 2 的兼容性

### 1. 数据库模式（Phase 1）

- **Session 模型：** WebSocket 使用相同的 `Session` 表，读取 `current_phase`、`intake_score` 等字段
- **Message 模型：** WebSocket 查询消息历史，恢复多轮对话
- **Guest 用户：** 支持 `is_guest=True` 的会话

### 2. REST API（Phase 2）

- **POST /api/v1/sessions：** 创建会话后返回 `ws_url`
- **POST /api/v1/sessions/{id}/messages：** 仍然可用，WebSocket 是可选增强
- **GET /api/v1/sessions/{id}：** 查询会话状态（WebSocket 连接中也可调用）

### 3. PostgreSQL Checkpointer

- **LangGraph 状态持久化：** WebSocket 与 `PostgresSaver` 无缝集成
- **断线恢复：** 重连后从数据库恢复 Graph 状态

---

## 常见问题

### Q1: 为什么不直接在 Agent 节点中操作 WebSocket？

**原因：**
1. **解耦：** 业务逻辑不应依赖通信层
2. **测试：** 单元测试时无需启动 WebSocket 服务器
3. **可选：** WebSocket 未连接时，Agent 逻辑不受影响

### Q2: 为什么使用内存字典而非 Redis？

**原因：**
1. **MVP 优先：** Phase 3 目标是快速上线，Redis 是 Phase 6+（扩展性）的任务
2. **状态持久化：** 断线时会保存到 PostgreSQL，重连后可恢复
3. **单实例场景：** 当前部署为单 Docker 容器，内存字典足够

**后续优化：** Phase 6+ 引入 Redis Pub/Sub 支持多实例

### Q3: 如何处理长时间无活动的连接？

**当前策略：**
- **Ping-Pong 心跳：** 客户端定时发送 `{"type": "ping"}`，服务器回复 `{"type": "pong"}`
- **超时断开：** 未实现（Phase 3 跳过），后续可添加 `idle_timeout`

---

## 后续优化方向

### Phase 4+

1. **真正的 LLM Streaming：** 替换 `_stream_response` 为 OpenAI `stream=True`
2. **心跳超时检测：** 30s 无 ping 自动断开
3. **连接池监控：** 活跃连接数、消息吞吐量统计
4. **Redis Pub/Sub：** 支持多实例部署（水平扩展）

---

## 附录

### A. 完整消息协议

见 `PHASE3_README.md` 中的「消息协议」章节

### B. 事件流示例

见 `PHASE3_README.md` 中的「事件流示例」章节

### C. 相关文件清单

- `app/api/websocket.py` - WebSocket 端点
- `app/api/websocket_notifier.py` - 通知助手
- `app/agents/nodes/intake.py` - Intake 节点（集成 WS）
- `app/agents/nodes/scoring.py` - Scoring 节点（集成 WS）
- `app/agents/nodes/human_confirm.py` - Human_confirm 节点（集成 WS）
- `app/agents/nodes/document_generation.py` - Document_generation 节点（集成 WS）
- `test_phase3.py` - Phase 3 测试脚本
- `main.py` - 注册 WebSocket 路由

---

**文档版本：** v1.0  
**最后更新：** Phase 3 实现完成  
**维护者：** Legal AI Agent 开发团队
