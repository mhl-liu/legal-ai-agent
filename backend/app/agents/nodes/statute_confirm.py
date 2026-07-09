"""
法条确认节点（Human-in-the-Loop）修正版

支持：
1. 确认 → 进入案例检索
2. 排除某些法条 → 从 retrieved_statutes 中移除
3. 补充检索 → 用用户提供的 query 追加检索
4. 自动确认 → 跳过等待

输入：messages, retrieved_statutes, statutes_auto_confirm
输出：statutes_confirmed, statutes_user_added, statutes_user_removed
"""
import re
from typing import Dict, List

from app.core.logging import get_logger
from app.core.tracing import trace_agent_node
from app.agents.state import GraphState
from app.rag.retriever import Retriever

logger = get_logger("statute_confirm_node")


@trace_agent_node("statute_confirm")
async def statute_confirm_node(state: GraphState) -> Dict:
    """法条确认节点"""
    messages = state.get("messages", [])
    retrieved_statutes = state.get("retrieved_statutes", [])
    auto_confirm = state.get("statutes_auto_confirm", False)

    # 自动确认模式：跳过等待
    if auto_confirm:
        logger.info("法条自动确认（auto_confirm=True）")
        return {
            "statutes_confirmed": True,
            "current_phase": "statute_confirm",
            "next_action": "proceed_to_case_search",
        }

    # 幂等放行：本图无 interrupt，每次 resume 都从 intake 顶部重跑整条链。
    # 若法条已确认过，说明我们只是"路过"（正为后续阶段而重跑），直接继续，
    # 绝不能再消费一次消息重新解析意图。
    if state.get("statutes_confirmed"):
        return {
            "current_phase": "statute_confirm",
            "next_action": "proceed_to_case_search",
        }

    # 区分"首次到达本确认阶段"与"用户已就本阶段作出新回复"。
    #
    # 关键难点：本图的确认节点不使用 LangGraph interrupt，而是路由到 END 暂停；
    # 下一次 resume 会从 intake 顶部把整条链重跑一遍，上游 statute_retrieval
    # 会再次向 messages 追加"法条展示"消息。因此既不能用 messages[-1] 是否为
    # 用户消息判断（重跑后末条恒为 assistant），也不能用"是否存在用户消息"判断
    # （上一阶段的"确认"始终残留）。
    #
    # 解法：用游标 statute_confirm_cursor 记录"首次展示确认框时的用户消息数"。
    # 仅当当前用户消息数 > 游标（即用户在看到确认框之后又发了新消息）时，才解析
    # 其确认/排除/补充意图；否则视为首次到达 → 展示确认框并等待。
    user_messages = [m for m in messages if m.get("role") == "user"]
    user_msg_count = len(user_messages)
    cursor = state.get("statute_confirm_cursor", -1)

    if cursor < 0 or user_msg_count <= cursor:
        # 首次到达（或内部重试回环但用户尚未新回复）：展示确认框，记录游标
        confirm_msg = _format_statute_confirm_message(retrieved_statutes)
        return {
            "messages": messages + [{"role": "assistant", "content": confirm_msg, "timestamp": None}],
            "statutes_confirmed": False,
            "statute_confirm_cursor": user_msg_count,
            "current_phase": "statute_confirm",
            "next_action": "wait_user_input",
        }

    last_msg = user_messages[-1]["content"].strip()

    # 判断用户意图
    if _is_confirm(last_msg):
        # 用户确认
        logger.info("用户确认法条", count=len(retrieved_statutes))
        return {
            "statutes_confirmed": True,
            "current_phase": "statute_confirm",
            "next_action": "proceed_to_case_search",
        }

    elif _is_remove(last_msg):
        # 用户排除某些法条
        removed_indices = _extract_remove_indices(last_msg, len(retrieved_statutes))
        logger.info("用户排除法条", removed=removed_indices)

        # 过滤掉被排除的法条
        filtered_statutes = [
            s for i, s in enumerate(retrieved_statutes)
            if i not in removed_indices
        ]

        # 展示更新后的结果
        update_msg = f"已排除 {len(removed_indices)} 条法条，剩余 {len(filtered_statutes)} 条：\n\n"
        update_msg += _format_statute_list(filtered_statutes)
        update_msg += "\n---\n请确认，或继续调整。"

        return {
            "messages": messages + [{"role": "assistant", "content": update_msg, "timestamp": None}],
            "retrieved_statutes": filtered_statutes,
            "statutes_user_removed": removed_indices,
            "statutes_confirmed": False,
            "statute_confirm_cursor": user_msg_count,  # 消费掉本条指令，等待下一次新回复
            "current_phase": "statute_confirm",
            "next_action": "wait_user_input",
        }

    elif _is_add(last_msg):
        # 用户要求补充检索
        add_queries = _extract_add_queries(last_msg)
        logger.info("用户补充法条检索", queries=add_queries)

        # 执行补充检索
        retriever = Retriever(use_rerank=True)
        new_statutes = []
        existing_articles = {s.get("article_number") for s in retrieved_statutes}

        for query in add_queries:
            results = await retriever.async_search(query, top_k=3)
            for r in results:
                if r.article_number not in existing_articles:
                    new_statutes.append({
                        "article_number": r.article_number,
                        "content": r.content,
                        "law_name": r.law_name,
                        "score": r.score,
                        "source": "user_added",
                    })
                    existing_articles.add(r.article_number)

        # 合并结果
        merged_statutes = retrieved_statutes + new_statutes

        # 展示更新
        update_msg = f"已补充检索，新增 {len(new_statutes)} 条法条：\n\n"
        if new_statutes:
            for s in new_statutes:
                update_msg += f"- 【{s['article_number']}】{s['content'][:80]}...\n"
        else:
            update_msg += "未找到新的相关法条。\n"
        update_msg += f"\n当前共 {len(merged_statutes)} 条法条。请确认或继续调整。"

        return {
            "messages": messages + [{"role": "assistant", "content": update_msg, "timestamp": None}],
            "retrieved_statutes": merged_statutes,
            "statutes_user_added": add_queries,
            "statutes_confirmed": False,
            "statute_confirm_cursor": user_msg_count,  # 消费掉本条指令，等待下一次新回复
            "current_phase": "statute_confirm",
            "next_action": "wait_user_input",
        }

    else:
        # 不确定意图，当作补充检索 query
        logger.info("用户输入作为补充检索", content=last_msg[:50])
        return {
            "statutes_user_added": [last_msg],
            "statutes_confirmed": False,
            "statute_confirm_cursor": user_msg_count,  # 消费掉本条指令，补充检索回来后重新展示确认框
            "current_phase": "statute_confirm",
            "next_action": "retry_statute_with_supplement",
        }


