"""
LangGraph 主图定义

完整流程（entry router 分发）：
  workflow_entry →（按 session_plan 分发）
    → intake → scoring → human_confirm（案情摘要组）
      → statute_retrieval → statute_confirm（法条搜索组）
      → case_search → case_confirm（案例搜索组）
      → document_generation → document_scoring → document_confirm（法律文书组）
    → complete

特性：
- entry router 支持跳过 intake（用户未选案情摘要时直接进入下游）
- 4 个 Human-in-the-Loop 确认点
- 文书评分闭环（不通过自动重试）
- 全节点幂等守卫（resume 不重复执行）
- OTel 全链路追踪
- WebSocket 实时推送
"""
from typing import Dict, Optional

from langgraph.graph import StateGraph, END

from app.core.logging import get_logger
from app.core import tracer
from app.agents.state import GraphState, AgentPhase
from app.agents.plan import (
    UserNode,
    normalize_plan,
    next_selected_stage,
)

# 导入所有节点
from app.agents.nodes.intake import intake_node
from app.agents.nodes.scoring import scoring_node
from app.agents.nodes.human_confirm import human_confirm_node
from app.agents.nodes.statute_retrieval import statute_retrieval_node
from app.agents.nodes.statute_confirm import statute_confirm_node
from app.agents.nodes.case_search import case_search_node
from app.agents.nodes.case_confirm import case_confirm_node
from app.agents.nodes.document_generation import document_generation_node
from app.agents.nodes.document_scoring import document_scoring_node
from app.agents.nodes.document_confirm import document_confirm_node
from app.agents.nodes.complete import complete_node

logger = get_logger("graph")


# ============================================================
# 计划感知的跳过路由
# ============================================================

# 每个用户 stage 的"入口后端节点"（进入该 stage 时先跑哪个节点）
_STAGE_ENTRY_NODE = {
    UserNode.STATUTE: "statute_retrieval",
    UserNode.CASE: "case_search",
    UserNode.DOCUMENT: "document_generation",
}


def _route_to_next_stage(state: dict, current_stage: str) -> str:
    """
    某个 stage 完成后，依据会话计划跳到下一个"被选中"的 stage 入口节点；
    若之后没有选中项，则进入 complete。

    未选中的中间 stage 会被自动跳过（对应"用户可自选节点"）。
    """
    plan = normalize_plan(state.get("session_plan"))
    nxt = next_selected_stage(plan, current_stage)
    if nxt is None:
        return "complete"
    return _STAGE_ENTRY_NODE[nxt]


# ============================================================
# 路由函数
# ============================================================

def route_after_intake(state: dict) -> str:
    """
    案情采集后路由

    - next_action=human_confirm → 直接进入案情确认（intake 已生成摘要，无需再评分）
    - next_action=scoring → scoring（先评分）
    - next_action=wait_user_input → END（继续追问，等待用户输入）
    """
    next_action = state.get("next_action", "")

    if next_action == "human_confirm":
        # intake 已生成摘要（评分达标或达到最大轮次），直接进入确认，
        # 避免落入 else 分支重复评分（Issue 2：后端多绕一次 scoring）。
        return "human_confirm"
    elif next_action == "scoring":
        return "scoring"
    elif next_action == "wait_user_input":
        # 等待用户输入后会重新进入 intake
        return END
    else:
        return "scoring"


def route_after_scoring(state: dict) -> str:
    """
    评分后路由

    - 分数 >= 阈值 → human_confirm（展示摘要让用户确认）
    - 达到最大追问轮次 → human_confirm（硬性守卫，防止无限循环）
    - 否则 → END（继续追问）
    """
    score = state.get("intake_score", 0)
    # 修复 Bug 4：使用真实存在的字段 intake_retry_count（原来的 intake_round 不存在，
    # 导致轮次守卫永远失效，从而出现 round=32 的无限循环）。
    intake_round = state.get("intake_retry_count", 0)
    max_rounds = state.get("intake_max_rounds") or 5

    # 达标或达到最大轮次
    if score >= 70 or intake_round >= max_rounds:
        return "human_confirm"
    else:
        return END  # 等待用户补充后重新进入 intake


def route_after_human_confirm(state: dict) -> str:
    """
    案情确认后路由（计划感知）

    - 用户确认 → 依计划跳到下一个选中 stage（法条 / 案例 / 文书 / complete）
    - 用户修改 → END（等待用户修改后重新进入）
    """
    if state.get("case_confirmed"):
        return _route_to_next_stage(state, UserNode.CASE_SUMMARY)
    else:
        # 用户有修改意见，回到 intake 重新处理
        return END  # 等待用户修改后重新进入


