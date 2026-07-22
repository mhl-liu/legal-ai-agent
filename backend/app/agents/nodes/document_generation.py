"""
文书生成节点（修复版）

修复：
1. Groq json_mode 兼容问题 → 改为手动解析 JSON
2. key_facts 类型安全处理
3. messages 索引安全处理
"""
import json
import re
from typing import Dict, Optional

from app.core.logging import get_logger
from app.core.tracing import trace_agent_node
from app.llm import get_llm
from app.agents.state import GraphState
from app.agents.prompts.document_prompts import (
    DOCUMENT_TYPE_PROMPT,
    LEGAL_OPINION_PROMPT,
    COMPLAINT_PROMPT,
    DEMAND_LETTER_PROMPT,
    SUMMARY_REPORT_PROMPT,
)
from app.api import websocket_notifier

logger = get_logger("document_generation_node")

DOCUMENT_PROMPTS = {
    "legal_opinion": LEGAL_OPINION_PROMPT,
    "complaint": COMPLAINT_PROMPT,
    "demand_letter": DEMAND_LETTER_PROMPT,
    "summary": SUMMARY_REPORT_PROMPT,
}

MAX_RETRY = 2


def _safe_json_parse(text: str) -> Optional[Dict]:
    """
    安全解析 JSON，兼容 Groq 输出格式

    处理：
    - 标准 JSON
    - 被 ```json ``` 包裹的 JSON
    - 带有前后缀文本的 JSON
    """
    if not text:
        return None

    # 尝试直接解析
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 尝试提取 ```json ... ``` 中的内容
    json_match = re.search(r'```(?:json)?\s*(\{[\s\S]*?\})\s*```', text)
    if json_match:
        try:
            return json.loads(json_match.group(1))
        except json.JSONDecodeError:
            pass

    # 尝试找到第一个 { 和最后一个 }
    start = text.find('{')
    end = text.rfind('}')
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            pass

    return None


def _safe_key_facts(key_facts) -> str:
    """安全处理 key_facts（可能是 List[str] 或 List[Dict] 或 str）"""
    if not key_facts:
        return "暂无"

    if isinstance(key_facts, str):
        return key_facts

    if isinstance(key_facts, list):
        parts = []
        for fact in key_facts:
            if isinstance(fact, str):
                parts.append(f"- {fact}")
            elif isinstance(fact, dict):
                # 如果是 dict，取 content 或 description 或第一个值
                content = fact.get("content") or fact.get("description") or str(fact)
                parts.append(f"- {content}")
            else:
                parts.append(f"- {str(fact)}")
        return "\n".join(parts)

    return str(key_facts)