def _format_statute_confirm_message(statutes: List[Dict]) -> str:
    """格式化法条确认消息"""
    if not statutes:
        msg = "📜 **法条检索结果**\n\n"
        msg += "未检索到相关法条。\n\n"
        msg += "您可以：\n"
        msg += "- 输入关键词补充检索（如\"劳动合同解除\"）\n"
        msg += "- 回复\"跳过\"直接进入案例检索\n"
        return msg

    msg = "📜 **法条检索结果**\n\n"
    msg += f"共检索到 **{len(statutes)}** 条相关法条：\n\n"
    msg += _format_statute_list(statutes)
    msg += "\n---\n"
    msg += "请确认以上法条：\n"
    msg += "- 回复\"确认\"→ 进入案例检索\n"
    msg += "- 回复\"排除 1,3\"→ 排除第1、3条\n"
    msg += "- 回复关键词 → 补充检索（如\"违约金上限\"）\n"
    msg += "- 回复\"跳过\"→ 不使用法条参考"
    return msg


def _format_statute_list(statutes: List[Dict]) -> str:
    """格式化法条列表"""
    msg = ""
    for i, s in enumerate(statutes, 1):
        article = s.get("article_number", "")
        content = s.get("content", "")[:150]
        law_name = s.get("law_name", "")
        score = s.get("score", 0)
        source = s.get("source", "")
        source_tag = " 🆕" if source == "user_added" else ""

        msg += f"**{i}. 【{article}】**{source_tag}\n"
        if law_name:
            msg += f"   来源：《{law_name}》\n"
        msg += f"   内容：{content}...\n"
        msg += f"   相关度：{score:.0%}\n\n"
    return msg