def route_after_statute_retrieval(state: dict) -> str:
    """
    法条检索后路由

    - 检索到法条 → statute_confirm（进入确认）
    - 无结果 → 跳过确认，依计划进入下一个选中 stage
    """
    statutes = state.get("retrieved_statutes", [])
    next_action = state.get("next_action", "")

    if next_action == "human_confirm" or statutes:
        return "statute_confirm"
    else:
        # 无检索结果：无需确认，依计划跳到下一个选中 stage
        return _route_to_next_stage(state, UserNode.STATUTE)


# route_after_statute_confirm（计划感知）
def route_after_statute_confirm(state: dict) -> str:
    next_action = state.get("next_action", "")

    if state.get("statutes_confirmed"):
        # 法条 stage 完成 → 依计划跳到下一个选中 stage（案例 / 文书 / complete）
        return _route_to_next_stage(state, UserNode.STATUTE)
    elif next_action == "retry_statute_with_supplement":
        return "statute_retrieval"  # 带补充 query 重新检索
    elif next_action == "wait_user_input":
        return END
    else:
        return END


def route_after_case_search(state: dict) -> str:
    """
    案例检索后路由

    - 有结果 → case_confirm（进入确认）
    - 无结果/跳过 → 依计划进入下一个选中 stage（文书 / complete）
    """
    next_action = state.get("next_action", "")

    if next_action == "skip_to_document":
        # 无案例可确认：依计划跳到下一个选中 stage
        return _route_to_next_stage(state, UserNode.CASE)
    elif next_action == "human_confirm":
        return "case_confirm"
    else:
        return "case_confirm"


# route_after_case_confirm（计划感知）
def route_after_case_confirm(state: dict) -> str:
    next_action = state.get("next_action", "")

    if state.get("cases_confirmed"):
        # 案例 stage 完成 → 依计划跳到下一个选中 stage（文书 / complete）
        return _route_to_next_stage(state, UserNode.CASE)
    elif next_action == "retry_case_search":
        return "case_search"
    elif next_action == "wait_user_input":
        return END
    else:
        return END


def route_after_document_generation(state: dict) -> str:
    """
    文书生成后路由

    - 正常 → document_scoring
    - 错误 → END
    """
    next_action = state.get("next_action", "")

    if next_action == "document_scoring":
        return "document_scoring"
    elif next_action == "force_pass":
        return "document_confirm"
    elif next_action == "error":
        return END
    else:
        return "document_scoring"


def route_after_document_scoring(state: dict) -> str:
    """
    文书评分后路由

    - 通过 → document_confirm
    - 不通过 → document_generation（带反馈重试）
    """
    next_action = state.get("next_action", "")

    if next_action == "document_confirm":
        return "document_confirm"
    elif next_action == "retry_document":
        return "document_generation"
    else:
        return "document_confirm"


def route_after_document_confirm(state: dict) -> str:
    """
    文书确认后路由

    - 用户确认 → complete
    - 用户要求修改 → document_generation（带用户反馈）
    """
    next_action = state.get("next_action", "")

    if next_action == "proceed_to_complete":
        return "complete"
    elif next_action == "retry_document":
        return "document_generation"
    else:
        return END  # 等待用户输入


# ============================================================
# Entry Router（方案 B：intake 可选）
# ============================================================

def workflow_entry_node(state: dict) -> Dict:
    """工作流入口路由器。

    直接使用 state 中已规范化的 session_plan（创建时已通过
    node_groups_to_plan / normalize_plan 处理），不再二次 normalize，
    避免把 case_summary 强制加回。
    """
    plan = state.get("session_plan") or []
    if not plan:
        plan = normalize_plan(None)

    if UserNode.CASE_SUMMARY in plan:
        return {"next_action": "intake"}
    if UserNode.STATUTE in plan:
        return {"next_action": "statute_retrieval"}
    if UserNode.CASE in plan:
        return {"next_action": "case_search"}
    if UserNode.DOCUMENT in plan:
        return {"next_action": "document_generation"}
    return {"next_action": "intake"}


def route_from_entry(state: dict) -> str:
    """entry router 的边映射：将 next_action 映射到目标节点名。"""
    action = state.get("next_action", "intake")
    mapping = {
        "intake": "intake",
        "statute_retrieval": "statute_retrieval",
        "case_search": "case_search",
        "document_generation": "document_generation",
        "complete": "complete",
    }
    return mapping.get(action, "intake")


# ============================================================
# 构建 Graph
# ============================================================