@trace_agent_node("document_generation")
async def document_generation_node(state: GraphState) -> Dict:
    """文书生成节点"""
    llm = get_llm("document_generation")

    structured_case = state.get("structured_case", {})
    retrieved_statutes = state.get("retrieved_statutes", [])
    retrieved_cases = state.get("retrieved_cases", [])
    doc_retry_count = state.get("document_retry_count", 0)
    doc_feedback = state.get("document_feedback", "")
    messages = state.get("messages", [])

    # 软依赖兜底：若用户跳过了"案情摘要"环节（无 structured_case），
    # 则用当前输入框文本（消息历史中最新的用户输入）临时构造最小案情，
    # 保证文书节点可独立运行（质量提示已在别处告知用户）。
    if not structured_case:
        user_messages = [m for m in messages if m.get("role") == "user"]
        raw_text = state.get("raw_case_description", "") or (
            user_messages[-1]["content"] if user_messages else ""
        )
        if raw_text.strip():
            logger.info("无结构化案情，使用输入框文本兜底生成文书")
            structured_case = {
                "summary": raw_text.strip(),
                "case_type": "未分类",
                "key_facts": [],
                "parties": {},
            }
        else:
            logger.warning("无案情信息且无输入文本，无法生成文书")
            return {
                "current_phase": "document_generation",
                "next_action": "error",
                "error": "缺少案情信息",
            }

    if doc_retry_count >= MAX_RETRY:
        logger.warning("文书生成重试次数已达上限", retry=doc_retry_count)
        return {
            "current_phase": "document_generation",
            "next_action": "force_pass",
        }

    # 幂等守卫：已有文书且无修改反馈时跳过重生成
    existing_doc = state.get("legal_document")
    is_retry = bool(doc_feedback) or doc_retry_count > 0
    if existing_doc and not is_retry:
        logger.info("文书已生成过，跳过重生成", doc_type=existing_doc.get("type", ""))
        return {
            "legal_document": existing_doc,
            "document_type": existing_doc.get("type", state.get("document_type", "")),
            "current_phase": "document_generation",
            "next_action": "document_scoring",
        }

    case_summary = structured_case.get("summary", "")
    case_type = structured_case.get("case_type", "未分类")
    key_facts = structured_case.get("key_facts", [])
    parties = structured_case.get("parties", {})

    logger.info(
        "开始文书生成",
        case_type=case_type,
        retry=doc_retry_count,
        has_feedback=bool(doc_feedback),
        session_id=state.get("session_id"),
    )

    # 推送处理中通知
    session_id = state.get("session_id", "")
    await websocket_notifier.send_processing(
        session_id=session_id,
        phase="document_generation",
        message="正在生成法律文书，请稍候..."
    )

    # 质量提示（方案 a）：仅首次生成时，若用户跳过了有助于提升质量的上游环节
    # （法条 / 案例 / 案情摘要）且当前 state 中也无对应产物，则给出温和提示。
    if doc_retry_count == 0:
        try:
            from app.agents.plan import normalize_plan, compute_quality_hint

            plan = normalize_plan(state.get("session_plan"))
            hint = compute_quality_hint(plan, state)
            if hint:
                await websocket_notifier.send_message(
                    session_id=session_id,
                    content=hint,
                    phase="document_generation",
                    metadata={"type": "quality_hint"},
                )
        except Exception as e:
            # 提示属增强功能，失败不影响主流程
            logger.debug(f"质量提示计算跳过: {e}")

    # Step 1: 判断文书类型
    doc_type = state.get("document_type", "")
    if not doc_type:
        doc_type = await _determine_document_type(llm, case_summary, case_type, state)

    # Step 2: 准备上下文
    context = _prepare_context(
        case_summary=case_summary,
        key_facts=key_facts,
        parties=parties,
        statutes=retrieved_statutes,
        cases=retrieved_cases,
    )

    # Step 3: 生成文书
    document = await _generate_document(llm, doc_type, context, doc_feedback)

    if not document:
        return {
            "current_phase": "document_generation",
            "next_action": "error",
            "error": "文书生成失败",
        }

    logger.info(
        "文书生成完成",
        doc_type=doc_type,
        title=document.get("title", "")[:30],
        content_length=len(document.get("content", "")),
    )

    # 推送消息通知（文书已生成）
    await websocket_notifier.send_message(
        session_id=session_id,
        content=f"✅ 法律文书已生成：{document.get('title', '未命名文书')}",
        phase="document_generation",
        metadata={
            "doc_type": doc_type,
            "content_length": len(document.get("content", ""))
        }
    )

    # 推送阶段切换通知（进入文书评分）
    await websocket_notifier.send_phase_change(
        session_id=session_id,
        from_phase="document_generation",
        to_phase="document_scoring",
        data={"message": "文书生成完成，正在质量评估"}
    )

    return {
        "legal_document": document,
        "document_type": doc_type,
        "doc_retry_count": doc_retry_count,
        "current_phase": "document_generation",
        "next_action": "document_scoring",
        "_doc_just_generated": True,
        "token_usage": state.get("token_usage", {}),
    }


async def _determine_document_type(llm, case_summary: str, case_type: str, state: dict) -> str:
    """判断应生成的文书类型"""
    messages = state.get("messages", [])
    user_messages = [m for m in messages if m.get("role") == "user"]
    user_request = user_messages[-1]["content"] if user_messages else ""

    prompt = DOCUMENT_TYPE_PROMPT.format(
        case_summary=case_summary,
        case_type=case_type,
        user_request=user_request,
    )

    try:
        # 不用 json_mode，手动解析
        response = await llm.chat([
            {"role": "system", "content": "你是法律文书专家。请直接输出 JSON，不要添加任何其他文字。"},
            {"role": "user", "content": prompt},
        ], temperature=0.3, max_tokens=200)

        result = _safe_json_parse(response.content)
        if result:
            doc_type = result.get("document_type", "legal_opinion")
            if doc_type not in DOCUMENT_PROMPTS:
                doc_type = "legal_opinion"
            logger.info("文书类型判断", type=doc_type, reason=result.get("reason", ""))
            return doc_type

    except Exception as e:
        logger.warning("文书类型判断失败，默认法律意见书", error=str(e))

    # 固定生成法律意见书，不判断其他文书类型
    return "legal_opinion"


