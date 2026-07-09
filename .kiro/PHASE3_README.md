# Phase 3: WebSocket Real-Time Push - README

## 概述

Phase 3 实现了 WebSocket 实时推送功能，为前端提供即时的会话状态更新和交互通知。

**核心特性：**
- ✅ 双向 WebSocket 通信（客户端 ⇄ 服务器）
- ✅ 3 种核心事件类型：phase_change、awaiting_confirm、message
- ✅ 4 个关键节点集成：intake、scoring、human_confirm、document_generation
- ✅ 基础重连机制（客户端重试 3 次）
- ✅ 优雅降级（WebSocket 可选，REST API 为主）

---

## 快速开始

### 1. 启动服务

```bash
# 启动 Docker 容器
docker-compose up -d

# 检查服务状态
docker-compose ps
docker-compose logs backend
```

### 2. 运行测试

```bash
# 运行 Phase 3 测试脚本
docker-compose exec backend python test_phase3.py
```

**测试覆盖：**
- 创建会话（REST API）
- WebSocket 连接/断开
- 发送用户消息并接收实时事件
- 发送确认动作
- Ping-Pong 心跳
- 重连机制（3 次重试）

### 3. 手动测试

#### 3.1 创建会话

```bash
curl -X POST http://localhost:8000/api/v1/sessions \
  -H "Content-Type: application/json" \
  -d '{}'
```

**响应示例：**
```json
{
  "session_id": "abc-123-def-456",
  "ws_url": "ws://localhost:8000/ws/abc-123-def-456",
  "created_at": "2024-01-15T10:30:00Z"
}
```

#### 3.2 连接 WebSocket

使用任何 WebSocket 客户端（如 `wscat`）:

```bash
npm install -g wscat
wscat -c ws://localhost:8000/ws/abc-123-def-456
```

**服务器会发送连接确认：**
```json
{
  "type": "connected",
  "session_id": "abc-123-def-456",
  "phase": "intake",
  "message": "您好！我是法律智能客服..."
}
```

#### 3.3 发送消息

**客户端发送：**
```json
{
  "type": "message",
  "content": "我想咨询一个劳动纠纷，公司拖欠我三个月工资"
}
```

**服务器推送事件流：**
```json
{"type": "processing", "phase": "intake", "message": "正在分析您的案情..."}
{"type": "stream_start", "phase": "intake"}
{"type": "stream", "content": "感谢"}
{"type": "stream", "content": "您的"}
{"type": "stream", "content": "咨询"}
...
{"type": "stream_end", "phase": "intake", "metadata": {...}}
{"type": "phase_change", "from": "intake", "to": "human_confirm", "data": {...}}
{"type": "awaiting_confirm", "phase": "human_confirm", "data": {"actions": ["approve", "reject"], ...}}
```

#### 3.4 发送确认

**客户端发送：**
```json
{
  "type": "confirm",
  "action": "approve",
  "data": {}
}
```

---

## 消息协议

### 客户端 → 服务器

| 类型 | 说明 | 示例 |
|------|------|------|
| `message` | 用户普通消息 | `{"type": "message", "content": "我的问题是..."}` |
| `confirm` | 确认/拒绝操作 | `{"type": "confirm", "action": "approve", "data": {}}` |
| `feedback` | 满意度反馈 | `{"type": "feedback", "rating": 5, "comment": "..."}` |
| `ping` | 心跳检测 | `{"type": "ping"}` |

### 服务器 → 客户端

| 类型 | 说明 | 触发时机 |
|------|------|----------|
| `connected` | 连接确认 | WebSocket 连接建立时 |
| `processing` | 处理中通知 | Agent 开始处理时 |
| `stream_start` | 流式输出开始 | Agent 回复开始前 |
| `stream` | 流式内容块 | 逐字输出时 |
| `stream_end` | 流式输出结束 | Agent 回复结束后 |
| `phase_change` | 阶段切换 | 从一个节点进入下一个节点时 |
| `awaiting_confirm` | 等待确认 | HITL 确认节点（human_confirm 等） |
| `message` | 普通消息推送 | Agent 生成追问、提示等 |
| `error` | 错误通知 | 处理失败时 |
| `pong` | 心跳响应 | 收到 ping 后 |

---

## 核心文件

