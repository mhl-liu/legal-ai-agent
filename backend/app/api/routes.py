"""
REST API 路由 - Phase 2 Implementation

提供5个核心端点：
1. POST /api/v1/sessions - 创建新会话
2. POST /api/v1/sessions/{id}/messages - 发送消息
3. GET /api/v1/sessions/{id} - 获取会话状态
4. POST /api/v1/sessions/{id}/confirm - 通用确认端点
5. GET /api/v1/sessions - 列出用户会话
"""
import uuid
from datetime import datetime
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, HTTPException, Depends, status, Query
from pydantic import BaseModel, Field

from app.core.logging import get_logger
from app.agents.graph import get_graph_executor
from app.agents.state import create_initial_state

logger = get_logger("api.routes")
# router = APIRouter(prefix="/api/v1", tags=["sessions"])
router = APIRouter(tags=["sessions"])

# ============================================================
# Request/Response Models
# ============================================================

class CreateSessionRequest(BaseModel):
    """创建会话请求"""
    user_id: Optional[str] = Field(None, description="用户ID，不提供则自动生成")
    auto_mode: bool = Field(False, description="是否自动模式（跳过确认）")
    node_groups: Optional[List[str]] = Field(
        default=None,
        description=(
            "用户勾选的节点组（业务标识），取值见 app.agents.plan.NodeGroup："
            "intake_group / statute_group / case_group / document_group。"
            "传了则以 node_groups 为准（忽略 session_plan）。"
        ),
    )
    session_plan: Optional[List[str]] = Field(
        None,
        description=(
            "（已弃用，优先使用 node_groups）"
            "本次会话用户勾选的节点（stage）列表，取值见 app.agents.plan.UserNode："
            "case_summary / statute / case / document。不传则默认全选（完整链路）。"
        ),
    )


class CreateSessionResponse(BaseModel):
    """创建会话响应"""
    session_id: str
    user_id: str
    created_at: str
    ws_url: str = Field(description="WebSocket连接地址")
    quality_warning: str = Field(default="", description="质量提示（软警告，不阻止执行）")


class SendMessageRequest(BaseModel):
    """发送消息请求"""
    message: str = Field(..., min_length=1, max_length=10000, description="用户消息内容")


class SendMessageResponse(BaseModel):
    """发送消息响应"""
    session_id: str
    current_phase: str
    messages: List[Dict[str, Any]] = Field(description="最新消息列表")
    data: Dict[str, Any] = Field(default_factory=dict, description="阶段相关数据")
    awaiting_action: Optional[str] = Field(None, description="等待的用户操作")


class ConfirmAction(BaseModel):
    """确认动作"""
    action_type: str = Field(..., description="确认类型: case/statute/document")
    confirmed: bool = Field(..., description="是否确认")
    feedback: Optional[str] = Field(None, description="用户反馈（不确认时提供）")
    modifications: Optional[Dict[str, Any]] = Field(None, description="修改内容")


class ConfirmResponse(BaseModel):
    """确认响应"""
    session_id: str
    action_type: str
    current_phase: str
    messages: List[Dict[str, Any]]
    data: Dict[str, Any] = Field(default_factory=dict)


class SessionStatusResponse(BaseModel):
    """会话状态响应"""
    session_id: str
    user_id: str
    current_phase: str
    created_at: Optional[str]
    updated_at: Optional[str]
    message_count: int
    recent_messages: List[Dict[str, Any]] = Field(default_factory=list)
    state_data: Dict[str, Any] = Field(default_factory=dict)


class SessionListResponse(BaseModel):
    """会话列表响应"""
    total: int
    sessions: List[Dict[str, Any]]


# ============================================================
# Endpoint 1: 创建新会话
# ============================================================

