# Phase 2 Architecture Overview

## 系统架构图

```
┌─────────────────────────────────────────────────────────────────┐
│                         Frontend (Phase 4)                       │
│                    React + Element Plus + Pinia                  │
└────────────────────────┬────────────────────────────────────────┘
                         │
                         │ HTTP REST API
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│                    FastAPI Backend (Phase 2)                     │
│                                                                   │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │              API Routes (routes.py)                        │ │
│  │  • POST /api/v1/sessions                                   │ │
│  │  • POST /api/v1/sessions/{id}/messages                     │ │
│  │  • GET  /api/v1/sessions/{id}                              │ │
│  │  • POST /api/v1/sessions/{id}/confirm                      │ │
│  │  • GET  /api/v1/sessions                                   │ │
│  └────────────────────┬───────────────────────────────────────┘ │
│                       │                                           │
│                       ▼                                           │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │           GraphExecutor (graph.py)                         │ │
│  │  • run(state, session_id) - 新会话                         │ │
│  │  • resume(state, input, session_id) - 继续会话            │ │
│  └────────────────────┬───────────────────────────────────────┘ │
│                       │                                           │
│                       ▼                                           │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │            LangGraph State Machine                         │ │
│  │  intake → scoring → human_confirm → statute_retrieval     │ │
│  │  → statute_confirm → case_search → case_confirm           │ │
│  │  → document_generation → document_scoring                 │ │
│  │  → document_confirm → complete                            │ │
│  └────────────────────┬───────────────────────────────────────┘ │
│                       │                                           │
└───────────────────────┼───────────────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────────────┐
│                    PostgreSQL Database                           │
│                                                                   │
│  ┌──────────────────┐  ┌──────────────────┐  ┌────────────────┐│
│  │  users           │  │  sessions         │  │  messages      ││
│  │  • id (UUID)     │  │  • id (UUID)      │  │  • id (UUID)   ││
│  │  • username      │  │  • session_id     │  │  • session_id  ││
│  │  • email         │  │  • user_id (FK)   │  │  • role        ││
│  │  • role          │  │  • current_phase  │  │  • content     ││
│  └──────────────────┘  │  • intake_score   │  │  • phase       ││
│                        │  • metadata       │  └────────────────┘│
│                        └──────────────────┘                      │
│                                                                   │
│  ┌──────────────────┐  ┌──────────────────┐  ┌────────────────┐│
│  │  documents       │  │  consultation_    │  │  token_usage_  ││
│  │  • id (UUID)     │  │  summaries        │  │  log           ││
│  │  • session_id    │  │  • id (UUID)      │  │  • id (UUID)   ││
│  │  • doc_type      │  │  • session_id     │  │  • session_id  ││
│  │  • content       │  │  • summary        │  │  • agent_name  ││
│  │  • score         │  │  • case_type      │  │  • model       ││
│  └──────────────────┘  └──────────────────┘  │  • tokens      ││
│                                                └────────────────┘│
│                                                                   │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  checkpoints (LangGraph)                                  │   │
│  │  • thread_id                                              │   │
│  │  • checkpoint_ns                                          │   │
│  │  • checkpoint_id                                          │   │
│  │  • parent_checkpoint_id                                   │   │
│  │  • type                                                   │   │
│  │  • checkpoint (JSONB) - 存储完整的Graph State           │   │
│  │  • metadata (JSONB)                                       │   │
│  └──────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
```

## 数据流图

### 1. 创建会话流程
```
Frontend                  Backend API              Database
   │                          │                        │
   │─── POST /sessions ──────>│                        │
   │                          │                        │
   │                          │─── INSERT sessions ───>│
   │                          │<───── session_id ──────│
   │                          │                        │
   │<─── session_id + ws_url ─│                        │
   │                          │                        │
```

