
"""
案情采集节点（字段已对齐 state.py）

变更：
- intake_round → intake_retry_count
- intake_result → structured_case
- intake_confirmed → case_confirmed
- intake_score_reason → intake_feedback
"""
import json
from typing import Dict

from app.core.logging import get_logger
from app.core.tracing import trace_agent_node
from app.llm import get_llm
from app.agents.state import GraphState
from app.agents.prompts.intake_prompts import (
    INTAKE_SYSTEM_PROMPT,
    INTAKE_FOLLOWUP_PROMPT,
    INTAKE_SUMMARY_PROMPT,
)
from app.api import websocket_notifier

logger = get_logger("intake_node")

SCORE_THRESHOLD = 70
MAX_INTAKE_ROUNDS = 5

# 中文/英文句子结束标点
_SENTENCE_END_RE = __import__("re").compile(r"[。！？…\.\!\?]+[\”\"'\)\]\s]*$")


def _ensure_complete_sentence(text: str) -> str:
    """确保 LLM 输出以完整句子结尾，避免 max_tokens 截断导致的半句话。

    若末尾无结束标点，则回退到最后一个结束标点处截断。
    """
    text = text.rstrip()
    if not text:
        return text
    if _SENTENCE_END_RE.search(text):
        return text
    # 未以句末标点结尾 → 回退到最后一个句末标点
    for i in range(len(text) - 1, -1, -1):
        if text[i] in "。！？….!?":
            return text[: i + 1]
    return text


@trace_agent_node("intake")
async def intake_node(state: GraphState) -> Dict:
    """
    案情采集节点
    """
    llm = get_llm("intake")
    messages = state.get("messages", [])
    retry_count = state.get("intake_retry_count", 0)
    intake_score = state.get("intake_score", 0)
    session_id = state.get("session_id", "")
    user_id = state.get("user_id", "")

    logger.info(
        "案情采集",
        round=retry_count,
        score=intake_score,
        msg_count=len(messages),
        session_id=state.get("session_id"),
    )

    # 幂等放行（关键）：本图无 interrupt，每次 resume 都从 intake 顶部重跑整条链。
    # 若案情已确认过（case_confirmed=True），说明我们只是为后续阶段"路过" intake，
    # 绝不能再次生成摘要 / 追问（否则会重复推送案情摘要、甚至把 case_confirmed 重置，
    # 表现为"确认法条后又回到案情摘要"）。直接透传，交给下游 human_confirm 幂等放行。
    if state.get("case_confirmed"):
        logger.info("案情已确认，intake 透传（resume 重跑保护）", session_id=session_id)
        return {
            "current_phase": "intake",
            "next_action": "human_confirm",
        }

    # ========== Memory 集成 ==========
    memory_prompt = ""
    try:
        from app.memory import get_memory_manager
        manager = await get_memory_manager()

        # 获取融合上下文
        current_query = messages[-1]["content"] if messages else ""
        memory_context = await manager.get_context(
            session_id=session_id,
            user_id=user_id,
            current_query=current_query,
            max_history=3,
            message_window=10,
        )

        # 转为 prompt 字符串
        memory_prompt = memory_context.to_prompt_string(max_tokens=1500)

        # 如果有高频模式推荐，可以用来优化追问
        if memory_context.pattern_recommendation:
            rec = memory_context.pattern_recommendation
            recommended_questions = rec.get("recommended_questions", [])
            # 后续在生成追问时可以参考这些推荐问题
            state["_recommended_questions"] = recommended_questions

    except Exception as e:
        # Memory 不可用不影响主流程
        logger.debug(f"Memory 读取跳过: {e}")
    # ========== Memory 集成结束 ==========

    # 构建 system prompt 时注入 memory_prompt
    system_prompt = INTAKE_SYSTEM_PROMPT
    if memory_prompt:
        system_prompt += f"\n\n{memory_prompt}"




    # 如果是第一轮且没有用户消息，发送欢迎语
    user_messages = [m for m in messages if m["role"] == "user"]
    if not user_messages:
        welcome = (
            "您好！我是您的法律咨询助手。请描述一下您遇到的法律问题，"
            "我会帮您梳理案情并提供相关法律参考。\n\n"
            "您可以从以下几个方面描述：\n"
            "• 发生了什么事？\n"
            "• 涉及哪些人或单位？\n"
            "• 您希望达到什么结果？"
        )
        return {
            "messages": messages + [{"role": "assistant", "content": welcome, "timestamp": None}],
            "current_phase": "intake",
            "next_action": "wait_user_input",
        }

    # 如果评分已达标，生成案情摘要
    if intake_score >= SCORE_THRESHOLD:
        return await _generate_summary(llm, state)

    # 硬性轮次守卫（Bug 4）：达到最大追问轮次后，强制结束追问、生成摘要，
    # 进入 human_confirm，避免因评分始终为 0 导致的无限追问循环。
    max_rounds = state.get("intake_max_rounds") or MAX_INTAKE_ROUNDS
    if retry_count >= max_rounds:
        logger.warning(
            "达到最大追问轮次，强制进入摘要/确认阶段",
            round=retry_count,
            max_rounds=max_rounds,
            score=intake_score,
            session_id=session_id,
        )
        return await _generate_summary(llm, state)

    # 正常追问流程
    return await _generate_followup(llm, state)


