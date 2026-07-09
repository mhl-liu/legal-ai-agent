# 企业级法律智能客服系统 - 生产就绪评审报告

**版本**: v1.0  
**评审日期**: 2024  
**当前完成度**: ~70%  
**评审人**: Principal Software Architect

---

## 执行摘要 (Executive Summary)

本报告基于原始架构设计文档与当前代码库实现的对比分析，识别了生产部署前必须完成的所有工作项。当前系统已实现核心 Multi-Agent 架构、LangGraph 工作流、基础 RAG 检索，但仍缺少关键的生产级特性。

### 关键发现

**✅ 已完成的核心功能**:
- LangGraph 多阶段工作流（11个节点）
- 案情采集与评分机制
- 法条 + 案例混合检索（Milvus + Elasticsearch）
- 文书生成与评分
- 三层记忆系统（短期/中期/长期）
- A2A 协议集成
- 基础认证系统（JWT + API Key）

**❌ 缺失的关键功能**:
- 完整的数据库表结构（缺少 8+ 核心表）
- Celery 异步任务集成（未激活）
- WebSocket 实时推送（未实现）
- 前端 UI 实现（仅框架）
- 可观测性栈（ELK + Prometheus + Grafana）
- 生产级部署配置
- 全面的错误处理与重试机制
- 安全加固（审计日志、加密、限流）

**优先级排序**:
1. **P0 - 阻断性**: 数据库 schema 完善、WebSocket 实时通信、前端实现
2. **P1 - 高优**: Celery 任务队列、可观测性、错误处理
3. **P2 - 中优**: 安全加固、性能优化、测试覆盖
4. **P3 - 低优**: 文档完善、监控告警、运维工具

---

## 1. 架构差距分析 (Architecture Gap Analysis)

### 1.1 设计 vs 实现对比表

| 组件 | 架构设计要求 | 当前实现状态 | 差距 |
|------|-------------|-------------|------|
| **Agent 编排** | LangGraph DAG + FSM | ✅ 已实现 11 节点 | 缺少流程可视化面板 |
| **Human-in-the-Loop** | 3 个确认点❌（案情/法条/文书） | ✅ 已实现状态机 | ❌ WebSocket 推送未实现 |
| **法条检索** | 混合检索 + Rerank | ✅ Milvus + ES + Rerank | ✅ 完整 |
| **案例检索** | 结构化字段索引 | ⚠️ 基础实现 | 缺少二级切分策略 |
| **文书生成** | Jinja2 模板 + LLM 填充 | ✅ 已实现 | 缺少多类型文书支持 |
| **评分闭环** | 4 个 Scoring Agent | ✅ 已实现 | 缺少 Calibration 机制 |
| **语义缓存** | Redis Stack L1/L2 | ⚠️ 部分实现 | 未使用 Redis Vector |
| **记忆系统** | 短期/中期/长期 | ✅ 已实现 | 长期记忆需测试验证 |
| **Celery 异步** | RabbitMQ + 4 workers | ❌ 未集成 | 代码存在但未激活 |
| **WebSocket** | 实时流程推送 | ❌ 未实现 | 路由定义但无逻辑 |
| **数据库** | 10+ 表 | ⚠️ 仅 3-4 表 | 缺少审计、Token 统计等 |
| **可观测性** | ELK + Prom + Grafana | ❌ 未部署 | 仅代码占位符 |
| **MCP/A2A** | 标准化对外接口 | ✅ 已实现 | ✅ 完整 |
| **认证** | JWT + OAuth2 + API Key | ⚠️ JWT + API Key | 缺少 SSO 集成 |

### 1.2 核心差距详述

#### 1.2.1 数据持久化 (Database)
**设计要求**: PostgreSQL 存储会话、消息、文书、Token 统计、审计日志  
**当前状态**: 仅实现部分工具函数，表结构不完整  
**影响**: 无法追溯历史、无法计费、无法审计

#### 1.2.2 异步任务队列 (Celery)
**设计要求**: 长耗时任务（法条索引、案例检索）通过 Celery 异步执行  
**当前状态**: Docker Compose 中配置了 celery-worker，但代码未集成  
**影响**: 高并发场景下会阻塞主线程，用户体验差

#### 1.2.3 实时通信 (WebSocket)
**设计要求**: 流程状态、评分结果、Human-in-the-loop 确认通过 WS 推送  
**当前状态**: 路由已定义，但节点内无推送逻辑  
**影响**: 前端无法实时展示进度，用户体验差

#### 1.2.4 前端实现 (Frontend)
**设计要求**: React/Vue3 + WebSocket + React Flow 流程可视化  
**当前状态**: 仅搭建基础框架（Vite + Vue3 + Router），无业务组件  
**影响**: 无法向用户交付可用产品

#### 1.2.5 可观测性 (Observability)
**设计要求**: ELK 日志聚合 + Prometheus 指标 + Grafana 仪表盘 + LangFuse LLM 追踪  
**当前状态**: 仅代码中导入了 tracer，未部署实际服务  
**影响**: 生产问题无法排查，成本无法监控

---

## 2. 代码质量评审 (Code Quality Review)

### 2.1 架构设计质量

**✅ 优点**:
- **清晰的分层**: `app/agents`, `app/api`, `app/core`, `app/services` 职责明确
- **状态机设计**: `GraphState` TypedDict 设计合理，支持增量更新
- **可扩展性**: Agent 节点独立，易于添加新节点
- **配置管理**: 使用 Pydantic Settings，支持环境变量覆盖
- **三层记忆**: 短期/中期/长期分离设计符合架构文档

**⚠️ 需改进**:
- **模块耦合**: 部分节点直接导入服务类，建议通过依赖注入
- **错误处理**: 大量 `try-except` 但缺少统一错误类型定义
- **类型注解**: 部分函数缺少返回类型，降低可维护性

### 2.2 代码重复与冗余

#### 2.2.1 LLM 调用逻辑重复
**问题**: 每个 Agent 节点都重复实现 LLM 调用 + Token 统计  
**位置**:  
- `app/agents/nodes/intake.py`  
- `app/agents/nodes/scoring.py`  
- `app/agents/nodes/document_generation.py`  

**建议**: 创建统一的 `LLMService` 封装调用逻辑
```python
# app/services/llm_service.py
class LLMService:
    async def invoke(self, agent_name: str, prompt: str, **kwargs) -> dict:
        # 统一处理：模型选择、Token 统计、错误重试、Trace
        pass
```

#### 2.2.2 评分逻辑重复
**问题**: `intake_scoring`, `case_scoring`, `document_scoring` 代码结构高度相似  
**建议**: 抽象为 `ScoringAgent` 基类，通过配置区分评分维度

#### 2.2.3 数据库操作重复
**问题**: `app/core/database.py` 中 `execute`, `fetch_one`, `fetch_all` 过于基础  
**建议**: 引入 ORM（已有 SQLAlchemy 依赖），定义 Model 类

### 2.3 耦合度分析

#### 高耦合点
1. **Graph → Services**: Graph 节点直接导入 `milvus_service`, `redis_service`  
   - **建议**: 通过 `state` 传递服务实例或使用依赖注入容器

2. **Memory → Database**: `mid_term.py` 直接调用 `fetch_all`  
   - **建议**: 定义 Repository 层抽象数据访问

3. **API → Graph**: `routes.py` 注释掉的代码直接调用 `legal_graph.ainvoke`  
   - **建议**: 通过 `GraphExecutor` 封装（已实现但未使用）

### 2.4 技术债务清单

| 债务项 | 严重性 | 位置 | 影响 |
|--------|-------|------|------|
| 大量注释掉的代码 | 中 | `routes.py`, `graph_executor.py` | 混淆代码意图 |
| 硬编码配置 | 高 | 多处 `max_retries=3` | 难以调整策略 |
| 缺少单元测试 | 高 | 仅 `test_health.py` | 重构风险高 |
| 日志级别不统一 | 低 | 部分 `print()`，部分 `logger.info()` | 难以调试 |
| 未使用的导入 | 低 | 多个文件 | 代码噪音 |
| `main.py` 混杂业务逻辑 | 中 | 尾部追加 Memory API | 应移至 `routes` |

### 2.5 建议重构项（优先级排序）

**P0 - 立即重构**:
1. **统一 LLM 调用**: 创建 `LLMService`，消除重复代码
2. **激活 Graph Executor**: 将注释的 `routes.py` 替换为 `GraphExecutor` 调用
3. **完善数据库 Models**: 使用 SQLAlchemy ORM 替代原始 SQL

**P1 - 近期重构**:
4. **抽象评分逻辑**: 创建 `ScoringAgent` 基类
5. **统一错误处理**: 定义 `AppException` 体系
6. **依赖注入**: 引入 FastAPI `Depends` 管理服务依赖

**P2 - 技术债务清理**:
7. 删除所有注释代码（保留 Git 历史）
8. 配置项移至 `settings.py`
9. 统一日志记录（禁用 `print`）

---

## 3. 缺失功能清单 (Missing Features)

### 3.1 核心业务功能

| 功能 | 架构设计描述 | 当前状态 | 优先级 |
|------|-------------|---------|--------|
| **文书类型支持** | 起诉状/答辩状/律师函/法律意见书 | ❌ 仅支持单一类型 | P0 |
| **文书模板引擎** | Jinja2 预定义骨架 | ❌ 未实现 | P0 |
| **Query Decomposition** | 将案情拆分为多个子查询 | ❌ 未实现 | P1 |
| **法条同义词扩展** | 法律词典增强检索 | ❌ 未实现 | P1 |
| **案例二级切分** | 裁判要旨/基本案情/裁判结果独立索引 | ❌ 仅一级切分 | P1 |
| **案例 Metadata 过滤** | 案由/适用法条/法院/日期筛选 | ⚠️ 部分实现 | P1 |
| **评分 Agent Calibration** | 基于标注数据集校准评分标准 | ❌ 未实现 | P2 |
| **成本分级策略** | 不同 Agent 使用不同模型降低成本 | ⚠️ 配置支持，但缺少动态调度 | P2 |

### 3.2 用户交互功能

| 功能 | 架构设计描述 | 当前状态 | 优先级 |
|------|-------------|---------|--------|
| **流程可视化面板** | React Flow 实时展示 DAG 进度 | ❌ 未实现 | P0 |
| **WebSocket 实时推送** | 节点状态/评分结果/HITL 请求 | ❌ 未实现 | P0 |
| **多轮追问 UI** | 动态追问问题展示 | ❌ 未实现 | P0 |
| **法条/案例确认 UI** | 可删除/添加的列表界面 | ❌ 未实现 | P0 |
| **文书编辑器** | Markdown 渲染 + 在线编辑 | ❌ 未实现 | P0 |
| **满意度反馈** | 1-5 星评分 + 文本反馈 | ❌ 未实现 | P1 |
| **历史会话列表** | 用户历史咨询记录 | ❌ 未实现 | P1 |

### 3.3 系统级功能

| 功能 | 架构设计描述 | 当前状态 | 优先级 |
|------|-------------|---------|--------|
| **Celery 任务队列** | 异步执行法条索引/案例检索 | ❌ 配置存在但未集成 | P0 |
| **精确哈希缓存** | Query MD5 Hash, TTL=7d | ❌ 未实现 | P1 |
| **法律更新 Pipeline** | 爬虫 + 增量索引 + 缓存失效 | ❌ 未实现 | P2 |
| **SSO 集成** | LDAP/SAML 企业单点登录 | ❌ 未实现 | P2 |
| **多租户隔离** | tenant_id 数据隔离 | ❌ 未实现 | P2 |
| **API Rate Limiting** | Nginx + Redis 限流 | ❌ 未实现 | P1 |
| **审计日志** | 全链路操作日志 | ❌ 未实现 | P1 |