@router.post("/sessions", response_model=CreateSessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(request: CreateSessionRequest = CreateSessionRequest()):
    """
    创建新会话
    
    支持 Guest 用户（无需认证）和 Registered 用户（Phase 5）
    - Guest: 不提供 user_id，自动生成临时 UUID，is_guest=True
    - Registered: 提供 user_id（从 JWT 获取），is_guest=False
    
    返回会话ID和WebSocket连接地址，供前端建立实时连接
    """
    try:
        # 生成会话ID
        session_id = str(uuid.uuid4())
        
        # 判断是 guest 还是 registered 用户
        if request.user_id:
            # Registered 用户（Phase 5 实现真实验证）
            user_id = uuid.UUID(request.user_id)
            is_guest = False
            user_id_str = request.user_id
        else:
            # Guest 用户：创建临时用户记录（满足 FK 约束）
            user_id = uuid.uuid4()
            is_guest = True
            user_id_str = str(user_id)
        
        # 规范化会话计划（用户勾选的节点），作为前后端唯一事实来源持久化
        from app.agents.plan import (
            normalize_plan,
            node_groups_to_plan,
            validate_node_groups,
        )

        # node_groups 优先于 session_plan
        if request.node_groups:
            session_plan = node_groups_to_plan(request.node_groups)
            quality_warning = validate_node_groups(request.node_groups)
        else:
            session_plan = normalize_plan(request.session_plan)
            quality_warning = ""

        # 创建会话记录
        from app.models import Session, User
        from app.core.database import get_db_session

        async with get_db_session() as db:
            now = datetime.utcnow()

            # Guest 模式：先创建 User 记录，满足 FK 约束
            if is_guest:
                guest_user = User(
                    id=user_id,
                    username=f"guest_{user_id_str[:8]}",
                    email=None,
                    hashed_password="",
                    role="guest",
                    is_active=True,
                    last_login=None,
                    user_meta={"is_guest": True, "source": "auto_created"},
                    created_at=now,
                    updated_at=now,
                )
                db.add(guest_user)

            new_session = Session(
                id=uuid.uuid4(),
                session_id=session_id,
                user_id=user_id,
                current_phase="intake",
                intake_score=0,
                document_score=0.0,
                session_meta={
                    "auto_mode": request.auto_mode,
                    "is_guest": is_guest,
                    "session_plan": session_plan,
                    "quality_warning": quality_warning,
                },
                created_at=now,
                updated_at=now,
            )
            db.add(new_session)
            await db.commit()

        logger.info(
            f"Created session: {session_id} for {'guest' if is_guest else 'registered'} user: {user_id_str}",
            extra={"session_plan": session_plan, "quality_warning": quality_warning},
        )

        return CreateSessionResponse(
            session_id=session_id,
            user_id=user_id_str,
            created_at=datetime.utcnow().isoformat(),
            ws_url=f"/ws/{session_id}",
            quality_warning=quality_warning,
        )
        
    except Exception as e:
        logger.error(f"Failed to create session: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create session: {str(e)}"
        )


# ============================================================
# Endpoint 2: 发送消息
# ============================================================

@router.post("/sessions/{session_id}/messages", response_model=SendMessageResponse)
async def send_message(session_id: str, request: SendMessageRequest):
    """
    向会话发送消息
    
    触发GraphExecutor执行，返回AI响应和当前状态
    """
    try:
        # 验证会话存在
        from app.core.database import get_db_session
        from app.models import Session, Message
        from sqlalchemy import select
        
        async with get_db_session() as db:
            result = await db.execute(
                select(Session).where(Session.session_id == session_id)
            )
            session = result.scalar_one_or_none()
            
            if not session:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Session {session_id} not found"
                )
            
            # 保存用户消息
            user_message = Message(
                id=uuid.uuid4(),
                session_id=session_id,
                role="user",
                content=request.message,
                phase=session.current_phase
            )
            db.add(user_message)
            await db.commit()
        
        # 执行Graph
        executor = get_graph_executor()
        
        # 判断是新会话还是继续会话
        async with get_db_session() as db:
            msg_count_result = await db.execute(
                select(Message).where(Message.session_id == session_id)
            )
            message_count = len(msg_count_result.scalars().all())
        
        if message_count == 1:  # 第一条消息
            initial_state = create_initial_state(session_id=session_id)
            initial_state["messages"] = [{"role": "user", "content": request.message}]
            initial_state["raw_case_description"] = request.message
            
            result = await executor.run(initial_state, session_id)
        else:  # 继续会话
            # 加载当前状态并继续
            async with get_db_session() as db:
                result = await db.execute(
                    select(Session).where(Session.session_id == session_id)
                )
                current_session = result.scalar_one()
                
                # 从checkpointer恢复状态
                state = {
                    "session_id": session_id,
                    "user_id": str(current_session.user_id),
                    "current_phase": current_session.current_phase,
                    "messages": [{"role": "user", "content": request.message}]
                }
                
                result = await executor.resume(state, request.message, session_id)
        
        # 解析结果
        current_phase = result.get("current_phase", "intake")
        messages = result.get("messages", [])
        
        # 保存AI响应消息
        async with get_db_session() as db:
            for msg in messages:
                if msg.get("role") == "assistant":
                    ai_message = Message(
                        id=uuid.uuid4(),
                        session_id=session_id,
                        role="assistant",
                        content=msg.get("content", ""),
                        phase=current_phase
                    )
                    db.add(ai_message)
            
            # 更新会话状态
            session_update = await db.execute(
                select(Session).where(Session.session_id == session_id)
            )
            session_obj = session_update.scalar_one()
            session_obj.current_phase = current_phase
            await db.commit()
        
        # 确定是否需要等待用户操作
        awaiting_action = None
        if current_phase == "human_confirm":
            awaiting_action = "confirm_case"
        elif current_phase == "statute_confirm":
            awaiting_action = "confirm_statute"
        elif current_phase == "document_confirm":
            awaiting_action = "confirm_document"
        
        logger.info(f"Message processed for session {session_id}, phase: {current_phase}")
        
        return SendMessageResponse(
            session_id=session_id,
            current_phase=current_phase,
            messages=messages,
            data=result,
            awaiting_action=awaiting_action
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to process message for session {session_id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to process message: {str(e)}"
        )


# ============================================================
# Endpoint 3: 获取会话状态
# ============================================================

@router.get("/sessions/{session_id}", response_model=SessionStatusResponse)
async def get_session(session_id: str):
    """
    获取会话当前状态和历史消息
    """
    try:
        from app.core.database import get_db_session
        from app.models import Session, Message
        from sqlalchemy import select
        
        async with get_db_session() as db:
            # 获取会话
            result = await db.execute(
                select(Session).where(Session.session_id == session_id)
            )
            session = result.scalar_one_or_none()
            
            if not session:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Session {session_id} not found"
                )
            
            # 获取消息历史（最近20条）
            messages_result = await db.execute(
                select(Message)
                .where(Message.session_id == session_id)
                .order_by(Message.created_at.desc())
                .limit(20)
            )
            messages = messages_result.scalars().all()
            message_list = [
                {
                    "role": msg.role,
                    "content": msg.content,
                    "phase": msg.phase,
                    "created_at": msg.created_at.isoformat()
                }
                for msg in reversed(messages)
            ]
            
            return SessionStatusResponse(
                session_id=session_id,
                user_id=str(session.user_id),
                current_phase=session.current_phase,
                created_at=session.created_at.isoformat(),
                updated_at=session.updated_at.isoformat(),
                message_count=len(messages),
                recent_messages=message_list,
                state_data={
                    "intake_score": session.intake_score,
                    "document_score": session.document_score,
                    "metadata": session.session_meta
                }
            )
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get session {session_id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get session: {str(e)}"
        )


