"""
案例确认节点（Human-in-the-Loop）修正版

支持：
1. 确认 → 进入文书生成
2. 跳过 → 不使用案例参考
3. 排除某些案例 → 从 retrieved_cases 中移除
4. 补充检索 → 用用户提供的 query 追加检索
5. 自动确认 → 跳过等待

输入：messages, retrieved_cases, cases_auto_confirm
输出：cases_confirmed, cases_user_added, cases_user_removed
"""
import re
from typing import Dict, List

from app.core.logging import get_logger
from app.core.tracing import trace_agent_node
from app.agents.state import GraphState
from app.rag.case_vector_store import CaseVectorStore

logger = get_logger("case_confirm_node")


@trace_agent_node("case_confirm")
async def case_confirm_node(state: GraphState) -> Dict:
    """案例确认节点"""
    messages = state.get("messages", [])
    retrieved_cases = state.get("retrieved_cases", [])
    auto_confirm = state.get("cases_auto_confirm", False)

    # 自动确认模式
    if auto_confirm:
        logger.info("案例自动确认（auto_confirm=True）")
        return {
            "cases_confirmed": True,
            "current_phase": "case_confirm",
            "next_action": "proceed_to_document",
        }

    # 幂等放行：本图无 interrupt，每次 resume 都从 intake 顶部重跑整条链。
    # 若案例已确认过，说明我们只是"路过"（正为后续阶段而重跑），直接继续，
    # 绝不能再消费一次消息重新解析意图。
    if state.get("cases_confirmed"):
        return {
            "current_phase": "case_confirm",
            "next_action": "proceed_to_document",
        }

    # 区分"首次到达本确认阶段"与"用户已就本阶段作出新回复"。
    #
    # 关键难点：本图的确认节点不使用 LangGraph interrupt，而是路由到 END 暂停；
    # 下一次 resume 会从 intake 顶部把整条链重跑一遍，上游 case_search 会再次
    # 向 messages 追加"案例展示"消息。因此既不能用 messages[-1] 是否为用户消息
    # 判断（重跑后末条恒为 assistant），也不能用"是否存在用户消息"判断（法条阶段
    # 的"确认"始终残留）。
    #
    # 解法：用游标 case_confirm_cursor 记录"首次展示确认框时的用户消息数"。
    # 仅当当前用户消息数 > 游标（即用户在看到确认框之后又发了新消息）时，才解析
    # 其意图；否则视为首次到达 → 展示确认框并等待。
    user_messages = [m for m in messages if m.get("role") == "user"]
    user_msg_count = len(user_messages)
    cursor = state.get("case_confirm_cursor", -1)

    if cursor < 0 or user_msg_count <= cursor:
        confirm_msg = _format_case_confirm_message(retrieved_cases)
        return {
            "messages": messages + [{"role": "assistant", "content": confirm_msg, "timestamp": None}],
            "cases_confirmed": False,
            "case_confirm_cursor": user_msg_count,
            "current_phase": "case_confirm",
            "next_action": "wait_user_input",
        }

    last_msg = user_messages[-1]["content"].strip()

    # 判断用户意图
    if _is_confirm(last_msg):
        logger.info("用户确认案例", count=len(retrieved_cases))
        return {
            "cases_confirmed": True,
            "current_phase": "case_confirm",
            "next_action": "proceed_to_document",
        }

    elif _is_skip(last_msg):
        logger.info("用户跳过案例参考")
        return {
            "cases_confirmed": True,
            "retrieved_cases": [],
            "current_phase": "case_confirm",
            "next_action": "proceed_to_document",
        }

    elif _is_remove(last_msg):
        # 用户排除某些案例
        removed_indices = _extract_remove_indices(last_msg, len(retrieved_cases))
        logger.info("用户排除案例", removed=removed_indices)

        filtered_cases = [
            c for i, c in enumerate(retrieved_cases)
            if i not in removed_indices
        ]

        update_msg = f"已排除 {len(removed_indices)} 个案例，剩余 {len(filtered_cases)} 个：\n\n"
        for i, c in enumerate(filtered_cases, 1):
            update_msg += f"{i}. {c.get('title', '')[:40]}（相关度 {c.get('relevance_score', 0):.0%}）\n"
        update_msg += "\n---\n请确认，或继续调整。"

        return {
            "messages": messages + [{"role": "assistant", "content": update_msg, "timestamp": None}],
            "retrieved_cases": filtered_cases,
            "cases_user_removed": removed_indices,
            "cases_confirmed": False,
            "case_confirm_cursor": user_msg_count,  # 消费掉本条指令，等待下一次新回复
            "current_phase": "case_confirm",
            "next_action": "wait_user_input",
        }

    elif _is_add(last_msg):
        # 用户要求补充检索
        add_queries = _extract_add_queries(last_msg)
        logger.info("用户补充案例检索", queries=add_queries)

        store = CaseVectorStore()
        new_cases = []
        existing_ids = {c.get("case_id", c.get("title", "")) for c in retrieved_cases}

        for query in add_queries:
            results = store.search(query=query, top_k=3)
            for r in results:
                case_id = r.get("case_id", r.get("title", ""))
                if case_id not in existing_ids:
                    r["source"] = "user_added"
                    new_cases.append(r)
                    existing_ids.add(case_id)

        merged_cases = retrieved_cases + new_cases

        update_msg = f"已补充检索，新增 {len(new_cases)} 个案例：\n\n"
        if new_cases:
            for c in new_cases:
                update_msg += f"- 🆕 {c.get('title', '')[:40]}\n"
        else:
            update_msg += "未找到新的相关案例。\n"
        update_msg += f"\n当前共 {len(merged_cases)} 个案例。请确认或继续调整。"

        return {
            "messages": messages + [{"role": "assistant", "content": update_msg, "timestamp": None}],
            "retrieved_cases": merged_cases,
            "cases_user_added": add_queries,
            "cases_confirmed": False,
            "case_confirm_cursor": user_msg_count,  # 消费掉本条指令，等待下一次新回复
            "current_phase": "case_confirm",
            "next_action": "wait_user_input",
        }

    else:
        # 不确定意图，当作补充检索
        logger.info("用户输入作为补充案例检索", content=last_msg[:50])
        return {
            "cases_user_added": [last_msg],
            "cases_confirmed": False,
            "case_confirm_cursor": user_msg_count,  # 消费掉本条指令，补充检索回来后重新展示确认框
            "current_phase": "case_confirm",
            "next_action": "retry_case_search",
        }