### 3.4 可观测性功能

| 功能 | 架构设计描述 | 当前状态 | 优先级 |
|------|-------------|---------|--------|
| **ELK Stack** | Elasticsearch + Logstash + Kibana | ❌ Docker Compose 未配置 | P1 |
| **Prometheus Metrics** | 延迟/吞吐/错误率指标 | ❌ 未暴露 `/metrics` | P1 |
| **Grafana Dashboard** | 实时监控仪表盘 | ❌ 未部署 | P1 |
| **LangFuse Tracing** | LLM 调用链全追踪 | ⚠️ 代码导入但未配置 | P1 |
| **Cost Dashboard** | Token 消耗趋势及费用分析 | ❌ 未实现 | P1 |
| **Alerting** | 异常评分/高延迟自动告警 | ❌ 未实现 | P2 |

### 3.5 测试与质量保障

| 功能 | 架构设计描述 | 当前状态 | 优先级 |
|------|-------------|---------|--------|
| **单元测试** | pytest 覆盖核心逻辑 | ❌ 仅 `test_health.py` | P0 |
| **集成测试** | Graph 端到端测试 | ❌ 未实现 | P0 |
| **RAGAS 评估** | RAG 质量评估（Faithfulness/Relevancy）| ⚠️ 脚本存在但未集成 CI | P1 |
| **性能测试** | Locust/K6 压力测试 | ❌ 未实现 | P2 |
| **安全测试** | SQL 注入/XSS/CSRF 防护验证 | ❌ 未实现 | P1 |

---

## 4. 后端详细评审 (Backend Deep Dive)

### 4.1 FastAPI 应用架构

**当前状态**: ✅ 良好的基础架构  
**优点**:
- CORS 中间件配置正确
- `lifespan` 生命周期管理服务连接/断开
- 路由分组清晰（`/api/v1`, `/ws`）

**问题与建议**:

| 问题 | 影响 | 建议 |
|------|------|------|
| `main.py` 包含大量业务逻辑（Memory API） | 违反单一职责 | 移至 `app/api/memory_routes.py` |
| 缺少请求 ID 中间件 | 无法追踪单个请求 | 添加 `X-Request-ID` header |
| 缺少全局异常处理器 | 错误响应格式不统一 | 添加 `@app.exception_handler` |
| 未配置 Request Validation Error | 返回 422 但格式不友好 | 自定义 ValidationError handler |
| 静态文件服务未配置 | 前端资源无法访问 | 添加 `app.mount("/static", StaticFiles)` |

**立即行动项**:
```python
# app/middleware/request_id.py
import uuid
from starlette.middleware.base import BaseHTTPMiddleware

class RequestIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response
```

### 4.2 LangGraph 工作流

**当前状态**: ✅ 核心流程已实现  
**实现质量**:
- ✅ 11 个节点清晰定义
- ✅ 条件路由逻辑正确
- ✅ Human-in-the-loop 暂停点正确
- ⚠️ 缺少超时控制
- ❌ 缺少并发限制（多用户同时调用可能耗尽资源）

**问题详述**:

#### 4.2.1 缺少节点超时
**风险**: LLM 调用卡死导致整个流程阻塞  
**建议**: 每个节点添加 `asyncio.wait_for(timeout=60)`

#### 4.2.2 状态持久化不完整
**当前**: `LangGraph` 使用 `MemorySaver`（内存）  
**问题**: 服务重启后会话丢失  
**建议**: 使用 `PostgresSaver` 持久化 checkpoint

```python
from langgraph.checkpoint.postgres import PostgresSaver

checkpointer = PostgresSaver(conn_string=settings.database_url)
compiled = graph.compile(checkpointer=checkpointer)
```

#### 4.2.3 Graph Executor 未激活
**问题**: `graph_executor.py` 完整实现但被注释，`routes.py` 直接调用 `graph`  
**建议**: 启用 `GraphExecutor`，提供统一入口

### 4.3 Celery 集成

**当前状态**: ❌ 配置存在但未使用  
**Docker Compose**: ✅ `celery-worker` 服务已定义  
**代码**: `app/worker.py` 存在但为空

**需补充**:
1. 定义异步任务
```python
# app/worker.py
from celery import Celery
from app.core.config import settings

celery_app = Celery(
    "legal-ai-worker",
    broker=settings.rabbitmq_url,
    backend=settings.redis_url,
)

@celery_app.task(name="index_law_document")
def index_law_document(file_path: str):
    # 索引法条文档
    pass

@celery_app.task(name="index_case_document")
def index_case_document(file_path: str):
    # 索引案例文档
    pass
```

2. 在 API 中触发任务
```python
from app.worker import index_law_document

@router.post("/admin/index-laws")
async def trigger_law_indexing(file_path: str):
    task = index_law_document.delay(file_path)
    return {"task_id": task.id, "status": "queued"}
```

### 4.4 Redis 使用

**当前状态**: ⚠️ 基础连接已实现，但功能不完整

| 功能 | 设计要求 | 当前状态 | 缺失 |
|------|---------|---------|------|
| 会话缓存 | TTL=2h | ✅ `short_term.py` | 无 |
| 精确哈希缓存 | MD5 Query | ❌ 未实现 | `app/services/cache_service.py` |
| 语义缓存 | Redis Vector Search | ❌ 未实现 | 需 Redis Stack 7.x |
| Rate Limiting | Token Bucket | ❌ 未实现 | `slowapi` 库 |

**立即行动项**:  
实现精确哈希缓存（快速优化成本）
```python
# app/services/cache_service.py
import hashlib
import json

class CacheService:
    async def get_cached_result(self, query: dict) -> Optional[dict]:
        cache_key = self._make_key(query)
        result = await redis.get(cache_key)
        return json.loads(result) if result else None
    
    async def cache_result(self, query: dict, result: dict, ttl=604800):  # 7 days
        cache_key = self._make_key(query)
        await redis.setex(cache_key, ttl, json.dumps(result))
    
    def _make_key(self, query: dict) -> str:
        canonical = json.dumps(query, sort_keys=True)
        return f"cache:exact:{hashlib.md5(canonical.encode()).hexdigest()}"
```

### 4.5 PostgreSQL 与 ORM

**当前状态**: ⚠️ 低级 API（asyncpg），缺少 ORM  
**问题**:
- 表结构未定义（见第 6 节详细分析）
- 原始 SQL 难以维护
- 缺少 migration 管理（Alembic 已安装但未初始化）

**建议**: 使用 SQLAlchemy 异步 ORM  
**行动项**: 见第 6 节《数据库评审》

### 4.6 Milvus 向量数据库

**当前状态**: ✅ 基础功能完整  
**优点**:
- Collection 创建逻辑正确
- 混合检索（Dense + Sparse）已实现
- Reranker 集成完善

**优化建议**:
1. **索引参数调优**: 当前 HNSW `M=16, efConstruction=200`，生产环境建议 `M=32, efConstruction=400`
2. **分片策略**: 当前单分片，数据量 > 1M 条建议配置多分片
3. **备份策略**: 未配置定期备份，建议每日备份至 S3

### 4.7 认证与授权

**当前状态**: ⚠️ 基础功能完整，缺少企业级特性

| 功能 | 状态 | 缺失 |
|------|------|------|
| JWT 认证 | ✅ | Refresh Token 轮换机制 |
| API Key | ✅ | 自动过期清理 |
| 密码哈希 | ✅ Bcrypt | 无 |
| RBAC | ⚠️ 3 个角色 | 细粒度权限（Resource + Action）|
| SSO | ❌ | LDAP/SAML 集成 |
| 审计日志 | ❌ | 登录/敏感操作记录 |

### 4.8 错误处理

**当前状态**: ❌ 不统一且不完整  
**问题**:
- 大量 `except Exception as e: logger.error(e)`，吞掉了错误
- 缺少自定义异常类型
- HTTP 错误码使用不规范

**建议架构**:
```python
# app/core/exceptions.py
class AppException(Exception):
    def __init__(self, message: str, code: str, status_code: int = 500):
        self.message = message
        self.code = code
        self.status_code = status_code

class ValidationError(AppException):
    def __init__(self, message: str):
        super().__init__(message, "VALIDATION_ERROR", 400)

class ResourceNotFound(AppException):
    def __init__(self, resource: str, id: str):
        super().__init__(f"{resource} {id} not found", "NOT_FOUND", 404)

# 全局异常处理器
@app.exception_handler(AppException)
async def app_exception_handler(request, exc: AppException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message}}
    )
```

### 4.9 API 设计评审

**问题**: `routes.py` 整个文件被注释  
**影响**: 无法通过 REST API 调用系统

**需实现的 API 端点**:

```
POST   /api/v1/sessions                    # 创建会话
POST   /api/v1/sessions/{id}/messages      # 发送消息
GET    /api/v1/sessions/{id}               # 获取会话状态
POST   /api/v1/sessions/{id}/confirm-case  # 确认案情
POST   /api/v1/sessions/{id}/confirm-statutes  # 确认法条
POST   /api/v1/sessions/{id}/confirm-document  # 确认文书
GET    /api/v1/sessions                    # 用户历史会话列表
GET    /api/v1/memory/stats                # Memory 统计
DELETE /api/v1/memory/my-data              # 删除我的记忆
```

---

## 5. 前端详细评审 (Frontend Deep Dive)

### 5.1 技术栈评估

**当前状态**: ⚠️ 框架搭建完成，业务逻辑缺失

| 组件 | 已安装 | 状态 | 缺失 |
|------|-------|------|------|
| Vue 3 | ✅ 3.4.0 | 框架OK | 业务组件 |
| Vue Router | ✅ 4.3.0 | 路由定义基础 | 守卫逻辑 |
| Pinia | ✅ 2.1.7 | 未使用 | Store 定义 |
| TypeScript | ✅ 5.4.0 | 配置OK | 类型定义不完整 |
| WebSocket Client | ❌ | 未安装 | 需添加 |
| React Flow (流程图) | ❌ | 未安装 | Vue Flow 替代 |
| Markdown 渲染 | ✅ marked 12.0.0 | 未使用 | 集成到组件 |
| UI 组件库 | ❌ | 无 | 建议 Element Plus |

### 5.2 目录结构分析

```
frontend/src/
├── components/       # 组件目录（空）
│   └── chat/
│       └── ChatView.vue   # 仅导入声明，未实现
├── services/         # API 服务（空）
├── stores/           # Pinia Store（空）
├── types/            # TypeScript 类型（空）
├── views/            # 页面组件
│   ├── Home.vue      # 未实现
│   └── Login.vue     # 未实现
├── App.vue           # 根组件（基础）
└── main.ts           # 入口文件（OK）
```

**问题**: 所有业务文件均为空或未创建

### 5.3 需实现的核心组件

#### 5.3.1 聊天界面组件
```
src/components/chat/
├── ChatView.vue           # 主聊天容器
├── MessageList.vue        # 消息列表（支持 Markdown）
├── MessageInput.vue       # 输入框（支持文件上传）
├── FlowVisualization.vue  # LangGraph 流程可视化（Vue Flow）
├── ConfirmationPanel.vue  # Human-in-the-loop 确认面板
│   ├── CaseConfirm.vue    # 案情确认
│   ├── StatuteConfirm.vue # 法条确认
│   └── DocumentConfirm.vue# 文书确认
└── DocumentPreview.vue    # 文书预览与编辑
```

