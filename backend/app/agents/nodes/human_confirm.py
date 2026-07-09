from typing import Dict

from app.core.logging import get_logger
from app.core.tracing import trace_agent_node
from app.agents.state import GraphState, AgentPhase
from app.api import websocket_notifier

logger = get_logger("human_confirm_node")

CONFIRM_KEYWORDS = ["确认", "没问题", "正确", "可以", "对的", "是的", "ok", "OK", "好的", "确定"]
MODIFY_KEYWORDS = ["修改", "不对", "错了", "不是", "改一下", "补充", "有误"]


@trace_agent_node("human_confirm")
async def human_confirm_node(state: GraphState) -> Dict:
    """
    人工确认节点

    读取用户最新消息，判断是确认还是修改。
    """
    messages = state.get("messages", [])

    # 幂等放行：本图无 interrupt，resume 会从 intake 顶部重跑整条链。
    # 若案情已确认，说明只是"路过"，直接依计划继续，不再解析陈旧消息、不再重推摘要。
    if state.get("case_confirmed"):
        return {
            "current_phase": AgentPhase.STATUTE_RETRIEVAL.value,
            "next_action": "statute_retrieval",
        }

    user_messages = [m for m in messages if m["role"] == "user"]
    if not user_messages:
        logger.warning("无用户消息，等待输入")
        
        # 推送等待确认通知
        session_id = state.get("session_id", "")
        structured_case = state.get("structured_case", {})
        await websocket_notifier.send_awaiting_confirm(
            session_id=session_id,
            phase="human_confirm",
            data={
                "structured_case": structured_case,
                "intake_score": state.get("intake_score", 0),
                "actions": ["confirm", "modify"],
                "message": "请确认案情摘要是否准确"
            }
        )
        
        return {"next_action": "wait_user_input"}

    latest_user_msg = user_messages[-1]["content"].strip()

    is_confirmed = _is_confirmation(latest_user_msg)
    is_modified = _is_modification(latest_user_msg)

    if is_confirmed:
        logger.info("用户确认案情", session_id=state.get("session_id"))

        confirm_response = "✅ 案情已确认！现在为您检索相关法律条文，请稍候..."

        # 推送阶段切换通知（确认后进入法条检索）
        session_id = state.get("session_id", "")
        await websocket_notifier.send_phase_change(
            session_id=session_id,
            from_phase="human_confirm",
            to_phase="statute_retrieval",
            data={"message": "案情已确认，开始检索法条"}
        )

        return {
            "messages": messages + [{"role": "assistant", "content": confirm_response, "timestamp": None}],
            "case_confirmed": True,
            "current_phase": AgentPhase.STATUTE_RETRIEVAL.value,
            "next_action": "statute_retrieval",
        }

    elif is_modified:
        logger.info("用户要求修改", content=latest_user_msg[:50])

        modify_response = "好的，请告诉我需要修改或补充的内容，我会更新案情摘要。"

        return {
            "messages": messages + [{"role": "assistant", "content": modify_response, "timestamp": None}],
            "case_confirmed": False,
            "user_modifications": latest_user_msg,
            "intake_score": 0.0,  # 重置评分
            "current_phase": AgentPhase.INTAKE.value,
            "next_action": "wait_user_input",
        }

    else:
        # 无法判断，当作补充信息
        logger.info("用户补充信息", content=latest_user_msg[:50])

        return {
            "case_confirmed": False,
            "user_modifications": latest_user_msg,
            "intake_score": 0.0,
            "current_phase": AgentPhase.INTAKE.value,
            "next_action": "intake",
        }


def _is_confirmation(text: str) -> bool:
    """判断是否为确认"""
    text_lower = text.lower().strip()
    if len(text_lower) <= 20:
        return any(kw in text_lower for kw in CONFIRM_KEYWORDS)
    return False


def _is_modification(text: str) -> bool:
    """判断是否为修改请求"""
    text_lower = text.lower().strip()
    return any(kw in text_lower for kw in MODIFY_KEYWORDS)

























# """
# Human-in-the-Loop 案情确认节点
#
# 工作流程：
# 1. intake 节点完成案情结构化后，进入此节点
# 2. 将结构化案情返回给用户，等待确认
# 3. 用户可以：
#    - 直接确认 → 进入法条搜索
#    - 修改后确认 → 更新案情，进入法条搜索
#    - 补充信息 → 回到 intake 重新处理
# """
# from typing import Literal
# from app.agents.state import AgentState
#
#
# # LangGraph interrupt 机制实现 human-in-the-loop
# def human_confirm_node(state: AgentState) -> AgentState:
#     """
#     此节点使用 LangGraph 的 interrupt() 机制暂停执行，
#     等待用户通过 API 提交确认/修改。
#
#     前端交互流程：
#     1. 后端返回 status="awaiting_confirmation" + 结构化案情
#     2. 前端展示案情摘要，提供"确认"/"修改"按钮
#     3. 用户操作后，前端调用 /api/confirm 端点
#     4. 后端恢复图执行
#     """
#     from langgraph.types import interrupt
#
#     # 准备展示给用户的案情摘要
#     case_summary = {
#         "case_type": state.get("case_type", ""),
#         "parties": state.get("parties", []),
#         "key_facts": state.get("key_facts", []),
#         "legal_issues": state.get("legal_issues", []),
#         "timeline": state.get("timeline", []),
#         "claims": state.get("claims", []),
#         "original_input": state.get("user_input", ""),
#     }
#
#     # 使用 LangGraph interrupt 暂停执行，等待用户输入
#     user_response = interrupt({
#         "type": "case_confirmation",
#         "message": "请确认以下案情摘要是否准确，您可以修改后确认或直接确认：",
#         "case_summary": case_summary,
#         "options": ["confirm", "modify", "supplement"]
#     })
#
#     # 处理用户响应
#     action = user_response.get("action", "confirm")
#
#     if action == "confirm":
#         # 用户直接确认，标记为已确认
#         return {
#             **state,
#             "case_confirmed": True,
#             "confirmation_status": "confirmed"
#         }
#
#     elif action == "modify":
#         # 用户修改了案情
#         modifications = user_response.get("modifications", {})
#         updated_state = {**state}
#
#         # 应用用户修改
#         if "case_type" in modifications:
#             updated_state["case_type"] = modifications["case_type"]
#         if "parties" in modifications:
#             updated_state["parties"] = modifications["parties"]
#         if "key_facts" in modifications:
#             updated_state["key_facts"] = modifications["key_facts"]
#         if "legal_issues" in modifications:
#             updated_state["legal_issues"] = modifications["legal_issues"]
#         if "claims" in modifications:
#             updated_state["claims"] = modifications["claims"]
#
#         updated_state["case_confirmed"] = True
#         updated_state["confirmation_status"] = "modified_and_confirmed"
#         return updated_state
#
#     elif action == "supplement":
#         # 用户要补充信息，回到 intake
#         supplementary_info = user_response.get("supplementary_text", "")
#         return {
#             **state,
#             "case_confirmed": False,
#             "confirmation_status": "needs_supplement",
#             "supplementary_input": supplementary_info,
#         }
#
#     return state
#
#
# def should_proceed_after_confirm(state: AgentState) -> Literal["retrieval", "intake"]:
#     """条件路由：确认后进入检索，未确认回到 intake"""
#     if state.get("case_confirmed", False):
#         return "retrieval"
#     else:
#         return "intake"
#