async def _generate_followup(llm, state: GraphState) -> Dict:
    """生成追问问题"""
    messages = state.get("messages", [])
    retry_count = state.get("intake_retry_count", 0)

    conversation_history = _format_conversation(messages)

    # 已收集信息
    collected_info = "暂无结构化信息，请从对话中提取。"
    structured_case = state.get("structured_case")
    if structured_case:
        collected_info = f"案件类型: {structured_case.get('case_type', '未知')}\n"
        collected_info += f"关键事实: {', '.join(structured_case.get('key_facts', []))}\n"
        collected_info += f"缺失信息: {', '.join(structured_case.get('missing_info', []))}"

    prompt = INTAKE_FOLLOWUP_PROMPT.format(
        collected_info=collected_info,
        conversation_history=conversation_history,
    )

    response = await llm.chat([
        {"role": "system", "content": INTAKE_SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ], temperature=0.7, max_tokens=800)

    followup_question = (response.content or "").strip()
    original_length = len(followup_question)

    # 防止 max_tokens 截断导致半句话：若末尾无句末标点，回退到上一句末标点
    if followup_question:
        followup_question = _ensure_complete_sentence(followup_question)
        if len(followup_question) < original_length:
            logger.warning(
                "追问被截断，已回退到完整句子",
                round=retry_count,
                original=original_length,
                trimmed=len(followup_question),
                session_id=state.get("session_id", ""),
            )

    # Bug 3 修复：LLM 在高 token / 解析异常时可能返回空字符串。
    # 若追问为空，则达到最大轮次时直接转入摘要，否则回退到一个标准、
    # 与上下文相关的追问，绝不向前端广播空内容（content_length=0 会导致前端挂起）。
    if not followup_question:
        max_rounds = state.get("intake_max_rounds") or MAX_INTAKE_ROUNDS
        logger.warning(
            "追问为空，触发回退",
            round=retry_count,
            tokens=response.total_tokens,
            session_id=state.get("session_id", ""),
        )
        # 已接近/达到轮次上限：直接生成摘要进入确认，避免继续空转
        if retry_count + 1 >= max_rounds:
            return await _generate_summary(llm, state)
        # 否则使用标准兜底追问，保证始终有非空内容
        followup_question = (
            "为了更准确地帮您梳理案情，请再用文字补充一下：\n"
            "1. 事情的关键经过和时间；\n"
            "2. 您希望达到的结果。"
        )

    logger.info(
        "追问生成",
        round=retry_count,
        question=followup_question[:50],
        tokens=response.total_tokens,
    )

    # 更新 token 统计
    token_usage = state.get("token_usage", {})
    token_usage["intake"] = token_usage.get("intake", 0) + response.total_tokens

    # 推送 WebSocket 消息通知
    session_id = state.get("session_id", "")
    await websocket_notifier.send_message(
        session_id=session_id,
        content=followup_question,
        phase="intake",
        metadata={"round": retry_count, "type": "followup"}
    )

    return {
        "messages": messages + [{"role": "assistant", "content": followup_question, "timestamp": None}],
        "intake_retry_count": retry_count + 1,
        "current_phase": "intake",
        "next_action": "wait_user_input",
        "token_usage": token_usage,
    }


def _parse_summary_response(raw_content: str) -> dict:
    """解析 LLM 返回的摘要 JSON，处理各种异常格式。"""
    cleaned = (raw_content or "").strip()

    # 去除 Markdown code block 包裹
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1]
    if cleaned.endswith("```"):
        cleaned = cleaned.rsplit("\n", 1)[0]
    cleaned = cleaned.strip()

    if not cleaned:
        return {}

    try:
        result = json.loads(cleaned)
    except json.JSONDecodeError:
        # 尝试提取首个 {...} 块
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                result = json.loads(cleaned[start : end + 1])
            except json.JSONDecodeError:
                return {}
        else:
            return {}

    if not isinstance(result, dict):
        return {}

    return {
        "summary": (result.get("summary") or "").strip(),
        "case_type": (result.get("case_type") or "未分类").strip(),
        "key_facts": result.get("key_facts") or [],
        "parties": result.get("parties") or {},
        "missing_info": result.get("missing_info") or [],
    }