#### 5.3.2 API 服务层
```typescript
// src/services/api.ts
export class APIClient {
  async createSession(): Promise<{ session_id: string }>
  async sendMessage(sessionId: string, message: string): Promise<void>
  async confirmCase(sessionId: string, confirmed: boolean): Promise<void>
  async confirmStatutes(sessionId: string, action: object): Promise<void>
  async confirmDocument(sessionId: string, confirmed: boolean): Promise<void>
  async getSessionHistory(): Promise<Session[]>
}

// src/services/websocket.ts
export class WebSocketService {
  connect(sessionId: string): void
  onMessage(callback: (msg: WSMessage) => void): void
  onPhaseChange(callback: (phase: string) => void): void
  disconnect(): void
}
```

#### 5.3.3 状态管理 (Pinia Stores)
```typescript
// src/stores/session.ts
export const useSessionStore = defineStore('session', {
  state: () => ({
    currentSessionId: null,
    currentPhase: 'idle',
    messages: [],
    awaitingConfirmation: null,
    caseData: null,
    statutes: [],
    cases: [],
    document: null,
  }),
  actions: {
    async startSession(initialMessage: string) { },
    async sendMessage(message: string) { },
    handleWSMessage(message: WSMessage) { },
    confirmCase(confirmed: boolean) { },
  },
})

// src/stores/auth.ts
export const useAuthStore = defineStore('auth', {
  state: () => ({
    token: null,
    user: null,
    isAuthenticated: false,
  }),
  actions: {
    async login(username: string, password: string) { },
    async refreshToken() { },
    logout() { },
  },
})
```

#### 5.3.4 TypeScript 类型定义
```typescript
// src/types/models.ts
export interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  timestamp: string
  phase?: string
}

export interface Session {
  session_id: string
  current_phase: string
  created_at: string
  last_message: string
}

export interface WSMessage {
  type: 'phase_change' | 'awaiting_confirm' | 'message' | 'progress'
  data: any
}

export interface CaseData {
  summary: string
  structured_case: object
  intake_score: number
  professional_description: string
}
```

### 5.4 WebSocket 集成

**当前状态**: ❌ 未实现  
**需求**: 实时接收服务端推送

**实现示例**:
```typescript
// src/services/websocket.ts
export class WebSocketService {
  private ws: WebSocket | null = null
  private reconnectAttempts = 0
  private maxReconnectAttempts = 5

  connect(sessionId: string) {
    const wsUrl = `ws://${import.meta.env.VITE_API_HOST}/ws/${sessionId}`
    this.ws = new WebSocket(wsUrl)

    this.ws.onopen = () => {
      console.log('WebSocket connected')
      this.reconnectAttempts = 0
    }

    this.ws.onmessage = (event) => {
      const message = JSON.parse(event.data)
      this.handleMessage(message)
    }

    this.ws.onerror = (error) => {
      console.error('WebSocket error:', error)
    }

    this.ws.onclose = () => {
      console.log('WebSocket closed')
      this.attemptReconnect(sessionId)
    }
  }

  private handleMessage(message: WSMessage) {
    // 分发到对应的回调
    switch (message.type) {
      case 'phase_change':
        this.phaseChangeCallbacks.forEach(cb => cb(message.data))
        break
      case 'awaiting_confirm':
        this.confirmCallbacks.forEach(cb => cb(message.data))
        break
      // ... 其他类型
    }
  }

  private attemptReconnect(sessionId: string) {
    if (this.reconnectAttempts < this.maxReconnectAttempts) {
      setTimeout(() => {
        this.reconnectAttempts++
        this.connect(sessionId)
      }, 2000 * this.reconnectAttempts)
    }
  }
}
```

### 5.5 流程可视化

**架构要求**: React Flow / D3.js 展示 LangGraph DAG  
**Vue 替代方案**: Vue Flow (https://vueflow.dev/)

**安装**:
```bash
npm install @vue-flow/core @vue-flow/background @vue-flow/controls
```

**实现示例**:
```vue
<!-- src/components/chat/FlowVisualization.vue -->
<template>
  <VueFlow v-model="elements" :fit-view-on-init="true">
    <Background />
    <Controls />
  </VueFlow>
</template>

<script setup lang="ts">
import { VueFlow, Background, Controls } from '@vue-flow/core'
import { computed } from 'vue'
import { useSessionStore } from '@/stores/session'

const sessionStore = useSessionStore()

const elements = computed(() => {
  const nodes = [
    { id: 'intake', type: 'default', label: '案情采集', 
      position: { x: 0, y: 0 },
      data: { active: sessionStore.currentPhase === 'intake' }
    },
    { id: 'scoring', type: 'default', label: '案情评分', 
      position: { x: 200, y: 0 },
      data: { active: sessionStore.currentPhase === 'scoring' }
    },
    // ... 其他节点
  ]

  const edges = [
    { id: 'e1', source: 'intake', target: 'scoring' },
    // ... 其他边
  ]

  return { nodes, edges }
})
</script>
```

### 5.6 认证流程

**需实现**:
1. 登录页面（JWT 获取）
2. Token 存储（localStorage + 内存）
3. 自动刷新（Refresh Token）
4. 路由守卫（未登录跳转）

```typescript
// src/router/guards.ts
export function setupAuthGuard(router: Router) {
  router.beforeEach(async (to, from, next) => {
    const authStore = useAuthStore()
    
    // 公开路由
    if (to.meta.public) {
      next()
      return
    }

    // 检查登录状态
    if (!authStore.isAuthenticated) {
      next({ name: 'login', query: { redirect: to.fullPath } })
      return
    }

    // Token 快过期，刷新
    if (authStore.shouldRefreshToken()) {
      await authStore.refreshToken()
    }

    next()
  })
}
```

### 5.7 缺失的 UI 组件

**需安装 UI 库**: Element Plus (推荐) 或 Ant Design Vue

```bash
npm install element-plus
npm install @element-plus/icons-vue
```

**需要的组件**:
- ElButton, ElInput, ElDialog (基础)
- ElCard, ElTag, ElBadge (展示)
- ElSteps (流程步骤)
- ElTimeline (消息历史)
- ElRate (满意度评分)
- ElDrawer (侧边栏)

### 5.8 前端优先级任务清单

**P0 - 阻断性（无法交付产品）**:
1. 实现 ChatView 主界面
2. 实现 MessageList + MessageInput
3. 实现 WebSocket 连接与消息处理
4. 实现 API Service 层
5. 实现 Pinia Store（session + auth）
6. 实现登录页面与认证流程

**P1 - 高优先级**:
7. 实现 Human-in-the-loop 确认面板
8. 实现 FlowVisualization 可视化
9. 实现 DocumentPreview 文书预览
10. 实现历史会话列表

**P2 - 中优先级**:
11. 错误提示与加载状态
12. 响应式布局（移动端适配）
13. 主题切换（暗色模式）

---

## 6. 数据库详细评审 (Database Review)

### 6.1 当前数据库状态

**问题**: 仅实现了工具函数（`database.py`），未定义表结构  
**影响**: 无法持久化数据，重启后所有会话丢失

**当前可用表**: 根据 `database.py` 中的 SQL 推断，可能存在以下表（但未找到 DDL）:
- `sessions` - 会话基础信息
- `messages` - 对话消息
- `documents` - 生成的文书

### 6.2 必需的数据库表结构

根据架构文档和业务需求，完整的表结构应包含：

#### 6.2.1 **users** 表 - 用户管理
**用途**: 存储用户基础信息、认证凭证  
**字段设计**:
```sql
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    username VARCHAR(50) UNIQUE NOT NULL,
    email VARCHAR(255) UNIQUE,
    hashed_password VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'user',  -- admin/user/api_caller
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    last_login TIMESTAMP,
    metadata JSONB DEFAULT '{}'
);

CREATE INDEX idx_users_username ON users(username);
CREATE INDEX idx_users_email ON users(email);
```

**SQLAlchemy Model**:
```python
from sqlalchemy import Column, String, Boolean, DateTime, JSON
from sqlalchemy.dialects.postgresql import UUID
import uuid

class User(Base):
    __tablename__ = "users"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username = Column(String(50), unique=True, nullable=False, index=True)
    email = Column(String(255), unique=True, index=True)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default="user")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
    last_login = Column(DateTime)
    metadata = Column(JSON, default={})
```

#### 6.2.2 **api_keys** 表 - API Key 管理
**用途**: 支持外部系统通过 API Key 调用  
**字段设计**:
```sql
CREATE TABLE api_keys (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(100) NOT NULL,
    key_hash VARCHAR(255) UNIQUE NOT NULL,  -- 哈希后的 Key
    key_prefix VARCHAR(20) NOT NULL,         -- 展示用前缀（如 lak_abc...）
    owner_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    scopes TEXT[] DEFAULT ARRAY['full'],     -- 权限范围
    is_active BOOLEAN DEFAULT TRUE,
    expires_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW(),
    last_used_at TIMESTAMP,
    usage_count BIGINT DEFAULT 0,
    rate_limit INT DEFAULT 100,              -- 每分钟请求上限
    metadata JSONB DEFAULT '{}'
);

CREATE INDEX idx_api_keys_key_hash ON api_keys(key_hash);
CREATE INDEX idx_api_keys_owner ON api_keys(owner_id);
```

#### 6.2.3 **sessions** 表 - 会话管理
**用途**: 存储每次咨询会话的状态  
**字段设计**:
```sql
CREATE TABLE sessions (
    session_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    current_phase VARCHAR(50) DEFAULT 'intake',  -- intake/scoring/...
    
    -- 评分
    intake_score FLOAT DEFAULT 0,
    document_score FLOAT DEFAULT 0,
    
    -- 统计
    message_count INT DEFAULT 0,
    token_usage JSONB DEFAULT '{}',              -- {intake: 100, statute: 200, ...}
    total_cost FLOAT DEFAULT 0,
    
    -- 时间
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    completed_at TIMESTAMP,
    duration_seconds INT,
    
    -- 附加信息
    metadata JSONB DEFAULT '{}'
);

CREATE INDEX idx_sessions_user ON sessions(user_id);
CREATE INDEX idx_sessions_phase ON sessions(current_phase);
CREATE INDEX idx_sessions_created_at ON sessions(created_at DESC);
```

#### 6.2.4 **messages** 表 - 对话消息
**用途**: 存储每条用户/助手消息  
**字段设计**:
```sql
CREATE TABLE messages (
    id BIGSERIAL PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
    role VARCHAR(20) NOT NULL,              -- user/assistant/system
    content TEXT NOT NULL,
    phase VARCHAR(50),                       -- 所属阶段
    created_at TIMESTAMP DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'              -- score, node_name 等
);

CREATE INDEX idx_messages_session ON messages(session_id, created_at);
CREATE INDEX idx_messages_phase ON messages(phase);
```

#### 6.2.5 **consultation_summaries** 表 - 咨询摘要（中期记忆）
**用途**: LLM 生成的会话摘要，用于历史检索  
**字段设计**:
```sql
CREATE TABLE consultation_summaries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    session_id UUID NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
    
    -- 摘要内容
    summary TEXT NOT NULL,
    case_type VARCHAR(50),                   -- labor/contract/tort/...
    legal_issues TEXT[],
    key_facts TEXT[],
    applicable_laws TEXT[],
    outcome TEXT,
    
    -- 用户反馈
    user_satisfaction INT CHECK (user_satisfaction BETWEEN 1 AND 5),
    user_feedback TEXT,
    document_modifications TEXT[],
    
    -- 元数据
    tags TEXT[],
    importance VARCHAR(20) DEFAULT 'medium',  -- high/medium/low
    embedding VECTOR(1024),                   -- 向量（需安装 pgvector）
    consultation_duration_seconds INT,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_summaries_user ON consultation_summaries(user_id, created_at DESC);
