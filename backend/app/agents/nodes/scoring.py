import json
from typing import Dict

from app.core.logging import get_logger
from app.core.tracing import trace_agent_node
from app.llm import get_llm
from app.agents.state import GraphState
from app.agents.prompts.scoring_prompts import SCORING_SYSTEM_PROMPT, SCORING_PROMPT
from app.api import websocket_notifier

logger = get_logger("scoring_node")


@trace_agent_node("scoring")
async def scoring_node(state: GraphState) -> Dict:
    """
    案情评分节点

    输入：对话历史 / structured_case
    输出：intake_score, intake_feedback
    """
    llm = get_llm("scoring")
    messages = state.get("messages", [])

    user_messages = [m for m in messages if m["role"] == "user"]

    if not user_messages:
        return {
            "intake_score": 0.0,
            "intake_feedback": "用户尚未提供任何信息",
            "next_action": "intake",
        }

    # 构建评分输入
    structured_case = state.get("structured_case")
    if structured_case and structured_case.get("summary"):
        summary = structured_case.get("summary", "")
        key_facts = "\n".join(f"- {f}" for f in structured_case.get("key_facts", []))
        parties = "\n".join(f"- {k}: {v}" for k, v in structured_case.get("parties", {}).items())
    else:
        summary = "\n".join(m["content"] for m in user_messages)
        key_facts = "（尚未提取）"
        parties = "（尚未提取）"

    prompt = SCORING_PROMPT.format(
        summary=summary,
        key_facts=key_facts,
        parties=parties,
    )

    response = await llm.chat([
        {"role": "system", "content": SCORING_SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ], temperature=0.1, max_tokens=500, json_mode=True)

    # 解析评分结果
    try:
        result = json.loads(response.content)
        score = float(result.get("score", 0))
        feedback = result.get("reason", "")
        can_proceed = result.get("can_proceed", False)
    except (json.JSONDecodeError, ValueError):
        logger.warning("评分 JSON 解析失败", raw=response.content[:100])
        score = 30.0
        feedback = "评分解析失败，默认低分"
        can_proceed = False

    score = max(0.0, min(100.0, score))

    logger.info(
        "案情评分完成",
        score=score,
        feedback=feedback,
        can_proceed=can_proceed,
        tokens=response.total_tokens,
    )

    # 更新 token 统计
    token_usage = state.get("token_usage", {})
    token_usage["scoring"] = token_usage.get("scoring", 0) + response.total_tokens

    # 决定下一步
    if can_proceed or score >= 70:
        next_action = "generate_summary"
    else:
        next_action = "intake"

    # 推送阶段切换通知（评分完成）
    session_id = state.get("session_id", "")
    if can_proceed or score >= 70:
        await websocket_notifier.send_phase_change(
            session_id=session_id,
            from_phase="scoring",
            to_phase="human_confirm",
            data={
                "message": f"案情评分完成（{score:.0f}/100），进入确认阶段",
                "intake_score": score,
            }
        )
    else:
        await websocket_notifier.send_message(
            session_id=session_id,
            content=f"案情评分：{score:.0f}/100。{feedback}",
            phase="scoring",
            metadata={"score": score, "feedback": feedback}
        )

    return {
        "intake_score": score,
        "intake_feedback": feedback,
        "next_action": next_action,
        "token_usage": token_usage,
    }