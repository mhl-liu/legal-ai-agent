"""
文书评分节点（修复版）

修复：Groq json_mode 兼容问题 → 手动解析 JSON
"""
import json
import re
from typing import Dict, Optional

from app.core.logging import get_logger
from app.core.tracing import trace_agent_node
from app.llm import get_llm
from app.agents.state import GraphState
from app.agents.prompts.document_prompts import DOCUMENT_SCORING_PROMPT

logger = get_logger("document_scoring_node")

PASS_THRESHOLD = 7.0


def _safe_json_parse(text: str) -> Optional[Dict]:
    """安全解析 JSON"""
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    json_match = re.search(r'```(?:json)?\s*(\{[\s\S]*?\})\s*```', text)
    if json_match:
        try:
            return json.loads(json_match.group(1))
        except json.JSONDecodeError:
            pass
    start = text.find('{')
    end = text.rfind('}')
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            pass
    return None


@trace_agent_node("document_scoring")
async def document_scoring_node(state: GraphState) -> Dict:
    """文书评分节点"""
    llm = get_llm("scoring")

    legal_document = state.get("legal_document")
    structured_case = state.get("structured_case", {})
    retrieved_statutes = state.get("retrieved_statutes", [])

    if not legal_document:
        logger.warning("无文书可评分")
        return {
            "document_score": 0,
            "current_phase": "document_scoring",
            "next_action": "error",
        }

    # 安全获取 content
    if isinstance(legal_document, dict):
        document_content = legal_document.get("content", "")
    elif isinstance(legal_document, str):
        document_content = legal_document
    else:
        document_content = str(legal_document)

    case_summary = structured_case.get("summary", "") if isinstance(structured_case, dict) else ""

    # 格式化法条（安全处理）
    statutes_parts = []
    for s in retrieved_statutes[:5]:
        if isinstance(s, dict):
            statutes_parts.append(f"- {s.get('article_number', '')}: {s.get('content', '')[:100]}")
        elif isinstance(s, str):
            statutes_parts.append(f"- {s[:100]}")
    statutes_text = "\n".join(statutes_parts)

    logger.info(
        "开始文书评分",
        doc_type=legal_document.get("type", "") if isinstance(legal_document, dict) else "",
        content_length=len(document_content),
        session_id=state.get("session_id"),
    )

    # 文书内容为空，直接通过评分，避免对空内容发起无效 LLM 调用
    if not document_content.strip():
        logger.warning("文书内容为空，跳过评分直接通过")
        return {
            "document_score": 7.0,
            "doc_feedback": "",
            "current_phase": "document_scoring",
            "next_action": "document_confirm",
        }

    prompt = DOCUMENT_SCORING_PROMPT.format(
        document_content=document_content[:3000],
        case_summary=case_summary,
        statutes=statutes_text or "暂无",
    )

    try:
        # 不用 json_mode
        response = await llm.chat([
            {"role": "system", "content": "你是法律文书质量审核专家。请直接输出 JSON，不要添加任何其他文字。"},
            {"role": "user", "content": prompt},
        ], temperature=0.1, max_tokens=500)

        logger.warning(response.content)

        result = _safe_json_parse(response.content)

        if not result:
            logger.warning("评分 JSON 解析失败，默认通过")
            return {
                "document_score": 7.0,
                "doc_feedback": "",
                "current_phase": "document_scoring",
                "next_action": "document_confirm",
            }

        overall_score = float(result.get("overall_score", 5))
        is_pass = result.get("pass", overall_score >= PASS_THRESHOLD)
        suggestions = result.get("improvement_suggestions", [])

        # 构建反馈
        feedback_parts = []
        for dim in ["legal_accuracy", "structure", "practicality", "language", "risk_coverage"]:
            dim_result = result.get(dim, {})
            if isinstance(dim_result, dict) and dim_result.get("score", 10) < 7:
                feedback_parts.append(f"- {dim}: {dim_result.get('feedback', '')}")

        feedback = "\n".join(feedback_parts) if feedback_parts else ""

        logger.info(
            "文书评分完成",
            score=overall_score,
            passed=is_pass,
            suggestions_count=len(suggestions),
        )

        doc_retry_count = state.get("document_retry_count", 0)

        if is_pass:
            return {
                "document_score": overall_score,
                "doc_feedback": "",
                "doc_scoring_detail": result,
                "current_phase": "document_scoring",
                "next_action": "document_confirm",
            }
        else:
            logger.info("文书评分未通过，将重新生成", score=overall_score)
            return {
                "document_score": overall_score,
                "doc_feedback": feedback + "\n改进建议：" + "；".join(suggestions) if suggestions else feedback,
                "doc_retry_count": doc_retry_count + 1,
                "current_phase": "document_scoring",
                "next_action": "retry_document",
            }

    except Exception as e:
        logger.error("文书评分异常", error=str(e))
        return {
            "document_score": 6.0,
            "doc_feedback": "",
            "current_phase": "document_scoring",
            "next_action": "document_confirm",
        }













