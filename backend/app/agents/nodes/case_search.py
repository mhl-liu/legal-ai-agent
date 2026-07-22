"""
案例检索节点

职责：
1. 根据案情 + 已检索法条，生成案例检索 query
2. 在案例库中检索相似案例
3. 评估案例相关性
4. 生成案例摘要供用户确认

输入：structured_case, retrieved_statutes
输出：retrieved_cases, next_action → human_confirm
"""
import json
from typing import Dict, List

from app.core.logging import get_logger
from app.core.tracing import trace_agent_node
from app.llm import get_llm
from app.rag.case_vector_store import CaseVectorStore
from app.agents.state import GraphState
from app.agents.prompts.case_prompts import (
    CASE_QUERY_PROMPT,
    CASE_RELEVANCE_PROMPT,
    CASE_SUMMARY_PROMPT,
)
from app.agents.nodes.document_generation import _safe_json_parse

logger = get_logger("case_search_node")


@trace_agent_node("case_search")
async def case_search_node(state: GraphState) -> Dict:
    """案例检索节点"""
    llm = get_llm("case_search")

    structured_case = state.get("structured_case")
    retrieved_statutes = state.get("retrieved_statutes", [])

    # 幂等守卫：已有检索结果且非补充检索模式时跳过
    existing_cases = state.get("retrieved_cases", [])
    is_supplement = state.get("next_action") == "retry_case_search"
    if existing_cases and not is_supplement:
        logger.info("案例检索已执行过，跳过重检索", count=len(existing_cases))
        return {
            "retrieved_cases": existing_cases,
            "current_phase": "case_search",
            "next_action": "case_confirm",
        }

    # 检查前置条件
    if not structured_case:
        raw = state.get("raw_case_description", "")
        if not raw:
            user_msgs = [m for m in messages if m.get("role") == "user"]
            raw = user_msgs[-1].get("content", "") if user_msgs else ""
        if raw.strip():
            structured_case = {
                "summary": raw.strip(),
                "case_type": "未分类",
                "key_facts": [],
                "parties": {},
            }
        else:
            logger.warning("无案情信息，无法检索案例")
            return {
                "retrieved_cases": [],
                "current_phase": "case_search",
                "next_action": "skip_to_document",
            }

    case_summary = structured_case.get("summary", "")
    case_type = structured_case.get("case_type", "未分类")

    # 格式化已检索法条
    statutes_text = ""
    if retrieved_statutes:
        statutes_text = "\n".join(
            f"- {s.get('article_number', '')}: {s.get('content', '')[:100]}"
            for s in retrieved_statutes[:5]
        )

    logger.info(
        "开始案例检索",
        case_type=case_type,
        statutes_count=len(retrieved_statutes),
        session_id=state.get("session_id"),
    )

    # Step 1: 生成检索 query
    queries = await _generate_queries(llm, case_summary, case_type, statutes_text)

    # Step 2: 检索案例
    raw_cases = await _search_cases(queries, case_summary)

    # Step 3: 评估相关性 + 生成摘要
    evaluated_cases = await _evaluate_cases(llm, case_summary, raw_cases)

    # Step 4: 过滤低相关性案例
    relevant_cases = [c for c in evaluated_cases if c.get("relevance_score", 0) >= 0.5]

    logger.info(
        "案例检索完成",
        raw_count=len(raw_cases),
        relevant_count=len(relevant_cases),
    )

    # 生成确认消息
    confirm_msg = _format_case_confirm_message(relevant_cases)

    messages = state.get("messages", [])
    token_usage = state.get("token_usage", {})

    return {
        "messages": messages + [{"role": "assistant", "content": confirm_msg, "timestamp": None}],
        "retrieved_cases": relevant_cases,
        "current_phase": "case_search",
        "next_action": "human_confirm",
        "token_usage": token_usage,
    }


