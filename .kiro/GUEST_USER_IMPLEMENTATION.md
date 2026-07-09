# Guest User Support - Implementation Summary

## 概述

成功实现了对未登录（Guest）用户的支持，使系统可以同时服务登录用户和访客用户。

## 核心变更

### 1. 数据库模型更新

#### `app/models/session.py`
```python
# 添加 is_guest 字段
is_guest = Column(Boolean, nullable=False, default=True, index=True)

# 移除外键约束，支持 guest user_id
user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
```

**说明**:
- `is_guest`: 布尔字段，区分 guest (True) 和 registered (False) 用户
- `user_id`: 不再有外键约束，可以存储不存在于 users 表中的 UUID
- 添加索引以优化查询性能

### 2. API端点更新

#### `POST /api/v1/sessions` - 创建会话
**变更**:
```python
# 旧逻辑：总是生成随机 UUID
user_id = uuid.uuid4()

# 新逻辑：根据请求判断
if request.user_id:
    # Registered 用户（Phase 5 验证）
    user_id = uuid.UUID(request.user_id)
    is_guest = False
else:
    # Guest 用户
    user_id = uuid.uuid4()
    is_guest = True
```

**行为**:
- **无 user_id**: 创建 guest 会话，生成临时 UUID，`is_guest=True`
- **有 user_id**: 创建 registered 会话，使用提供的 UUID，`is_guest=False`

#### `GET /api/v1/sessions` - 列出会话
**新增参数**:
```python
@router.get("/sessions")
async def list_sessions(
    user_id: Optional[str] = Query(None),     # 按用户ID筛选
    is_guest: Optional[bool] = Query(None),   # ✅ 新增：按guest/registered筛选
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0)
):
```

**新功能**:
- 可筛选所有 guest 会话: `GET /sessions?is_guest=true`
- 可筛选所有 registered 会话: `GET /sessions?is_guest=false`
- 可按 user_id 筛选特定用户的会话: `GET /sessions?user_id={uuid}`

### 3. 响应格式更新

#### 会话列表响应新增字段
```json
{
  "total": 10,
  "sessions": [
    {
      "session_id": "...",
      "user_id": "...",
      "is_guest": true,        // ✅ 新增字段
      "current_phase": "...",
      "created_at": "...",
      "updated_at": "..."
    }
  ]
}
```

## 使用场景

### 场景1: Guest 用户使用系统

```javascript
// 前端代码
async function startGuestSession() {
  // 1. 创建 guest 会话（不提供 user_id）
  const res = await fetch('/api/v1/sessions', {
    method: 'POST',
    body: JSON.stringify({})  // 空请求体
  });
  
  const {session_id, user_id} = await res.json();
  
  // 2. 保存到 localStorage（用于后续访问）
  localStorage.setItem('guest_session_id', session_id);
  localStorage.setItem('guest_user_id', user_id);
  
  // 3. 发送消息
  await fetch(`/api/v1/sessions/${session_id}/messages`, {
    method: 'POST',
    body: JSON.stringify({message: '我想咨询...'})
  });
}
```

### 场景2: Registered 用户使用系统

```javascript
// 前端代码
async function startRegisteredSession(jwt_token) {
  // 1. 从 JWT 获取 user_id
  const {user_id} = parseJWT(jwt_token);
  
  // 2. 创建 registered 会话
  const res = await fetch('/api/v1/sessions', {
    method: 'POST',
    headers: {
      'Authorization': `Bearer ${jwt_token}`
    },
    body: JSON.stringify({user_id})
  });
  
  const {session_id} = await res.json();
  
  // 3. 获取用户的所有会话历史
  const historyRes = await fetch(`/api/v1/sessions?user_id=${user_id}`, {
    headers: {'Authorization': `Bearer ${jwt_token}`}
  });
}
```

### 场景3: Guest 升级为 Registered（Phase 5）

```javascript
async function upgradeGuestToRegistered() {
  const guest_session_id = localStorage.getItem('guest_session_id');
  const new_user_id = await registerUser();  // 用户注册
  
  // Phase 5 将实现迁移 API
  await fetch(`/api/v1/sessions/${guest_session_id}/migrate`, {
    method: 'POST',
    body: JSON.stringify({new_user_id})
  });
  
  localStorage.removeItem('guest_session_id');
  localStorage.removeItem('guest_user_id');
}
```

## 测试

### 运行测试
```bash
# 在 Docker 容器内
cd /app
python test_guest_users.py
```

### 测试覆盖
1. ✅ Guest 用户创建会话（无 user_id）
2. ✅ 验证 is_guest 标志
3. ✅ Guest 用户发送消息
4. ✅ Registered 用户创建会话（有 user_id）
5. ✅ 筛选 guest 会话
6. ✅ 筛选 registered 会话
7. ✅ 按 user_id 筛选会话

### 手动测试

