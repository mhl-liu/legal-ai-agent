# Guest User Support - Quick Reference

## 快速了解

### Guest 用户 vs Registered 用户

| 特性 | Guest 用户 | Registered 用户 |
|------|-----------|----------------|
| **认证要求** | ❌ 无需注册/登录 | ✅ 需要注册和登录 |
| **user_id** | 自动生成临时 UUID | 来自 users 表的真实 UUID |
| **is_guest** | `true` | `false` |
| **会话保存** | 仅在浏览器 localStorage | 持久化到数据库，跨设备访问 |
| **会话历史** | ❌ 无法查看历史 | ✅ 可查看所有历史会话 |
| **数据保留** | 24小时后自动清理（Phase 9） | 永久保留 |

## API 使用

### 创建 Guest 会话
```bash
curl -X POST http://localhost:8000/api/v1/sessions \
  -H "Content-Type: application/json" \
  -d '{}'

# 响应
{
  "session_id": "abc-123",
  "user_id": "guest-uuid-456",  // 自动生成
  "created_at": "2024-01-01T00:00:00Z",
  "ws_url": "/ws/abc-123"
}
```

### 创建 Registered 会话
```bash
curl -X POST http://localhost:8000/api/v1/sessions \
  -H "Content-Type: application/json" \
  -d '{"user_id": "real-user-uuid"}'

# 响应
{
  "session_id": "xyz-789",
  "user_id": "real-user-uuid",  // 使用提供的值
  "created_at": "2024-01-01T00:00:00Z",
  "ws_url": "/ws/xyz-789"
}
```

### 筛选会话
```bash
# 所有 guest 会话
curl "http://localhost:8000/api/v1/sessions?is_guest=true"

# 所有 registered 会话
curl "http://localhost:8000/api/v1/sessions?is_guest=false"

# 特定用户的会话
curl "http://localhost:8000/api/v1/sessions?user_id={uuid}"
```

## 前端集成示例

### React/Vue/Angular

```javascript
// utils/session.js
export async function createSession(userId = null) {
  const response = await fetch('/api/v1/sessions', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(userId ? {user_id: userId} : {})
  });
  
  const {session_id, user_id} = await response.json();
  
  if (!userId) {
    // Guest 用户：保存到 localStorage
    localStorage.setItem('guest_session_id', session_id);
    localStorage.setItem('guest_user_id', user_id);
  }
  
  return {session_id, user_id};
}

// 使用示例
// Guest 用户
const {session_id} = await createSession();

// Registered 用户
const currentUser = getCurrentUser();  // 从你的认证系统获取
const {session_id} = await createSession(currentUser.id);
```

## 数据库模式

```sql
-- sessions 表结构
CREATE TABLE sessions (
    id UUID PRIMARY KEY,
    session_id VARCHAR(255) UNIQUE NOT NULL,
    user_id UUID NOT NULL,              -- 无外键约束
    is_guest BOOLEAN NOT NULL DEFAULT true,  -- 新增字段
    current_phase VARCHAR(50) NOT NULL,
    intake_score INTEGER DEFAULT 0,
    document_score FLOAT DEFAULT 0.0,
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- 索引
CREATE INDEX ix_sessions_session_id ON sessions(session_id);
CREATE INDEX ix_sessions_user_id ON sessions(user_id);
CREATE INDEX ix_sessions_is_guest ON sessions(is_guest);
```

## 测试命令

```bash
# 进入容器
docker exec -it legal-ai-backend bash

# 运行 guest 用户测试
cd /app
python test_guest_users.py

# 手动测试
# 1. Guest 创建会话
curl -X POST http://localhost:8000/api/v1/sessions -d '{}'

# 2. 查看 guest 会话
curl "http://localhost:8000/api/v1/sessions?is_guest=true&limit=5"
```

## 常见问题

### Q1: Guest 用户的数据会丢失吗？
**A**: Guest 会话数据存储在数据库中，只要用户保存了 `session_id`（通常在 localStorage），就可以继续访问。但建议引导用户注册以永久保存数据。

### Q2: Guest 用户可以查看历史会话吗？
**A**: 不可以。Guest 用户只能通过 `session_id` 访问单个会话。只有 Registered 用户可以查看所有历史会话。

### Q3: 如何将 Guest 会话转换为 Registered 会话？
**A**: Phase 5 将实现迁移 API。目前 guest 会话保持独立。

### Q4: Guest 用户有使用限制吗？
**A**: Phase 2 暂无限制。Phase 5 将实施速率限制（如每小时3个会话）。

### Q5: 如何清理过期的 Guest 会话？
**A**: Phase 9 将实现自动清理（24小时后删除）。当前需要手动清理。

## 迁移检查清单

### 数据库迁移
- [ ] 添加 `is_guest` 字段
- [ ] 创建 `is_guest` 索引
- [ ] 移除 `user_id` 外键约束（如果存在）
- [ ] 测试现有会话仍可访问

### 代码更新
- [x] 更新 `app/models/session.py`
- [x] 更新 `app/api/routes.py`
- [x] 添加 `is_guest` 参数到列表端点
- [x] 更新测试脚本

### 前端更新
- [ ] 检测用户是否登录
- [ ] Guest: 保存 session_id 到 localStorage
- [ ] Registered: 从 JWT 获取 user_id
- [ ] 实现"注册以保存进度"提示

### 测试
- [x] 单元测试（test_guest_users.py）
- [ ] 集成测试
- [ ] E2E 测试
- [ ] 负载测试（guest vs registered）

## 监控指标

### 建议追踪的指标
1. **用户分布**: Guest vs Registered 比例
2. **转化率**: Guest → Registered 转化率
3. **会话使用**: Guest 平均会话时长
4. **留存率**: Guest 用户返回率

### SQL 查询示例
```sql
-- Guest vs Registered 统计
SELECT 
    is_guest,
    COUNT(*) as session_count,
    COUNT(DISTINCT user_id) as unique_users
FROM sessions
GROUP BY is_guest;

-- 每日新增 Guest 用户
SELECT 
    DATE(created_at) as date,
    COUNT(*) as new_guest_sessions
FROM sessions
WHERE is_guest = true
GROUP BY DATE(created_at)
ORDER BY date DESC;
```

## 下一步

### Phase 3: WebSocket 实时推送
- 实现 WebSocket 连接（guest 和 registered 都支持）
- 实时推送进度更新

### Phase 5: JWT 认证
- 实现可选认证中间件
- Guest 会话迁移 API
- 差异化速率限制

### Phase 9: 生产加固
- 自动清理过期 guest 会话
- 使用统计和分析
- 容量规划

## 参考资料

- [完整设计文档](./GUEST_USER_DESIGN.md)
- [实现细节](./GUEST_USER_IMPLEMENTATION.md)
- [Phase 2 文档](./PHASE2_README.md)
- [API 文档](http://localhost:8000/docs)

---

**最后更新**: 2024-01-01
**状态**: ✅ 完成
**作者**: Phase 2 Implementation Team
