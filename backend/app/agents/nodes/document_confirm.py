"""
文书确认节点（修复版）

修复：
1. legal_document 为 None 时的类型安全
2. doc_score 类型安全
"""
from typing import Dict

from app.core.logging import get_logger
from app.core.tracing import trace_agent_node
from app.agents.state import GraphState

logger = get_logger("document_confirm_node")


@trace_agent_node("document_confirm")
async def document_confirm_node(state: GraphState) -> Dict:
    """文书确认节点"""
    messages = state.get("messages", [])
    legal_document = state.get("legal_document") or {}
    doc_score = state.get("document_score", 0)

    # 确保类型安全
    if not isinstance(legal_document, dict):
        legal_document = {"content": str(legal_document), "type": "unknown"}
    if not isinstance(doc_score, (int, float)):
        doc_score = 0.0

    # 已确认过的 idempotency 守卫：graph 从 END 重启后直接进入 complete，
    # 避免重复展示文书、重复等待用户输入导致死循环。
    if state.get("document_confirmed"):
        return {
            "document_confirmed": True,
            "current_phase": "document_confirm",
            "next_action": "proceed_to_complete",
        }

    # 获取用户最新消息
    user_messages = [m for m in messages if m.get("role") == "user"]

    # 首次进入：展示文书给用户
    if state.get("_doc_just_generated", False):
        confirm_msg = _format_document_for_confirm(legal_document, float(doc_score))
        return {
            "messages": messages + [{"role": "assistant", "content": confirm_msg, "timestamp": None}],
            "current_phase": "document_confirm",
            "next_action": "wait_user_input",
            "_doc_just_generated": False,
        }

    if not user_messages:
        confirm_msg = _format_document_for_confirm(legal_document, float(doc_score))
        return {
            "messages": messages + [{"role": "assistant", "content": confirm_msg, "timestamp": None}],
            "current_phase": "document_confirm",
            "next_action": "wait_user_input",
            "_doc_just_generated": False,
        }

    last_msg = user_messages[-1].get("content", "").strip()

    # 判断用户意图
    if _is_confirm(last_msg):
        doc_type = legal_document.get("type", "unknown")
        logger.info(
            "用户确认文书",
            doc_type=str(doc_type),
            session_id=str(state.get("session_id", "")),
        )
        return {
            "document_confirmed": True,
            "current_phase": "document_confirm",
            "next_action": "proceed_to_complete",
        }

    elif _is_request_modification(last_msg):
        modification = _extract_modification(last_msg)
        logger.info(
            "用户要求修改文书",
            modification=str(modification)[:50],
            session_id=str(state.get("session_id", "")),
        )
        return {
            "document_confirmed": False,
            "doc_feedback": "用户修改意见：" + str(modification),
            "doc_retry_count": state.get("document_retry_count", 0) + 1,
            "current_phase": "document_confirm",
            "next_action": "retry_document",
        }

    elif _is_change_type(last_msg):
        new_type = _extract_document_type(last_msg)
        logger.info("用户要求更换文书类型", new_type=str(new_type))
        return {
            "document_confirmed": False,
            "document_type": new_type,
            "doc_retry_count": 0,
            "doc_feedback": "",
            "legal_document": None,
            "current_phase": "document_confirm",
            "next_action": "retry_document",
        }

    else:
        clarify_msg = (
            "请问您对这份文书的意见是？\n"
            "- 回复\"确认\"或\"可以\"→ 完成本次咨询\n"
            "- 回复具体修改意见 → 我会根据您的意见修改\n"
            "- 回复\"换成起诉状/律师函/意见书\"→ 更换文书类型"
        )
        return {
            "messages": messages + [{"role": "assistant", "content": clarify_msg, "timestamp": None}],
            "current_phase": "document_confirm",
            "next_action": "wait_user_input",
        }


