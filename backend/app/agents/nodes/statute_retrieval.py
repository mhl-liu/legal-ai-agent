"""
法条检索节点

职责：
1. 根据 structured_case 生成多个检索 query
2. 对每个 query 执行混合检索
3. 合并去重 + LLM 相关性筛选
4. 输出格式化的法条列表供用户确认
"""
import json
from typing import Dict, List

from app.core.logging import get_logger
from app.core.tracing import trace_agent_node
from app.llm import get_llm
from app.rag.retriever import Retriever
from app.agents.state import GraphState, AgentPhase
from app.agents.prompts.statute_prompts import (
    QUERY_GENERATION_PROMPT,
    STATUTE_RELEVANCE_PROMPT,
    STATUTE_DISPLAY_TEMPLATE,
    QUERY_GENERATION_EXPECTED_SCHEMA,
    STATUTE_RELEVANCE_EXPECTED_SCHEMA,
)

logger = get_logger("statute_retrieval_node")

# 生成检索 query 的 token 预算。
# 原值 500 对推理模型（如 groq openai/gpt-oss-120b）过小，
# 推理过程会耗尽预算导致空 completion / JSON 校验失败，因此提高到 1500。
QUERY_GEN_MAX_TOKENS = 1500
RELEVANCE_MAX_TOKENS = 800


def _parse_json_lenient(content: str) -> dict:
    """
    尽量从 LLM 文本中解析出 JSON 对象。

    先直接 json.loads；失败则截取第一个 '{' 到最后一个 '}' 再试。
    解析失败抛出 json.JSONDecodeError，由调用方处理回退。
    """
    text = (content or "").strip()
    if not text:
        raise json.JSONDecodeError("empty content", "", 0)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}") + 1
        if start != -1 and end > start:
            return json.loads(text[start:end])
        raise


@trace_agent_node("statute_retrieval")
async def statute_retrieval_node(state: GraphState) -> Dict:
    """
    法条检索节点

    流程：
    1. 幂等守卫：已有检索结果且非补充检索模式时直接跳过
    2. 从 structured_case 提取信息
    3. LLM 生成多个检索 query
    4. 混合检索（语义 + BM25 + RRF）
    5. LLM 相关性筛选
    6. 格式化输出
    """
    llm = get_llm("statute")
    messages = state.get("messages", [])
    structured_case = state.get("structured_case", {})

    # 幂等守卫：已有检索结果且非补充检索模式时跳过
    existing_statutes = state.get("retrieved_statutes", [])
    is_supplement = state.get("next_action") == "retry_statute_with_supplement"
    if existing_statutes and not is_supplement:
        logger.info("法条检索已执行过，跳过重检索", count=len(existing_statutes))
        return {
            "current_phase": AgentPhase.STATUTE_RETRIEVAL.value,
            "next_action": "statute_confirm",
        }

    if not structured_case:
        raw = state.get("raw_case_description", "")
        if not raw and messages:
            raw = messages[-1].get("content", "") or ""
        if raw:
            structured_case = {"summary": raw, "key_facts": [], "parties": {}}
            logger.info("structured_case 缺失，从 raw_case_description 重建")
        else:
            logger.warning("无案情信息，无法检索")
            return {
                "error": "案情信息为空，请先完成案情采集",
                "next_action": "skip_to_document",
            }

    # ============================================================
    # Step 1: 生成检索 query
    # ============================================================
    queries = await _generate_queries(llm, structured_case)
    logger.info("检索 query 生成", count=len(queries))

    # ============================================================
    # Step 2: 执行混合检索
    # ============================================================
    retriever = Retriever()
    all_results = []
    seen_articles = set()  # 去重

    for query in queries:
        results = await retriever.async_search(query, top_k=5)
        for r in results:
            # 用 law_name + article_number 去重
            key = f"{r.law_name}:{r.article_number}"
            if key not in seen_articles:
                seen_articles.add(key)
                all_results.append({
                    "article_number": r.article_number,
                    "content": r.content,
                    "law_name": r.law_name,
                    "score": r.score,
                    "source": r.source,
                })

    logger.info("检索完成", total_results=len(all_results))

    # ============================================================
    # Step 2.5: 过滤低相关度法条（得分 < 0.7 不展示给用户）
    # ============================================================
    STATUTE_SCORE_THRESHOLD = 0.7
    before_filter = len(all_results)
    all_results = [r for r in all_results if r.get("score", 0) >= STATUTE_SCORE_THRESHOLD]
    logger.info(
        "低相关度法条过滤",
        threshold=STATUTE_SCORE_THRESHOLD,
        before=before_filter,
        after=len(all_results),
    )

    # ============================================================
    # Step 3: LLM 相关性筛选（可选，结果多时启用）
    # ============================================================
    # if len(all_results) > 10:
    #     all_results = await _filter_by_relevance(llm, structured_case, all_results)
    #     logger.info("相关性筛选后", remaining=len(all_results))
    # else:
    #     # 按 score 排序取 top 10
    #     all_results = sorted(all_results, key=lambda x: x["score"], reverse=True)[:10]

    # ============================================================
    # Step 4: 格式化输出
    # ============================================================
    display_msg = _format_statute_display(all_results)

    # 更新 token 统计
    token_usage = state.get("token_usage", {})
    token_usage["statute"] = token_usage.get("statute", 0)

    return {
        "messages": messages + [{"role": "assistant", "content": display_msg, "timestamp": None}],
        "retrieved_statutes": all_results,
        "statute_query": " | ".join(queries),
        "current_phase": AgentPhase.STATUTE_RETRIEVAL.value,
        "next_action": "statute_confirm",
        "token_usage": token_usage,
    }


