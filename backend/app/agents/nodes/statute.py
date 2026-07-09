# """法条检索 Agent 节点 (Phase 2 完整实现)"""
# import json
#
# from app.agents.state import AgentState, AgentPhase
#
#
# async def statute_retrieval_node(state: AgentState) -> dict:
#     """混合检索: 语义(Milvus) + BM25(ES) → RRF → Rerank"""
#     # return {
#     #     "current_phase": AgentPhase.STATUTE_SEARCH,
#     #     "relevant_statutes": [],
#     #     "statute_retry_count": state.get("statute_retry_count", 0),
#     # }
#     """
#     法条检索节点
#
#     行为：
#     1. 用 LLM 根据案情生成多个检索 query（多角度覆盖）
#     2. 对每个 query 执行混合检索（Milvus 向量 + BM25 关键词）
#     3. RRF 融合排序，去重
#     4. 返回 Top-K 相关法条
#
#     输入：structured_case, professional_description
#     输出：retrieved_statutes, statute_query
#     """
#     from app.rag.retriever2 import get_retriever
#     from app.llm.factory1 import get_llm
#     from app.llm.base1 import Message
#
#     llm = get_llm()
#
#     # Step 1: 用 LLM 生成多角度检索 query
#     case_desc = state.get("professional_description", "")
#     structured = state.get("structured_case", {})
#
#     query_gen_prompt = f"""基于以下案情，生成 3 个用于法条检索的查询语句。
#     每个查询应聚焦不同的法律争议点，使用法律术语。
#
#     案情描述：
#     {case_desc}
#
#     结构化信息：
#     {json.dumps(structured, ensure_ascii=False)}
#
#     请直接输出 3 个查询，每行一个，不要编号和其他内容："""
#
#     response = await llm.chat(
#         messages=[Message(role="user", content=query_gen_prompt)],
#         temperature=0.3,
#     )
#
#     queries = [q.strip() for q in response.content.strip().split("\n") if q.strip()]
#     if not queries:
#         queries = [case_desc[:200]]
#
#     # Step 2: 对每个 query 执行混合检索
#     retriever = get_retriever()
#     all_results = []
#     seen_ids = set()
#
#     for query in queries[:3]:
#         results = retriever.retrieve(query=query, top_k=15)
#         for r in results:
#             if r.article_id not in seen_ids:
#                 seen_ids.add(r.article_id)
#                 all_results.append({
#         "article_id": r.article_id,
#         "content": r.content,
#         "metadata": r.metadata,
#         "score": r.score,
#         "query": query,
#     })
#
#     # 按分数排序，取 Top 10
#     all_results.sort(key=lambda x: x["score"], reverse=True)
#     top_results = all_results[:10]
#
#     # 更新 token 统计
#     token_usage = state.get("token_usage", {}) or {}
#     if hasattr(response, 'token_usage') and response.token_usage:
#         token_usage["statute_query_gen"] = (
#                 token_usage.get("statute_query_gen", 0) + response.token_usage.total_tokens
#         )
#
#     return {
#         "retrieved_statutes": top_results,
#         "statute_query": "".join(queries),
#         "current_phase": "statute_retrieval",
#         "token_usage": token_usage,
#         "messages": [{
#         "role": "assistant",
#         "content": f"📜 已检索到 {len(top_results)} 条相关法条，正在匹配相关案例..."
#     }],
#     }
#
#