| 文件 | 说明 |
|------|------|
| `app/api/websocket.py` | WebSocket 端点主文件 |
| `app/api/websocket_notifier.py` | 通知助手（供节点调用） |
| `app/agents/nodes/intake.py` | Intake 节点（集成 WS 推送） |
| `app/agents/nodes/scoring.py` | Scoring 节点（集成 WS 推送） |
| `app/agents/nodes/human_confirm.py` | 人工确认节点（集成 WS 推送） |
| `app/agents/nodes/document_generation.py` | 文书生成节点（集成 WS 推送） |
| `test_phase3.py` | Phase 3 测试脚本 |

---

## 事件流示例

### 完整会话流程

```
[客户端] 连接 WebSocket
    ↓
[服务器] → connected (session_id, phase: intake, 欢迎消息)
    ↓
[客户端] → message (用户案情描述)
    ↓
[服务器] → processing (正在分析...)
[服务器] → stream_start
[服务器] → stream (逐字输出追问)
[服务器] → stream_end
    ↓
[客户端] → message (补充信息)
    ↓
[服务器] → processing
[服务器] → stream_start
[服务器] → stream (逐字输出专业化描述)
[服务器] → stream_end
[服务器] → phase_change (from: intake, to: human_confirm)
[服务器] → awaiting_confirm (请确认案情)
    ↓
[客户端] → confirm (action: approve)
    ↓
[服务器] → processing
[服务器] → phase_change (from: human_confirm, to: statute_retrieval)
    ↓
... (后续阶段类似)
```

---

## 重连机制

**策略：客户端重试（3 次）**

```javascript
// 前端示例代码
let ws;
let retryCount = 0;
const maxRetries = 3;

function connect(sessionId) {
  ws = new WebSocket(`ws://localhost:8000/ws/${sessionId}`);
  
  ws.onopen = () => {
    console.log('WebSocket 连接成功');
    retryCount = 0;
  };
  
  ws.onclose = () => {
    console.log('WebSocket 断开');
    if (retryCount < maxRetries) {
      retryCount++;
      console.log(`重连尝试 ${retryCount}/${maxRetries}...`);
      setTimeout(() => connect(sessionId), 1000);
    } else {
      console.error('重连失败，已达最大重试次数');
    }
  };
  
  ws.onerror = (error) => {
    console.error('WebSocket 错误:', error);
  };
  
  ws.onmessage = (event) => {
    const data = JSON.parse(event.data);
    handleMessage(data);
  };
}
```

---

## 常见问题

### Q1: WebSocket 连接失败怎么办？

**检查步骤：**
1. 确认后端服务已启动：`docker-compose ps`
2. 检查端口 8000 是否被占用：`lsof -i :8000`
3. 查看后端日志：`docker-compose logs backend`
4. 确认防火墙/代理设置

### Q2: 收不到实时通知？

**排查方法：**
1. 确认 WebSocket 已连接（收到 `connected` 消息）
2. 检查后端日志是否有 `发送xxx通知` 日志
3. 前端检查 `onmessage` 回调是否正确处理
4. 使用 `test_phase3.py` 验证后端功能

### Q3: 断线后无法重连？

**可能原因：**
1. 会话已过期（检查数据库中的 session 记录）
2. 超过最大重试次数（默认 3 次）
3. 服务器重启导致内存状态丢失（状态已持久化到数据库，重连后可恢复）

---

## 与 Phase 1 & 2 的兼容性

**✅ 完全向下兼容：**

- **Phase 1（数据库模式）：** WebSocket 使用相同的 Session 和 Message 模型
- **Phase 2（REST API）：** WebSocket 是可选的增强功能，REST API 保持不变
- **Guest 用户支持：** WebSocket 支持游客会话（`is_guest=True`）
- **PostgreSQL Checkpointer：** WebSocket 与 LangGraph 状态持久化无缝集成

**优雅降级：**
- 如果 WebSocket 未连接，通知函数会静默跳过（记录 debug 日志）
- 前端可纯 REST API 轮询方式工作（无需 WebSocket）

---

## 下一步

**Phase 4: Frontend MVP（Week 3-4）**
- 安装 Element Plus UI 库
- 实现 5 个核心组件：ChatView、MessageList、MessageInput、ConfirmDialog、StatusIndicator
- 集成 WebSocket 客户端（监听 3 种事件类型）
- 实现 Pinia 状态管理（sessionStore、authStore）

参考：`.kiro/Implementation Phases.md` 中的 Phase 4 任务清单

---

## 维护与支持

- **日志位置：** Docker 容器日志 `docker-compose logs -f backend`
- **监控端点：** `GET /health` 返回服务状态和版本信息
- **版本：** v0.3.0（Phase 3 WebSocket 实时推送）
