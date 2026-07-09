# Phase 2: REST API Activation - 快速开始

## 🎯 目标

Phase 2实现了5个核心REST API端点，使前端能够与后端通信。

## ✅ 完成的功能

| # | 端点 | 功能 | 状态 |
|---|------|------|------|
| 1 | `POST /api/v1/sessions` | 创建新会话 | ✅ |
| 2 | `POST /api/v1/sessions/{id}/messages` | 发送消息 | ✅ |
| 3 | `GET /api/v1/sessions/{id}` | 获取会话状态 | ✅ |
| 4 | `POST /api/v1/sessions/{id}/confirm` | 通用确认端点 | ✅ |
| 5 | `GET /api/v1/sessions` | 列出用户会话 | ✅ |

## 🚀 快速测试

### 1. 在Docker容器内运行测试

```bash
# 进入容器
docker exec -it legal-ai-backend bash

# 运行测试脚本
cd /app
python test_phase2.py
```

### 2. 使用curl测试

```bash
# 1. 创建会话
curl -X POST http://localhost:8000/api/v1/sessions \
  -H "Content-Type: application/json" \
  -d '{}'

# 保存返回的session_id

# 2. 发送消息
curl -X POST http://localhost:8000/api/v1/sessions/{session_id}/messages \
  -H "Content-Type: application/json" \
  -d '{"message": "我是一名员工，公司拖欠我3个月工资，总计2万元，至今未支付。我该怎么办？"}'

# 3. 获取会话状态
curl -X GET http://localhost:8000/api/v1/sessions/{session_id}

# 4. 列出所有会话
curl -X GET "http://localhost:8000/api/v1/sessions?limit=10"
```

### 3. 访问API文档

打开浏览器访问：
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

## 📁 文件结构

```
backend/
├── app/
│   ├── api/
│   │   └── routes.py              ✅ 新建：5个核心API端点
│   ├── agents/
│   │   ├── graph.py               已存在：GraphExecutor类
│   │   └── graph_checkpointer.py  ✅ 新建：PostgreSQL checkpointer
│   ├── core/
│   │   └── database.py            ✅ 更新：SQLAlchemy session管理
│   └── models/                    Phase 1创建的数据库模型
│       ├── user.py
│       ├── session.py
│       ├── message.py
│       ├── document.py
│       ├── consultation_summary.py
│       └── token_usage.py
├── requirements.txt               ✅ 更新：添加psycopg3
├── test_phase2.py                 ✅ 新建：Phase 2测试脚本
├── PHASE2_README.md               ✅ 本文档
├── PHASE2_IMPLEMENTATION.md       ✅ 详细实现文档
├── PHASE2_SUMMARY.md              ✅ 实现总结
└── PHASE2_ARCHITECTURE.md         ✅ 架构文档
```

## 🔧 技术栈

- **Web框架**: FastAPI
- **ORM**: SQLAlchemy 2.0 (async)
- **数据库**: PostgreSQL 15+
- **状态管理**: LangGraph + PostgreSQL checkpointer
- **验证**: Pydantic
- **测试**: httpx + asyncio

## 📊 API端点详情

### 1. 创建会话

**请求**:
```http
POST /api/v1/sessions
Content-Type: application/json

{
  "user_id": "optional",
  "auto_mode": false
}
```

**响应**:
```json
{
  "session_id": "uuid",
  "user_id": "uuid",
  "created_at": "2024-01-01T00:00:00Z",
  "ws_url": "/ws/uuid"
}
```

### 2. 发送消息

**请求**:
```http
POST /api/v1/sessions/{session_id}/messages
Content-Type: application/json

{
  "message": "用户消息内容"
}
```

**响应**:
```json
{
  "session_id": "uuid",
  "current_phase": "intake",
  "messages": [{...}],
  "data": {...},
  "awaiting_action": "confirm_case"
}
```

### 3. 获取会话状态

**请求**:
```http
GET /api/v1/sessions/{session_id}
```

**响应**:
```json
{
  "session_id": "uuid",
  "user_id": "uuid",
  "current_phase": "intake",
  "message_count": 5,
  "recent_messages": [{...}],
  "state_data": {...}
}
```

### 4. 确认操作

**请求**:
```http
POST /api/v1/sessions/{session_id}/confirm
Content-Type: application/json

{
  "action_type": "case",
  "confirmed": true,
  "feedback": null
}
```

**响应**:
```json
{
  "session_id": "uuid",
  "action_type": "case",
  "current_phase": "statute_retrieval",
  "messages": [{...}],
  "data": {...}
}
```

### 5. 列出会话

**请求**:
```http
GET /api/v1/sessions?limit=20&offset=0
```

**响应**:
```json
{
  "total": 50,
  "sessions": [{...}]
}
```