async def _generate_queries(llm, structured_case: dict) -> List[str]:
    """用 LLM 生成检索 query（带完整日志与健壮的错误处理）"""
    summary = structured_case.get("summary", "")
    case_type = structured_case.get("case_type", "")
    key_facts = "\n".join(f"- {f}" for f in structured_case.get("key_facts", []))

    # 确定性回退 query：即使 LLM 失败也能保证检索继续进行
    fallback_queries = [q for q in [summary[:100], case_type] if q]
    if not fallback_queries:
        fallback_queries = ["法律纠纷"]

    prompt = QUERY_GENERATION_PROMPT.format(
        summary=summary,
        case_type=case_type,
        key_facts=key_facts,
    )

    # --- LLM 调用前日志：prompt + 期望 schema ---
    logger.info(
        "生成检索 query - LLM 调用前",
        prompt=prompt,
        expected_schema=json.dumps(QUERY_GENERATION_EXPECTED_SCHEMA, ensure_ascii=False),
        max_tokens=QUERY_GEN_MAX_TOKENS,
    )

    try:
        response = await llm.chat([
            {"role": "system", "content": "你是法律检索专家，请严格以 JSON 格式输出。"},
            {"role": "user", "content": prompt},
        ], temperature=0.3, max_tokens=QUERY_GEN_MAX_TOKENS, json_mode=True)
    except Exception as e:
        # API 层错误（如 Groq json_validate_failed 400、超时等）
        logger.error(
            "生成检索 query - LLM 调用失败，使用回退 query",
            error=str(e)[:300],
            fallback_queries=fallback_queries,
        )
        return fallback_queries

    # --- LLM 调用后日志：原始响应 ---
    logger.info(
        "生成检索 query - LLM 调用后",
        raw_response=(response.content or "")[:1000],
        total_tokens=response.total_tokens,
    )

    try:
        result = _parse_json_lenient(response.content)
        queries = result.get("queries", []) or []
        # 只保留非空字符串
        queries = [str(q).strip() for q in queries if str(q).strip()]
        # --- 解析后日志 ---
        logger.info(
            "生成检索 query - 解析成功",
            parsed_queries=queries,
            reasoning=result.get("reasoning", ""),
        )
        return queries if queries else fallback_queries
    except json.JSONDecodeError:
        logger.warning(
            "生成检索 query - JSON 解析失败，使用回退 query",
            raw_response=(response.content or "")[:500],
            fallback_queries=fallback_queries,
        )
        return fallback_queries


async def _filter_by_relevance(
    llm, structured_case: dict, results: List[Dict]
) -> List[Dict]:
    """用 LLM 筛选相关法条（结果多时使用，带日志与健壮错误处理）"""
    summary = structured_case.get("summary", "")
    filtered = []

    for statute in results:
        prompt = STATUTE_RELEVANCE_PROMPT.format(
            summary=summary,
            statute_content=statute["content"][:200],
        )

        # --- LLM 调用前日志 ---
        logger.debug(
            "法条相关性筛选 - LLM 调用前",
            statute=f"{statute.get('law_name', '')}:{statute.get('article_number', '')}",
            expected_schema=json.dumps(STATUTE_RELEVANCE_EXPECTED_SCHEMA, ensure_ascii=False),
        )

        try:
            response = await llm.chat([
                {"role": "system", "content": "你是法律专家，请严格以 JSON 格式输出。"},
                {"role": "user", "content": prompt},
            ], temperature=0.1, max_tokens=RELEVANCE_MAX_TOKENS, json_mode=True)
        except Exception as e:
            # 单条筛选调用失败：保守保留该法条，不中断整体流程
            logger.warning(
                "法条相关性筛选 - LLM 调用失败，保留该法条",
                error=str(e)[:200],
            )
            filtered.append(statute)
            continue

        logger.debug(
            "法条相关性筛选 - LLM 调用后",
            raw_response=(response.content or "")[:300],
        )

        try:
            result = _parse_json_lenient(response.content)
            if result.get("relevant", False):
                statute["relevance_reason"] = result.get("application", "")
                statute["relevance_score"] = result.get("relevance_score", 50)
                filtered.append(statute)
        except json.JSONDecodeError:
            # 解析失败的保留
            logger.debug("法条相关性筛选 - JSON 解析失败，保留该法条")
            filtered.append(statute)

    # 按相关性分数排序
    filtered.sort(key=lambda x: x.get("relevance_score", 0), reverse=True)
    return filtered[:10]


def _format_statute_display(statutes: List[Dict]) -> str:
    """格式化法条展示"""
    if not statutes:
        return "未检索到相关法条，请补充案情描述或调整检索方向。"

    statute_lines = []
    for i, s in enumerate(statutes, 1):
        line = f"**{i}. 《{s['law_name']}》{s['article_number']}**\n"
        # 内容截取前 150 字
        content = s["content"]
        if len(content) > 150:
            content = content[:150] + "..."
        line += f"   {content}\n"
        if s.get("relevance_reason"):
            line += f"   *适用说明：{s['relevance_reason']}*\n"
        statute_lines.append(line)

    statute_list = "\n".join(statute_lines)

    return STATUTE_DISPLAY_TEMPLATE.format(statute_list=statute_list)