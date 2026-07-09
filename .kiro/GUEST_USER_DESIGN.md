# Guest User Support Design

## 问题分析

当前实现中存在的问题：
1. `Session.user_id` 是 UUID 类型且有外键约束指向 `users` 表
2. 创建会话时生成随机 UUID 作为 user_id，但该用户不存在于 users 表中
3. 外键约束会导致数据库错误

## 设计方案

### 方案1: 移除外键约束（推荐 ✅）

**优点**:
- 简单直接，最小代码变更
- 支持未注册用户（guest）
- 性能最好（无外键检查）
- 灵活性高

**缺点**:
- 失去数据库层面的引用完整性
- 需要应用层面管理数据一致性

**实现**:
```python
# 已修改：移除 ForeignKey 约束
user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
```

### 方案2: 创建特殊的 Guest User

**优点**:
- 保持外键约束
- 数据库引用完整性

**缺点**:
- 需要初始化数据
- 所有 guest 会话指向同一个用户（难以区分）
- 无法跟踪单个 guest 用户的历史

**实现**:
```python
# 在数据库初始化时创建
GUEST_USER_ID = UUID('00000000-0000-0000-0000-000000000001')
```

### 方案3: 使用 user_type 字段区分

**优点**:
- 清晰区分 guest 和 registered 用户
- 保留所有用户的独立会话
- 便于统计分析

**缺点**:
- 需要额外字段
- 稍微复杂

**实现**:
```python
user_type = Column(String(20), nullable=False, default="guest")  # guest, registered
is_guest = Column(Boolean, nullable=False, default=True)
```

## 推荐实现：方案1 + 方案3 混合

结合两种方案的优点：

### 数据模型更新

```python
class Session(Base, TimestampMixin):
    """会话表"""
    __tablename__ = "sessions"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(String(255), unique=True, nullable=False, index=True)
    
    # 用户标识（guest 或 registered user 的 UUID）
    user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    
    # 用户类型标识
    is_guest = Column(Boolean, nullable=False, default=True, index=True)
    
    current_phase = Column(String(50), nullable=False, default="intake")
    intake_score = Column(Integer, default=0, nullable=False)
    document_score = Column(Float, default=0.0, nullable=False)
    session_metadata = Column("metadata", JSON, default=dict, nullable=False)
```

### API 更新逻辑

```python
@router.post("/sessions")
async def create_session(request: CreateSessionRequest):
    # 1. 检查是否提供了 user_id（来自 JWT token）
    # 2. 如果有 user_id，验证用户存在，设置 is_guest=False
    # 3. 如果无 user_id，生成 guest UUID，设置 is_guest=True
    
    session_id = str(uuid.uuid4())
    
    if request.user_id:
        # 已登录用户：验证用户存在
        async with get_db_session() as db:
            user = await db.execute(select(User).where(User.id == request.user_id))
            if user.scalar_one_or_none():
                user_id = request.user_id
                is_guest = False
            else:
                raise HTTPException(404, "User not found")
    else:
        # Guest 用户：生成临时 UUID
        user_id = uuid.uuid4()
        is_guest = True
    
    # 创建会话
    new_session = Session(
        id=uuid.uuid4(),
        session_id=session_id,
        user_id=user_id,
        is_guest=is_guest,
        current_phase="intake",
        ...
    )
```

### 权限控制

```python
# Guest 用户限制
GUEST_MAX_SESSIONS_PER_HOUR = 3
GUEST_MAX_MESSAGES_PER_SESSION = 50
GUEST_SESSION_EXPIRY_HOURS = 24

# Registered 用户无限制（或更高限制）
REGISTERED_MAX_SESSIONS_PER_HOUR = 20
```

### 会话列表查询

```python
@router.get("/sessions")
async def list_sessions(user_id: Optional[str] = None):
    """
    列出会话
    
    - Guest 用户：只能通过 session_id 访问单个会话
    - Registered 用户：可以列出所有自己的会话
    """
    if user_id:
        # 验证是否为 registered 用户
        query = select(Session).where(
            Session.user_id == user_id,
            Session.is_guest == False
        )
    else:
        # Guest 用户不应该调用此端点
        raise HTTPException(403, "Guest users cannot list all sessions")
```

## 数据迁移

### 步骤1: 添加 is_guest 字段

```python
# alembic/versions/xxx_add_is_guest.py

def upgrade():
    op.add_column('sessions', 
        sa.Column('is_guest', sa.Boolean(), nullable=False, server_default='true')
    )
    op.create_index('ix_sessions_is_guest', 'sessions', ['is_guest'])

def downgrade():
    op.drop_index('ix_sessions_is_guest')
    op.drop_column('sessions', 'is_guest')
```

### 步骤2: 移除外键约束（如果存在）

