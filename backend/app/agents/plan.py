"""
会话执行计划（Session Plan）—— 前后端唯一事实来源

设计背景
========
产品希望用户在开始咨询前，用图形化方式勾选"本次会话要用到哪些节点"，并在
运行过程中看到每个节点的状态（待执行 / 进行中 / 已完成 / 已跳过 / 等待输入）。

为摆脱节点间的"硬依赖"，采用如下设计：
- 每个用户可见节点都能独立运行，其输入优先取"当前输入框文本"。
- 若上游产物（结构化案情 / 法条 / 案例）已存在，则自动复用以提升质量。
- 因此依赖从"硬约束"降级为"软增强"：有则用、无则兜底。

用户可见节点（4 个）与后端内部节点的映射
=========================================
1. 案情摘要   case_summary  -> intake, scoring, human_confirm
2. 法条搜索   statute       -> statute_retrieval, statute_confirm
3. 案例搜索   case          -> case_search, case_confirm
4. 法律文书   document      -> document_generation, document_scoring, document_confirm

`complete` 节点始终在末尾运行，用于生成总结与归档，不作为可勾选项。

本模块只包含纯逻辑（无 IO、无副作用），便于完整单元测试，作为前后端、
图路由、状态展示共同读取的唯一事实来源。
"""
from __future__ import annotations

from typing import Dict, List, Optional


# ============================================================
# 用户可见节点（stage）标识
# ============================================================

class UserNode:
    """用户可见的 4 个节点标识（与前端图形化流程一一对应）。"""
    CASE_SUMMARY = "case_summary"   # 案情摘要
    STATUTE = "statute"             # 法条搜索
    CASE = "case"                   # 案例搜索
    DOCUMENT = "document"           # 法律文书生成


# 稳定顺序：前端画流程图、后端跳过路由都以此为准
STAGE_ORDER: List[str] = [
    UserNode.CASE_SUMMARY,
    UserNode.STATUTE,
    UserNode.CASE,
    UserNode.DOCUMENT,
]


# ============================================================
# 节点状态（node_status）取值
# ============================================================

class NodeStatus:
    """节点在一次会话中的执行状态。"""
    PENDING = "pending"              # 已选中，尚未执行
    RUNNING = "running"             # 正在执行
    AWAITING_INPUT = "awaiting_input"  # 暂停等待用户确认/输入
    COMPLETED = "completed"         # 已完成
    SKIPPED = "skipped"             # 用户未选中，跳过


# ============================================================
# 节点元数据
# ============================================================

# 每个用户节点 → 其覆盖的后端内部节点、展示信息、软依赖
USER_NODE_META: Dict[str, Dict] = {
    UserNode.CASE_SUMMARY: {
        "label": "案情摘要",
        "icon": "📋",
        "order": 1,
        "backend_nodes": ["intake", "scoring", "human_confirm"],
        # 案情摘要是信息采集入口，用户输入的问题描述从这里进入，
        # 建议始终保留；但允许用户不勾选（此时后续节点直接用输入框文本）。
        "soft_deps": [],
    },
    UserNode.STATUTE: {
        "label": "法条搜索",
        "icon": "📜",
        "order": 2,
        "backend_nodes": ["statute_retrieval", "statute_confirm"],
        "soft_deps": [UserNode.CASE_SUMMARY],
    },
    UserNode.CASE: {
        "label": "案例搜索",
        "icon": "📂",
        "order": 3,
        "backend_nodes": ["case_search", "case_confirm"],
        "soft_deps": [UserNode.CASE_SUMMARY],
    },
    UserNode.DOCUMENT: {
        "label": "法律文书",
        "icon": "📄",
        "order": 4,
        "backend_nodes": [
            "document_generation",
            "document_scoring",
            "document_confirm",
        ],
        "soft_deps": [UserNode.CASE_SUMMARY, UserNode.STATUTE, UserNode.CASE],
    },
}

# 后端内部节点 → 所属用户节点（反向映射）
_BACKEND_TO_STAGE: Dict[str, str] = {
    backend: stage
    for stage, meta in USER_NODE_META.items()
    for backend in meta["backend_nodes"]
}

# 默认计划：全选（兼容旧行为——不传 plan 时跑完整链路）
DEFAULT_PLAN: List[str] = list(STAGE_ORDER)


# ============================================================
# 计划构建 / 校验
# ============================================================