CREATE INDEX idx_summaries_case_type ON consultation_summaries(case_type);
CREATE INDEX idx_summaries_embedding ON consultation_summaries USING ivfflat (embedding vector_cosine_ops);
```

#### 6.2.6 **user_preferences** 表 - 用户偏好（中期记忆）
**用途**: 从历史交互提取的用户偏好  
**字段设计**:
```sql
CREATE TABLE user_preferences (
    user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    
    -- 偏好设置
    document_style VARCHAR(50) DEFAULT 'professional',    -- professional/simple/detailed
    language_level VARCHAR(50) DEFAULT 'intermediate',    -- basic/intermediate/advanced
    preferred_case_types TEXT[],
    interaction_style VARCHAR(50) DEFAULT 'balanced',     -- concise/balanced/detailed
    
    -- 统计
    total_consultations INT DEFAULT 0,
    avg_satisfaction FLOAT DEFAULT 0,
    last_consultation_at TIMESTAMP,
    
    updated_at TIMESTAMP DEFAULT NOW()
);
```

#### 6.2.7 **user_profiles** 表 - 用户画像（长期记忆）
**用途**: 长期记忆系统的用户画像  
**字段设计**:
```sql
CREATE TABLE user_profiles (
    user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    
    -- 画像数据
    dominant_case_types JSONB DEFAULT '{}',  -- {labor: 10, contract: 5, ...}
    expertise_level VARCHAR(50) DEFAULT 'beginner',
    interaction_stats JSONB DEFAULT '{}',    -- {avg_session_length: 15, ...}
    document_style_preference VARCHAR(50),
    successful_consultation_rate FLOAT,
    
    -- 行为特征
    typical_questions TEXT[],
    preferred_statutes TEXT[],
    
    updated_at TIMESTAMP DEFAULT NOW(),
    last_learning_at TIMESTAMP
);
```

#### 6.2.8 **legal_patterns** 表 - 法律模式学习（长期记忆）
**用途**: 高频案件类型的处理模式  
**字段设计**:
```sql
CREATE TABLE legal_patterns (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pattern_name VARCHAR(100) NOT NULL,
    case_type VARCHAR(50),
    
    -- 模式特征
    typical_questions TEXT[],
    recommended_statutes TEXT[],
    success_rate FLOAT,
    usage_count INT DEFAULT 0,
    
    -- 学习数据
    learned_from_sessions TEXT[],
    last_updated TIMESTAMP DEFAULT NOW(),
    
    metadata JSONB DEFAULT '{}'
);

CREATE INDEX idx_patterns_case_type ON legal_patterns(case_type);
CREATE INDEX idx_patterns_success_rate ON legal_patterns(success_rate DESC);
```

#### 6.2.9 **documents** 表 - 生成的文书
**用途**: 存储生成的法律文书及其版本  
**字段设计**:
```sql
CREATE TABLE documents (
    id BIGSERIAL PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
    doc_type VARCHAR(50) NOT NULL,           -- legal_opinion/complaint/...
    content TEXT NOT NULL,
    score FLOAT,
    version INT DEFAULT 1,
    
    -- 引用
    referenced_statutes JSONB DEFAULT '[]',
    referenced_cases JSONB DEFAULT '[]',
    
    created_at TIMESTAMP DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'
);