async def _generate_queries(
    llm, case_summary: str, case_type: str, statutes_text: str
) -> List[str]:
    """生成案例检索 query"""
    prompt = CASE_QUERY_PROMPT.format(
        case_summary=case_summary,
        case_type=case_type,
        statutes=statutes_text or "暂无",
    )

    try:
        response = await llm.chat([
            {"role": "system", "content": "你是法律案例检索专家，严格 JSON 输出。"},
            {"role": "user", "content": prompt},
        ], temperature=0.5, max_tokens=300, json_mode=True)

        result = _safe_json_parse(response.content)
        queries = result.get("queries", []) if result else []
        # 清洗 query：去除空串、过长截断
        queries = [q.strip()[:200] for q in queries if q and q.strip()]
        if not queries:
            raise ValueError("LLM 返回空 queries 列表")
        logger.debug("案例检索 query 生成", count=len(queries))
        return queries

    except Exception as e:
        logger.warning("Query 生成失败，使用案情摘要", error=str(e))
        # 案情摘要本身也可以作为检索 query（即使不是最优 query）
        if case_summary and case_summary.strip():
            return [case_summary.strip()[:500]]
        # 兜底：用案件类型 + 简短描述
        fallback = f"{case_type} 案件 法律纠纷"
        return [fallback]


async def _search_cases(queries: List[str], case_summary: str) -> List[Dict]:
    """在案例库中检索"""
    store = CaseVectorStore()

    all_results = []
    seen_case_ids = set()

    # 用 search_similar_cases 做综合搜索
    similar = store.search_similar_cases(case_summary, top_k=5)
    for r in similar:
        case_id = r.get("case_id", "")
        if case_id not in seen_case_ids:
            seen_case_ids.add(case_id)
            all_results.append(r)

    # 用每个 query 补充搜索
    for query in queries:
        results = store.search(query=query, top_k=3)
        for r in results:
            case_id = r.get("case_id", "")
            if case_id not in seen_case_ids:
                seen_case_ids.add(case_id)
                all_results.append(r)

    logger.debug("案例检索原始结果", total=len(all_results))
    return all_results[:10]  # 最多取 10 个候选


async def _evaluate_cases(llm, case_summary: str, cases: List[Dict]) -> List[Dict]:
    """评估案例相关性"""
    import asyncio

    evaluated = []

    for case in cases:
        case_info = (
            f"标题：{case.get('title', '')}\n"
            f"案号：{case.get('case_number', '')}\n"
            f"关键词：{case.get('keywords', '')}\n"
            f"内容：{case.get('content', '')[:500]}"
        )

        prompt = CASE_RELEVANCE_PROMPT.format(
            case_summary=case_summary,
            case_info=case_info,
        )

        try:
            response = await llm.chat([
                {"role": "system", "content": "你是法律案例分析专家，严格 JSON 输出。"},
                {"role": "user", "content": prompt},
            ], temperature=0.1, max_tokens=300, json_mode=True)

            result = _safe_json_parse(response.content)

            if result:
                evaluated.append({
                    **case,
                    "relevance_score": float(result.get("relevance_score", 0.5)),
                    "relevance_reason": result.get("relevance_reason", ""),
                    "reference_value": result.get("reference_value", ""),
                    "key_similarities": result.get("key_similarities", []),
                    "key_differences": result.get("key_differences", []),
                })
            else:
                raise ValueError("JSON 解析返回空")

        except Exception as e:
            logger.warning("案例评估失败", title=case.get("title", "")[:20], error=str(e))
            evaluated.append({
                **case,
                "relevance_score": case.get("score", 0.5),
                "relevance_reason": "评估失败，按检索分数排序",
                "reference_value": "",
                "key_similarities": [],
                "key_differences": [],
            })

        # Rate limit
        await asyncio.sleep(1)

    # 按相关性排序
    evaluated.sort(key=lambda x: x.get("relevance_score", 0), reverse=True)
    return evaluated