def _prepare_context(
    case_summary: str,
    key_facts,
    parties,
    statutes: list,
    cases: list,
) -> Dict:
    """准备文书生成上下文"""
    # 格式化法条（安全处理）
    statutes_text = ""
    if statutes:
        parts = []
        for s in statutes[:10]:
            if isinstance(s, dict):
                article = s.get("article_number", "")
                content = s.get("content", "")[:200]
                parts.append(f"【{article}】{content}")
            elif isinstance(s, str):
                parts.append(s)
        statutes_text = "\n".join(parts)

    # 格式化案例（安全处理）
    cases_text = ""
    if cases:
        for i, c in enumerate(cases[:3], 1):
            if isinstance(c, dict):
                cases_text += f"\n案例{i}：{c.get('title', '')}\n"
                cases_text += f"  裁判要点：{c.get('ruling_points', '')[:200]}\n"
                if c.get("relevance_reason"):
                    cases_text += f"  参考价值：{c['relevance_reason']}\n"
            elif isinstance(c, str):
                cases_text += f"\n案例{i}：{c[:200]}\n"

    # 格式化当事人（安全处理）
    if isinstance(parties, dict):
        parties_text = "\n".join(f"- {role}: {name}" for role, name in parties.items())
    elif isinstance(parties, str):
        parties_text = parties
    else:
        parties_text = "未明确"

    # 格式化关键事实（安全处理）
    facts_text = _safe_key_facts(key_facts) or case_summary

    return {
        "case_summary": case_summary,
        "key_facts": facts_text,
        "parties": parties_text,
        "statutes": statutes_text or "暂无相关法条",
        "cases": cases_text or "暂无参考案例",
    }


async def _generate_document(llm, doc_type: str, context: Dict, feedback: str = "") -> Optional[Dict]:
    """生成文书"""
    prompt_template = DOCUMENT_PROMPTS.get(doc_type, LEGAL_OPINION_PROMPT)
    prompt = prompt_template.format(**context)

    if feedback:
        prompt += f"\n\n## ⚠️ 上一版反馈（请针对性改进）：\n{feedback}"

    try:
        # 第一轮：完整 prompt
        response = await llm.chat([
            {"role": "system", "content": "你是资深法律文书撰写专家。请直接输出 JSON 格式，不要添加 ```json 标记或其他文字。"},
            {"role": "user", "content": prompt},
        ], temperature=0.5, max_tokens=3000)

        document = _safe_json_parse(response.content)

        # 若 content 为空（推理模型 token 耗尽等情况），降级重试：截断上下文后重试
        if not document or not document.get("content"):
            if not response.content.strip():
                logger.warning(
                    "文书生成返回空内容，降级截断上下文重试",
                    doc_type=doc_type,
                    session_id=context.get("session_id", ""),
                )
                # 截断 statutes / cases 后重试
                slim_context = {
                    **context,
                    "statutes": (context.get("statutes") or "暂无相关法条")[:500],
                    "cases": (context.get("cases") or "暂无参考案例")[:500],
                }
                slim_prompt = prompt_template.format(**slim_context)
                if feedback:
                    slim_prompt += f"\n\n## ⚠️ 上一版反馈（请针对性改进）：\n{feedback}"

                response = await llm.chat([
                    {"role": "system", "content": "你是资深法律文书撰写专家。请直接输出 JSON 格式，不要添加 ```json 标记或其他文字。"},
                    {"role": "user", "content": slim_prompt},
                ], temperature=0.5, max_tokens=3000)

                document = _safe_json_parse(response.content)

        # 仍然失败：用原始文本兜底，保证 content 非空
        if not document:
            logger.warning("文书 JSON 解析失败，使用原始文本")
            document = {
                "title": f"法律文书 - {doc_type}",
                "content": response.content or "（文书生成失败，请稍后重试或联系人工咨询。）",
                "type": doc_type,
            }
        else:
            if "content" not in document:
                document["content"] = response.content or "（文书生成失败，请稍后重试或联系人工咨询。）"
            if "title" not in document:
                document["title"] = f"法律文书 - {doc_type}"
            document["type"] = doc_type

        return document

    except Exception as e:
        logger.error("文书生成异常", error=str(e))
        return {
            "title": f"法律文书 - {doc_type}",
            "content": "（文书生成异常，请稍后重试或联系人工咨询。）",
            "type": doc_type,
        }
