def build_graph() -> StateGraph:
    """
    构建完整的 LangGraph 状态图

    Returns:
        编译后的 StateGraph
    """
    graph = StateGraph(GraphState)

    # ============================================================
    # 注册节点
    # ============================================================
    graph.add_node("intake", intake_node)
    graph.add_node("scoring", scoring_node)
    graph.add_node("human_confirm", human_confirm_node)
    graph.add_node("statute_retrieval", statute_retrieval_node)
    graph.add_node("statute_confirm", statute_confirm_node)
    graph.add_node("case_search", case_search_node)
    graph.add_node("case_confirm", case_confirm_node)
    graph.add_node("document_generation", document_generation_node)
    graph.add_node("document_scoring", document_scoring_node)
    graph.add_node("document_confirm", document_confirm_node)
    graph.add_node("complete", complete_node)

    # ============================================================
    # 注册 Entry Router 节点（方案 B：intake 可选）
    # ============================================================
    graph.add_node("workflow_entry", workflow_entry_node)

    # ============================================================
    # 设置入口
    # ============================================================
    graph.set_entry_point("workflow_entry")

    # ============================================================
    # Entry Router 条件边
    # ============================================================
    graph.add_conditional_edges(
        "workflow_entry",
        route_from_entry,
        {
            "intake": "intake",
            "statute_retrieval": "statute_retrieval",
            "case_search": "case_search",
            "document_generation": "document_generation",
            "complete": "complete",
        },
    )

    # ============================================================
    # 条件边（路由）
    # ============================================================

    # intake → scoring | human_confirm | END(等待用户)
    graph.add_conditional_edges(
        "intake",
        route_after_intake,
        {
            "scoring": "scoring",
            "human_confirm": "human_confirm",
            END: END,
        },
    )

    # scoring → human_confirm | END(继续追问)
    graph.add_conditional_edges(
        "scoring",
        route_after_scoring,
        {
            "human_confirm": "human_confirm",
            END: END,
        },
    )

    # human_confirm →（计划感知）statute_retrieval | case_search | document_generation | complete | END(用户修改)
    graph.add_conditional_edges(
        "human_confirm",
        route_after_human_confirm,
        {
            "statute_retrieval": "statute_retrieval",
            "case_search": "case_search",
            "document_generation": "document_generation",
            "complete": "complete",
            END: END,
        },
    )

    # statute_retrieval → statute_confirm |（无结果时计划感知跳转）case_search | document_generation | complete
    graph.add_conditional_edges(
        "statute_retrieval",
        route_after_statute_retrieval,
        {
            "statute_confirm": "statute_confirm",
            "case_search": "case_search",
            "document_generation": "document_generation",
            "complete": "complete",
        },
    )

    # statute_confirm →（计划感知）case_search | document_generation | complete | statute_retrieval | END
    graph.add_conditional_edges(
        "statute_confirm",
        route_after_statute_confirm,
        {
            "case_search": "case_search",
            "document_generation": "document_generation",
            "complete": "complete",
            "statute_retrieval": "statute_retrieval",
            END: END,
        },
    )

    # case_search → case_confirm |（无结果时计划感知跳转）document_generation | complete
    graph.add_conditional_edges(
        "case_search",
        route_after_case_search,
        {
            "case_confirm": "case_confirm",
            "document_generation": "document_generation",
            "complete": "complete",
        },
    )

    # case_confirm →（计划感知）document_generation | complete | case_search | END
    graph.add_conditional_edges(
        "case_confirm",
        route_after_case_confirm,
        {
            "document_generation": "document_generation",
            "complete": "complete",
            "case_search": "case_search",
            END: END,
        },
    )

    # document_generation → document_scoring | document_confirm | END
    graph.add_conditional_edges(
        "document_generation",
        route_after_document_generation,
        {
            "document_scoring": "document_scoring",
            "document_confirm": "document_confirm",
            END: END,
        },
    )

    # document_scoring → document_confirm | document_generation
    graph.add_conditional_edges(
        "document_scoring",
        route_after_document_scoring,
        {
            "document_confirm": "document_confirm",
            "document_generation": "document_generation",
        },
    )

    # document_confirm → complete | document_generation | END
    graph.add_conditional_edges(
        "document_confirm",
        route_after_document_confirm,
        {
            "complete": "complete",
            "document_generation": "document_generation",
            END: END,
        },
    )

    # complete → END
    graph.add_edge("complete", END)

    logger.info("Graph 构建完成", nodes=11, phases=len(AgentPhase))
    return graph


# ============================================================
# Graph 执行器
# ============================================================