def _is_confirm(msg: str) -> bool:
    confirm_keywords = ["确认", "可以", "没问题", "ok", "OK", "好的", "通过", "继续"]
    return any(k in msg for k in confirm_keywords) and not _is_add(msg) and not _is_remove(msg)


def _is_remove(msg: str) -> bool:
    remove_keywords = ["排除", "去掉", "删除", "不要", "移除"]
    return any(k in msg for k in remove_keywords)


def _is_add(msg: str) -> bool:
    add_keywords = ["补充", "添加", "加上", "再找", "还有"]
    return any(k in msg for k in add_keywords)


def _extract_remove_indices(msg: str, total: int) -> List[int]:
    """提取用户要排除的法条索引"""
    # 匹配数字
    numbers = re.findall(r'\d+', msg)
    indices = []
    for n in numbers:
        idx = int(n) - 1  # 用户输入是 1-based
        if 0 <= idx < total:
            indices.append(idx)
    return indices


def _extract_add_queries(msg: str) -> List[str]:
    """提取用户补充的检索关键词"""
    # 去掉常见前缀
    prefixes = ["补充", "添加", "加上", "再找", "还有", "搜索", "检索"]
    result = msg
    for p in prefixes:
        result = result.replace(p, "")

    # 按逗号、顿号分割
    queries = re.split(r'[,，、；;]', result)
    return [q.strip() for q in queries if q.strip() and len(q.strip()) > 1]



