# Phase 3: WebSocket Real-Time Push - Architecture

## 系统架构概览

Phase 3 WebSocket 实时推送架构在 Phase 1（数据持久化）和 Phase 2（REST API）的基础上，增加了实时通信层。

```
┌────────────────────────────────────────────────────────────────────────┐
│                          Frontend (Vue.js)                             │
├────────────────────────────────────────────────────────────────────────┤
│  WebSocket Client              │         HTTP Client (Axios)           │
│  · 连接管理                     │         · 会话创建                     │
│  · 事件监听                     │         · 消息发送（备用）              │
│  · 重连机制 (3 次重试)         │         · 状态查询                     │
└──────────┬────────────────────┴──────────────────┬─────────────────────┘
           │ WebSocket                             │ HTTP/REST
           │ (ws://host:8000/ws/{session_id})     │ (http://host:8000/api/v1/*)
           │                                       │
┌──────────▼───────────────────────────────────────▼─────────────────────┐
│                       Backend (FastAPI)                                │
├────────────────────────────────────────────────────────────────────────┤
│  WebSocket Router          │         REST API Router                   │
│  (/ws/{session_id})        │         (/api/v1/*)                       │
│                            │                                           │
│  ConnectionManager         │         Session/Message Handlers          │
│  · active_connections      │         · create_session                  │
│  · session_states          │         · send_message                    │
│  · send_json()             │         · get_session                     │
│                            │         · list_sessions                   │
└────────────┬───────────────┴──────────────────┬────────────────────────┘
             │                                  │
             │                                  │
┌────────────▼──────────────────────────────────▼────────────────────────┐
│                       WebSocket Notifier                               │
│                  (websocket_notifier.py)                               │
├────────────────────────────────────────────────────────────────────────┤
│  · send_phase_change()        (阶段切换通知)                           │
│  · send_awaiting_confirm()    (等待确认通知)                           │
│  · send_message()             (普通消息推送)                           │
│  · send_processing()          (处理中通知)                             │
│  · send_error()               (错误通知)                               │
└────────────┬───────────────────────────────────────────────────────────┘
             │ (被 Agent 节点调用)
             │
┌────────────▼───────────────────────────────────────────────────────────┐
│                       Agent Nodes (LangGraph)                          │
├────────────────────────────────────────────────────────────────────────┤
│  intake_node               │  human_confirm_node                       │
│  · 案情分析                 │  · 等待用户确认                            │
│  · 追问生成                 │  · 发送 awaiting_confirm                  │
│  · 推送 message            │  · 确认后推送 phase_change                │
│                            │                                           │
│  scoring_node              │  document_generation_node                 │
│  · 案情评分                 │  · 文书生成                               │
│  · 推送 phase_change       │  · 推送 processing                        │
│                            │  · 完成后推送 message + phase_change      │
└────────────┬───────────────────────────────────────────────────────────┘
             │
             │
┌────────────▼───────────────────────────────────────────────────────────┐
│                       Data Layer (PostgreSQL)                          │
├────────────────────────────────────────────────────────────────────────┤
│  Sessions Table            │  Messages Table                           │
│  · session_id (PK)         │  · message_id (PK)                        │
│  · user_id                 │  · session_id (FK)                        │
│  · is_guest                │  · role (user/assistant)                  │
│  · current_phase           │  · content                                │
│  · intake_score            │  · created_at                             │
│  · document_score          │                                           │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 核心组件关系图

### 1. WebSocket 连接生命周期

```
[客户端]                [ConnectionManager]              [Agent Nodes]
   │                           │                               │
   ├─ connect() ──────────────►│                               │
   │   ws://host/ws/{id}       │                               │
   │                           │                               │
   │◄─── connected ────────────┤                               │
   │   {type: "connected"}     │                               │
   │                           │                               │
   ├─ message ────────────────►│                               │
   │   {type: "message"}       │                               │
   │                           │                               │
   │                           ├─ 调用 GraphExecutor ─────────►│
   │                           │                               │
   │                           │◄─ 调用 websocket_notifier ────┤
   │                           │   send_processing()           │
   │                           │                               │
   │◄─── processing ───────────┤                               │
   │   {type: "processing"}    │                               │
   │                           │                               │
   │                           │◄─ 调用 websocket_notifier ────┤
   │                           │   send_message()              │
   │                           │                               │
   │◄─── message ──────────────┤                               │
   │   {type: "message"}       │                               │
   │                           │                               │