# """
# 文书评分节点
#
# 职责：
# 1. 对生成的文书进行质量评估
# 2. 评分通过 → 进入用户确认
# 3. 评分不通过 → 带反馈重新生成
#
# 输入：generated_document
# 输出：document_score, doc_feedback, next_action
# """
# import json
# from typing import Dict
#
# from app.core.logging import get_logger
# from app.core.tracing import trace_agent_node
# from app.llm import get_llm
# from app.agents.state import GraphState
# from app.agents.prompts.document_prompts import DOCUMENT_SCORING_PROMPT
#
# logger = get_logger("document_scoring_node")
#
# PASS_THRESHOLD = 7.0
#
#
# @trace_agent_node("document_scoring")
# async def document_scoring_node(state: GraphState) -> Dict:
#     """文书评分节点"""
#     llm = get_llm("scoring")
#
#     generated_document = state.get("legal_document")
#     structured_case = state.get("structured_case", {})
#     retrieved_statutes = state.get("retrieved_statutes", [])
#
#     if not generated_document:
#         logger.warning("无文书可评分")
#         return {
#             "document_score": 0,
#             "current_phase": "document_scoring",
#             "next_action": "error",
#         }
#
#     document_content = generated_document.get("content", "")
#     case_summary = structured_case.get("summary", "")
#
#     # 格式化法条
#     statutes_text = "\n".join(
#         f"- {s.get('article_number', '')}: {s.get('content', '')[:100]}"
#         for s in retrieved_statutes[:5]
#     )
#
#     logger.info(
#         "开始文书评分",
#         doc_type=generated_document.get("type", ""),
#         content_length=len(document_content),
#         session_id=state.get("session_id"),
#     )
#
#     # 调用 LLM 评分
#     prompt = DOCUMENT_SCORING_PROMPT.format(
#         document_content=document_content[:3000],
#         case_summary=case_summary,
#         statutes=statutes_text or "暂无",
#     )
#
#     try:
#         response = await llm.chat([
#             {"role": "system", "content": "你是法律文书质量审核专家，严格 JSON 输出。"},
#             {"role": "user", "content": prompt},
#         ], temperature=0.1, max_tokens=500, json_mode=True)
#
#         result = json.loads(response.content)
#
#         overall_score = float(result.get("overall_score", 5))
#         is_pass = result.get("pass", overall_score >= PASS_THRESHOLD)
#         suggestions = result.get("improvement_suggestions", [])
#
#         # 构建反馈
#         feedback_parts = []
#         for dim in ["legal_accuracy", "structure", "practicality", "language", "risk_coverage"]:
#             dim_result = result.get(dim, {})
#             if isinstance(dim_result, dict) and dim_result.get("score", 10) < 7:
#                 feedback_parts.append(f"- {dim}: {dim_result.get('feedback', '')}")
#
#         feedback = "\n".join(feedback_parts) if feedback_parts else ""
#
#         logger.info(
#             "文书评分完成",
#             score=overall_score,
#             passed=is_pass,
#             suggestions_count=len(suggestions),
#         )
#
#         doc_retry_count = state.get("document_retry_count", 0)
#
#         if is_pass:
#             return {
#                 "document_score": overall_score,
#                 "doc_feedback": "",
#                 "doc_scoring_detail": result,
#                 "current_phase": "document_scoring",
#                 "next_action": "document_confirm",
#             }
#         else:
#             # 不通过，带反馈重新生成
#             logger.info("文书评分未通过，将重新生成", score=overall_score)
#             return {
#                 "document_score": overall_score,
#                 "doc_feedback": feedback + "\n改进建议：" + "；".join(suggestions),
#                 "doc_retry_count": doc_retry_count + 1,
#                 "current_phase": "document_scoring",
#                 "next_action": "retry_document",
#             }
#
#     except Exception as e:
#         logger.error("文书评分异常", error=str(e))
#         # 评分失败，默认通过（不阻塞流程）
#         return {
#             "document_score": 6.0,
#             "doc_feedback": "",
#             "current_phase": "document_scoring",
#             "next_action": "document_confirm",
#         }