# """
# 法条确认节点（Human-in-the-Loop）
#
# 职责：
# - 用户确认 → 进入案例检索
# - 用户要求补充 → 追加检索
# - 用户要求排除 → 移除指定法条
# """
# import re
# from typing import Dict, List
#
# from app.core.logging import get_logger
# from app.core.tracing import trace_agent_node
# from app.rag.retriever import Retriever
# from app.agents.state import GraphState, AgentPhase
#
# logger = get_logger("statute_confirm_node")
#
# CONFIRM_KEYWORDS = ["确认", "没问题", "可以", "ok", "OK", "好的", "确定", "就这些"]
#
#
# @trace_agent_node("statute_confirm")
# async def statute_confirm_node(state: GraphState) -> Dict:
#     """
#     法条确认节点
#
#     判断用户意图：
#     1. 确认 → 进入案例检索
#     2. 补充检索 → 追加检索结果
#     3. 排除法条 → 移除指定法条
#     """
#     messages = state.get("messages", [])
#     retrieved_statutes = state.get("retrieved_statutes", [])
#
#     # auto_mode 下自动跳过确认
#     if state.get("statutes_auto_confirm") or state.get("auto_mode"):
#         logger.info("自动模式，跳过法条确认")
#         return {
#             "statutes_confirmed": True,
#             "current_phase": AgentPhase.CASE_SEARCH.value,
#             "next_action": "case_search",
#         }
#
#     # 获取用户最新消息
#     user_messages = [m for m in messages if m["role"] == "user"]
#     if not user_messages:
#         return {"next_action": "wait_user_input"}
#
#     latest_msg = user_messages[-1]["content"].strip()
#
#     # 判断意图
#     if _is_confirmation(latest_msg):
#         # 确认
#         logger.info("用户确认法条", count=len(retrieved_statutes))
#         confirm_response = "✅ 法条已确认！现在为您检索相关案例，请稍候..."
#
#         return {
#             "messages": messages + [{"role": "assistant", "content": confirm_response, "timestamp": None}],
#             "statutes_confirmed": True,
#             "current_phase": AgentPhase.CASE_SEARCH.value,
#             "next_action": "case_search",
#         }
#
#     elif _is_removal_request(latest_msg):
#         # 排除法条
#         indices_to_remove = _extract_removal_indices(latest_msg)
#         updated_statutes, removed_names = _remove_statutes(retrieved_statutes, indices_to_remove)
#
#         response = f"已移除以下法条：{', '.join(removed_names)}\n\n当前剩余 {len(updated_statutes)} 条法条。请确认或继续调整。"
#
#         # 记录用户排除的索引
#         user_removed = state.get("statutes_user_removed", [])
#         user_removed.extend(indices_to_remove)
#
#         return {
#             "messages": messages + [{"role": "assistant", "content": response, "timestamp": None}],
#             "retrieved_statutes": updated_statutes,
#             "statutes_user_removed": user_removed,
#             "next_action": "wait_user_input",
#         }
#
#     else:
#         # 当作补充检索请求
#         logger.info("用户要求补充检索", query=latest_msg[:50])
#         additional_results = await _additional_search(latest_msg, retrieved_statutes)
#
#         if additional_results:
#             # 合并结果
#             merged = retrieved_statutes + additional_results
#             response = f"已补充检索到 {len(additional_results)} 条相关法条：\n\n"
#             for i, s in enumerate(additional_results, len(retrieved_statutes) + 1):
#                 response += f"**{i}. 《{s['law_name']}》{s['article_number']}**\n"
#                 response += f"   {s['content'][:100]}...\n\n"
#             response += "请确认或继续调整。"
#
#             # 记录用户添加的查询
#             user_added = state.get("statutes_user_added", [])
#             user_added.append(latest_msg)
#
#             return {
#                 "messages": messages + [{"role": "assistant", "content": response, "timestamp": None}],
#                 "retrieved_statutes": merged,
#                 "statutes_user_added": user_added,
#                 "next_action": "wait_user_input",
#             }
#         else:
#             response = "未找到更多相关法条。请确认当前结果或换个方向描述。"
#             return {
#                 "messages": messages + [{"role": "assistant", "content": response, "timestamp": None}],
#                 "next_action": "wait_user_input",
#             }
#
#
# async def _additional_search(query: str, existing: List[Dict]) -> List[Dict]:
#     """补充检索"""
#     retriever = Retriever()
#     results = retriever.search(query, top_k=5)
#
#     # 去重（排除已有的）
#     existing_keys = {f"{s['law_name']}:{s['article_number']}" for s in existing}
#     new_results = []
#     for r in results:
#         key = f"{r.law_name}:{r.article_number}"
#         if key not in existing_keys:
#             new_results.append({
#                 "article_number": r.article_number,
#                 "content": r.content,
#                 "law_name": r.law_name,
#                 "score": r.score,
#                 "source": r.source,
#             })
#
#     return new_results
#
#
# def _is_confirmation(text: str) -> bool:
#     """判断是否为确认"""
#     text_lower = text.lower().strip()
#     if len(text_lower) <= 20:
#         return any(kw in text_lower for kw in CONFIRM_KEYWORDS)
#     return False
#
#
# def _is_removal_request(text: str) -> bool:
#     """判断是否为排除请求"""
#     removal_patterns = ["去掉", "删除", "移除", "不要", "排除", "不相关"]
#     return any(p in text for p in removal_patterns)
#
#
# def _extract_removal_indices(text: str) -> List[int]:
#     """从文本中提取要排除的法条编号"""
#     # 匹配 "第1条"、"第3条"、"1"、"3" 等
#     numbers = re.findall(r'第?(\d+)条?', text)
#     # 转为 0-based index
#     return [int(n) - 1 for n in numbers if n.isdigit()]
#
#
# def _remove_statutes(statutes: List[Dict], indices: List[int]) -> tuple:
#     """移除指定索引的法条"""
#     removed_names = []
#     updated = []
#     for i, s in enumerate(statutes):
#         if i in indices:
#             removed_names.append(f"《{s['law_name']}》{s['article_number']}")
#         else:
#             updated.append(s)
#     return updated, removed_names