### 2. 发送消息流程
```
Frontend                  Backend API           GraphExecutor         Database
   │                          │                      │                   │
   │─ POST messages ─────────>│                      │                   │
   │                          │                      │                   │
   │                          │─── INSERT message ──────────────────────>│
   │                          │                      │                   │
   │                          │─── run/resume ──────>│                   │
   │                          │                      │                   │
   │                          │                      │─── load state ───>│
   │                          │                      │<──  state  ───────│
   │                          │                      │                   │
   │                          │                      │ [Execute Graph]   │
   │                          │                      │                   │
   │                          │                      │─── save state ───>│
   │                          │                      │                   │
   │                          │<─── result ──────────│                   │
   │                          │                      │                   │
   │                          │─── INSERT ai_msg ───────────────────────>│
   │                          │                      │                   │
   │                          │─── UPDATE session ──────────────────────>│
   │                          │                      │                   │
   │<─── response ────────────│                      │                   │
   │                          │                      │                   │
```

### 3. 获取会话状态流程
```
Frontend                  Backend API              Database
   │                          │                        │
   │─── GET /sessions/:id ───>│                        │
   │                          │                        │
   │                          │─── SELECT session ────>│
   │                          │<───── session data ────│
   │                          │                        │
   │                          │─── SELECT messages ───>│
   │                          │<───── messages ────────│
   │                          │                        │
   │<─── session + messages ──│                        │
   │                          │                        │
```

### 4. 确认操作流程
```
Frontend                  Backend API           GraphExecutor         Database
   │                          │                      │                   │
   │─ POST confirm ──────────>│                      │                   │
   │                          │                      │                   │
   │                          │─── resume ──────────>│                   │
   │                          │     (with confirm)   │                   │
   │                          │                      │                   │
   │                          │                      │─── load state ───>│
   │                          │                      │<──  state  ───────│
   │                          │                      │                   │
   │                          │                      │ [Execute Graph]   │
   │                          │                      │ (move to next)    │
   │                          │                      │                   │
   │                          │                      │─── save state ───>│
   │                          │                      │                   │
   │                          │<─── result ──────────│                   │
   │                          │                      │                   │
   │                          │─── UPDATE session ──────────────────────>│
   │                          │                      │                   │
   │<─── new state ───────────│                      │                   │
   │                          │                      │                   │
```

## API端点详细设计

### 1. POST /api/v1/sessions

**请求**:
```json
{
  "user_id": "optional-user-id",
  "auto_mode": false
}
```

**响应** (201 Created):
```json
{
  "session_id": "uuid-v4",
  "user_id": "user-uuid or generated",
  "created_at": "2024-01-01T00:00:00Z",
  "ws_url": "/ws/uuid-v4"
}
```

**数据库操作**:
- INSERT INTO sessions (id, session_id, user_id, current_phase, metadata)

---

### 2. POST /api/v1/sessions/{session_id}/messages

**请求**:
```json
{
  "message": "用户消息内容"
}
```

**响应** (200 OK):
```json
{
  "session_id": "uuid-v4",
  "current_phase": "human_confirm",
  "messages": [
    {"role": "user", "content": "...", "timestamp": "..."},
    {"role": "assistant", "content": "...", "timestamp": "..."}
  ],
  "data": {
    "professional_description": "...",
    "intake_score": 85,
    "structured_case": {...}
  },
  "awaiting_action": "confirm_case"
}
```

**数据库操作**:
- INSERT INTO messages (user message)
- GraphExecutor.run() or .resume()
  - LangGraph checkpoint save
- INSERT INTO messages (AI messages)
- UPDATE sessions SET current_phase = ...

---

### 3. GET /api/v1/sessions/{session_id}

**响应** (200 OK):
```json
{
  "session_id": "uuid-v4",
  "user_id": "user-uuid",
  "current_phase": "intake",
  "created_at": "2024-01-01T00:00:00Z",
  "updated_at": "2024-01-01T00:01:00Z",
  "message_count": 5,
  "recent_messages": [
    {"role": "user", "content": "...", "phase": "intake", "created_at": "..."},
    {"role": "assistant", "content": "...", "phase": "intake", "created_at": "..."}
  ],
  "state_data": {
    "intake_score": 85,
    "document_score": 0.0,
    "metadata": {...}
  }
}
```