# ============================================================
# Endpoint 4: 通用确认端点
# ============================================================

@router.post("/sessions/{session_id}/confirm", response_model=ConfirmResponse)
async def confirm_action(session_id: str, action: ConfirmAction):
    """
    通用确认端点
    
    处理三种确认类型：
    - case: 案情确认
    - statute: 法条确认
    - document: 文书确认
    """
    try:
        from app.core.database import get_db_session
        from app.models import Session
        from sqlalchemy import select
        
        # 验证会话存在
        async with get_db_session() as db:
            result = await db.execute(
                select(Session).where(Session.session_id == session_id)
            )
            session = result.scalar_one_or_none()
            
            if not session:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Session {session_id} not found"
                )
        
        # 获取executor
        executor = get_graph_executor()
        
        # 根据action_type调用相应的确认方法
        if action.action_type == "case":
            # 案情确认
            state = {
                "session_id": session_id,
                "case_confirmed": action.confirmed,
                "user_modifications": action.feedback if not action.confirmed else None
            }
            result = await executor.resume(state, action.feedback or "确认", session_id)
            
        elif action.action_type == "statute":
            # 法条确认
            state = {
                "session_id": session_id,
                "statutes_confirmed": action.confirmed,
                "statutes_user_added": action.modifications.get("added", []) if action.modifications else [],
                "statutes_user_removed": action.modifications.get("removed", []) if action.modifications else []
            }
            result = await executor.resume(state, "确认法条", session_id)
            
        elif action.action_type == "document":
            # 文书确认
            state = {
                "session_id": session_id,
                "document_confirmed": action.confirmed,
                "document_user_feedback": action.feedback if not action.confirmed else None
            }
            result = await executor.resume(state, action.feedback or "确认文书", session_id)
            
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid action_type: {action.action_type}. Must be one of: case, statute, document"
            )
        
        current_phase = result.get("current_phase", "unknown")
        messages = result.get("messages", [])
        
        # 更新会话状态
        async with get_db_session() as db:
            session_update = await db.execute(
                select(Session).where(Session.session_id == session_id)
            )
            session_obj = session_update.scalar_one()
            session_obj.current_phase = current_phase
            await db.commit()
        
        logger.info(f"Confirmed {action.action_type} for session {session_id}")
        
        return ConfirmResponse(
            session_id=session_id,
            action_type=action.action_type,
            current_phase=current_phase,
            messages=messages,
            data=result
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to confirm action for session {session_id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to confirm action: {str(e)}"
        )


# ============================================================
# Endpoint 5: 列出用户会话
# ============================================================

@router.get("/sessions", response_model=SessionListResponse)
async def list_sessions(
    user_id: Optional[str] = Query(None, description="用户ID（仅 registered 用户）"),
    is_guest: Optional[bool] = Query(None, description="是否筛选 guest 会话"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0)
):
    """
    列出会话（支持按用户ID筛选）
    
    **Guest 用户**: 无法列出所有会话，应通过 session_id 直接访问单个会话
    **Registered 用户**: 可列出自己的所有会话（Phase 5 实现 JWT 验证）
    
    当前版本（Phase 2）：返回所有会话或按条件筛选
    """
    try:
        from app.core.database import get_db_session
        from app.models import Session
        from sqlalchemy import select, func
        
        async with get_db_session() as db:
            # 构建查询
            query = select(Session).order_by(Session.created_at.desc())
            count_query = select(func.count()).select_from(Session)
            
            # 按 user_id 筛选（Phase 5 将验证 JWT）
            if user_id:
                try:
                    user_uuid = uuid.UUID(user_id)
                    query = query.where(Session.user_id == user_uuid)
                    count_query = count_query.where(Session.user_id == user_uuid)
                except ValueError:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Invalid user_id format"
                    )
            
            # 按 is_guest 筛选（is_guest 存储在 session_meta JSON 中，
            # 无法在数据库层面过滤，这里先加载全部再在 Python 中过滤）
            # 注：Guest 用户无法列出所有会话，应通过 session_id 直接访问
            
            # 获取总数
            total_result = await db.execute(count_query)
            total = total_result.scalar()
            
            # 获取分页数据
            query = query.limit(limit).offset(offset)
            result = await db.execute(query)
            sessions = result.scalars().all()
            
            session_list = [
                {
                    "session_id": s.session_id,
                    "user_id": str(s.user_id),
                    "is_guest": s.session_meta.get("is_guest", True),
                    "current_phase": s.current_phase,
                    "intake_score": s.intake_score,
                    "document_score": s.document_score,
                    "created_at": s.created_at.isoformat(),
                    "updated_at": s.updated_at.isoformat()
                }
                for s in sessions
            ]
            
            return SessionListResponse(
                total=total,
                sessions=session_list
            )
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to list sessions: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list sessions: {str(e)}"
        )