def _format_case_confirm_message(cases: List[Dict]) -> str:
    """格式化案例确认消息"""
    if not cases:
        msg = "📂 **案例检索结果**\n\n"
        msg += "未找到高度相关的参考案例。\n\n"
        msg += "您可以：\n"
        msg += "- 输入关键词补充检索（如\"证据保全阻碍\"）\n"
        msg += "- 回复\"跳过\"直接生成法律文书\n"
        return msg

    msg = "📂 **案例检索结果**\n\n"
    msg += f"共找到 **{len(cases)}** 个相关参考案例：\n\n"

    for i, case in enumerate(cases, 1):
        source_tag = " 🆕" if case.get("source") == "user_added" else ""
        msg += f"### {i}. {case.get('title', '未知')}{source_tag}\n"
        if case.get("case_number"):
            msg += f"- **案号：** {case['case_number']}\n"
        if case.get("keywords"):
            msg += f"- **关键词：** {case['keywords']}\n"
        msg += f"- **相关度：** {case.get('relevance_score', 0):.0%}\n"
        if case.get("relevance_reason"):
            msg += f"- **关联说明：** {case['relevance_reason']}\n"
        if case.get("reference_value"):
            msg += f"- **参考价值：** {case['reference_value']}\n"
        msg += "\n"

    msg += "---\n"
    msg += "请确认以上案例：\n"
    msg += "- 回复\"确认\"→ 进入文书生成\n"
    msg += "- 回复\"排除 1,3\"→ 排除第1、3个案例\n"
    msg += "- 回复关键词 → 补充检索（如\"赔偿金额计算\"）\n"
    msg += "- 回复\"跳过\"→ 不使用案例参考"
    return msg


def _is_confirm(msg: str) -> bool:
    confirm_keywords = ["确认", "可以", "没问题", "ok", "OK", "好的", "通过", "继续"]
    return any(k in msg for k in confirm_keywords) and not _is_add(msg) and not _is_remove(msg)


def _is_skip(msg: str) -> bool:
    skip_keywords = ["跳过", "不需要", "不用", "skip", "不参考"]
    return any(k in msg for k in skip_keywords)


def _is_remove(msg: str) -> bool:
    remove_keywords = ["排除", "去掉", "删除", "不要", "移除"]
    return any(k in msg for k in remove_keywords)