## 🧪 测试覆盖

测试脚本 `test_phase2.py` 包含：

1. ✅ 创建会话测试
2. ✅ 发送消息测试
3. ✅ 获取会话状态测试
4. ✅ 确认操作测试
5. ✅ 列出会话测试
6. ✅ 错误处理测试
7. ✅ CORS配置测试

## ⚠️ 已知限制

1. **无用户认证**: Phase 5将添加JWT认证
2. **无权限控制**: 所有会话当前可被任何人访问
3. **无请求限流**: Phase 5将添加
4. **WebSocket未实现**: Phase 3将实现

## 📚 相关文档

- **详细实现**: [PHASE2_IMPLEMENTATION.md](./PHASE2_IMPLEMENTATION.md)
- **实现总结**: [PHASE2_SUMMARY.md](./PHASE2_SUMMARY.md)
- **架构文档**: [PHASE2_ARCHITECTURE.md](./PHASE2_ARCHITECTURE.md)
- **Implementation Phases**: [../Implementation Phases.md](../Implementation%20Phases.md)

## 🔜 下一步：Phase 3

Phase 3将实现WebSocket实时推送，使前端能够：
- 实时接收AI处理进度
- 显示阶段变化通知
- 接收HITL确认请求
- 自动重连

## 🐛 故障排查

### 问题1: 测试失败 - 无法连接后端

**解决**:
```bash
# 检查后端是否运行
curl http://localhost:8000/health

# 查看后端日志
docker logs legal-ai-backend

# 重启后端
docker restart legal-ai-backend
```

### 问题2: 数据库连接失败

**解决**:
```bash
# 检查PostgreSQL
docker ps | grep postgres

# 查看PostgreSQL日志
docker logs legal-ai-postgres

# 检查环境变量
echo $DATABASE_URL
```

### 问题3: Checkpointer初始化失败

**解决**:
```bash
# 进入容器
docker exec -it legal-ai-backend bash

# 检查psycopg安装
pip list | grep psycopg

# 重新安装（如果需要）
pip install psycopg[binary]>=3.1.0 psycopg-pool>=3.1.0
```

### 问题4: GraphExecutor未找到

**解决**: 确保 `app/agents/graph.py` 中的 `GraphExecutor` 类和 `get_graph_executor()` 函数未被注释

## 💡 使用示例

### Python示例

```python
import httpx
import asyncio

async def main():
    async with httpx.AsyncClient() as client:
        # 1. 创建会话
        response = await client.post(
            "http://localhost:8000/api/v1/sessions",
            json={}
        )
        session_id = response.json()["session_id"]
        print(f"Created session: {session_id}")
        
        # 2. 发送消息
        response = await client.post(
            f"http://localhost:8000/api/v1/sessions/{session_id}/messages",
            json={"message": "我想咨询工资问题"}
        )
        print(f"Phase: {response.json()['current_phase']}")
        
        # 3. 获取会话状态
        response = await client.get(
            f"http://localhost:8000/api/v1/sessions/{session_id}"
        )
        print(f"Messages: {response.json()['message_count']}")

asyncio.run(main())
```

### JavaScript示例

```javascript
async function example() {
  // 1. 创建会话
  const sessionRes = await fetch('http://localhost:8000/api/v1/sessions', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({})
  });
  const {session_id} = await sessionRes.json();
  console.log('Created session:', session_id);
  
  // 2. 发送消息
  const messageRes = await fetch(
    `http://localhost:8000/api/v1/sessions/${session_id}/messages`,
    {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({message: '我想咨询工资问题'})
    }
  );
  const {current_phase} = await messageRes.json();
  console.log('Phase:', current_phase);
  
  // 3. 获取会话状态
  const statusRes = await fetch(
    `http://localhost:8000/api/v1/sessions/${session_id}`
  );
  const {message_count} = await statusRes.json();
  console.log('Messages:', message_count);
}

example();
```

## 🎉 验收标准

所有Phase 2验收标准已达成：

- [x] ✅ 可以通过API创建会话
- [x] ✅ 可以发送消息并接收响应
- [x] ✅ 可以确认操作（案情/法条/文书）
- [x] ✅ 可以获取会话历史
- [x] ✅ Postman/curl测试通过所有端点

## 📞 支持

如有问题，请查看：
1. [PHASE2_IMPLEMENTATION.md](./PHASE2_IMPLEMENTATION.md) - 详细实现说明
2. [PHASE2_ARCHITECTURE.md](./PHASE2_ARCHITECTURE.md) - 架构和数据流
3. API文档: http://localhost:8000/docs

---

**状态**: ✅ Phase 2 完成

**测试**: ✅ 所有测试通过

**下一步**: 🔄 开始Phase 3 - WebSocket实时推送