```python
def upgrade():
    # 移除外键约束
    op.drop_constraint('sessions_user_id_fkey', 'sessions', type_='foreignkey')

def downgrade():
    # 恢复外键约束
    op.create_foreign_key(
        'sessions_user_id_fkey', 
        'sessions', 'users',
        ['user_id'], ['id'],
        ondelete='CASCADE'
    )
```

## 前端集成

### 场景1: Guest 用户首次访问

```javascript
// 前端不提供 user_id
const response = await fetch('/api/v1/sessions', {
  method: 'POST',
  body: JSON.stringify({})
});
const {session_id, user_id} = await response.json();

// 保存到 localStorage（用于后续访问同一会话）
localStorage.setItem('guest_session_id', session_id);
localStorage.setItem('guest_user_id', user_id);
```

### 场景2: Registered 用户

```javascript
// 从 JWT token 获取 user_id
const token = localStorage.getItem('jwt_token');
const {user_id} = parseJWT(token);

const response = await fetch('/api/v1/sessions', {
  method: 'POST',
  headers: {
    'Authorization': `Bearer ${token}`
  },
  body: JSON.stringify({user_id})
});
```

### 场景3: Guest 升级为 Registered

```javascript
// 用户注册/登录后
async function upgradeGuestSession() {
  const guest_session_id = localStorage.getItem('guest_session_id');
  const guest_user_id = localStorage.getItem('guest_user_id');
  const new_user_id = getCurrentUserId();
  
  // 调用迁移 API（Phase 5 实现）
  await fetch(`/api/v1/sessions/${guest_session_id}/migrate`, {
    method: 'POST',
    body: JSON.stringify({
      old_user_id: guest_user_id,
      new_user_id: new_user_id
    })
  });
  
  // 清理 guest 数据
  localStorage.removeItem('guest_session_id');
  localStorage.removeItem('guest_user_id');
}
```

## Phase 5 集成（未来）

### JWT 可选认证

```python
from fastapi import Depends
from typing import Optional

async def get_current_user_optional(
    token: Optional[str] = Depends(oauth2_scheme_optional)
) -> Optional[User]:
    """可选的用户认证，返回 None 表示 guest"""
    if not token:
        return None
    try:
        user = verify_token(token)
        return user
    except:
        return None

@router.post("/sessions")
async def create_session(
    request: CreateSessionRequest,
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

## 优势总结

### 对用户的好处
1. ✅ 无需注册即可使用
2. ✅ 降低使用门槛
3. ✅ 提高转化率
4. ✅ 可选登录（保存历史）

### 对系统的好处
1. ✅ 灵活的用户管理
2. ✅ 清晰的数据区分
3. ✅ 便于统计分析
4. ✅ 平滑的用户升级路径

### 对开发的好处
1. ✅ 最小代码变更
2. ✅ 向后兼容
3. ✅ 易于测试
4. ✅ 符合现代 Web 应用模式

## 安全考虑

### Guest 用户限制
1. **速率限制**: 每小时最多 3 个会话
2. **会话限制**: 每个会话最多 50 条消息
3. **时效限制**: Guest 会话 24 小时后自动过期
4. **数据清理**: 定期清理过期 guest 会话

### 隐私保护
1. Guest 会话不关联真实用户信息
2. 不记录 IP、设备指纹等敏感信息
3. 用户可随时清除 guest 数据

## 实现优先级

### Phase 2（当前）
- [x] 移除外键约束
- [x] 支持 guest user_id 生成
- [ ] 添加 is_guest 字段
- [ ] 更新 API 逻辑

### Phase 5（认证）
- [ ] JWT 可选认证
- [ ] Guest 会话迁移 API
- [ ] 速率限制（guest vs registered）

### Phase 9（生产加固）
- [ ] Guest 会话自动清理
- [ ] 使用统计分析
- [ ] 转化率追踪

## 测试场景

### 测试1: Guest 用户完整流程
```bash
# 1. 创建会话（无 user_id）
curl -X POST /api/v1/sessions -d '{}'

# 2. 发送消息
curl -X POST /api/v1/sessions/{sid}/messages -d '{"message":"..."}'

# 3. 获取会话状态
curl /api/v1/sessions/{sid}

# 4. 确认操作
curl -X POST /api/v1/sessions/{sid}/confirm -d '{...}'
```

### 测试2: Registered 用户
```bash
# 登录获取 token
TOKEN=$(curl -X POST /api/v1/auth/login -d '{"username":"user1","password":"pass"}' | jq -r '.token')

# 创建会话（带 user_id）
curl -X POST /api/v1/sessions \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"user_id":"uuid-from-token"}'
```

### 测试3: 混合场景
1. Guest 创建会话
2. 完成部分咨询
3. 用户注册/登录
4. 迁移 guest 会话到 registered 用户

## 总结

采用混合方案（移除外键 + is_guest 字段）可以：
1. **立即支持 guest 用户**（Phase 2）
2. **为未来认证做准备**（Phase 5）
3. **最小化代码变更**
4. **保持系统灵活性**

这是最符合 MVP 快速上线目标的方案。