def _format_document_for_confirm(document: Dict, score: float) -> str:
    """格式化文书展示给用户"""
    if not document or not document.get("content"):
        return "⚠️ 文书生成失败，请重试。"

    doc_type_names = {
        "legal_opinion": "法律意见书",
        "complaint": "民事起诉状",
        "defense": "答辩状",
        "demand_letter": "律师函",
        "mediation": "调解申请书",
        "summary": "案情分析报告",
    }

    doc_type = str(document.get("type", "legal_opinion"))
    type_name = doc_type_names.get(doc_type, "法律文书")

    msg = f"📄 **{type_name}已生成**\n\n"
    msg += f"**质量评分：** {score:.1f}/10\n\n"
    msg += "---\n\n"

    if document.get("title"):
        msg += f"## {document['title']}\n\n"

    content = str(document.get("content", ""))
    msg += content
    msg += "\n\n---\n\n"

    if document.get("key_conclusions"):
        msg += "**核心结论：**\n"
        for c in document["key_conclusions"]:
            msg += f"- {c}\n"
        msg += "\n"

    if document.get("risk_warnings"):
        msg += "**⚠️ 风险提示：**\n"
        for r in document["risk_warnings"]:
            msg += f"- {r}\n"
        msg += "\n"

    if document.get("suggested_actions"):
        msg += "**建议行动：**\n"
        for a in document["suggested_actions"]:
            msg += f"- {a}\n"
        msg += "\n"

    if document.get("claims"):
        msg += "**诉讼请求：**\n"
        for i, c in enumerate(document["claims"], 1):
            msg += f"{i}. {c}\n"
        msg += "\n"

    msg += "---\n"
    msg += "请确认以上文书内容：\n"
    msg += "- 回复\"确认\"→ 完成本次咨询\n"
    msg += "- 回复修改意见 → 我会根据您的意见修改\n"
    msg += "- 回复\"换成XX\"→ 更换文书类型（如：换成起诉状）"

    return msg


def _is_confirm(msg: str) -> bool:
    confirm_keywords = ["确认", "可以", "没问题", "ok", "OK", "好的", "通过", "满意", "不用改"]
    return any(k in msg for k in confirm_keywords)


def _is_request_modification(msg: str) -> bool:
    modify_keywords = ["修改", "改一下", "调整", "补充", "加上", "删掉", "去掉", "换个说法", "不够"]
    return any(k in msg for k in modify_keywords)


def _is_change_type(msg: str) -> bool:
    type_keywords = ["换成", "改成", "生成一份", "要起诉状", "要律师函", "要意见书"]
    return any(k in msg for k in type_keywords)


def _extract_modification(msg: str) -> str:
    prefixes = ["请", "帮我", "麻烦", "能不能"]
    result = msg
    for p in prefixes:
        if result.startswith(p):
            result = result[len(p):]
    return result.strip()


def _extract_document_type(msg: str) -> str:
    type_mapping = {
        "起诉状": "complaint",
        "答辩状": "defense",
        "律师函": "demand_letter",
        "催告函": "demand_letter",
        "意见书": "legal_opinion",
        "法律意见": "legal_opinion",
        "分析报告": "summary",
        "调解": "mediation",
    }
    for keyword, doc_type in type_mapping.items():
        if keyword in msg:
            return doc_type
    return "legal_opinion"