async def _generate_summary(llm, state: GraphState) -> Dict:
    """生成案情摘要"""
    messages = state.get("messages", [])
    conversation_history = _format_conversation(messages)

    prompt = INTAKE_SUMMARY_PROMPT.format(
        conversation_history=conversation_history,
    )

    # 第一轮：使用 json_mode 强约束
    response = await llm.chat([
        {"role": "system", "content": "你是法律案情分析专家，请严格以 JSON 格式输出。"},
        {"role": "user", "content": prompt},
    ], temperature=0.3, max_tokens=1200, json_mode=True)

    structured_case = _parse_summary_response(response.content)

    # 若 json_mode 返回空摘要（某些模型在 json_object 模式下可能输出空），
    # 降级为非 json_mode 重试，并在 prompt 中显式要求 JSON 字符串。
    if not structured_case.get("summary"):
        logger.warning(
            "摘要 json_mode 返回空内容，降级重试",
            session_id=state.get("session_id", ""),
        )
        response = await llm.chat([
            {"role": "system", "content": "你是法律案情分析专家。请只输出 JSON，不要输出其他内容。"},
            {"role": "user", "content": prompt},
        ], temperature=0.3, max_tokens=1200)
        structured_case = _parse_summary_response(response.content)

    # 兜底：若仍然为空，用原始对话拼装摘要
    if not structured_case.get("summary"):
        user_messages = [m["content"] for m in messages if m["role"] == "user"]
        raw_description = "\n".join(user_messages).strip()
        structured_case = {
            "summary": raw_description or "（用户未提供有效案情信息）",
            "case_type": "未分类",
            "key_facts": [],
            "parties": {},
            "missing_info": [],
        }
        logger.warning(
            "摘要生成失败，使用原始对话兜底",
            session_id=state.get("session_id", ""),
        )

    logger.info(
        "案情摘要生成",
        case_type=structured_case["case_type"],
        facts_count=len(structured_case["key_facts"]),
    )

    # 生成确认消息
    confirm_msg = _format_confirm_message(structured_case)

    # 拼接原始描述
    user_messages = [m for m in messages if m["role"] == "user"]
    raw_description = "\n".join(m["content"] for m in user_messages)

    # 更新 token 统计
    token_usage = state.get("token_usage", {})
    token_usage["intake"] = token_usage.get("intake", 0) + response.total_tokens

    # 推送 WebSocket 消息通知（案情摘要生成完成）
    session_id = state.get("session_id", "")
    await websocket_notifier.send_message(
        session_id=session_id,
        content=confirm_msg,
        phase="intake",
        metadata={"type": "summary", "case_type": structured_case["case_type"]}
    )

    # 推送阶段切换通知（进入确认阶段）
    await websocket_notifier.send_phase_change(
        session_id=session_id,
        from_phase="intake",
        to_phase="human_confirm",
        data={
            "message": "案情采集完成，等待确认",
            "intake_score": state.get("intake_score", 0),
        }
    )

    return {
        "messages": messages + [{"role": "assistant", "content": confirm_msg, "timestamp": None}],
        "raw_case_description": raw_description,
        "structured_case": structured_case,
        "current_phase": "intake",
        "next_action": "human_confirm",
        "token_usage": token_usage,
    }