def _is_add(msg: str) -> bool:
    add_keywords = ["补充", "添加", "加上", "再找", "还有"]
    return any(k in msg for k in add_keywords)


def _extract_remove_indices(msg: str, total: int) -> List[int]:
    numbers = re.findall(r'\d+', msg)
    indices = []
    for n in numbers:
        idx = int(n) - 1
        if 0 <= idx < total:
            indices.append(idx)
    return indices


def _extract_add_queries(msg: str) -> List[str]:
    prefixes = ["补充", "添加", "加上", "再找", "还有", "搜索", "检索"]
    result = msg
    for p in prefixes:
        result = result.replace(p, "")
    queries = re.split(r'[,，、；;]', result)
    return [q.strip() for q in queries if q.strip() and len(q.strip()) > 1]























# """
# 案例确认节点（Human-in-the-Loop）
#
# 职责：
# - 接收用户对案例检索结果的确认/修改/跳过
# - 确认后进入文书生成阶段
# - 用户可以要求重新检索
#
# 输入：user message (confirm / modify / skip)
# 输出：case_confirmed, next phase
# """
# from typing import Dict
#
# from app.core.logging import get_logger
# from app.core.tracing import trace_agent_node
# from app.agents.state import GraphState
#
# logger = get_logger("case_confirm_node")
#
#
# @trace_agent_node("case_confirm")
# async def case_confirm_node(state: GraphState) -> Dict:
#     """案例确认节点"""
#     messages = state.get("messages", [])
#     retrieved_cases = state.get("retrieved_cases", [])
#
#     # 获取用户最新消息
#     user_messages = [m for m in messages if m["role"] == "user"]
#     if not user_messages:
#         logger.warning("无用户消息")
#         return {
#             "current_phase": "case_search",
#             "next_action": "wait_user_input",
#         }
#
#     last_msg = user_messages[-1]["content"].strip()
#
#     # 判断用户意图
#     if _is_confirm(last_msg):
#         # 用户确认
#         logger.info(
#             "用户确认案例",
#             cases_count=len(retrieved_cases),
#             session_id=state.get("session_id"),
#         )
#         return {
#             "case_confirmed": True,
#             "current_phase": "case_search",
#             "next_action": "proceed_to_document",
#         }
#
#     elif _is_skip(last_msg):
#         # 用户跳过案例
#         logger.info("用户跳过案例参考", session_id=state.get("session_id"))
#         return {
#             "case_confirmed": True,
#             "retrieved_cases": [],  # 清空案例
#             "current_phase": "case_search",
#             "next_action": "proceed_to_document",
#         }
#
#     elif _is_retry(last_msg):
#         # 用户要求重新检索
#         logger.info("用户要求重新检索案例", session_id=state.get("session_id"))
#
#         # 提取用户补充的关键词
#         retry_msg = (
#             "好的，请告诉我您希望从哪个角度检索案例？\n"
#             "例如：\n"
#             "- 补充关键词（如\"劳动仲裁 经济补偿\"）\n"
#             "- 指定案件类型（如\"合同纠纷\"）\n"
#             "- 描述您关注的争议焦点"
#         )
#
#         return {
#             "messages": messages + [{"role": "assistant", "content": retry_msg, "timestamp": None}],
#             "case_confirmed": False,
#             "current_phase": "case_search",
#             "next_action": "wait_user_input_for_retry",
#         }
#
#     else:
#         # 用户可能在补充信息（用于重新检索）
#         logger.info("用户补充案例检索信息", content=last_msg[:50])
#
#         # 将用户补充信息作为新的检索 query
#         return {
#             "case_confirmed": False,
#             "case_search_supplement": last_msg,
#             "current_phase": "case_search",
#             "next_action": "retry_case_search",
#         }
#
#
# def _is_confirm(msg: str) -> bool:
#     """判断是否为确认"""
#     confirm_keywords = ["确认", "可以", "没问题", "ok", "OK", "好的", "继续", "通过"]
#     return any(k in msg for k in confirm_keywords)
#
#
# def _is_skip(msg: str) -> bool:
#     """判断是否为跳过"""
#     skip_keywords = ["跳过", "不需要", "不用", "skip", "不参考"]
#     return any(k in msg for k in skip_keywords)
#
#
# def _is_retry(msg: str) -> bool:
#     """判断是否为重新检索"""
#     retry_keywords = ["重新检索", "重新搜索", "再找找", "换个方向", "重新查"]
#     return any(k in msg for k in retry_keywords)