def _format_case_confirm_message(cases: List[Dict]) -> str:
    """格式化案例确认消息"""
    if not cases:
        msg = "📂 **相关案例检索**\n\n"
        msg += "未找到高度相关的参考案例。系统将基于法条直接生成法律意见。\n\n"
        msg += "---\n"
        msg += "是否继续生成法律文书？回复\"确认\"继续，或告诉我您想补充的信息。"
        return msg

    msg = "📂 **相关案例检索结果**\n\n"
    msg += f"共找到 **{len(cases)}** 个相关参考案例：\n\n"

    for i, case in enumerate(cases, 1):
        msg += f"### 案例 {i}：{case.get('title', '未知')}\n"
        if case.get("case_number"):
            msg += f"- **案号：** {case['case_number']}\n"
        if case.get("keywords"):
            msg += f"- **关键词：** {case['keywords']}\n"
        msg += f"- **相关度：** {case.get('relevance_score', 0):.0%}\n"
        if case.get("relevance_reason"):
            msg += f"- **关联说明：** {case['relevance_reason']}\n"
        if case.get("reference_value"):
            msg += f"- **参考价值：** {case['reference_value']}\n"
        if case.get("key_similarities"):
            msg += f"- **相似点：** {'；'.join(case['key_similarities'])}\n"
        msg += "\n"

    msg += "---\n"
    msg += "请确认以上案例是否有参考价值？\n"
    msg += "- 回复\"确认\"继续生成法律文书\n"
    msg += "- 回复\"重新检索\"并补充关键词\n"
    msg += "- 回复\"跳过\"不使用案例参考"

    return msg
