def _format_conversation(messages: list) -> str:
    """格式化对话历史"""
    lines = []
    for msg in messages:
        role = "用户" if msg["role"] == "user" else "助手"
        lines.append(f"{role}: {msg['content']}")
    return "\n".join(lines)


def _format_confirm_message(structured_case: dict) -> str:
    """格式化确认消息"""
    msg = "📋 **案情摘要**\n\n"
    msg += f"**案件类型：** {structured_case['case_type']}\n\n"
    msg += f"**案情概述：** {structured_case['summary']}\n\n"

    if structured_case["key_facts"]:
        msg += "**关键事实：**\n"
        for i, fact in enumerate(structured_case["key_facts"], 1):
            msg += f"  {i}. {fact}\n"
        msg += "\n"

    if structured_case["parties"]:
        msg += "**当事人：**\n"
        for role, name in structured_case["parties"].items():
            msg += f"  • {role}: {name}\n"
        msg += "\n"

    if structured_case["missing_info"]:
        msg += "**待补充信息：**\n"
        for info in structured_case["missing_info"]:
            msg += f"  • {info}\n"
        msg += "\n"

    msg += "---\n"
    msg += "请确认以上信息是否准确？如需修改请直接告诉我，确认无误请回复\"确认\"。"

    return msg





















# """
# 案情采集 Agent 节点 - Phase 1 完整实现
# 功能：多轮追问 + 要素提取 + 专业化改写
# """
#
# import json
#
# from typing import Dict, Any
# from app.agents.state import AgentState, AgentPhase
# from app.llm import get_llm
# from app.llm.base1 import Message
# from app.prompts.intake_prompts import (
#     INTAKE_ANALYSIS_PROMPT,
#     PROFESSIONAL_REWRITE_PROMPT,
#     FOLLOW_UP_RESPONSE_PROMPT,
#     CASE_ELEMENTS_SCHEMA,
# )
#
#
# async def intake_collect_node(state: AgentState) -> dict:
#
#     """
#     案情采集节点 - 完整实现
#
#     逻辑流程：
#     1. 调用 LLM 分析用户输入，提取要素 + 检测缺失
#     2. 如果要素不完整 → 生成追问回复，等待用户补充
#     3. 如果要素完整 → 调用专业化改写，输出结构化描述
#     """
#     llm = get_llm()  # 使用默认模型（gpt-4o）
#
#     # 获取对话历史
#     messages = state.get("messages", [])
#     user_input = ""
#     conversation_history = ""
#
#     # 提取最新用户输入和历史
#     for msg in messages:
#         if hasattr(msg, "content"):
#             role = getattr(msg, "type", "user")  # LangGraph message type
#             if role == "human":
#                 user_input = msg.content
#             conversation_history += f"{'用户' if role == 'human' else 'AI'}: {msg.content}\\n"
#         elif isinstance(msg, dict):
#             role = msg.get("role", "user")
#             content = msg.get("content", "")
#             if role == "user":
#                 user_input = content
#             conversation_history += f"{'用户' if role == 'user' else 'AI'}: {content}\\n"
#
#     # ===== Step 1: 要素分析 =====
#     analysis_prompt = INTAKE_ANALYSIS_PROMPT.format(
#         case_elements_schema=CASE_ELEMENTS_SCHEMA,
#         conversation_history=conversation_history,
#         user_input=user_input,
#     )
#
#     analysis_response = await llm.chat(
#         messages=[
#             Message(role="system", content="你是法律案情分析专家，请严格按 JSON 格式输出。"),
#             Message(role="user", content=analysis_prompt),
#         ],
#         temperature=0.3,  # 低温度保证结构化输出稳定
#     )
#
#     # 解析 JSON 响应
#     analysis_result = _parse_json_response(analysis_response.content)
#
#     # 记录 token 消耗
#     token_usage = state.get("token_usage", {})
#     token_usage["intake_analysis"] = token_usage.get("intake_analysis", 0) + analysis_response.token_usage.total_tokens
#
#     # ===== Step 2: 判断是否完整 =====
#     is_complete = analysis_result.get("is_complete", False)
#     completeness = analysis_result.get("completeness_ratio", 0)
#
#     if not is_complete and completeness < 0.8:
#         # 要素不完整 → 生成追问回复
#         questions = analysis_result.get("follow_up_questions", ["请补充更多案情细节"])
#         collected_info = _summarize_extracted(analysis_result.get("extracted_elements", {}))
#
#         followup_prompt = FOLLOW_UP_RESPONSE_PROMPT.format(
#             collected_info=collected_info,
#             questions=json.dumps(questions, ensure_ascii=False),
#             completeness=int(completeness * 100),
#         )
#
#         followup_response = await llm.chat(
#             messages=[
#                 Message(role="system", content="你是温和专业的法律咨询师。"),
#                 Message(role="user", content=followup_prompt),
#             ],
#             temperature=0.7,
#         )
#
#         token_usage["intake_followup"] = token_usage.get("intake_followup", 0) + followup_response.token_usage.total_tokens
#
#         return {
#             "current_phase": AgentPhase.INTAKE,
#             "structured_case": analysis_result.get("extracted_elements"),
#             "professional_description": "",  # 尚未改写
#             "intake_score": completeness * 100,  # 临时分数，用于路由判断
#             "intake_retry_count": state.get("intake_retry_count", 0),
#             "messages": [{"role": "assistant", "content": followup_response.content}],
#             "token_usage": token_usage,
#             "total_cost": _calculate_cost(token_usage),
#         }
#
#     # ===== Step 3: 要素完整 → 专业化改写 =====
#     structured_case = analysis_result.get("extracted_elements", {})
#     raw_description = state.get("raw_case_description", user_input)
#
#     rewrite_prompt = PROFESSIONAL_REWRITE_PROMPT.format(
#         structured_case=json.dumps(structured_case, ensure_ascii=False, indent=2),
#         raw_description=raw_description,
#         supplementary_info=conversation_history,
#     )
#
#     rewrite_response = await llm.chat(
#         messages=[
#             Message(role="system", content="你是法律文书撰写专家，请输出专业化案情描述。"),
#             Message(role="user", content=rewrite_prompt),
#         ],
#         temperature=0.1,
#     )
#
#     token_usage["intake_rewrite"] = token_usage.get("intake_rewrite", 0) + rewrite_response.token_usage.total_tokens
#
#     return {
#         "current_phase": AgentPhase.INTAKE,
#         "structured_case": structured_case,
#         "professional_description": rewrite_response.content,
#         "raw_case_description": raw_description,
#         "intake_retry_count": state.get("intake_retry_count", 0),
#         "messages": [{"role": "assistant", "content": f"已完成案情整理，正在进行质量评估...\\n\\n{rewrite_response.content}"}],
#         "token_usage": token_usage,
#         "total_cost": _calculate_cost(token_usage),
#     }
#
#
# async def intake_scoring_node(state: AgentState) -> dict:
#     """
#     案情描述评分节点 - 完整实现
#
#     使用轻量模型 (gpt-4o-mini) 降低成本
#     评分维度：要素完整性(30) + 术语准确性(25) + 逻辑连贯性(25) + 可诉性(20)
#     """
#     from app.prompts.intake_prompts import INTAKE_SCORING_PROMPT
#
#     professional_description = state.get("professional_description", "")
#
#     # 如果还没有专业化描述（追问阶段），直接返回低分触发继续追问
#     if not professional_description:
#         return {
#             "intake_score": state.get("intake_score", 0),  # 保持之前的临时分数
#             "intake_retry_count": state.get("intake_retry_count", 0) + 1,
#         }
#
#     # 使用轻量模型评分（降低成本）
#     llm_scorer = get_llm()
#
#     scoring_prompt = INTAKE_SCORING_PROMPT.format(
#         professional_description=professional_description,
#         structured_case=json.dumps(
#             state.get("structured_case", {}), ensure_ascii=False, indent=2
#         ),
#     )
#
#     scoring_response = await llm_scorer.chat(
#         messages=[
#             Message(role="system", content="你是法律案情质量评审专家，请严格按 JSON 格式评分。"),
#             Message(role="user", content=scoring_prompt),
#         ],
#         temperature=0.2,  # 极低温度保证评分一致性
#     )
#
#     # 解析评分结果
#     score_result = _parse_json_response(scoring_response.content)
#     total_score = score_result.get("total_score", 0)
#     is_pass = total_score >= 80
#
#     # 更新 token 统计
#     token_usage = state.get("token_usage", {})
#     token_usage["intake_scoring"] = token_usage.get("intake_scoring", 0) + scoring_response.token_usage.total_tokens
#
#     # 如果未通过，生成改进建议消息
#     result = {
#         "intake_score": float(total_score),
#         "intake_retry_count": state.get("intake_retry_count", 0) + 1,
#         "token_usage": token_usage,
#         "total_cost": _calculate_cost(token_usage),
#     }
#
#     if not is_pass:
#         suggestions = score_result.get("improvement_suggestions", [])
#         msg = f"案情描述评分：{total_score}/100，未达到通过标准(80分)。\\n改进建议：\\n"
#         for i, s in enumerate(suggestions, 1):
#             msg += f"{i}. {s}\\n"
#         result["messages"] = [{"role": "assistant", "content": msg}]
#
#     return result
#
#
# # ===== 辅助函数 =====
#
# def _parse_json_response(content: str) -> dict:
#     """从 LLM 响应中提取 JSON（兼容 markdown code block）"""
#     import re
#
#     # 尝试提取 ```json ... ``` 中的内容
#     json_match = re.search(r"```(?:json)?\\s*\\n?(.*?)\\n?```", content, re.DOTALL)
#     if json_match:
#         json_str = json_match.group(1).strip()
#     else:
#         # 尝试直接解析整个内容
#         json_str = content.strip()
#
#     try:
#         return json.loads(json_str)
#     except json.JSONDecodeError:
#         # 降级：尝试找到第一个 { 和最后一个 }
#         start = content.find("{")
#         end = content.rfind("}") + 1
#         if start != -1 and end > start:
#             try:
#                 return json.loads(content[start:end])
#             except json.JSONDecodeError:
#                 pass
#         # 完全解析失败，返回默认值
#         return {
#             "extracted_elements": {},
#             "missing_required": ["解析失败"],
#             "completeness_ratio": 0.0,
#             "follow_up_questions": ["抱歉，我没有完全理解您的描述，能否重新详细说明一下？"],
#             "is_complete": False,
#         }
#
#
# def _summarize_extracted(elements: dict) -> str:
#     """将已提取要素转为可读摘要"""
#     parts = []
#     if elements.get("parties"):
#         p = elements["parties"]
#         if p.get("plaintiff"):
#             parts.append(f"当事人: {p['plaintiff']}")
#         if p.get("defendant"):
#             parts.append(f"对方: {p['defendant']}")
#     if elements.get("dispute_type"):
#         dt = elements["dispute_type"]
#         parts.append(f"纠纷类型: {dt.get('level1', '')} - {dt.get('level2', '')}")
#     if elements.get("core_facts", {}).get("events"):
#         parts.append(f"事实: {elements['core_facts']['events'][:100]}...")
#     if elements.get("claims"):
#         parts.append(f"诉求: {elements['claims']}")
#     return "; ".join(parts) if parts else "暂无"
#
#
# def _calculate_cost(token_usage: dict) -> float:
#     """简易成本估算"""
#     # 粗略估算：平均每 token $0.00001
#     total_tokens = sum(v for v in token_usage.values() if isinstance(v, (int, float)))
#     return total_tokens * 0.00001
