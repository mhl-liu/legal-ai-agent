
"""
Memory 与 Graph 节点集成示例

展示如何在各个 Graph 节点中使用 MemoryManager。
"""
from typing import Dict, Any

from app.memory import MemoryManager
from app.memory.manager import get_memory_manager
from app.memory.models import MessageRole


# ============================================================
# 在 intake 节点中使用 Memory
# ============================================================

async def intake_node_with_memory(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    案情采集节点（集成 Memory）

    Memory 的作用：
    1. 记录用户输入
    2. 召回相关历史（如果是老用户）
    3. 根据历史优化追问策略
    """
    memory = await get_memory_manager()
    session_id = state["session_id"]
    user_id = state["user_id"]
    user_message = state["messages"][-1]["content"]

    # 1. 记录用户消息
    await memory.add_message(
        session_id=session_id,
        user_id=user_id,
        role="user",
        content=user_message,
        metadata={"phase": "intake"},
    )

    # 2. 获取融合上下文（含历史记忆）
    context = await memory.get_context(
        session_id=session_id,
        user_id=user_id,
        current_query=user_message,
        max_history=3,
        message_window=10,
    )

    # 3. 构建增强 Prompt
    memory_prompt = ""
    if context.relevant_history:
        memory_prompt = f"""
                [历史记忆参考]
                该用户之前有过类似咨询，以下是相关历史：
                {context.to_prompt_string(max_tokens=800)}
                
                请参考历史记录：
                - 如果用户之前咨询过类似问题，可以直接引用之前的信息，减少重复追问
                - 如果用户之前对文书有修改意见，本次生成时注意避免同样的问题
                - 根据用户偏好调整回复风格
                """

    # 4. 调用 LLM（带记忆增强）
    from app.llm.factory1 import get_llm
    from app.llm.base1 import Message as LLMMessage

    llm = get_llm()

    system_prompt = f"""你是一个专业的法律咨询助手，正在采集用户案情。
                        {memory_prompt}
                        
                        请根据用户描述：
                        1. 判断案情完整度（0-100分）
                        2. 如果不完整，生成追问问题
                        3. 如果完整，生成专业案情描述"""

    response = await llm.chat(
        messages=[
            LLMMessage(role="system", content=system_prompt),
            LLMMessage(role="user", content=user_message),
        ],
        temperature=0.4,
    )

    # 5. 记录助手回复
    await memory.add_message(
        session_id=session_id,
        user_id=user_id,
        role="assistant",
        content=response.content,
        metadata={"phase": "intake", "node": "intake"},
    )

    # 6. 更新会话状态
    await memory.update_state(
        session_id=session_id,
        current_phase="intake",
        raw_case_description=user_message,
    )

    return {
        **state,
        "intake_response": response.content,
        "memory_context": context.memory_sources,
    }


# ============================================================
# 在 document_generation 节点中使用 Memory
# ============================================================

async def document_node_with_memory(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    文书生成节点（集成 Memory）

    Memory 的作用：
    1. 获取用户偏好（文书风格）
    2. 获取历史修改意见（避免重复问题）
    3. 生成后记录文书
    """
    memory = await get_memory_manager()
    session_id = state["session_id"]
    user_id = state["user_id"]

    # 1. 获取用户偏好
    preference = await memory.get_user_preference(user_id)

    # 2. 获取历史修改意见
    context = await memory.get_context(
        session_id=session_id,
        user_id=user_id,
        current_query=state.get("professional_description", ""),
    )

    # 提取历史修改意见
    past_modifications = []
    for hist in context.relevant_history:
        past_modifications.extend(hist.document_modifications)

    # 3. 构建文书生成 Prompt
    style_instruction = ""
    if preference:
        style_instruction = f"文书风格要求: {preference.preferred_document_style}"
    if past_modifications:
        style_instruction += f"用户历史修改意见（请避免同样问题）: {'; '.join(past_modifications[:5])}"

    # 4. 生成文书（省略具体 LLM 调用...）
    # ...

    # 5. 更新会话状态
    await memory.update_state(
        session_id=session_id,
        current_phase="document_generation",
        document_draft=state.get("document", ""),
        document_score=state.get("document_score", 0),
    )

    return state


# ============================================================
# 会话结束时归档
# ============================================================

async def complete_node_with_memory(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    完成节点（归档会话）

    会话结束后：
    1. 生成摘要
    2. 存入中期记忆
    3. 清理短期记忆
    """
    memory = await get_memory_manager()
    session_id = state["session_id"]
    user_id = state["user_id"]

    # 归档
    summary = await memory.archive_session(
        session_id=session_id,
        user_id=user_id,
        case_description=state.get("professional_description", ""),
        statutes=[s.get("article_number", "") for s in state.get("confirmed_statutes", [])],
        document_score=state.get("document_score", 0),
        document_modifications=state.get("document_modifications", []),
    )

    return {
        **state,
        "archived": True,
        "summary_id": summary.id if summary else None,
    }