```


### 2. 消息流转架构

```
┌─────────────────────────────────────────────────────────────────────┐
│                     消息流转层次架构                                  │
└─────────────────────────────────────────────────────────────────────┘

Level 1: Transport Layer (WebSocket)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  · WebSocket 连接建立/维护
  · 原始 JSON 消息收发
  · 连接断开/重连

        ↓  ↑

Level 2: Connection Manager
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  · 连接池管理 (session_id → WebSocket)
  · 会话状态管理 (session_id → state)
  · send_json() 方法

        ↓  ↑

Level 3: WebSocket Notifier
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  · 业务事件 → JSON 消息转换
  · send_phase_change()
  · send_awaiting_confirm()
  · send_message()
  · 错误处理 + 静默降级

        ↓  ↑

Level 4: Agent Nodes (Business Logic)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  · LLM 调用
  · 业务流程执行
  · 调用 websocket_notifier 发送通知
```

---

## 事件流示例

### 场景 1: 用户首次咨询

```
时间轴 →

T0: 客户端创建会话
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
[前端] POST /api/v1/sessions
       → [后端] 创建 Session 记录
       → [后端] 返回 {session_id, ws_url}

T1: 客户端连接 WebSocket
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
[前端] ws.connect(ws://host:8000/ws/{session_id})
       → [ConnectionManager] accept() + 加入连接池
       → [后端] 发送 {type: "connected", phase: "intake", message: "欢迎..."}
       → [前端] 显示欢迎消息

T2: 用户发送案情描述
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
[前端] ws.send({type: "message", content: "我想咨询劳动纠纷..."})
       → [websocket.py] _handle_message()
       → [后端] 发送 {type: "processing", phase: "intake", message: "正在分析..."}
       → [前端] 显示加载指示器
       
       → [GraphExecutor] run(state, session_id)
       → [intake_node] 分析案情
       → [intake_node] 调用 websocket_notifier.send_message()
       → [后端] 发送 {type: "stream_start", phase: "intake"}
       → [后端] 发送 {type: "stream", content: "请问"}
       → [后端] 发送 {type: "stream", content: "您能"}
       → [后端] 发送 {type: "stream", content: "详细"}
       → [后端] 发送 {type: "stream", content: "说明"}
       → [后端] 发送 {type: "stream", content: "..."}
       → [后端] 发送 {type: "stream_end", phase: "intake"}
       → [前端] 显示追问消息

T3: 用户补充信息
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
[前端] ws.send({type: "message", content: "拖欠三个月工资，约 15 万元"})
       → [后端] processing...
       → [intake_node] 再次分析，判断信息完整
       → [intake_node] 生成专业化描述
       → [scoring_node] 评分 → 85 分
       → [scoring_node] 调用 websocket_notifier.send_phase_change()
       → [后端] 发送 {type: "phase_change", from: "intake", to: "human_confirm", data: {intake_score: 85}}
       → [前端] 更新阶段状态

T4: 等待用户确认
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
       → [human_confirm_node] 调用 websocket_notifier.send_awaiting_confirm()
       → [后端] 发送 {type: "awaiting_confirm", phase: "human_confirm", data: {structured_case: {...}, actions: ["approve", "reject"]}}
       → [前端] 显示确认对话框

T5: 用户确认
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
[前端] ws.send({type: "confirm", action: "approve", data: {}})
       → [websocket.py] _handle_confirm()
       → [human_confirm_node] 用户确认，进入下一阶段
       → [human_confirm_node] 调用 websocket_notifier.send_phase_change()
       → [后端] 发送 {type: "phase_change", from: "human_confirm", to: "statute_retrieval"}
       → [前端] 更新阶段为"法条检索"

... (后续阶段类似)
```

---

### 场景 2: 断线重连

```
T0: WebSocket 断开
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
[网络] 连接中断（网络波动、服务器重启等）
       → [websocket.py] except WebSocketDisconnect
       → [ConnectionManager] disconnect(session_id)
       → [websocket.py] _persist_state(session_id, graph_state)
       → [PostgreSQL] 更新 Session 表（current_phase, intake_score 等）

T1: 客户端检测到断开
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
[前端] ws.onclose 触发
       → [前端] retryCount = 0
       → [前端] 显示"连接断开，正在重连..."

T2: 第 1 次重连尝试
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
[前端] 延迟 1 秒后重新连接
       → [前端] ws = new WebSocket(ws://host:8000/ws/{session_id})
       → [ConnectionManager] accept() + 加入连接池
       → [websocket.py] _init_or_recover_state(session_id)
       → [PostgreSQL] 查询 Session 表
       → [PostgreSQL] 查询 Messages 表
       → [websocket.py] 恢复 graph_state
       → [后端] 发送 {type: "connected", session_id, phase: "human_confirm", message: "欢迎回来！..."}
       → [前端] 隐藏"重连中"提示，恢复正常界面

T3: 重连成功
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
[前端] retryCount = 0
[前端] 用户可继续操作（状态已恢复）
```

---

## 模块交互时序图

### 1. 用户发送消息流程

```sequence
Frontend          WebSocket         ConnectionMgr     GraphExecutor     AgentNode         Notifier          PostgreSQL
   │                  │                   │                 │                │                │                 │
   ├─ send msg ──────►│                   │                 │                │                │                 │
   │                  ├─ receive() ──────►│                 │                │                │                 │
   │                  │                   ├─ processing ───►│                 │                │                 │
   │◄─ processing ────┤                   │                 │                │                │                 │
   │                  │                   │                 ├─ run() ───────►│                │                 │
   │                  │                   │                 │                ├─ LLM call      │                 │
   │                  │                   │                 │                ├─ send_msg() ──►│                 │
   │                  │                   │◄─ send_json() ──────────────────┤                │                 │
   │◄─ message ───────┤                   │                 │                │                │                 │
   │                  │                   │                 │◄─ result ──────┤                │                 │
   │                  │                   │◄─ update state ─┤                │                │                 │
   │                  │                   ├─ persist ──────────────────────────────────────────────────────────►│
```

### 2. 阶段切换流程

```sequence
AgentNode         Notifier         ConnectionMgr     WebSocket         Frontend
   │                  │                   │                 │                │
   ├─ 判断完成 ────────┤                   │                 │                │
   ├─ send_phase_change()───►│                 │                │                │
   │                  ├─ send_json() ─────►│                 │                │
   │                  │                   ├─ send_json() ───►│                │
   │                  │                   │                 ├─ onmessage ────►│
   │                  │                   │                 │                ├─ 更新 UI 阶段
```

---

## 数据流图

### 1. WebSocket 状态存储

```
┌──────────────────────────────────────────────────────────────┐
│                Memory (ConnectionManager)                     │
├──────────────────────────────────────────────────────────────┤
│  active_connections: Dict[session_id, WebSocket]             │
│  · 存储活跃的 WebSocket 连接对象                               │
│  · 用于发送实时消息                                           │
│                                                              │
│  session_states: Dict[session_id, graph_state]               │
│  · 存储当前会话的 Graph 状态（内存缓存）                        │
│  · 包含 messages, current_phase, structured_case 等          │
└──────────────────────────────────────────────────────────────┘
                         ↓  ↑ (断线时持久化)
┌──────────────────────────────────────────────────────────────┐
│                PostgreSQL (Persistent Storage)                │
├──────────────────────────────────────────────────────────────┤
│  Sessions 表                                                 │
│  · session_id, user_id, is_guest                             │
│  · current_phase (用于恢复状态)                               │
│  · intake_score, document_score                              │
│                                                              │
│  Messages 表                                                 │
│  · session_id (FK), role, content                            │
│  · created_at                                                │
└──────────────────────────────────────────────────────────────┘
```


### 2. 消息类型映射

```
┌─────────────────────────────────────────────────────────────────┐
│                       Event Type Mapping                         │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Business Event                → WebSocket Message Type         │
│  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━   │
│                                                                 │
│  1. 阶段切换                    → phase_change                  │
│     (from: "intake", to: "human_confirm")                       │
│                                                                 │
│  2. 等待确认 (HITL)             → awaiting_confirm              │
│     (phase: "human_confirm", actions: ["approve", "reject"])    │
│                                                                 │
│  3. Agent 回复/追问             → message                       │
│     (content: "请问...", phase: "intake")                       │
│                                                                 │
│  4. 开始处理                    → processing                    │
│     (phase: "document_generation", message: "正在生成...")      │
│                                                                 │
│  5. 流式输出开始                → stream_start                  │
│     (phase: "intake")                                           │
│                                                                 │
│  6. 流式内容块                  → stream                        │
│     (content: "感谢")                                           │
│                                                                 │
│  7. 流式输出结束                → stream_end                    │
│     (phase: "intake", metadata: {...})                          │
│                                                                 │
│  8. 错误发生                    → error                         │
│     (message: "AI 处理出错", recoverable: true)                 │
│                                                                 │
│  9. 心跳检测                    → ping / pong                   │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## 技术选型

### 1. WebSocket 库

**选择：** FastAPI 内置 WebSocket 支持

**理由：**
- 与现有 FastAPI 框架无缝集成
- 原生支持 `async/await`，性能优异
- 无需额外依赖（如 Socket.IO）

**权衡：**
- ✅ 优点：轻量级、高性能、与 REST API 共享路由
- ❌ 缺点：无内置房间/广播功能（对本项目无影响，单对单通信）

### 2. 连接管理

**选择：** 内存字典（`Dict[session_id, WebSocket]`）

**理由：**
- MVP 阶段单实例部署，内存字典足够
- 访问速度快（O(1)）
- 断线时持久化到 PostgreSQL

**后续优化：**
- Phase 6+ 引入 Redis Pub/Sub 支持多实例部署

### 3. 状态存储

**选择：** 混合存储（内存 + PostgreSQL）

| 数据类型 | 存储位置 | 理由 |
|---------|---------|------|
| 活跃连接 | 内存 (`active_connections`) | 快速查找，无需持久化 |
| 会话状态 | 内存 (`session_states`) + PostgreSQL | 内存缓存提升性能，断线时持久化 |
| 消息历史 | PostgreSQL (`Messages` 表) | 必须持久化，恢复时查询 |

### 4. 通知机制

**选择：** 集中式通知助手（`websocket_notifier.py`）

**理由：**
- 解耦业务逻辑和 WebSocket 通信
- 统一错误处理（静默降级）
- 便于测试和维护

**设计模式：** Observer Pattern（观察者模式）
- Agent Nodes 是事件发布者
- WebSocket Notifier 是事件分发器
- Frontend 是事件订阅者

---

## 可扩展性设计

### 1. 水平扩展（多实例）

**当前限制：** 单实例部署（内存字典存储连接）

**扩展方案（Phase 6+）：**

```
┌────────────┐         ┌────────────┐         ┌────────────┐
│ Backend 1  │         │ Backend 2  │         │ Backend 3  │
│ (Replica)  │         │ (Replica)  │         │ (Replica)  │
└─────┬──────┘         └─────┬──────┘         └─────┬──────┘
      │                      │                      │
      └──────────────────────┼──────────────────────┘
                             │
                    ┌────────▼────────┐
                    │  Redis Pub/Sub  │
                    │  · 跨实例消息    │
                    │  · 订阅/发布     │
                    └─────────────────┘
```

**实现步骤：**
1. 引入 Redis Pub/Sub
2. `ConnectionManager.send_json()` 改为发布消息到 Redis
3. 每个实例订阅 Redis 频道，转发到本地连接

### 2. 事件类型扩展

**当前支持：** 3 种核心事件类型（phase_change, awaiting_confirm, message）

**扩展方式：** 在 `websocket_notifier.py` 中添加新函数

**示例：** 添加「文档下载通知」
```python
async def send_document_ready(
    session_id: str,
    document_id: str,
    document_url: str,
):
    """通知前端文档已生成，可下载"""
    if not _manager or not _manager.is_connected(session_id):
        return
    
    await _manager.send_json(session_id, {
        "type": "document_ready",
        "document_id": document_id,
        "document_url": document_url,
    })
```

### 3. 新 Agent 节点集成

**步骤：**
1. 在节点函数中导入 `websocket_notifier`
2. 在关键逻辑点调用通知函数
3. 无需修改 `websocket.py` 或 `ConnectionManager`

**示例：** 集成「法条检索节点」
```python
from app.api import websocket_notifier

async def statute_retrieval_node(state: dict) -> dict:
    session_id = state["session_id"]
    
    # 开始检索
    await websocket_notifier.send_processing(
        session_id=session_id,
        phase="statute_retrieval",
        message="正在检索相关法条..."
    )
    
    # 执行检索逻辑
    statutes = await retrieve_statutes(state)
    
    # 检索完成，推送消息
    await websocket_notifier.send_message(
        session_id=session_id,
        content=f"已检索到 {len(statutes)} 条相关法条",
        phase="statute_retrieval",
    )
    
    # 进入确认阶段
    await websocket_notifier.send_phase_change(
        session_id=session_id,
        from_phase="statute_retrieval",
        to_phase="statute_confirm",
    )
    
    return {"retrieved_statutes": statutes}
```

---

## 性能指标

### 1. 连接性能

| 指标 | 目标值 | 实测值 (Phase 3) |
|------|--------|------------------|
| 建立连接时间 | < 100ms | ~50ms |
| 消息延迟 (server → client) | < 50ms | ~10-20ms |
| 流式输出流畅度 | 20ms/chunk | 20ms/chunk |
| 并发连接数 | > 1000 | 未测试（单实例足够） |

### 2. 状态恢复性能

| 场景 | 目标值 | 实测值 (Phase 3) |
|------|--------|------------------|
| 重连恢复时间 | < 500ms | ~200ms (PostgreSQL 查询) |
| 消息历史加载 | < 100ms (50 条消息) | ~50ms |

### 3. 错误处理性能

| 场景 | 目标值 | 实测值 |
|------|--------|--------|
| 通知发送失败 | 不阻塞业务逻辑 | ✅ 静默降级 |
| WebSocket 断开 | 自动重连 (3 次) | ✅ 客户端实现 |

---

## 安全考虑

### 1. 认证与授权

**当前实现（Phase 3）：**
- WebSocket URL 包含 `session_id`，前端从 REST API 获取
- 简化版：从 URL 提取 `session_id`，无 JWT 验证

**生产环境增强（Phase 5+）：**
```python
@router.websocket("/ws/{session_id}")
async def websocket_chat(websocket: WebSocket, session_id: str, token: str = None):
    # 验证 JWT token
    user = await verify_jwt(token)
    if not user:
        await websocket.close(code=1008, reason="Unauthorized")
        return
    
    # 验证 session_id 归属
    session = await get_session(session_id)
    if session.user_id != user.id:
        await websocket.close(code=1008, reason="Forbidden")
        return
    
    # 正常流程
    await manager.connect(websocket, session_id)
    ...
```

### 2. 消息验证

**当前实现：**
- 基础 JSON 解析验证
- `message.get("type")` 白名单检查

**增强方案：**
- 使用 Pydantic 模型验证消息结构
- 限制消息大小（防止 DoS）
- Rate limiting（每秒最多 10 条消息）

### 3. XSS 防护

**前端责任：**
- 使用 `v-html` 时必须 sanitize
- 优先使用 `v-text` 渲染用户输入
- Markdown 渲染使用 `marked` + `DOMPurify`

### 4. 敏感信息

**规则：**
- WebSocket 消息不传输密码、支付信息等敏感数据
- 个人身份信息（PII）仅在必要时传输
- 日志中脱敏处理

---

## 监控与日志

### 1. 日志记录

**位置：** `app/core/logging.py`

**WebSocket 相关日志：**
```python
logger.info("WebSocket 连接", session_id=session_id)
logger.info("发送阶段切换通知", session_id=session_id, from_phase=..., to_phase=...)
logger.warning("发送消息失败", session_id=session_id, error=...)
logger.error("Graph 执行失败", session_id=session_id, error=...)
```

### 2. 指标收集（Phase 5+）

**Prometheus Metrics：**
```python
websocket_connections_total = Counter("ws_connections_total", "Total WebSocket connections")
websocket_active_connections = Gauge("ws_active_connections", "Active WebSocket connections")
websocket_messages_sent = Counter("ws_messages_sent", "Total messages sent")
websocket_message_latency = Histogram("ws_message_latency_seconds", "Message send latency")
```

### 3. Tracing

**当前实现：** OpenTelemetry span

```python
with tracer.start_as_current_span("ws.handle_message") as span:
    span.set_attribute("ws.session_id", session_id)
    span.set_attribute("ws.phase", current_phase)
    span.set_attribute("ws.user_input_length", len(user_content))
```

---

## 故障处理

### 1. WebSocket 断开场景

| 场景 | 原因 | 处理方式 |
|------|------|---------|
| 客户端主动关闭 | 用户关闭浏览器标签页 | 服务器保存状态，等待重连 |
| 网络波动 | 临时网络中断 | 客户端自动重连 (3 次) |
| 服务器重启 | 部署/维护 | 状态持久化到 PostgreSQL，重启后可恢复 |
| 超时 | 长时间无活动 (未实现) | Phase 5+ 添加 idle_timeout |

### 2. 错误恢复策略

```
┌────────────────────────────────────────────────────────────┐
│                     Error Recovery Matrix                   │
├────────────────────────────────────────────────────────────┤
│ Error Type              │ Client Action    │ Server Action │
├─────────────────────────┼──────────────────┼───────────────┤
│ Connection Lost         │ Retry 3 times    │ Persist state │
│ Message Send Failure    │ Show error toast │ Log warning   │
│ Graph Execution Error   │ Display error    │ Send error    │
│ Invalid Message Format  │ -                │ Send error    │
│ Session Expired         │ Redirect to home │ Close WS      │
└────────────────────────────────────────────────────────────┘
```

---

## 与其他 Phase 的集成

### Phase 1: 数据持久化

```
WebSocket ──┬─► Session 表 (current_phase, intake_score)
            └─► Messages 表 (role, content, created_at)
```

**集成点：**
- `_init_or_recover_state()` 查询 Session 和 Messages
- `_persist_state()` 更新 Session 字段
- 消息发送后写入 Messages 表（在 `_handle_message` 中）

### Phase 2: REST API

```
WebSocket 与 REST API 并存，互不干扰

REST API:
  POST /api/v1/sessions          → 创建会话，返回 ws_url
  POST /api/v1/sessions/{id}/messages  → 备用消息发送（无 WS 时）
  GET /api/v1/sessions/{id}      → 查询会话状态

WebSocket:
  ws://host/ws/{session_id}      → 实时推送
```

**兼容性：**
- 前端可同时使用 REST + WebSocket
- REST API 不依赖 WebSocket
- WebSocket 未连接时，Agent 逻辑正常执行（静默降级）

### Phase 4: Frontend MVP

```
Frontend 集成步骤:

1. 创建会话 (REST)
   const { session_id, ws_url } = await axios.post('/api/v1/sessions', {})

2. 连接 WebSocket
   const ws = new WebSocket(ws_url)

3. 监听事件
   ws.onmessage = (event) => {
     const data = JSON.parse(event.data)
     if (data.type === 'phase_change') { updatePhase(data.to) }
     if (data.type === 'awaiting_confirm') { showConfirmDialog(data.data) }
     if (data.type === 'message') { addMessage(data.content) }
   }

4. 发送消息
   ws.send(JSON.stringify({type: 'message', content: userInput}))
```

---

## 总结

Phase 3 WebSocket 实时推送架构特点：

1. **非侵入式：** WebSocket 是可选增强，不破坏现有 REST API
2. **解耦设计：** `websocket_notifier` 集中管理通知逻辑，Agent 节点无需直接操作 WebSocket
3. **优雅降级：** 通知发送失败时静默跳过，不影响业务逻辑
4. **状态持久化：** 内存 + PostgreSQL 混合存储，断线后可恢复
5. **向下兼容：** 完全兼容 Phase 1 & 2 的数据库模式和 API
6. **易扩展：** 新增事件类型或节点集成只需添加通知函数调用

**下一步（Phase 4）：**
- 前端 Vue.js 集成 WebSocket 客户端
- 实现 ChatView、MessageList、ConfirmDialog 组件
- Pinia 状态管理（sessionStore、authStore）

---

**文档版本：** v1.0  
**最后更新：** Phase 3 实现完成  
**维护者：** Legal AI Agent 开发团队