# """
# 文书生成节点
#
# 职责：
# 1. 判断应生成的文书类型
# 2. 整合案情 + 法条 + 案例，生成法律文书
# 3. 支持重试（评分不通过时重新生成）
#
# 输入：structured_case, retrieved_statutes, retrieved_cases
# 输出：generated_document, next_action → document_scoring
# """
# import json
# from typing import Dict
# #
# from app.core.logging import get_logger
# from app.core.tracing import trace_agent_node
# from app.llm import get_llm
# from app.agents.state import GraphState
# from app.agents.prompts.document_prompts import (
#     DOCUMENT_TYPE_PROMPT,
#     LEGAL_OPINION_PROMPT,
#     COMPLAINT_PROMPT,
#     DEMAND_LETTER_PROMPT,
#     SUMMARY_REPORT_PROMPT,
# )
#
# logger = get_logger("document_generation_node")
#
# # 文书类型 → Prompt 映射
# DOCUMENT_PROMPTS = {
#     "legal_opinion": LEGAL_OPINION_PROMPT,
#     "complaint": COMPLAINT_PROMPT,
#     "demand_letter": DEMAND_LETTER_PROMPT,
#     "summary": SUMMARY_REPORT_PROMPT,
# }
#
# MAX_RETRY = 2
#
#
# @trace_agent_node("document_generation")
# async def document_generation_node(state: GraphState) -> Dict:
#     """文书生成节点"""
#     llm = get_llm("document_generation")
#
#     structured_case = state.get("structured_case", {})
#     retrieved_statutes = state.get("retrieved_statutes", [])
#     retrieved_cases = state.get("retrieved_cases", [])
#     doc_retry_count = state.get("document_retry_count", 0)
#     doc_feedback = state.get("document_feedback", "")
#
#     # 检查前置条件
#     if not structured_case:
#         logger.warning("无案情信息，无法生成文书")
#         return {
#             "current_phase": "document_generation",
#             "next_action": "error",
#             "error": "缺少案情信息",
#         }
#
#     # 检查重试次数
#     if doc_retry_count >= MAX_RETRY:
#         logger.warning("文书生成重试次数已达上限", retry=doc_retry_count)
#         # 强制通过，附带提示
#         return {
#             "current_phase": "document_generation",
#             "next_action": "force_pass",
#         }
#
#     case_summary = structured_case.get("summary", "")
#     case_type = structured_case.get("case_type", "未分类")
#     key_facts = structured_case.get("key_facts", [])
#     parties = structured_case.get("parties", {})
#
#     logger.info(
#         "开始文书生成",
#         case_type=case_type,
#         retry=doc_retry_count,
#         has_feedback=bool(doc_feedback),
#         session_id=state.get("session_id"),
#     )
#
#     # Step 1: 判断文书类型（首次生成时判断）
#     doc_type = state.get("document_type", "")
#     if not doc_type:
#         doc_type = await _determine_document_type(llm, case_summary, case_type, state)
#
#     # Step 2: 准备上下文
#     context = _prepare_context(
#         case_summary=case_summary,
#         key_facts=key_facts,
#         parties=parties,
#         statutes=retrieved_statutes,
#         cases=retrieved_cases,
#     )
#
#     # Step 3: 生成文书
#     document = await _generate_document(llm, doc_type, context, doc_feedback)
#
#     if not document:
#         return {
#             "current_phase": "document_generation",
#             "next_action": "error",
#             "error": "文书生成失败",
#         }
#
#     logger.info(
#         "文书生成完成",
#         doc_type=doc_type,
#         title=document.get("title", "")[:30],
#         content_length=len(document.get("content", "")),
#     )
#
#     token_usage = state.get("token_usage", {})
#
#     return {
#         "generated_document": document,
#         "document_type": doc_type,
#         "doc_retry_count": doc_retry_count,
#         "current_phase": "document_generation",
#         "next_action": "document_scoring",
#         "token_usage": token_usage,
#     }
#
#
# async def _determine_document_type(llm, case_summary: str, case_type: str, state: dict) -> str:
#     """判断应生成的文书类型"""
#     # 从用户消息中提取诉求
#     messages = state.get("messages", [])
#     user_messages = [m for m in messages if m["role"] == "user"]
#     user_request = user_messages[-1]["content"] if user_messages else ""
#
#     prompt = DOCUMENT_TYPE_PROMPT.format(
#         case_summary=case_summary,
#         case_type=case_type,
#         user_request=user_request,
#     )
#
#     try:
#         response = await llm.chat([
#             {"role": "system", "content": "你是法律文书专家，严格 JSON 输出。"},
#             {"role": "user", "content": prompt},
#         ], temperature=0.3, max_tokens=200, json_mode=True)
#
#         result = json.loads(response.content)
#         doc_type = result.get("document_type", "legal_opinion")
#
#         # 确保是支持的类型
#         if doc_type not in DOCUMENT_PROMPTS:
#             doc_type = "legal_opinion"
#
#         logger.info("文书类型判断", type=doc_type, reason=result.get("reason", ""))
#         return doc_type
#
#     except Exception as e:
#         logger.warning("文书类型判断失败，默认法律意见书", error=str(e))
#         return "legal_opinion"
#
#
# def _prepare_context(
#     case_summary: str,
#     key_facts: list,
#     parties: dict,
#     statutes: list,
#     cases: list,
# ) -> Dict:
#     """准备文书生成上下文"""
#     # 格式化法条
#     statutes_text = ""
#     if statutes:
#         statutes_text = "\n".join(
#             f"【{s.get('article_number', '')}】{s.get('content', '')[:200]}"
#             for s in statutes[:10]
#         )
#
#     # 格式化案例
#     cases_text = ""
#     if cases:
#         for i, c in enumerate(cases[:3], 1):
#             cases_text += f"\n案例{i}：{c.get('title', '')}\n"
#             cases_text += f"  裁判要点：{c.get('ruling_points', '')[:200]}\n"
#             if c.get("relevance_reason"):
#                 cases_text += f"  参考价值：{c['relevance_reason']}\n"
#
#     # 格式化当事人
#     parties_text = "\n".join(f"- {role}: {name}" for role, name in parties.items()) if parties else "未明确"
#
#     # 格式化关键事实
#     facts_text = "\n".join(f"- {fact}" for fact in key_facts) if key_facts else case_summary
#
#     return {
#         "case_summary": case_summary,
#         "key_facts": facts_text,
#         "parties": parties_text,
#         "statutes": statutes_text or "暂无相关法条",
#         "cases": cases_text or "暂无参考案例",
#     }
#
#
# async def _generate_document(llm, doc_type: str, context: Dict, feedback: str = "") -> Dict:
#     """生成文书"""
#     prompt_template = DOCUMENT_PROMPTS.get(doc_type, LEGAL_OPINION_PROMPT)
#     prompt = prompt_template.format(**context)
#
#     # 如果有反馈，加入 prompt
#     if feedback:
#         prompt += f"\n\n## ⚠️ 上一版反馈（请针对性改进）：\n{feedback}"
#
#     try:
#         response = await llm.chat([
#             {"role": "system", "content": "你是资深法律文书撰写专家，请严格以 JSON 格式输出。"},
#             {"role": "user", "content": prompt},
#         ], temperature=0.5, max_tokens=3000, json_mode=True)
#
#         document = json.loads(response.content)
#
#         # 确保必要字段
#         if "content" not in document:
#             document["content"] = response.content
#         if "title" not in document:
#             document["title"] = f"法律文书 - {doc_type}"
#
#         document["type"] = doc_type
#         return document
#
#     except json.JSONDecodeError:
#         # JSON 解析失败，尝试提取内容
#         logger.warning("文书 JSON 解析失败，使用原始文本")
#         return {
#             "title": f"法律文书 - {doc_type}",
#             "content": response.content if 'response' in dir() else "生成失败",
#             "type": doc_type,
#         }
#     except Exception as e:
#         logger.error("文书生成异常", error=str(e))
#         return None