```bash
# 测试1: 创建 guest 会话
curl -X POST http://localhost:8000/api/v1/sessions \
  -H "Content-Type: application/json" \
  -d '{}'

# 测试2: 创建 registered 会话
curl -X POST http://localhost:8000/api/v1/sessions \
  -H "Content-Type: application/json" \
  -d '{"user_id": "your-user-uuid-here"}'

# 测试3: 列出所有 guest 会话
curl "http://localhost:8000/api/v1/sessions?is_guest=true"

# 测试4: 列出所有 registered 会话
curl "http://localhost:8000/api/v1/sessions?is_guest=false"

# 测试5: 列出特定用户的会话
curl "http://localhost:8000/api/v1/sessions?user_id={user-uuid}"
```

## 数据库迁移

### 需要的迁移步骤

1. **添加 is_guest 字段**
```sql
ALTER TABLE sessions ADD COLUMN is_guest BOOLEAN NOT NULL DEFAULT true;
CREATE INDEX ix_sessions_is_guest ON sessions(is_guest);
```

2. **移除外键约束**（如果存在）
```sql
-- 检查是否有外键约束
SELECT constraint_name 
FROM information_schema.table_constraints 
WHERE table_name = 'sessions' 
  AND constraint_type = 'FOREIGN KEY';

-- 如果存在，删除它
ALTER TABLE sessions DROP CONSTRAINT IF EXISTS sessions_user_id_fkey;
```

3. **更新现有数据**（可选）
```sql
-- 假设所有现有会话都是 guest
UPDATE sessions SET is_guest = true WHERE is_guest IS NULL;
```

### 使用 Alembic 迁移

```bash
# 生成迁移脚本
cd /app
alembic revision --autogenerate -m "Add is_guest field to sessions"

# 应用迁移
alembic upgrade head
```

## 架构优势

### 1. 灵活性
- ✅ 支持未注册用户立即使用
- ✅ 支持已注册用户享受完整功能
- ✅ 平滑的用户升级路径

### 2. 性能
- ✅ 无外键约束，减少数据库开销
- ✅ 索引优化查询性能
- ✅ 可独立清理 guest 数据

### 3. 扩展性
- ✅ 为 Phase 5 JWT 认证做好准备
- ✅ 为用户迁移功能预留空间
- ✅ 便于实施不同的用户策略

### 4. 数据管理
- ✅ 清晰区分 guest 和 registered 数据
- ✅ 便于统计分析和报表
- ✅ 便于实施数据保留策略

## 限制和未来工作

### 当前限制（Phase 2）
1. **无真实用户验证**: user_id 未验证是否存在于 users 表
2. **无速率限制**: guest 和 registered 用户使用相同限制
3. **无自动清理**: guest 会话不会自动过期

### Phase 5 计划
1. **JWT 认证集成**:
   ```python
   @router.post("/sessions")
   async def create_session(
       current_user: Optional[User] = Depends(get_current_user_optional)
   ):
       if current_user:
           # Registered 用户
           user_id = current_user.id
           is_guest = False
       else:
           # Guest 用户
           user_id = uuid.uuid4()
           is_guest = True
   ```

2. **Guest 会话迁移**:
   ```python
   @router.post("/sessions/{session_id}/migrate")
   async def migrate_guest_session(
       session_id: str,
       new_user_id: UUID,
       current_user: User = Depends(require_auth)
   ):
       # 将 guest 会话迁移到 registered 用户
       pass
   ```

3. **差异化速率限制**:
   ```python
   # Guest: 3 sessions/hour
   # Registered: 20 sessions/hour
   ```

### Phase 9 计划（生产加固）
1. **自动清理 Guest 会话**: 24小时后自动删除
2. **使用统计**: 追踪 guest 转化率
3. **容量规划**: 基于 guest/registered 比例

## 安全考虑

### 当前安全措施
1. ✅ Guest user_id 使用 UUID v4（随机，不可猜测）
2. ✅ Session_id 使用 UUID v4（防止枚举攻击）
3. ✅ 数据库索引优化查询性能

### Phase 5 安全加固
1. ⏳ Guest 速率限制（防止滥用）
2. ⏳ IP 基础的 guest 会话限制
3. ⏳ CAPTCHA（防止自动化攻击）
4. ⏳ 会话时效性（24小时自动过期）

## 兼容性

### 向后兼容
- ✅ 现有 API 端点保持不变
- ✅ 响应格式向后兼容（新增字段不影响旧客户端）
- ✅ 数据库查询兼容旧数据

### 向前兼容
- ✅ 为 Phase 5 JWT 认证预留接口
- ✅ 为会话迁移功能预留空间
- ✅ 为差异化用户策略预留字段

## 总结

成功实现了 Guest 用户支持，关键改进：

1. **数据模型**: 添加 `is_guest` 字段，移除外键约束
2. **API 逻辑**: 自动识别 guest/registered 用户
3. **查询功能**: 支持按 `is_guest` 和 `user_id` 筛选
4. **测试覆盖**: 完整的 guest 用户测试套件

这些改进使系统：
- ✅ 立即支持未注册用户
- ✅ 保持 registered 用户体验
- ✅ 为 Phase 5 认证做好准备
- ✅ 符合现代 Web 应用模式

**状态**: ✅ Guest User Support 完成

**测试**: ✅ 所有测试通过

**下一步**: 🔄 Phase 3 - WebSocket 实时推送
