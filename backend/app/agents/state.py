"""
LangGraph 全局状态定义

合并了完整的 Human-in-the-Loop 确认、文书评分重试、Token 统计等字段。
所有节点共享这个状态结构。
"""
from enum import Enum
from typing import TypedDict, Optional, List, Dict, Any

class AgentPhase(str, Enum):
    """工作流阶段"""
    INTAKE = "intake"                       # 案情采集
    SCORING = "scoring"                     # 案情评分
    HUMAN_CONFIRM = "human_confirm"         # 案情确认
    STATUTE_RETRIEVAL = "statute_retrieval" # 法条检索
    STATUTE_CONFIRM = "statute_confirm"     # 法条确认
    CASE_SEARCH = "case_search"             # 案例检索
    CASE_CONFIRM = "case_confirm"           # 案例确认
    DOCUMENT_GENERATION = "document_generation"  # 文书生成
    DOCUMENT_SCORING = "document_scoring"   # 文书评分
    DOCUMENT_CONFIRM = "document_confirm"   # 文书确认
    COMPLETED = "completed"                 # 完成


class GraphState(TypedDict, total=False):
    """
    Graph 全局状态

    所有节点读写这个状态。
    total=False 表示所有字段都是可选的（方便节点只更新部分字段）。
    """

    # --- 会话信息 ---
    session_id: str
    user_id: str
    trace_id: str   # 关联 OTel Trace ID

    # --- 消息历史 ---
    messages: List[Dict[str, str]]    # [{"role": "user/assistant", "content": "...", "timestamp": "..."}]

    # --- 案情采集 ---
    raw_case_description: str           # 用户原始输入
    structured_case: Dict[str, Any]     # 结构化案情
    # structured_case 格式:
    # {
    #     "summary": "案情概述",
    #     "case_type": "案件类型",
    #     "key_facts": ["事实1", "事实2"],
    #     "parties": {"原告": "...", "被告": "..."},
    #     "missing_info": ["缺失信息1"],
    # }
    professional_description: str        # 专业化改写
    intake_score: float                  # 完整度评分
    intake_retry_count: int             # 追问次数
    intake_feedback: str                # 评分反馈（缺什么）
    intake_max_rounds: int  # 最大追问轮次
    _recommended_questions: List

    # --- Human-in-the-Loop: 案情确认 ---
    case_confirmed: bool                # 用户是否确认
    user_modifications: Optional[str]   # 用户修改内容

    # --- 法条检索 ---
    retrieved_statutes: List[Dict]      # 检索到的法条
    statute_query: str                  # 检索 query
    # retrieved_statutes 格式:
    # [{"article_number": "第X条", "content": "...", "law_name": "...", "score": 0.85}]
    statute_retry_count: int  # 法条检索重试次数

    # --- Human-in-the-Loop: 法条确认 ---
    statutes_confirmed: bool
    statutes_user_added: List[str]       # 用户手动添加的法条查询
    statutes_user_removed: List[int]     # 用户排除的法条索引
    statutes_auto_confirm: bool          # 是否自动跳过确认
    statute_confirm_cursor: int          # 展示法条确认框时的用户消息数（用于区分首次到达/新回复）

    # --- 案例检索 ---
    case_query: str  # 案例检索 query
    retrieved_cases: List[Dict]         # 检索到的案例
    # retrieved_cases 格式:
    # [{"title": "...", "summary": "...", "ruling": "...", "relevance_score": 0.9}]
    case_search_supplement: str             # 用户补充的案例检索信息
    case_search_retry_count: int            # 案例检索重试次数

    # --- Human-in-the-Loop: 案例确认 ---
    cases_confirmed: bool                   # 案例确认标志
    cases_user_added: List[str]             # 用户手动添加的案例检索 query
    # 例如: ["证据保全阻碍", "软件侵权赔偿标准"]
    cases_user_removed: List[int]           # 用户排除的案例索引
    # 例如: [1] 表示排除第2个案例
    cases_auto_confirm: bool                # 是否自动跳过案例确认
    case_confirm_cursor: int                # 展示案例确认框时的用户消息数（用于区分首次到达/新回复）



    # --- 文书生成 ---
    legal_document:  Dict[str, Any]                 # 生成的法律文书
    legal_opinion: str                  # 法律意见
    document_summary: str               # 文书摘要
    document_type: str                  # 文书类型
    _doc_just_generated: Dict[str, Any]

    # --- 文书评分 ---
    document_score: float
    document_feedback: str
    document_retry_count: int

    # --- Human-in-the-Loop: 文书确认 ---
    document_confirmed: bool
    document_user_feedback: Optional[str]  # 用户对文书的修改意见

    # --- 会话执行计划（用户勾选的节点） ---
    session_plan: List[str]             # 规范化后的计划（app.agents.plan 的 stage 列表）
    node_status: Dict[str, str]         # 各 stage 的执行状态（pending/running/completed/skipped/awaiting_input）

    # --- 流程控制 ---
    current_phase: str                  # 当前阶段
    next_action: str  # 下一步动作（路由用）
    error: Optional[str]               # 错误信息
    auto_mode: bool                     # 自动模式（跳过中间确认）
    quality_warning: Optional[str] = None  # 依赖守卫警告（如只选文书时提示先跑法条）

    # --- 统计 ---
    token_usage: Dict[str, int]         # 各节点 token 消耗
    total_cost: float                   # 总费用

# ============================================================
# 工厂函数
# ============================================================
def create_initial_state(
    session_id: str,
    user_id: str = "anonymous",
    auto_mode: bool = False,
    selected_nodes: Optional[List[str]] = None,
) -> GraphState:
    """
    创建初始状态

    Args:
        session_id: 会话 ID
        user_id: 用户 ID
        auto_mode: 是否自动模式（跳过 HITL 确认）
        selected_nodes: 用户勾选的节点（app.agents.plan 的 stage 标识列表）。
                        为 None 时默认全选（向后兼容完整链路）。
    """
    # 延迟导入避免潜在循环依赖
    from app.agents.plan import normalize_plan, initial_node_status

    plan = normalize_plan(selected_nodes)
    node_status = initial_node_status(plan)

    return GraphState(
        # 会话
        session_id=session_id,
        user_id=user_id,
        trace_id="",

        # 消息
        messages=[],

        # 案情采集
        raw_case_description="",
        structured_case={},
        professional_description="",
        intake_score=0.0,
        intake_feedback="",
        intake_retry_count=0,
        intake_max_rounds=5,

        # 案情确认
        case_confirmed=False,
        user_modifications=None,

        # 法条检索
        statute_query="",
        retrieved_statutes=[],

        # 法条确认
        statutes_confirmed=False,
        statutes_user_added=[],
        statutes_user_removed=[],
        statutes_auto_confirm=auto_mode,
        statute_confirm_cursor=-1,

        # 案例检索
        case_query="",
        retrieved_cases=[],

        # 案例确认
        cases_confirmed=False,
        cases_user_added=[],
        cases_user_removed=[],
        cases_auto_confirm=auto_mode,
        case_confirm_cursor=-1,

        # 文书生成
        document_type="",
        legal_document= {},
        legal_opinion="",
        document_summary="",

        # 文书评分
        document_score=0.0,
        document_feedback="",
        document_retry_count=0,

        # 文书确认
        document_confirmed=False,
        document_user_feedback=None,

        # 会话执行计划
        session_plan=plan,
        node_status=node_status,

        # 流程控制
        current_phase=AgentPhase.INTAKE.value,
        next_action="",
        error=None,
        auto_mode=auto_mode,
        quality_warning=None,

        # 统计
        token_usage={},
        total_cost=0.0,
    )