def normalize_plan(selected: Optional[List[str]]) -> List[str]:
    """
    将用户勾选（任意顺序、可能含非法值）规范化为有序、去重、合法的计划。

    规则：
    - None 或空 → 返回默认全选计划（向后兼容）。
    - 过滤掉未知的 stage 标识。
    - 按 STAGE_ORDER 排序去重。
    - 案情摘要（CASE_SUMMARY）作为信息采集入口始终包含：即便用户没勾，
      也需要 intake 接收输入框文本；否则整条链路没有文本来源。

    Args:
        selected: 用户勾选的 stage 标识列表

    Returns:
        规范化后的有序 stage 列表
    """
    if not selected:
        return list(DEFAULT_PLAN)

    chosen = {s for s in selected if s in USER_NODE_META}

    # 入口节点始终保留（承载用户输入文本）
    chosen.add(UserNode.CASE_SUMMARY)

    if not chosen:
        return list(DEFAULT_PLAN)

    return [s for s in STAGE_ORDER if s in chosen]


def is_selected(plan: List[str], stage: str) -> bool:
    """判断某 stage 是否在计划中。"""
    return stage in plan


def stage_of_backend_node(backend_node: str) -> Optional[str]:
    """由后端内部节点名反查其所属的用户 stage。"""
    return _BACKEND_TO_STAGE.get(backend_node)


def next_selected_stage(plan: List[str], after_stage: str) -> Optional[str]:
    """
    返回 after_stage 之后、计划中的下一个 stage；若之后没有选中项则返回 None。

    用于跳过路由：某个 stage 完成后，直接跳到下一个"被选中"的 stage，
    中间未选中的 stage 全部跳过。

    Args:
        plan: 规范化后的计划
        after_stage: 当前刚完成的 stage（可以是未在 plan 中的 stage）

    Returns:
        下一个选中的 stage，或 None（表示后面没有选中项 → 应进入 complete）
    """
    try:
        start_idx = STAGE_ORDER.index(after_stage)
    except ValueError:
        return None

    for stage in STAGE_ORDER[start_idx + 1:]:
        if stage in plan:
            return stage
    return None


def first_selected_stage(plan: List[str]) -> Optional[str]:
    """返回计划中的第一个 stage（按 STAGE_ORDER）。"""
    for stage in STAGE_ORDER:
        if stage in plan:
            return stage
    return None


# ============================================================
# 节点状态初始化
# ============================================================

def initial_node_status(plan: List[str]) -> Dict[str, str]:
    """
    根据计划生成初始节点状态表：选中的为 PENDING，未选中的为 SKIPPED。

    前端据此渲染流程图的初始态。
    """
    return {
        stage: (NodeStatus.PENDING if stage in plan else NodeStatus.SKIPPED)
        for stage in STAGE_ORDER
    }


# ============================================================
# 质量提示（方案 a：允许跳步但提示）
# ============================================================

def compute_quality_hint(plan: List[str], state: Optional[Dict] = None) -> str:
    """
    当用户选择了"法律文书"但缺少有助于提升质量的上游环节时，返回一段温和提示。

    判定依据（软依赖）：文书生成质量依赖 案情摘要 / 法条 / 案例。
    - 若计划里没有勾选 法条搜索 或 案例搜索，则提示建议补充。
    - 若提供了 state，则进一步检查是否已有对应产物（有产物则不提示对应项）。

    Args:
        plan: 规范化后的计划
        state: 可选，当前 GraphState（用于检查已有产物）

    Returns:
        提示文本；无需提示时返回空字符串。
    """
    if UserNode.DOCUMENT not in plan:
        return ""

    state = state or {}
    missing_labels: List[str] = []

    # 案情摘要：计划未含且无结构化案情产物
    has_case = bool(state.get("structured_case"))
    if UserNode.CASE_SUMMARY not in plan and not has_case:
        missing_labels.append(USER_NODE_META[UserNode.CASE_SUMMARY]["label"])

    # 法条：计划未含且无已检索法条
    has_statutes = bool(state.get("retrieved_statutes"))
    if UserNode.STATUTE not in plan and not has_statutes:
        missing_labels.append(USER_NODE_META[UserNode.STATUTE]["label"])

    # 案例：计划未含且无已检索案例
    has_cases = bool(state.get("retrieved_cases"))
    if UserNode.CASE not in plan and not has_cases:
        missing_labels.append(USER_NODE_META[UserNode.CASE]["label"])

    if not missing_labels:
        return ""

    joined = "、".join(missing_labels)
    return (
        f"💡 温馨提示：本次未包含【{joined}】环节，法律文书将主要基于您当前输入的内容生成。"
        f"如需更严谨、引用更充分的文书，建议先运行【{joined}】以提升质量。"
    )