# """
# 案例检索 Agent 节点
#
# 职责：
# 1. 基于案情描述，从案例库中检索相似案例
# 2. 用 LLM 分析检索到的案例与当前案情的关联性
# 3. 提取裁判要旨、适用法条、胜诉率预估
# 4. 输出结构化的案例分析结果
#
# 调用链：
#     case_description → case_vector_store.search → LLM 分析 → 结构化输出
# """
# import json
# import re
# from typing import List, Dict
#
# from app.llm.factory1 import get_llm
# from app.llm.base1 import Message
#
#
# # 全局案例检索器实例
# _case_store_instance = None
#
#
# def get_case_store():
#     """获取案例向量库实例（单例）"""
#     global _case_store_instance
#     if _case_store_instance is None:
#         from app.rag.case_vector_store import CaseVectorStore
#         _case_store_instance = CaseVectorStore()
#         print("✓ CaseVectorStore initialized")
#     return _case_store_instance
#
#
# async def case_search_node(state: dict) -> dict:
#     """
#     案例检索节点
#
#     输入：
#         - professional_description: 专业化案情描述
#         - structured_case: 结构化案情
#         - retrieved_statutes: 已检索到的法条（用于交叉验证）
#
#     输出：
#         - retrieved_cases: 结构化的案例分析结果列表
#
#     流程：
#         1. 向量检索相似案例
#         2. LLM 分析案例与当前案情的关联性
#         3. 提取关键信息，输出结构化结果
#     """
#     case_desc = state.get("professional_description", "")
#     structured = state.get("structured_case", {})
#     statutes = state.get("retrieved_statutes", [])
#
#     # 如果没有专业描述，用原始输入
#     if not case_desc:
#         messages = state.get("messages", [])
#         for msg in reversed(messages):
#             if isinstance(msg, dict) and msg.get("role") == "user":
#                 case_desc = msg.get("content", "")
#                 break
#
#     # Step 1: 向量检索相似案例
#     case_store = get_case_store()
#     search_results = case_store.search_similar_cases(
#         case_description=case_desc,
#         top_k=5,
#     )
#
#     if not search_results:
#         # 案例库为空或没有匹配结果
#         return {
#             "retrieved_cases": [],
#             "current_phase": "case_search",
#             "messages": [{
#                 "role": "assistant",
#                 "content": "📋 案例库中暂未找到高度相似的案例，将基于法条直接生成法律意见。"
#             }],
#         }
#
#     # Step 2: LLM 分析案例关联性
#     llm = get_llm()
#
#     # 构建已检索法条的摘要
#     statutes_summary = ""
#     if statutes:
#         statutes_summary = "".join([
#             f"- {s.get('metadata', {}).get('article_number', '')}: {s.get('content', '')[:80]}"
#             for s in statutes[:5]
#         ])
#
#     # 构建检索到的案例文本
#     cases_text = ""
#     for i, case in enumerate(search_results[:3], 1):
#         cases_text += f"""
#             --- 案例 {i} ---
#             案例编号：{case.get('case_number', '未知')}
#             案例标题：{case.get('title', '未知')}
#             关键词：{case.get('keywords', '')}
#             相关法条：{case.get('related_laws', '')}
#             内容摘要：{case.get('content', '')[:600]}
#             相似度分数：{case.get('score', 0):.4f}
#             """
#
#     analysis_prompt = f"""你是一位资深法律研究员。请分析以下检索到的案例与当前案情的关联性。
#
#                         ## 当前案情
#                         {case_desc[:800]}
#
#                         ## 已匹配的法条
#                         {statutes_summary if statutes_summary else "暂无"}
#
#                         ## 检索到的相似案例
#                         {cases_text}
#
#                         ## 请输出 JSON 格式的分析结果
#
#                         对每个案例分析以下内容：
#                         ```json
#                         [
#                           {{
#                             "case_number": "案例编号",
#                             "title": "案例标题",
#                             "relevance_score": 0.85,
#                             "relevance_reason": "与当前案情的关联点说明",
#                             "key_ruling_points": ["裁判要旨1", "裁判要旨2"],
#                             "applicable_to_current": "对当前案情的参考价值说明",
#                             "similar_aspects": ["相似点1", "相似点2"],
#                             "different_aspects": ["不同点1"],
#                             "predicted_outcome": "基于此案例的预测结果",
#                             "win_rate_reference": "参考胜诉率（如 70%-80%）"
#                           }}
#                         ]
#
#                         请严格输出 JSON 数组，不要有其他内容。"""
#
#     response = await llm.chat(
#         messages=[Message(role="user", content=analysis_prompt)],
#         temperature=0.3,
#     )
#
#     # Step 3: 解析 LLM 输出
#     try:
#         # 提取 JSON
#         json_match = re.search(r'\[.*\]', response.content, re.DOTALL)
#         if json_match:
#             analyzed_cases = json.loads(json_match.group())
#         else:
#             analyzed_cases = []
#     except (json.JSONDecodeError, AttributeError):
#         # 解析失败，构建基础结果
#         analyzed_cases = [{
#             "case_number": case.get("case_number", "未知"),
#             "title": case.get("title", "未知"),
#             "relevance_score": case.get("score", 0),
#             "content_summary": case.get("content", "")[:200],
#             "analysis_raw": response.content[:500],
#         } for case in search_results[:3]]
#
#     # 合并检索元数据
#     for i, case_analysis in enumerate(analyzed_cases):
#         if i < len(search_results):
#             case_analysis["vector_score"] = search_results[i].get("score", 0)
#             case_analysis["chunk_type"] = search_results[i].get("chunk_type", "")
#             case_analysis["source_keywords"] = search_results[i].get("keywords", "")
#
#     # Token 统计
#     token_usage = state.get("token_usage", {}) or {}
#     if hasattr(response, 'token_usage') and response.token_usage:
#         token_usage["case_search"] = (
#             token_usage.get("case_search", 0) + response.token_usage.total_tokens
#         )
#
#     return {
#         "retrieved_cases": analyzed_cases,
#         "current_phase": "case_search",
#         "token_usage": token_usage,
#         "messages": [{
#             "role": "assistant",
#             "content": f"📋 已检索到 {len(analyzed_cases)} 个相关案例并完成分析，正在生成法律意见..."
#         }],
#     }