class GraphExecutor:
    """
    Graph 执行器

    封装 Graph 的调用逻辑，集成：
    - PostgreSQL Checkpointer（持久化会话状态）
    - OTel 全链路追踪
    - WebSocket 实时推送
    - 断点续跑（Human-in-the-loop）
    - 错误处理
    """

    def __init__(self):
        self.graph = build_graph()
        self.compiled = None  # 延迟编译，等待 checkpointer 初始化
        logger.info("GraphExecutor 初始化完成（延迟编译）")

    async def _ensure_compiled(self):
        """确保 graph 已编译（带 checkpointer）"""
        if self.compiled is None:
            # 动态导入避免循环依赖
            from app.agents.graph_checkpointer import get_checkpointer
            checkpointer = await get_checkpointer()
            self.compiled = self.graph.compile(checkpointer=checkpointer)
            logger.info("Graph 已编译（使用 PostgreSQL Checkpointer）")

    
    async def run(self, initial_state: dict, session_id: str) -> dict:
        """
        运行 Graph（从头开始）

        Args:
            initial_state: 初始状态
            session_id: 会话 ID（用于持久化）

        Returns:
            最终状态
        """
        await self._ensure_compiled()
        
        with tracer.start_as_current_span("graph.run") as span:
            span.set_attribute("graph.session_id", session_id)

            logger.info("Graph 开始执行", session_id=session_id)

            try:
                # 使用 session_id 作为 thread_id 来持久化状态
                config = {"configurable": {"thread_id": session_id}}
                
                final_state = await self.compiled.ainvoke(initial_state, config=config)

                span.set_attribute("graph.final_phase", final_state.get("current_phase", ""))
                logger.info(
                    "Graph 执行完成",
                    session_id=session_id,
                    phase=final_state.get("current_phase", ""),
                )
                return final_state

            except Exception as e:
                span.set_attribute("graph.error", str(e))
                error_msg = str(e) or repr(e)
                logger.error(
                    "Graph 执行异常",
                    session_id=session_id,
                    error=error_msg,
                    exc_info=True,
                )
                raise

   
    async def resume(self, state: dict, user_input: str, session_id: str) -> dict:
        """
        断点续跑（用户输入后继续）

        当 Graph 在 Human-in-the-loop 节点暂停后，
        用户输入新消息，从暂停点继续执行。

        Args:
            state: 当前状态（包含之前的所有数据）
            user_input: 用户新输入
            session_id: 会话 ID

        Returns:
            更新后的状态
        """
        await self._ensure_compiled()
        
        with tracer.start_as_current_span("graph.resume") as span:
            current_phase = state.get("current_phase", "intake")
            span.set_attribute("graph.session_id", session_id)
            span.set_attribute("graph.resume_phase", current_phase)

            # 追加用户消息
            messages = state.get("messages", [])
            messages.append({
                "role": "user",
                "content": user_input,
                "timestamp": None,
            })
            state["messages"] = messages

            logger.info(
                "Graph 断点续跑",
                session_id=session_id,
                phase=current_phase,
                user_input=user_input[:50],
            )

            # 根据当前阶段决定从哪个节点继续
            resume_node = self._get_resume_node(current_phase, state)

            try:
                # 使用相同的 thread_id 从持久化状态继续
                config = {"configurable": {"thread_id": session_id}}
                
                # 从指定节点重新执行
                final_state = await self.compiled.ainvoke(state, config=config)

                span.set_attribute("graph.final_phase", final_state.get("current_phase", ""))
                return final_state

            except Exception as e:
                span.set_attribute("graph.error", str(e))
                error_msg = str(e) or repr(e)
                logger.error(
                    "Graph 续跑异常",
                    session_id=session_id,
                    error=error_msg,
                    exc_info=True,
                )
                raise

    def _get_resume_node(self, current_phase: str, state: dict) -> str:
        """
        根据当前阶段和状态，确定续跑的入口节点

        Human-in-the-loop 暂停点：
        - human_confirm 阶段 → 从 human_confirm 节点继续
        - statute_confirm 阶段 → 从 statute_confirm 节点继续
        - case_confirm 阶段 → 从 case_confirm 节点继续
        - document_confirm 阶段 → 从 document_confirm 节点继续
        - intake 阶段（追问中）→ 从 intake 节点继续
        """
        phase_to_node = {
            "intake": "intake",
            "scoring": "intake",
            "human_confirm": "human_confirm",
            "statute_retrieval": "statute_retrieval",
            "statute_confirm": "statute_confirm",
            "case_search": "case_search",
            "case_confirm": "case_confirm",
            "document_generation": "document_generation",
            "document_scoring": "document_scoring",
            "document_confirm": "document_confirm",
            "completed": "complete",
        }
        return phase_to_node.get(current_phase, "intake")