# ============================================================
# 前端 NodeGroup ↔ 后端 Session Plan 转换层
# ============================================================

class NodeGroup:
    """前端 toggle 使用的节点组标识（与前端图形化节点组一一对应）。

    注意：这是**业务概念层**的标识，LangGraph 状态机不感知。
    由 plan.py 转换为 session_plan（UserNode stage 列表）后，
    才进入后端执行流程。
    """
    INTAKE = "intake_group"         # 案情摘要组 → case_summary
    STATUTE = "statute_group"       # 法条搜索组 → statute
    CASE = "case_group"             # 案例搜索组 → case
    DOCUMENT = "document_group"     # 法律文书组 → document


_NODE_GROUP_TO_STAGE: Dict[str, str] = {
    NodeGroup.INTAKE: UserNode.CASE_SUMMARY,
    NodeGroup.STATUTE: UserNode.STATUTE,
    NodeGroup.CASE: UserNode.CASE,
    NodeGroup.DOCUMENT: UserNode.DOCUMENT,
}

# 反向映射：stage → node_group（用于 API 响应）
_STAGE_TO_NODE_GROUP: Dict[str, str] = {
    v: k for k, v in _NODE_GROUP_TO_STAGE.items()
}


def node_groups_to_plan(node_groups: List[str]) -> List[str]:
    """将前端传来的 node_group 列表转换为后端 session_plan（stage 列表）。

    规则：
     - 过滤掉未知的 node_group 标识。
     - 按 STAGE_ORDER 排序去重。
     - 案情摘要（CASE_SUMMARY）不再强制保留：entry router 会根据
       session_plan 直接跳转到第一个选中的 stage。

    Args:
        node_groups: 前端勾选的 node_group 标识列表

    Returns:
        规范化后的 session_plan（UserNode stage 列表）
    """
    stages = set()
    for g in node_groups:
        stage = _NODE_GROUP_TO_STAGE.get(g)
        if stage is not None:
            stages.add(stage)

    if not stages:
        return list(DEFAULT_PLAN)

    return [s for s in STAGE_ORDER if s in stages]


def session_plan_to_node_groups(plan: List[str]) -> List[str]:
    """将后端 session_plan 转换为前端 node_group 列表（用于 API 响应）。

    Args:
        plan: 规范化后的 session_plan

    Returns:
        对应的 node_group 标识列表
    """
    groups = set()
    for stage in plan:
        g = _STAGE_TO_NODE_GROUP.get(stage)
        if g is not None:
            groups.add(g)
    return sorted(groups, key=lambda g: STAGE_ORDER.index(_NODE_GROUP_TO_STAGE[g]))


def validate_node_groups(node_groups: List[str]) -> str:
    """依赖守卫：检查 node_groups 组合是否会导致质量下降。

    如果用户只选了文书组且没有案情摘要/法条搜索/案例搜索的上游环节，
    返回温和提示（soft warning，不阻止执行）。

    Args:
        node_groups: 前端勾选的 node_group 标识列表

    Returns:
        提示文本；无需提示时返回空字符串。
    """
    plan = node_groups_to_plan(node_groups)

    has_statute = UserNode.STATUTE in plan
    has_case = UserNode.CASE in plan
    has_document = NodeGroup.DOCUMENT in node_groups

    if has_document and not has_statute and not has_case:
        return "建议先跑案情摘要/法条搜索以提升质量"

    return ""


def merge_node_status(
    current_status: Dict[str, str],
    new_plan: List[str],
) -> Dict[str, str]:
    """将已有 node_status 与新 plan 合并（用于运行时修改 plan）。

    规则：
    - COMPLETED 的 stage 保持不变（保护已完成阶段）。
    - PENDING 且在新 plan 中 → 保持 PENDING。
    - PENDING 且不在新 plan 中 → SKIPPED。
    - SKIPPED 且在新 plan 中 → PENDING（允许恢复已跳过的 stage）。
    - SKIPPED 且不在新 plan 中 → 保持 SKIPPED。

    Args:
        current_status: 当前的 node_status dict
        new_plan: 新的 session_plan

    Returns:
        合并后的 node_status dict
    """
    merged = {}
    for stage in STAGE_ORDER:
        current = current_status.get(stage, NodeStatus.SKIPPED)
        if current == NodeStatus.COMPLETED:
            merged[stage] = NodeStatus.COMPLETED
        elif stage in new_plan:
            merged[stage] = NodeStatus.PENDING
        else:
            merged[stage] = NodeStatus.SKIPPED
    return merged
