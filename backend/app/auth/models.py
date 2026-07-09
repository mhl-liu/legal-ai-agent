
"""
认证数据模型

包含：
- User: 用户模型
- APIKey: API Key 模型
- 请求/响应 Schema
"""
from typing import Optional, List
from pydantic import BaseModel, Field
from datetime import datetime
from enum import Enum


# ============================================================
# 枚举
# ============================================================

class UserRole(str, Enum):
    """用户角色"""
    ADMIN = "admin"           # 管理员：全部权限
    USER = "user"             # 普通用户：使用咨询功能
    API_CALLER = "api_caller" # API 调用者：仅通过 API/A2A 调用


class APIKeyScope(str, Enum):
    """API Key 权限范围"""
    FULL = "full"                       # 全部权限
    STATUTE_RETRIEVAL = "statute_retrieval"  # 仅法条检索
    CASE_SEARCH = "case_search"         # 仅案例检索
    DOCUMENT_GENERATION = "document_generation"  # 仅文书生成
    READ_ONLY = "read_only"             # 只读


# ============================================================
# 数据库模型（对应 PostgreSQL 表）
# ============================================================

class UserInDB(BaseModel):
    """数据库中的用户"""
    id: str
    username: str
    email: Optional[str] = None
    hashed_password: str
    role: UserRole = UserRole.USER
    is_active: bool = True
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    last_login: Optional[datetime] = None
    metadata: dict = Field(default_factory=dict)


class APIKeyInDB(BaseModel):
    """数据库中的 API Key"""
    id: str
    name: str                           # Key 名称（如 "生产环境-CRM系统"）
    key_hash: str                       # Key 的哈希值（不存明文）
    key_prefix: str                     # Key 前缀（用于展示，如 "lak_abc1..."）
    owner_id: str                       # 所属用户 ID
    scopes: List[APIKeyScope] = [APIKeyScope.FULL]
    is_active: bool = True
    expires_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.now)
    last_used_at: Optional[datetime] = None
    usage_count: int = 0
    rate_limit: int = 100               # 每分钟请求上限
    metadata: dict = Field(default_factory=dict)


# ============================================================
# 请求 Schema
# ============================================================

class RegisterRequest(BaseModel):
    """注册请求"""
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=8, max_length=128)
    email: Optional[str] = None


class LoginRequest(BaseModel):
    """登录请求"""
    username: str
    password: str


class CreateAPIKeyRequest(BaseModel):
    """创建 API Key 请求"""
    name: str = Field(..., min_length=1, max_length=100)
    scopes: List[APIKeyScope] = [APIKeyScope.FULL]
    expires_in_days: Optional[int] = None  # None = 永不过期
    rate_limit: int = Field(default=100, ge=1, le=10000)


class ChangePasswordRequest(BaseModel):
    """修改密码请求"""
    old_password: str
    new_password: str = Field(..., min_length=8, max_length=128)


# ============================================================
# 响应 Schema
# ============================================================

class TokenResponse(BaseModel):
    """登录响应"""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # 秒
    user: "UserResponse"


class UserResponse(BaseModel):
    """用户信息响应"""
    id: str
    username: str
    email: Optional[str] = None
    role: UserRole
    is_active: bool
    created_at: datetime
    last_login: Optional[datetime] = None


class APIKeyResponse(BaseModel):
    """API Key 响应（创建时返回完整 Key，之后只返回前缀）"""
    id: str
    name: str
    key: Optional[str] = None           # 仅创建时返回完整 Key
    key_prefix: str
    scopes: List[APIKeyScope]
    is_active: bool
    expires_at: Optional[datetime] = None
    created_at: datetime
    last_used_at: Optional[datetime] = None
    usage_count: int
    rate_limit: int


class APIKeyListResponse(BaseModel):
    """API Key 列表响应"""
    total: int
    keys: List[APIKeyResponse]