CREATE INDEX idx_documents_session ON documents(session_id, version);
```

#### 6.2.10 **token_usage_log** 表 - Token 消耗统计
**用途**: 用于成本分析和计费  
**字段设计**:
```sql
CREATE TABLE token_usage_log (
    id BIGSERIAL PRIMARY KEY,
    session_id UUID REFERENCES sessions(session_id) ON DELETE CASCADE,
    user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    agent_name VARCHAR(50) NOT NULL,         -- intake/statute/document/...
    model VARCHAR(100) NOT NULL,             -- gpt-oss-120b/...
    prompt_tokens INT NOT NULL,
    completion_tokens INT NOT NULL,
    total_tokens INT NOT NULL,
    cost_usd FLOAT,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_token_log_session ON token_usage_log(session_id);
CREATE INDEX idx_token_log_user_date ON token_usage_log(user_id, created_at DESC);
CREATE INDEX idx_token_log_agent ON token_usage_log(agent_name);
```

#### 6.2.11 **audit_logs** 表 - 审计日志
**用途**: 安全审计、合规要求  
**字段设计**:
```sql
CREATE TABLE audit_logs (
    id BIGSERIAL PRIMARY KEY,
    user_id UUID REFERENCES users(id),
    action VARCHAR(100) NOT NULL,            -- login/create_session/delete_memory/...
    resource_type VARCHAR(50),               -- session/document/user/...
    resource_id VARCHAR(255),
    details JSONB DEFAULT '{}',
    ip_address INET,
    user_agent TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_audit_logs_user ON audit_logs(user_id, created_at DESC);
CREATE INDEX idx_audit_logs_action ON audit_logs(action);
CREATE INDEX idx_audit_logs_resource ON audit_logs(resource_type, resource_id);
```

### 6.3 缺失的索引

**性能关键索引**:
```sql
-- 会话查询优化
CREATE INDEX idx_sessions_user_phase ON sessions(user_id, current_phase);

-- 消息分页优化
CREATE INDEX idx_messages_session_created ON messages(session_id, created_at DESC);

-- 摘要向量检索（需 pgvector 扩展）
CREATE EXTENSION IF NOT EXISTS vector;
CREATE INDEX idx_summaries_embedding_ivfflat 
  ON consultation_summaries 
  USING ivfflat (embedding vector_cosine_ops) 
  WITH (lists = 100);

-- 审计日志查询优化
CREATE INDEX idx_audit_logs_created_at ON audit_logs(created_at DESC);
```

### 6.4 Alembic Migration 初始化

**当前状态**: Alembic 已安装但未初始化  
**操作步骤**:
```bash
cd backend
alembic init alembic
```

**修改 `alembic.ini`**:
```ini
sqlalchemy.url = postgresql://legal_ai:legal_ai_2024@localhost:5432/legal_ai_db
```

**修改 `alembic/env.py`**:
```python
from app.core.database import Base
from app.models import *  # 导入所有 Model

target_metadata = Base.metadata
```

**创建初始 Migration**:
```bash
alembic revision --autogenerate -m "initial schema"
alembic upgrade head
```

### 6.5 数据库设计建议

**分区策略** (未来优化):
- `messages` 表按月分区（时间序列数据）
- `audit_logs` 表按月分区
- `token_usage_log` 表按月分区

**归档策略**:
- 超过 6 个月的 `messages` 归档至冷存储（S3）
- 超过 1 年的 `audit_logs` 归档

**备份策略**:
- 每日增量备份
- 每周全量备份
- 保留 30 天备份

---

## 7. 记忆模块评审 (Memory Module Review)

### 7.1 当前实现评估

**已实现**: ✅ 三层记忆架构完整  
**质量**: ⚠️ 代码质量良好，但需验证与测试

| 层级 | 存储 | 功能 | 状态 | 问题 |
|------|------|------|------|------|
| **短期记忆** | Redis (TTL=2h) | 当前会话消息 + 状态 | ✅ 已实现 | Redis 连接未测试回退逻辑 |
| **中期记忆** | PostgreSQL + Milvus | 历史摘要 + 用户偏好 | ✅ 已实现 | 向量检索未测试 |
| **长期记忆** | PostgreSQL | 用户画像 + 模式学习 | ✅ 已实现 | 需测试验证 |

### 7.2 短期记忆（Short-Term Memory）

**实现文件**: `app/memory/short_term.py`  
**存储**: Redis  
**TTL**: 2 小时

**功能清单**:
- ✅ 消息添加与检索
- ✅ 会话状态持久化
- ✅ 会话删除（归档后清理）
- ⚠️ Fallback 机制（Redis 宕机时内存兜底）

**问题与建议**:

#### 7.2.1 Redis 连接失败处理
**当前**: 有 `try-except` 但未实现内存 fallback  
**建议**: 添加内存字典兜底
```python
class ShortTermMemory:
    def __init__(self):
        self._redis: Optional[Redis] = None
        self._memory_fallback: Dict = {}  # Redis 不可用时的内存兜底
        self._use_fallback = False
    
    async def add_message(self, ...):
        if self._use_fallback:
            # 使用内存字典
            return self._add_message_memory(...)
        try:
            return await self._add_message_redis(...)
        except Exception as e:
            logger.warning("Redis unavailable, fallback to memory")
            self._use_fallback = True
            return self._add_message_memory(...)
```

#### 7.2.2 消息窗口管理
**当前**: `get_messages(limit=N)` 简单裁剪  
**建议**: 支持智能窗口（保留首尾，压缩中间）
```python
async def get_messages_smart(self, session_id: str, max_tokens: int = 2000):
    """智能窗口：保留最新N条 + 最早的系统消息"""
    all_msgs = await self.get_messages(session_id, limit=100)
    
    # 保留前3条（系统消息 + 初始问题）
    head = all_msgs[:3]
    # 保留最新10条
    tail = all_msgs[-10:]
    
    return head + tail
```

### 7.3 中期记忆（Mid-Term Memory）

**实现文件**: `app/memory/mid_term.py`  
**存储**: PostgreSQL (摘要/偏好) + Milvus (向量)

**功能清单**:
- ✅ 咨询摘要存储
- ✅ 向量嵌入与检索
- ✅ 用户偏好管理
- ⚠️ 向量检索未充分测试

**问题与建议**:

#### 7.3.1 向量检索性能
**当前**: 直接调用 Milvus `search()`  
**建议**: 添加两阶段检索优化
```python
async def search_relevant(self, user_id: str, query: str, top_k: int = 5):
    # 第一阶段：语义检索 Top 20
    query_embedding = await self._embed(query)
    candidates = await self._milvus.search(
        collection="consultation_summaries",
        query_vectors=[query_embedding],
        filter=f"user_id == '{user_id}'",
        limit=20,
    )
    
    # 第二阶段：Rerank 精排 Top 5
    if self._reranker:
        reranked = await self._reranker.rank(
            query=query,
            documents=[c['summary'] for c in candidates],
        )
        return reranked[:top_k]
    
    return candidates[:top_k]
```

#### 7.3.2 用户偏好更新策略
**当前**: 每次归档更新偏好  
**问题**: 未考虑时间衰减（远期偏好影响过大）  
**建议**: 引入时间衰减因子
```python
async def update_preference(self, user_id: str, new_consultation: ConsultationSummary):
    pref = await self.get_preference(user_id) or UserPreference(user_id=user_id)
    
    # 计算时间衰减权重
    days_since_last = (datetime.now() - pref.last_consultation_at).days
    decay_factor = 0.95 ** days_since_last  # 每天衰减 5%
    
    # 加权更新偏好
    pref.document_style = self._weighted_update(
        old=pref.document_style,
        new=new_consultation.preferred_style,
        weight=decay_factor,
    )
```

### 7.4 长期记忆（Long-Term Memory）

**实现文件**: `app/memory/long_term.py`  
**存储**: PostgreSQL

**功能清单**:
- ✅ 用户画像生成
- ✅ 法律模式学习
- ⚠️ 需测试验证

**问题与建议**:

#### 7.4.1 用户画像生成策略
**当前**: 基于统计聚合  
**建议**: 引入 LLM 生成自然语言画像
```python
async def generate_profile_summary(self, user_id: str) -> str:
    """使用 LLM 生成用户画像文本"""
    stats = await self._get_user_stats(user_id)
    summaries = await self.mid_term.get_user_summaries(user_id, limit=10)
    
    prompt = f"""
    基于以下数据生成用户画像摘要（3-5句话）：
    
    **统计数据**:
    - 总咨询次数: {stats['total_consultations']}
    - 主要案件类型: {stats['dominant_case_types']}
    - 平均满意度: {stats['avg_satisfaction']}
    
    **近期咨询**:
    {[s.summary for s in summaries[:5]]}
    
    生成一段专业的用户画像，供 Agent 参考。
    """
    
    profile_text = await llm.invoke(prompt)
    return profile_text
```

#### 7.4.2 模式学习触发时机
**当前**: 每次归档时学习  
**问题**: 高频触发可能影响性能  
**建议**: 异步批量学习
```python
# 通过 Celery 异步学习
@celery_app.task
def learn_patterns_batch(summaries: List[ConsultationSummary]):
    """批量学习法律模式"""
    # 聚类相似案件
    clusters = cluster_by_similarity(summaries)
    
    for cluster in clusters:
        pattern = extract_pattern(cluster)
        save_or_update_pattern(pattern)
```

### 7.5 记忆上下文组装（MemoryContext）

**实现文件**: `app/memory/models.py` 中的 `MemoryContext.to_prompt_string()`

**当前实现**: ✅ 基础逻辑正确  
**问题**: Token 估算不准确（简单字符数除以 2）

**建议**: 使用 `tiktoken` 精确计算
```python
import tiktoken

def to_prompt_string(self, max_tokens: int = 2000) -> str:
    encoding = tiktoken.encoding_for_model("gpt-4")
    
    parts = []
    current_tokens = 0
    
    for section in [
        self._user_profile_section(),
        self._pattern_recommendation_section(),
        self._user_preference_section(),
        self._relevant_history_section(),
    ]:
        section_tokens = len(encoding.encode(section))
        if current_tokens + section_tokens < max_tokens:
            parts.append(section)
            current_tokens += section_tokens
        else:
            break
    
    return "\n".join(parts)
```

### 7.6 记忆系统集成测试建议

**测试场景**:
1. **短期记忆持久化**: 会话消息写入 Redis 后，服务重启能否恢复
2. **中期记忆检索**: 相似案件能否被正确召回
3. **长期记忆学习**: 10 次同类咨询后，用户画像是否更新
4. **记忆隔离**: 不同用户的记忆互不干扰
5. **隐私删除**: 删除用户记忆后，检索不再返回

**测试脚本示例**:
```python
# tests/test_memory_integration.py
async def test_memory_lifecycle():
    manager = await get_memory_manager()
    
    # 1. 创建会话并添加消息
    await manager.add_message(
        session_id="test_session",
        user_id="test_user",
        role="user",
        content="我被公司辞退了",
    )
    
    # 2. 获取上下文
    context = await manager.get_context(
        session_id="test_session",
        user_id="test_user",
        current_query="劳动合同解除",
    )
    
    assert len(context.current_messages) == 1
    
    # 3. 归档会话
    summary = await manager.archive_session(
        session_id="test_session",
        user_id="test_user",
        case_description="劳动合同解除",
    )
    
    assert summary is not None
    
    # 4. 验证中期记忆
    history = await manager.get_user_history("test_user", limit=5)
    assert len(history) == 1
    
    # 5. 验证长期记忆
    profile = await manager.get_user_profile("test_user")
    assert profile is not None
```

### 7.7 生产就绪建议

**P0 - 立即修复**:
1. 实现 Redis Fallback（内存兜底）
2. 完善向量检索错误处理
3. 添加记忆系统集成测试

**P1 - 近期优化**:
4. 引入 `tiktoken` 精确 Token 计算
5. 实现两阶段检索（Semantic + Rerank）
6. 异步批量学习法律模式

**P2 - 长期优化**:
7. 用户偏好时间衰减
8. LLM 生成用户画像
9. 记忆压缩策略（长期记忆定期归档）

---

## 8. AWS 部署评审 (AWS Deployment Review)

### 8.1 当前部署状态

**当前**: Docker Compose 本地开发环境  
**目标**: AWS 生产部署（自托管架构）

### 8.2 生产部署架构图

```
┌─────────────────────────────────────────────────────────────┐
│                        Internet                              │
└────────────────────────┬────────────────────────────────────┘
                         │
                    ┌────▼────┐
                    │  Route53 │ DNS 解析
                    └────┬────┘
                         │
                    ┌────▼────┐
                    │   ALB    │ Application Load Balancer
                    │ (HTTPS)  │ SSL Termination
                    └────┬────┘
                         │
         ┌───────────────┼───────────────┐
         │               │               │
    ┌────▼────┐     ┌────▼────┐    ┌────▼────┐
    │ ECS/EC2 │     │ ECS/EC2 │    │ ECS/EC2 │  Frontend Nginx
    │Frontend │     │Frontend │    │Frontend │
    └────┬────┘     └────┬────┘    └────┬────┘
         │               │               │
         └───────────────┼───────────────┘
                         │
                    ┌────▼────┐
                    │   ALB    │ Internal Load Balancer
                    │(Backend) │
                    └────┬────┘
                         │
         ┌───────────────┼──────────────────────┐
         │               │                      │
    ┌────▼────┐     ┌────▼────┐          ┌────▼────┐
    │ ECS/EC2 │     │ ECS/EC2 │          │ ECS/EC2 │  Backend FastAPI
    │Backend 1│     │Backend 2│          │Backend 3│
    └────┬────┘     └────┬────┘          └────┬────┘
         │               │                      │
         └───────────────┼──────────────────────┘
                         │
     ┌───────────────────┼──────────────────────────────┐
     │                   │                              │
┌────▼────┐        ┌────▼────┐                   ┌────▼────┐
│  RDS    │        │ElastiCache│                 │   SQS   │
│Postgres │        │  Redis   │                 │RabbitMQ │
└────┬────┘        └──────────┘                 └────┬────┘
     │                                                │
     │              ┌──────────────┐           ┌─────▼─────┐
     │              │   EC2        │           │  Lambda   │
     └──────────────│   Milvus     │           │  Workers  │
                    └──────────────┘           └───────────┘
                           │
                      ┌────▼────┐
                      │   EFS   │ Milvus 数据持久化
                      └─────────┘
                           
┌──────────────────────────────────────────────────────────────┐
│                   Observability Layer                        │
├──────────────┬──────────────┬──────────────┬────────────────┤
│ CloudWatch   │ OpenSearch   │ Prometheus   │   LangFuse     │
│   Logs       │  (ELK 替代) │  + Grafana   │  (Self-Hosted) │
└──────────────┴──────────────┴──────────────┴────────────────┘
```

### 8.3 核心服务部署方案

#### 8.3.1 Frontend (Nginx + Vue3)

**选项 1: ECS Fargate** (推荐)
```yaml
# ecs-frontend-task.yaml
family: legal-ai-frontend
networkMode: awsvpc
requiresCompatibilities:
  - FARGATE
cpu: "256"
memory: "512"
containerDefinitions:
  - name: frontend
    image: <AWS_ACCOUNT_ID>.dkr.ecr.<REGION>.amazonaws.com/legal-ai-frontend:latest
    portMappings:
      - containerPort: 80
        protocol: tcp
    environment:
      - name: VITE_API_HOST
        value: api.legal-ai.internal
    logConfiguration:
      logDriver: awslogs
      options:
        awslogs-group: /ecs/legal-ai-frontend
        awslogs-region: us-east-1
        awslogs-stream-prefix: ecs
```

**选项 2: EC2 Auto Scaling Group**
- AMI: Amazon Linux 2023
- Instance Type: t3.small (2 vCPU, 2GB)
- Min: 2, Max: 10, Desired: 3
- User Data: 安装 Docker + 启动容器

**选项 3: CloudFront + S3**
- 构建静态资源上传至 S3
- CloudFront 作为 CDN
- 最低成本，但需处理 SPA 路由

#### 8.3.2 Backend (FastAPI + LangGraph)

**推荐: ECS Fargate**
```yaml
# ecs-backend-task.yaml
family: legal-ai-backend
networkMode: awsvpc
requiresCompatibilities:
  - FARGATE
cpu: "2048"  # 2 vCPU
memory: "4096"  # 4 GB
containerDefinitions:
  - name: backend
    image: <AWS_ACCOUNT_ID>.dkr.ecr.<REGION>.amazonaws.com/legal-ai-backend:latest
    portMappings:
      - containerPort: 8000
    environment:
      - name: DATABASE_URL
        valueFrom: arn:aws:secretsmanager:...  # Secrets Manager
      - name: REDIS_URL
        value: redis://redis.legal-ai.internal:6379
    secrets:
      - name: GROQ_API_KEY
        valueFrom: arn:aws:secretsmanager:...
    healthCheck:
      command: ["CMD-SHELL", "curl -f http://localhost:8000/health || exit 1"]
      interval: 30
      timeout: 5
      retries: 3
    logConfiguration:
      logDriver: awslogs
```

**Auto Scaling 策略**:
```json
{
  "TargetTrackingScaling": {
    "TargetValue": 70.0,
    "PredefinedMetricSpecification": {
      "PredefinedMetricType": "ECSServiceAverageCPUUtilization"
    },
    "ScaleOutCooldown": 60,
    "ScaleInCooldown": 300
  }
}
```

#### 8.3.3 PostgreSQL (RDS)

**推荐配置**:
- Engine: PostgreSQL 16
- Instance Class: db.t3.medium (生产) / db.t4g.micro (开发)
- Storage: 100GB GP3 (自动扩展至 1TB)
- Multi-AZ: Yes (高可用)
- Backup: 每日自动备份，保留 7 天
- Encryption: 启用 at-rest encryption (KMS)

**必需扩展**:
```sql
CREATE EXTENSION IF NOT EXISTS vector;    -- pgvector for embeddings
CREATE EXTENSION IF NOT EXISTS pg_trgm;   -- 模糊搜索
CREATE EXTENSION IF NOT EXISTS btree_gin;  -- 数组索引优化
```

**连接池**: 使用 RDS Proxy (连接复用，减少连接数)

#### 8.3.4 Redis (ElastiCache)

**推荐配置**:
- Engine: Redis 7.x
- Node Type: cache.t3.medium (生产) / cache.t4g.micro (开发)
- Cluster Mode: 启用（多分片，支持横向扩展）
- Replication: 2 副本（高可用）
- Encryption: 启用 in-transit + at-rest

**配置项**:
```
maxmemory-policy: allkeys-lru
timeout: 300
tcp-keepalive: 300
```

#### 8.3.5 Milvus (EC2 Self-Hosted)

**推荐**: EC2 专用实例（ECS 不适合有状态服务）

**实例配置**:
- Instance Type: r6i.xlarge (4 vCPU, 32GB RAM, 内存优化型)
- Storage: 500GB GP3 EBS (高 IOPS)
- EFS: 挂载 EFS 作为持久化存储

**Docker Compose 部署**:
```yaml
# docker-compose.milvus.yaml
services:
  etcd:
    image: quay.io/coreos/etcd:v3.5.5
    volumes:
      - /mnt/efs/etcd:/etcd
  
  minio:
    image: minio/minio:latest
    volumes:
      - /mnt/efs/minio:/minio_data
    
  milvus:
    image: milvusdb/milvus:v2.4.0
    volumes:
      - /mnt/efs/milvus:/var/lib/milvus
```

**备份策略**: 每日快照至 S3

#### 8.3.6 RabbitMQ (Amazon MQ)

**推荐**: Amazon MQ for RabbitMQ (托管服务)

**配置**:
- Broker Type: RabbitMQ 3.12
- Instance Type: mq.t3.micro (开发) / mq.m5.large (生产)
- Deployment Mode: Cluster (多 AZ 高可用)
- Storage: 20GB EBS

**备选**: 自托管 EC2 (更灵活但需维护)

#### 8.3.7 Celery Workers (ECS Fargate)

**Task Definition**:
```yaml
family: legal-ai-celery-worker
networkMode: awsvpc
requiresCompatibilities:
  - FARGATE
cpu: "1024"
memory: "2048"
containerDefinitions:
  - name: celery-worker
    image: <AWS_ACCOUNT_ID>.dkr.ecr.<REGION>.amazonaws.com/legal-ai-backend:latest
    command: ["celery", "-A", "app.worker", "worker", "--loglevel=info", "--concurrency=4"]
```

**Auto Scaling**: 基于 SQS 队列深度自动扩展

### 8.4 网络架构

**VPC 设计**:
```
VPC: 10.0.0.0/16

Public Subnets:
  - 10.0.1.0/24 (us-east-1a) - ALB, NAT Gateway
  - 10.0.2.0/24 (us-east-1b) - ALB, NAT Gateway

Private Subnets (Application):
  - 10.0.10.0/24 (us-east-1a) - ECS Tasks
  - 10.0.11.0/24 (us-east-1b) - ECS Tasks

Private Subnets (Data):
  - 10.0.20.0/24 (us-east-1a) - RDS, ElastiCache, EC2 (Milvus)
  - 10.0.21.0/24 (us-east-1b) - RDS Replica, ElastiCache Replica
```

**Security Groups**:
```
SG-ALB-Public:
  Inbound: 443 from 0.0.0.0/0
  Outbound: 80 to SG-Frontend

SG-Frontend:
  Inbound: 80 from SG-ALB-Public
  Outbound: 8000 to SG-Backend

SG-Backend:
  Inbound: 8000 from SG-Frontend
  Outbound: 5432 to SG-RDS, 6379 to SG-Redis, 19530 to SG-Milvus

SG-RDS:
  Inbound: 5432 from SG-Backend, SG-Celery

SG-Redis:
  Inbound: 6379 from SG-Backend, SG-Celery

SG-Milvus:
  Inbound: 19530, 9091 from SG-Backend, SG-Celery
```

### 8.5 HTTPS 与 SSL

**方案**: ALB + ACM 证书

**步骤**:
1. Route53 托管域名 `legal-ai.com`
2. ACM 申请证书（自动续期）
3. ALB 配置 HTTPS 监听器，转发至 HTTP 后端
4. 配置 HTTP → HTTPS 重定向

```yaml
# ALB Listener
Listeners:
  - Protocol: HTTPS
    Port: 443
    Certificates:
      - CertificateArn: arn:aws:acm:...
    DefaultActions:
      - Type: forward
        TargetGroupArn: !Ref FrontendTargetGroup

  - Protocol: HTTP
    Port: 80
    DefaultActions:
      - Type: redirect
        RedirectConfig:
          Protocol: HTTPS
          Port: "443"
          StatusCode: HTTP_301
```

### 8.6 可观测性栈部署

#### 8.6.1 CloudWatch Logs
- 所有 ECS Task 日志自动聚合
- 日志保留期: 30 天
- 告警: 错误日志超过阈值触发 SNS

#### 8.6.2 OpenSearch (ELK 替代)
- Managed OpenSearch Service
- Instance Type: t3.small.search (开发) / r6g.large.search (生产)
- Storage: 100GB
- Kibana 自带可视化

**日志收集**: Fluent Bit Sidecar → OpenSearch

#### 8.6.3 Prometheus + Grafana (ECS)
```yaml
# ecs-prometheus-task.yaml
containerDefinitions:
  - name: prometheus
    image: prom/prometheus:latest
    portMappings:
      - containerPort: 9090
    volumes:
      - name: config
        host: {sourcePath: /etc/prometheus}
  
  - name: grafana
    image: grafana/grafana:latest
    portMappings:
      - containerPort: 3000
```

#### 8.6.4 LangFuse (ECS Self-Hosted)
```yaml
containerDefinitions:
  - name: langfuse
    image: langfuse/langfuse:latest
    environment:
      - name: DATABASE_URL
        valueFrom: arn:aws:secretsmanager:...
    portMappings:
      - containerPort: 3000
```

### 8.7 CI/CD Pipeline

**工具**: GitHub Actions + AWS CodePipeline

**流程**:
```
┌─────────┐     ┌──────────┐     ┌─────────┐     ┌─────────┐
│ Git Push├────▶│Build Image├────▶│Push to ECR├───▶│Deploy ECS│
└─────────┘     └──────────┘     └─────────┘     └─────────┘
                     │
                     ▼
                ┌──────────┐
                │Run Tests │
                └──────────┘
```

**GitHub Actions 配置**:
```yaml
# .github/workflows/deploy.yml
name: Deploy to AWS
on:
  push:
    branches: [main]

jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      
      - name: Configure AWS credentials
        uses: aws-actions/configure-aws-credentials@v2
        with:
          aws-access-key-id: ${{ secrets.AWS_ACCESS_KEY_ID }}
          aws-secret-access-key: ${{ secrets.AWS_SECRET_ACCESS_KEY }}
          aws-region: us-east-1
      
      - name: Build and push Backend
        run: |
          docker build -t legal-ai-backend ./backend
          aws ecr get-login-password | docker login --username AWS --password-stdin <ECR_URI>
          docker tag legal-ai-backend:latest <ECR_URI>/legal-ai-backend:latest
          docker push <ECR_URI>/legal-ai-backend:latest
      
      - name: Deploy to ECS
        run: |
          aws ecs update-service --cluster legal-ai --service backend --force-new-deployment
```

### 8.8 成本估算（月度）

| 服务 | 配置 | 月成本（USD） |
|------|------|--------------|
| **ECS Fargate (Backend)** | 3 Tasks, 2vCPU 4GB | $120 |
| **ECS Fargate (Frontend)** | 3 Tasks, 0.25vCPU 0.5GB | $15 |
| **RDS PostgreSQL** | db.t3.medium, 100GB | $85 |
| **ElastiCache Redis** | cache.t3.medium, 2 nodes | $70 |
| **EC2 Milvus** | r6i.xlarge, 500GB EBS | $250 |
| **Amazon MQ** | mq.m5.large | $350 |
| **ALB** | 2个，处理 10M 请求 | $30 |
| **OpenSearch** | t3.small.search | $35 |
| **EFS** | 100GB | $30 |
| **S3** | 50GB + 传输 | $5 |
| **CloudWatch** | 日志 + 指标 | $20 |
| **数据传输** | 估算 500GB/月 | $45 |
| **合计** | | **~$1,055/月** |

**优化建议**:
- 开发环境使用更小实例类型，成本可降至 $300/月
- Reserved Instances (RI) 可节省 30-50%
- Spot Instances for Celery Workers 可节省 70%

### 8.9 部署检查清单

**Pre-Deployment**:
- [ ] 创建 VPC 与子网
- [ ] 配置 Security Groups
- [ ] 申请 ACM 证书
- [ ] 创建 ECR 仓库
- [ ] 配置 Secrets Manager (API Keys)
- [ ] 创建 RDS 数据库
- [ ] 创建 ElastiCache 集群
- [ ] 创建 Amazon MQ Broker
- [ ] 部署 Milvus EC2
- [ ] 配置 EFS 文件系统

**Deployment**:
- [ ] 推送 Docker 镜像至 ECR
- [ ] 创建 ECS Task Definitions
- [ ] 创建 ECS Services
- [ ] 配置 ALB Target Groups
- [ ] 配置 ALB Listeners
- [ ] 配置 Route53 DNS 记录
- [ ] 启动 Auto Scaling

**Post-Deployment**:
- [ ] 验证 HTTPS 访问
- [ ] 运行端到端测试
- [ ] 配置 CloudWatch 告警
- [ ] 配置日志聚合
- [ ] 设置备份策略
- [ ] 文档化运维流程

---

## 9. 安全评审 (Security Review)

### 9.1 认证与授权

| 安全领域 | 当前状态 | 风险等级 | 建议措施 |
|----------|---------|---------|---------|
| **密码存储** | ✅ Bcrypt 哈希 | 低 | 无需改进 |
| **JWT 签名** | ⚠️ HS256, 固定密钥 | 中 | 改用 RS256 (非对称) |
| **Token 过期** | ✅ 1小时过期 | 低 | 添加 Refresh Token 轮换 |
| **API Key 存储** | ⚠️ 哈希存储但无盐 | 中 | 使用 Bcrypt 或带盐哈希 |
| **会话管理** | ✅ Redis 存储 | 低 | 添加会话失效机制 |
| **RBAC** | ⚠️ 3个角色，无细粒度权限 | 中 | 实现 Resource-Action 模型 |

**立即修复项**:

#### 9.1.1 JWT 改用 RS256
```python
# app/auth/jwt_handler.py
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

# 生成密钥对
private_key = rsa.generate_private_key(
    public_exponent=65537,
    key_size=2048,
)
public_key = private_key.public_key()

def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(hours=1)
    to_encode.update({"exp": expire})
    
    # 使用 RS256 签名
    return jwt.encode(
        to_encode,
        private_key,
        algorithm="RS256",
    )

def verify_token(token: str) -> dict:
    return jwt.decode(
        token,
        public_key,
        algorithms=["RS256"],
    )
```

#### 9.1.2 Refresh Token 轮换
```python
def create_token_pair(user_id: str) -> dict:
    access_token = create_access_token({"sub": user_id})
    refresh_token = create_refresh_token({"sub": user_id})
    
    # 存储 Refresh Token 哈希（防止泄露后滥用）
    await redis.setex(
        f"refresh:{user_id}",
        timedelta(days=30),
        hash_token(refresh_token),
    )
    
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
    }

@router.post("/refresh")
async def refresh_tokens(refresh_token: str):
    # 验证 Refresh Token
    payload = verify_refresh_token(refresh_token)
    user_id = payload["sub"]
    
    # 检查 Redis 中的哈希是否匹配
    stored_hash = await redis.get(f"refresh:{user_id}")
    if not stored_hash or stored_hash != hash_token(refresh_token):
        raise HTTPException(401, "Invalid refresh token")
    
    # 生成新的 Token 对（轮换）
    return create_token_pair(user_id)
```

### 9.2 输入验证与注入防护

| 攻击类型 | 当前防护 | 风险等级 | 建议措施 |
|----------|---------|---------|---------|
| **SQL 注入** | ⚠️ 使用参数化查询，但部分拼接 | 中 | 全面审查，禁止字符串拼接 |
| **NoSQL 注入** | ⚠️ Milvus filter 使用字符串拼接 | 高 | 使用参数化 filter |
| **XSS** | ❌ 未实施 | 高 | 前端输出转义 + CSP |
| **CSRF** | ❌ 未实施 | 中 | 添加 CSRF Token |
| **Path Traversal** | ⚠️ 文件上传未验证 | 高 | 路径规范化 + 白名单 |
| **Command Injection** | ✅ 未使用 shell 命令 | 低 | 无 |

**高危漏洞修复**:

#### 9.2.1 Milvus Filter SQL 注入
```python
# ❌ 危险：字符串拼接
filter_expr = f"user_id == '{user_id}'"

# ✅ 安全：使用参数化（Milvus 2.4+ 支持）
filter_expr = "user_id == $1"
params = {"$1": user_id}

results = collection.search(
    data=[embedding],
    anns_field="embedding",
    param=search_params,
    expr=filter_expr,
    output_fields=["*"],
    # 传递参数
    **params,
)
```

#### 9.2.2 XSS 防护
```python
# 后端：CSP Header
@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: https:; "
        "connect-src 'self' wss://*.legal-ai.com"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    return response
```

```typescript
// 前端：输出转义（使用 DOMPurify）
import DOMPurify from 'dompurify'

function renderMessage(content: string) {
  const clean = DOMPurify.sanitize(content)
  return <div dangerouslySetInnerHTML={{ __html: clean }} />
}
```

#### 9.2.3 CSRF 防护
```python
# app/middleware/csrf.py
from starlette.middleware.base import BaseHTTPMiddleware
import secrets

class CSRFMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        # 非安全方法需验证 CSRF Token
        if request.method in ["POST", "PUT", "DELETE", "PATCH"]:
            csrf_token = request.headers.get("X-CSRF-Token")
            session_token = request.cookies.get("csrf_token")
            
            if not csrf_token or csrf_token != session_token:
                return JSONResponse(
                    {"error": "CSRF token missing or invalid"},
                    status_code=403,
                )
        
        response = await call_next(request)
        
        # 设置新的 CSRF Token
        if not request.cookies.get("csrf_token"):
            token = secrets.token_urlsafe(32)
            response.set_cookie(
                "csrf_token",
                token,
                httponly=False,  # JavaScript 需读取
                secure=True,
                samesite="strict",
            )
        
        return response
```

### 9.3 敏感数据保护

| 数据类型 | 当前保护 | 风险等级 | 建议措施 |
|----------|---------|---------|---------|
| **数据库加密** | ❌ 未启用 at-rest | 高 | RDS 启用加密 (KMS) |
| **传输加密** | ⚠️ HTTPS 但内部 HTTP | 中 | 内部流量 mTLS |
| **日志脱敏** | ❌ 可能记录敏感信息 | 高 | 实现日志脱敏过滤器 |
| **API Key 明文** | ❌ 返回完整 Key | 高 | 仅创建时返回一次 |
| **环境变量** | ⚠️ .env 文件 | 中 | 改用 AWS Secrets Manager |

**立即修复**:

#### 9.3.1 日志脱敏
```python
# app/core/logging.py
import re

SENSITIVE_PATTERNS = [
    (re.compile(r'"password":\s*"[^"]*"'), '"password": "***"'),
    (re.compile(r'"api_key":\s*"[^"]*"'), '"api_key": "***"'),
    (re.compile(r'"token":\s*"[^"]*"'), '"token": "***"'),
    (re.compile(r'\d{15,16}'), '****CARD****'),  # 信用卡号
    (re.compile(r'\d{3}-\d{2}-\d{4}'), '***-**-****'),  # SSN
]

def sanitize_log(message: str) -> str:
    """脱敏日志消息"""
    for pattern, replacement in SENSITIVE_PATTERNS:
        message = pattern.sub(replacement, message)
    return message

class SanitizingFilter(logging.Filter):
    def filter(self, record):
        record.msg = sanitize_log(str(record.msg))
        return True

logger.addFilter(SanitizingFilter())
```

#### 9.3.2 API Key 安全返回
```python
@router.post("/api-keys", response_model=APIKeyResponse)
async def create_api_key(request: CreateAPIKeyRequest):
    # 生成随机 Key
    raw_key = f"lak_{secrets.token_urlsafe(32)}"
    key_hash = hash_password(raw_key)  # 使用 Bcrypt
    
    api_key = APIKeyInDB(
        name=request.name,
        key_hash=key_hash,
        key_prefix=raw_key[:10] + "...",  # 仅存前缀
        owner_id=current_user.id,
    )
    
    await db.save(api_key)
    
    # ⚠️ 仅创建时返回完整 Key（用户需保存）
    return APIKeyResponse(
        **api_key.dict(),
        key=raw_key,  # 之后永不返回
    )

@router.get("/api-keys")
async def list_api_keys():
    keys = await db.get_user_api_keys(current_user.id)
    # 列表不返回完整 Key
    return [
        APIKeyResponse(**k.dict(), key=None)
        for k in keys
    ]
```

### 9.4 Rate Limiting 与 DDoS 防护

**当前状态**: ❌ 无限流机制

**建议实现**:

#### 9.4.1 应用层限流（FastAPI）
```python
# app/middleware/rate_limit.py
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

@app.get("/api/v1/sessions")
@limiter.limit("10/minute")  # 每分钟 10 次
async def list_sessions(request: Request):
    pass

@app.post("/api/v1/sessions")
@limiter.limit("5/minute")  # 每分钟 5 次
async def create_session(request: Request):
    pass
```

#### 9.4.2 基础设施层限流（AWS WAF）
```json
{
  "Name": "RateLimitRule",
  "Priority": 1,
  "Statement": {
    "RateBasedStatement": {
      "Limit": 2000,
      "AggregateKeyType": "IP"
    }
  },
  "Action": {
    "Block": {}
  }
}
```

#### 9.4.3 API Key 限流
```python
async def check_api_key_rate_limit(api_key_id: str) -> bool:
    """检查 API Key 是否超限"""
    minute_key = f"rate_limit:api_key:{api_key_id}:{datetime.now().strftime('%Y%m%d%H%M')}"
    
    current = await redis.incr(minute_key)
    if current == 1:
        await redis.expire(minute_key, 60)
    
    api_key = await db.get_api_key(api_key_id)
    return current <= api_key.rate_limit
```

### 9.5 依赖项安全

**工具**: `pip-audit` (扫描已知漏洞)

```bash
pip install pip-audit
pip-audit --requirement requirements.txt
```

**定期更新**: 设置 Dependabot (GitHub) 自动 PR 更新依赖

```yaml
# .github/dependabot.yml
version: 2
updates:
  - package-ecosystem: "pip"
    directory: "/backend"
    schedule:
      interval: "weekly"
    open-pull-requests-limit: 10
```

### 9.6 容器安全

**镜像扫描**: AWS ECR 自动扫描

```bash
aws ecr start-image-scan --repository-name legal-ai-backend --image-id imageTag=latest
```

**最小化镜像**:
```dockerfile
# 使用非 root 用户运行
FROM python:3.11-slim

RUN adduser --disabled-password --gecos '' appuser
USER appuser

WORKDIR /app
COPY --chown=appuser:appuser . /app

CMD ["uvicorn", "main:app", "--host", "0.0.0.0"]
```

**敏感文件排除**:
```dockerignore
.env
.env.*
*.pem
*.key
*.p12
secrets/
```

### 9.7 审计日志

**必须记录的事件**:
- 用户登录/登出（成功/失败）
- 密码修改
- API Key 创建/删除
- 敏感数据访问（会话详情、文书下载）
- 用户记忆删除
- 管理员操作

**实现**:
```python
# app/services/audit_service.py
async def log_audit_event(
    user_id: str,
    action: str,
    resource_type: str,
    resource_id: str,
    details: dict,
    request: Request,
):
    await db.execute(
        """
        INSERT INTO audit_logs (user_id, action, resource_type, resource_id, details, ip_address, user_agent)
        VALUES ($1, $2, $3, $4, $5, $6, $7)
        """,
        user_id,
        action,
        resource_type,
        resource_id,
        json.dumps(details),
        request.client.host,
        request.headers.get("user-agent"),
    )

# 使用装饰器自动记录
@audit_log(action="session.create")
async def create_session(user_id: str):
    # ...
```

### 9.8 安全检查清单

**代码审查**:
- [ ] 所有 SQL 查询使用参数化
- [ ] 所有用户输入经过验证（Pydantic）
- [ ] 敏感数据不记录到日志
- [ ] API Key / Token 不返回明文
- [ ] 文件上传路径规范化

**配置审查**:
- [ ] JWT 使用 RS256 非对称签名
- [ ] HTTPS 强制启用（HTTP 重定向）
- [ ] CORS 限制为可信域名
- [ ] Cookie 设置 `httponly`, `secure`, `samesite`
- [ ] CSP Header 配置正确

**基础设施**:
- [ ] RDS at-rest 加密启用
- [ ] ElastiCache in-transit 加密启用
- [ ] Security Groups 最小权限原则
- [ ] IAM Roles 最小权限原则
- [ ] Secrets Manager 存储敏感配置

**监控**:
- [ ] 失败登录次数告警
- [ ] API 异常错误率告警
- [ ] 异常访问模式检测（WAF）
- [ ] 审计日志定期审查

---

## 10. 生产就绪检查清单 (Production Readiness Checklist)

### 10.1 代码完成度

| 模块 | 完成度 | 阻断问题 | 优先级 |
|------|--------|---------|--------|
| **LangGraph 工作流** | 90% | 无 WebSocket 推送 | P0 |
| **RESTful API** | 30% | routes.py 全部注释 | P0 |
| **WebSocket 服务** | 10% | 路由存在但无逻辑 | P0 |
| **数据库 Schema** | 30% | 缺少 8+ 核心表 | P0 |
| **认证授权** | 70% | 缺少 Refresh Token 轮换 | P1 |
| **记忆系统** | 85% | 需验证测试 | P1 |
| **RAG 检索** | 90% | 案例二级切分缺失 | P1 |
| **前端 UI** | 15% | 仅框架无业务组件 | P0 |
| **Celery 集成** | 20% | 配置存在未激活 | P1 |
| **可观测性** | 10% | 仅代码占位符 | P1 |

### 10.2 核心功能验证

#### 10.2.1 Agent 工作流 ✅
- [x] 案情采集节点
- [x] 评分节点
- [x] Human-in-the-loop 确认点
- [x] 法条检索节点
- [x] 案例检索节点
- [x] 文书生成节点
- [x] 文书评分节点
- [ ] WebSocket 实时推送
- [ ] 流程可视化前端

#### 10.2.2 数据持久化 ⚠️
- [x] Redis 会话缓存
- [ ] PostgreSQL 完整表结构
- [ ] 消息历史查询 API
- [ ] Token 消耗统计
- [ ] 审计日志记录
- [x] Milvus 向量索引

#### 10.2.3 用户体验 ❌
- [ ] 聊天界面
- [ ] 消息列表（Markdown 渲染）
- [ ] 输入框
- [ ] 确认面板（案情/法条/文书）
- [ ] 流程可视化
- [ ] 历史会话列表
- [ ] 登录/注册页面

#### 10.2.4 安全性 ⚠️
- [x] JWT 认证
- [ ] Refresh Token 轮换
- [ ] API Key 管理
- [ ] Rate Limiting
- [ ] CSRF 防护
- [ ] 日志脱敏
- [ ] 审计日志

#### 10.2.5 可观测性 ❌
- [ ] 结构化日志（JSON）
- [ ] ELK/OpenSearch 部署
- [ ] Prometheus 指标暴露
- [ ] Grafana 仪表盘
- [ ] LangFuse LLM 追踪
- [ ] 告警规则配置

### 10.3 性能与可靠性

#### 10.3.1 性能测试 ❌
- [ ] 单用户端到端测试（完成时间 < 2分钟）
- [ ] 并发 10 用户测试（无明显延迟）
- [ ] 并发 100 用户压力测试
- [ ] 法条检索延迟 < 2秒
- [ ] 案例检索延迟 < 3秒
- [ ] LLM 调用超时机制（60秒）

#### 10.3.2 错误处理 ⚠️
- [x] 节点级别 try-except
- [ ] 统一异常类型定义
- [ ] 全局异常处理器
- [ ] 优雅降级（LLM 失败 → 回退策略）
- [ ] 重试机制（指数退避）
- [ ] 断路器模式（防止级联失败）

#### 10.3.3 数据一致性 ⚠️
- [x] LangGraph Checkpointer（内存）
- [ ] PostgreSQL Checkpointer（持久化）
- [ ] 事务支持（关键操作）
- [ ] 幂等性保证（API 重复调用）

### 10.4 运维就绪

#### 10.4.1 部署自动化 ⚠️
- [x] Docker Compose (开发环境)
- [ ] Dockerfile 优化（多阶段构建）
- [ ] Docker 镜像安全扫描
- [ ] CI/CD Pipeline（GitHub Actions）
- [ ] 蓝绿部署 / 金丝雀发布
- [ ] 回滚脚本

#### 10.4.2 配置管理 ⚠️
- [x] 环境变量配置
- [ ] AWS Secrets Manager 集成
- [ ] 配置热重载（无需重启）
- [ ] 敏感配置加密存储

#### 10.4.3 备份与恢复 ❌
- [ ] RDS 自动备份（每日）
- [ ] Milvus 数据备份至 S3
- [ ] Redis 持久化配置
- [ ] 备份恢复演练
- [ ] 灾难恢复计划（RTO < 1小时）

#### 10.4.4 监控与告警 ❌
- [ ] 服务健康检查（/health endpoint）
- [ ] 资源使用监控（CPU/内存/磁盘）
- [ ] 应用指标监控（请求数/延迟/错误率）
- [ ] 业务指标监控（会话数/Token 消耗）
- [ ] 告警规则（错误率 > 5% 触发）
- [ ] On-Call 流程

### 10.5 文档完整性

#### 10.5.1 开发文档 ⚠️
- [x] 架构设计文档（PDF）
- [ ] API 文档（OpenAPI/Swagger）
- [ ] 数据库 Schema 文档
- [ ] 开发环境搭建指南
- [ ] 代码贡献指南

#### 10.5.2 运维文档 ❌
- [ ] 部署手册（AWS）
- [ ] 配置参数说明
- [ ] 常见问题排查
- [ ] 日志分析指南
- [ ] 性能调优指南
- [ ] 备份恢复流程
- [ ] 应急响应手册

#### 10.5.3 用户文档 ❌
- [ ] 用户使用手册
- [ ] FAQ
- [ ] 视频教程
- [ ] API 调用示例

### 10.6 合规性

#### 10.6.1 数据隐私 ⚠️
- [x] 用户记忆删除功能
- [ ] 数据匿名化（导出/分析）
- [ ] 隐私政策文档
- [ ] GDPR 合规性审查（如需）
- [ ] 数据留存策略（6个月自动归档）

#### 10.6.2 安全合规 ⚠️
- [x] 传输加密（HTTPS）
- [ ] 数据库 at-rest 加密
- [ ] 密钥管理（KMS）
- [ ] 定期安全审计
- [ ] 渗透测试
- [ ] 安全事件响应计划

---

## 11. 优先级任务清单 (Prioritized Task List)

### P0 - 阻断性任务（必须完成才能上线）

**预计工时**: 40-50 人天

#### 数据库（10 人天）
1. [ ] 定义完整的 SQLAlchemy Models（11张表）
2. [ ] 编写 Alembic Migration 脚本
3. [ ] 创建数据库索引（性能关键）
4. [ ] 实现数据访问层（Repository 模式）
5. [ ] 编写数据库集成测试

#### RESTful API（8 人天）
6. [ ] 激活并完善 `routes.py`（当前全部注释）
7. [ ] 实现会话管理 API（创建/查询/列表）
8. [ ] 实现消息发送 API
9. [ ] 实现 Human-in-the-loop 确认 API（案情/法条/文书）
10. [ ] 添加全局异常处理器
11. [ ] 编写 API 集成测试

#### WebSocket 实时推送（5 人天）
12. [ ] 实现 WebSocket 连接管理
13. [ ] 在 Graph 节点中添加推送逻辑（阶段变更/评分/HITL）
14. [ ] 实现重连机制（客户端 + 服务端）
15. [ ] 编写 WebSocket 测试

#### 前端核心功能（15 人天）
16. [ ] 实现 ChatView 主界面
17. [ ] 实现 MessageList（支持 Markdown + 代码高亮）
18. [ ] 实现 MessageInput（文本 + 文件上传）
19. [ ] 实现 WebSocket 客户端服务
20. [ ] 实现 Pinia Store（session + auth）
21. [ ] 实现 API Service 层（axios 封装）
22. [ ] 实现登录/注册页面
23. [ ] 实现 Human-in-the-loop 确认面板（3个）
24. [ ] 实现错误提示 + 加载状态
25. [ ] 编写前端单元测试

#### 测试与验证（2 人天）
26. [ ] 端到端测试（完整会话流程）
27. [ ] 修复测试发现的 Bug

---

### P1 - 高优先级任务（上线后1个月内）

**预计工时**: 30-35 人天

#### Celery 异步任务（3 人天）
28. [ ] 激活 Celery Worker
29. [ ] 定义异步任务（法条索引/案例索引）
30. [ ] 在 API 中触发异步任务
31. [ ] 实现任务状态查询

#### 可观测性（8 人天）
32. [ ] 配置结构化日志（JSON）
33. [ ] 部署 OpenSearch (ELK)
34. [ ] 配置 Fluent Bit 日志收集
35. [ ] 暴露 Prometheus `/metrics`
36. [ ] 部署 Prometheus + Grafana
37. [ ] 创建 Grafana 仪表盘（系统 + 业务）
38. [ ] 集成 LangFuse LLM 追踪
39. [ ] 配置告警规则

#### 安全加固（5 人天）
40. [ ] 实现 Refresh Token 轮换
41. [ ] 添加 Rate Limiting（slowapi）
42. [ ] 添加 CSRF 防护
43. [ ] 实现日志脱敏过滤器
44. [ ] 完善审计日志记录
45. [ ] 修复 SQL/NoSQL 注入漏洞

#### 性能优化（4 人天）
46. [ ] 实现精确哈希缓存（Query MD5）
47. [ ] 实现语义缓存（Redis Vector）
48. [ ] 优化 Milvus 索引参数
49. [ ] 添加节点超时控制（asyncio.wait_for）
50. [ ] 性能压力测试 + 调优

#### 前端增强（6 人天）
51. [ ] 实现流程可视化（Vue Flow）
52. [ ] 实现 DocumentPreview（文书预览）
53. [ ] 实现历史会话列表
54. [ ] 实现满意度评分
55. [ ] 响应式布局（移动端）
56. [ ] 暗色模式

#### 部署准备（4 人天）
57. [ ] 编写 AWS 部署文档
58. [ ] 配置 GitHub Actions CI/CD
59. [ ] 创建 Terraform/CloudFormation 模板
60. [ ] 部署到 Staging 环境验证

---

### P2 - 中优先级任务（上线后3个月内）

**预计工时**: 20-25 人天

#### 功能完善（8 人天）
61. [ ] 支持多种文书类型（起诉状/答辩状/律师函）
62. [ ] 实现文书模板引擎（Jinja2）
63. [ ] 案例二级切分（裁判要旨/基本案情/裁判结果）
64. [ ] Query Decomposition（拆分子查询）
65. [ ] 法条同义词扩展
66. [ ] 评分 Agent Calibration（基于标注数据）

#### 记忆系统优化（4 人天）
67. [ ] 实现记忆系统集成测试
68. [ ] 用户偏好时间衰减
69. [ ] LLM 生成用户画像
70. [ ] 异步批量学习法律模式

#### 运维工具（3 人天）
71. [ ] 管理后台（用户管理/API Key 管理）
72. [ ] 数据导出工具
73. [ ] 日志查询工具

#### 文档完善（3 人天）
74. [ ] API 文档（Swagger 自动生成）
75. [ ] 数据库 Schema 文档
76. [ ] 运维手册
77. [ ] 用户使用手册

#### 合规性（2 人天）
78. [ ] 数据匿名化工具
79. [ ] 隐私政策文档
80. [ ] 安全审计报告

---

### P3 - 低优先级任务（持续优化）

**预计工时**: 15-20 人天

#### 高级功能（6 人天）
81. [ ] SSO 集成（LDAP/SAML）
82. [ ] 多租户隔离
83. [ ] 法律更新 Pipeline（爬虫 + 增量索引）
84. [ ] 成本分级策略（动态模型调度）

#### 测试覆盖（5 人天）
85. [ ] 单元测试覆盖率 > 80%
86. [ ] RAGAS 评估集成到 CI
87. [ ] 性能基准测试（Locust）
88. [ ] 安全测试（SQL 注入/XSS/CSRF）

#### 国际化（2 人天）
89. [ ] i18n 支持（中文/英文）
90. [ ] 多语言文书生成

#### 高级监控（2 人天）
91. [ ] 分布式追踪（Jaeger）
92. [ ] 业务指标仪表盘（用户留存/满意度）

---

## 12. 风险评估与缓解

### 高风险项

| 风险 | 概率 | 影响 | 缓解措施 |
|------|------|------|---------|
| **数据库 Schema 设计错误** | 中 | 高 | 先设计 ERD，团队评审后再实施 |
| **WebSocket 稳定性问题** | 中 | 中 | 充分测试重连机制，添加降级方案（轮询） |
| **LLM API 限流/故障** | 高 | 高 | 实现断路器，自动降级到备用模型 |
| **向量检索性能瓶颈** | 中 | 中 | Milvus 索引调优，添加缓存层 |
| **前端开发延期** | 中 | 高 | 简化 MVP 功能，先实现核心流程 |

### 技术债务风险
- 大量注释代码影响可维护性 → 立即清理
- 缺少单元测试增加重构风险 → P1 补充测试
- 配置硬编码难以调整策略 → 重构为配置文件

---

## 13. 结论与建议

### 当前状态总结
- **完成度**: ~70%（核心逻辑完成，外围系统缺失）
- **距离生产**: 还需 **70-85 人天** 开发工作
- **最快上线时间**: 2 个月（2人全职）

### 关键路径
1. **数据库 Schema 完善**（10 天） → 解除数据持久化阻塞
2. **RESTful API 激活**（8 天） → 前端可调用后端
3. **WebSocket 实现**（5 天） → 实时用户体验
4. **前端核心功能**（15 天） → 可交付产品

### 架构优势
- ✅ Multi-Agent 架构设计清晰
- ✅ LangGraph 工作流扩展性强
- ✅ 三层记忆系统设计先进
- ✅ 混合检索 + Rerank 质量高

### 主要不足
- ❌ 数据持久化层不完整
- ❌ 前端几乎空白
- ❌ 可观测性缺失
- ❌ 安全防护不足

### 最终建议
**建议执行顺序**:
1. **Sprint 1 (2周)**: P0 任务中的数据库 + API + WebSocket
2. **Sprint 2 (3周)**: P0 任务中的前端核心功能
3. **Sprint 3 (1周)**: P0 任务中的测试与 Bug 修复
4. **Sprint 4 (2周)**: P1 任务中的 Celery + 可观测性
5. **Sprint 5 (2周)**: P1 任务中的安全加固 + 部署准备

**人力配置建议**:
- 后端开发: 1人（数据库 + API + WebSocket）
- 前端开发: 1人（UI 组件 + 状态管理）
- 全栈/DevOps: 0.5人（部署 + 可观测性 + 测试）

**总工作量**: 约 10 周（2.5 个月）

---

**评审完成日期**: 2024  
**下次评审**: 完成 P0 任务后