# ============================================================
# 全局实例
# ============================================================

_executor: Optional[GraphExecutor] = None


def get_graph_executor() -> GraphExecutor:
    """获取 Graph 执行器单例"""
    global _executor
    if _executor is None:
        _executor = GraphExecutor()
    return _executor













# """
# LangGraph DAG 主编排
#
# 流程:
#   intake → intake_scoring →[≥80]→ statute_retrieval → case_search
#        ↑       ↓[<80]                                     ↓
#        └───────┘                                    case_scoring
#                                                         ↓[≥0.75]
#                                                 document_generation
#                                                         ↓
#                                                 document_scoring →[≥85]→ END
#
#   任何节点 retries≥3 → human_review → (approve/retry/terminate)
# """
# from langgraph.graph import StateGraph, END
# from langgraph.checkpoint.memory import MemorySaver
#
# from app.agents.state import AgentState, AgentPhase
# from app.agents.nodes.intake import intake_node, intake_scoring_node
# from app.agents.nodes.statute import statute_retrieval_node
# from app.agents.nodes.case_search import case_search_node, case_scoring_node
# from app.agents.nodes.document import document_generation_node, document_scoring_node
#
#
# def route_after_intake_score(state: AgentState) -> str:
#     if state["intake_score"] >= 80:
#         return "statute_retrieval"
#     elif state["intake_retry_count"] >= 3:
#         return "human_review"
#     return "intake"
#
#
# def route_after_case_score(state: AgentState) -> str:
#     scores = state.get("case_relevance_scores", [])
#     if scores and max(scores) >= 0.75:
#         return "document_generation"
#     elif state["case_retry_count"] >= 3:
#         return "human_review"
#     return "case_search"
#
#
# def route_after_document_score(state: AgentState) -> str:
#     if state["document_score"] >= 85:
#         return "completed"
#     elif state["document_retry_count"] >= 3:
#         return "human_review"
#     return "document_generation"
#
#
# def route_human_review(state: AgentState) -> str:
#     feedback = state.get("human_feedback", "")
#     if feedback == "approve":
#         routing = {
#             AgentPhase.INTAKE: "statute_retrieval",
#             AgentPhase.CASE_SEARCH: "document_generation",
#             AgentPhase.DOCUMENT_GEN: "completed",
#         }
#         return routing.get(state["current_phase"], "completed")
#     elif feedback == "terminate":
#         return "completed"
#     return state["current_phase"].value
#
#
# def human_review_node(state: AgentState) -> AgentState:
#     return state
#
#
# def create_legal_agent_graph():
#     """构建法律智能客服 Agent DAG"""
#     workflow = StateGraph(AgentState)
#
#     # 添加节点
#     workflow.add_node("intake", intake_node)
#     workflow.add_node("intake_scoring", intake_scoring_node)
#     workflow.add_node("statute_retrieval", statute_retrieval_node)
#     workflow.add_node("case_search", case_search_node)
#     workflow.add_node("case_scoring", case_scoring_node)
#     workflow.add_node("document_generation", document_generation_node)
#     workflow.add_node("document_scoring", document_scoring_node)
#     workflow.add_node("human_review", human_review_node)
#
#     workflow.set_entry_point("intake")
#
#     workflow.add_edge("intake", "intake_scoring")
#     workflow.add_conditional_edges("intake_scoring", route_after_intake_score, {
#         "statute_retrieval": "statute_retrieval",
#         "human_review": "human_review",
#         "intake": "intake",
#     })
#
#     workflow.add_edge("statute_retrieval", "case_search")
#     workflow.add_edge("case_search", "case_scoring")
#     workflow.add_conditional_edges("case_scoring", route_after_case_score, {
#         "document_generation": "document_generation",
#         "human_review": "human_review",
#         "case_search": "case_search",
#     })
#
#     workflow.add_edge("document_generation", "document_scoring")
#     workflow.add_conditional_edges("document_scoring", route_after_document_score, {
#         "completed": END,
#         "human_review": "human_review",
#         "document_generation": "document_generation",
#     })
#
#     workflow.add_conditional_edges("human_review", route_human_review, {
#         "statute_retrieval": "statute_retrieval",
#         "document_generation": "document_generation",
#         "completed": END,
#         "intake": "intake",
#         "case_search": "case_search",
#     })
#
#     checkpointer = MemorySaver()
#     return workflow.compile(
#         checkpointer=checkpointer,
#         interrupt_before=["human_review"],
#     )