**数据库操作**:
- SELECT FROM sessions WHERE session_id = ...
- SELECT FROM messages WHERE session_id = ... ORDER BY created_at DESC LIMIT 20

---

### 4. POST /api/v1/sessions/{session_id}/confirm

**请求**:
```json
{
  "action_type": "case",  // "case" | "statute" | "document"
  "confirmed": true,
  "feedback": "optional user feedback",
  "modifications": {
    "added": ["item1", "item2"],
    "removed": [0, 2]
  }
}
```

**响应** (200 OK):
```json
{
  "session_id": "uuid-v4",
  "action_type": "case",
  "current_phase": "statute_retrieval",
  "messages": [
    {"role": "assistant", "content": "案情已确认，开始检索相关法条..."}
  ],
  "data": {...}
}
```

**数据库操作**:
- GraphExecutor.resume() with confirmation state
  - LangGraph checkpoint save
- UPDATE sessions SET current_phase = ...

---

### 5. GET /api/v1/sessions

**请求参数**:
- `user_id`: optional, string
- `limit`: optional, int (1-100), default 20
- `offset`: optional, int, default 0

**响应** (200 OK):
```json
{
  "total": 50,
  "sessions": [
    {
      "session_id": "uuid-1",
      "user_id": "user-uuid",
      "current_phase": "completed",
      "intake_score": 85,
      "document_score": 90.5,
      "created_at": "2024-01-01T00:00:00Z",
      "updated_at": "2024-01-01T00:10:00Z"
    },
    ...
  ]
}
```

**数据库操作**:
- SELECT COUNT(*) FROM sessions [WHERE user_id = ...]
- SELECT * FROM sessions [WHERE user_id = ...] ORDER BY created_at DESC LIMIT ... OFFSET ...

## 错误处理

### HTTP状态码

| 状态码 | 场景 | 示例 |
|--------|------|------|
| 200 OK | 成功 | 获取会话、发送消息成功 |
| 201 Created | 资源创建 | 创建新会话 |
| 400 Bad Request | 参数错误 | 空消息、无效action_type |
| 404 Not Found | 资源不存在 | 会话不存在 |
| 422 Unprocessable Entity | Pydantic验证失败 | 字段类型错误 |
| 500 Internal Server Error | 服务器错误 | 数据库连接失败、Graph执行异常 |

### 错误响应格式
```json
{
  "detail": "Session abc-123 not found"
}
```

## 性能优化

### 当前优化
1. **异步处理**: 所有数据库操作使用async/await
2. **连接池**: SQLAlchemy连接池复用连接
3. **索引**: session_id, user_id上有索引
4. **分页**: 列表查询支持limit/offset

### 未来优化（Phase 6+）
1. **Redis缓存**: 缓存会话状态
2. **CDN**: 静态资源CDN加速
3. **负载均衡**: ECS多实例
4. **数据库读写分离**: RDS读副本

## 安全考虑

### 当前安全措施
1. **SQL注入防护**: SQLAlchemy参数化查询
2. **CORS配置**: 限制跨域请求
3. **参数验证**: Pydantic模型验证

### Phase 5将添加
1. **JWT认证**: 用户身份验证
2. **请求限流**: slowapi限流
3. **安全头**: X-Frame-Options, CSP等
4. **日志脱敏**: 过滤敏感信息

## 监控和可观测性

### Phase 6将实现
1. **结构化日志**: python-json-logger
2. **CloudWatch集成**: 日志聚合
3. **健康检查**: /health端点
4. **Grafana仪表板**: 指标可视化

## 总结

Phase 2成功实现了完整的REST API层，包括：
- ✅ 5个核心端点完整实现
- ✅ SQLAlchemy ORM集成
- ✅ PostgreSQL持久化
- ✅ LangGraph checkpointer集成
- ✅ 完善的错误处理
- ✅ 详细的API文档

系统现在可以支持前端开发（Phase 4），并为WebSocket实时通信（Phase 3）打下基础。