# """
# 文书确认节点（Human-in-the-Loop）
#
# 职责：
# - 将生成的文书展示给用户
# - 接收用户确认/修改意见
# - 确认后进入完成阶段
# - 用户要求修改则带反馈重新生成
#
# 输入：legal_document, doc_score, user message
# 输出：document_confirmed, next phase
# """
# from typing import Dict
#
# from app.core.logging import get_logger
# from app.core.tracing import trace_agent_node
# from app.agents.state import GraphState
#
# logger = get_logger("document_confirm_node")
#
#
# @trace_agent_node("document_confirm")
# async def document_confirm_node(state: GraphState) -> Dict:
#     """文书确认节点"""
#     messages = state.get("messages", [])
#     legal_document = state.get("legal_document", {})
#     doc_score = state.get("document_score", 0)
#
#     # 获取用户最新消息
#     user_messages = [m for m in messages if m["role"] == "user"]
#
#     # 首次进入：展示文书给用户
#     if not user_messages or state.get("legal_document"):
#         confirm_msg = _format_document_for_confirm(legal_document, doc_score)
#         return {
#             "messages": messages + [{"role": "assistant", "content": confirm_msg, "timestamp": None}],
#             "current_phase": "document_confirm",
#             "next_action": "wait_user_input",
#             "legal_document": False,
#         }
#
#     last_msg = user_messages[-1]["content"].strip()
#
#     # 判断用户意图
#     if _is_confirm(last_msg):
#         logger.info(
#             "用户确认文书",
#             doc_type=legal_document.get("type", ""),
#             session_id=state.get("session_id"),
#         )
#         return {
#             "document_confirmed": True,
#             "current_phase": "document_confirm",
#             "next_action": "proceed_to_complete",
#         }
#
#     elif _is_request_modification(last_msg):
#         # 用户要求修改
#         modification = _extract_modification(last_msg)
#         logger.info(
#             "用户要求修改文书",
#             modification=modification[:50],
#             session_id=state.get("session_id"),
#         )
#
#         return {
#             "document_confirmed": False,
#             "doc_feedback": f"用户修改意见：{modification}",
#             "doc_retry_count": state.get("document_retry_count", 0) + 1,
#             "current_phase": "document_confirm",
#             "next_action": "retry_document",
#         }
#
#     elif _is_change_type(last_msg):
#         # 用户要求换文书类型
#         new_type = _extract_document_type(last_msg)
#         logger.info("用户要求更换文书类型", new_type=new_type)
#
#         return {
#             "document_confirmed": False,
#             "document_type": new_type,
#             "doc_retry_count": 0,
#             "doc_feedback": "",
#             "legal_document": None,
#             "current_phase": "document_confirm",
#             "next_action": "retry_document",
#         }
#
#     else:
#         # 不确定用户意图，追问
#         clarify_msg = (
#             "请问您对这份文书的意见是？\n"
#             "- 回复\"确认\"或\"可以\"→ 完成本次咨询\n"
#             "- 回复具体修改意见 → 我会根据您的意见修改\n"
#             "- 回复\"换成起诉状/律师函/意见书\"→ 更换文书类型"
#         )
#         return {
#             "messages": messages + [{"role": "assistant", "content": clarify_msg, "timestamp": None}],
#             "current_phase": "document_confirm",
#             "next_action": "wait_user_input",
#         }
#
#
# def _format_document_for_confirm(document: Dict, score: float) -> str:
#     """格式化文书展示给用户"""
#     if not document:
#         return "⚠️ 文书生成失败，请重试。"
#
#     doc_type_names = {
#         "legal_opinion": "法律意见书",
#         "complaint": "民事起诉状",
#         "defense": "答辩状",
#         "demand_letter": "律师函",
#         "mediation": "调解申请书",
#         "summary": "案情分析报告",
#     }
#
#     doc_type = document.get("type", "legal_opinion")
#     type_name = doc_type_names.get(doc_type, "法律文书")
#
#     msg = f"📄 **{type_name}已生成**\n\n"
#     msg += f"**质量评分：** {score:.1f}/10\n\n"
#     msg += "---\n\n"
#
#     # 标题
#     if document.get("title"):
#         msg += f"## {document['title']}\n\n"
#
#     # 正文
#     content = document.get("content", "")
#     msg += content
#     msg += "\n\n---\n\n"
#
#     # 附加信息
#     if document.get("key_conclusions"):
#         msg += "**核心结论：**\n"
#         for c in document["key_conclusions"]:
#             msg += f"- {c}\n"
#         msg += "\n"
#
#     if document.get("risk_warnings"):
#         msg += "**⚠️ 风险提示：**\n"
#         for r in document["risk_warnings"]:
#             msg += f"- {r}\n"
#         msg += "\n"
#
#     if document.get("suggested_actions"):
#         msg += "**建议行动：**\n"
#         for a in document["suggested_actions"]:
#             msg += f"- {a}\n"
#         msg += "\n"
#
#     if document.get("claims"):
#         msg += "**诉讼请求：**\n"
#         for i, c in enumerate(document["claims"], 1):
#             msg += f"{i}. {c}\n"
#         msg += "\n"
#
#     # 确认提示
#     msg += "---\n"
#     msg += "请确认以上文书内容：\n"
#     msg += "- 回复\"确认\"→ 完成本次咨询\n"
#     msg += "- 回复修改意见 → 我会根据您的意见修改\n"
#     msg += "- 回复\"换成XX\"→ 更换文书类型（如：换成起诉状）"
#
#     return msg
#
#
# def _is_confirm(msg: str) -> bool:
#     """判断是否为确认"""
#     confirm_keywords = ["确认", "可以", "没问题", "ok", "OK", "好的", "通过", "满意", "不用改"]
#     return any(k in msg for k in confirm_keywords)
#
#
# def _is_request_modification(msg: str) -> bool:
#     """判断是否要求修改"""
#     modify_keywords = ["修改", "改一下", "调整", "补充", "加上", "删掉", "去掉", "换个说法", "不够"]
#     return any(k in msg for k in modify_keywords)
#
#
# def _is_change_type(msg: str) -> bool:
#     """判断是否要求换文书类型"""
#     type_keywords = ["换成", "改成", "生成一份", "要起诉状", "要律师函", "要意见书"]
#     return any(k in msg for k in type_keywords)
#
#
# def _extract_modification(msg: str) -> str:
#     """提取修改意见"""
#     # 去掉常见前缀
#     prefixes = ["请", "帮我", "麻烦", "能不能"]
#     result = msg
#     for p in prefixes:
#         if result.startswith(p):
#             result = result[len(p):]
#     return result.strip()
#
#
# def _extract_document_type(msg: str) -> str:
#     """从用户消息中提取文书类型"""
#     type_mapping = {
#         "起诉状": "complaint",
#         "答辩状": "defense",
#         "律师函": "demand_letter",
#         "催告函": "demand_letter",
#         "意见书": "legal_opinion",
#         "法律意见": "legal_opinion",
#         "分析报告": "summary",
#         "调解": "mediation",
#     }
#     for keyword, doc_type in type_mapping.items():
#         if keyword in msg:
#             return doc_type
#     return "legal_opinion"
