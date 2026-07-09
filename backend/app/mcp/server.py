
"""
MCP Server 统一入口

支持两种启动模式：
1. stdio 模式：供本地 MCP Client 调用（如 Claude Desktop、Cursor）
2. SSE 模式：供远程 Agent 通过 HTTP 调用

启动方式：
    # stdio 模式
    python -m app.mcp.server --mode stdio

    # SSE 模式（HTTP，默认端口 8001）
    python -m app.mcp.server --mode sse --port 8001

注册的 Tools：
    - search_similar_cases: 搜索相似案例
    - get_case_detail: 获取案例详情
    - analyze_case_relevance: 分析案例关联性
    - search_law_statutes: 搜索法条（法条检索 MCP Tool）
"""
import argparse
import asyncio
from mcp.server import FastMCP
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent
import json
from typing import Optional


# 创建统一的 MCP Server
server = FastMCP("legal-ai-agent")


# ===== 案例检索 Tools =====

@server.tool()
async def search_similar_cases(
    case_description: str,
    top_k: int = 3,
    chunk_type: Optional[str] = None,
) -> str:
    """
    根据案情描述搜索相似案例。

    Args:
        case_description: 案情描述文本
        top_k: 返回案例数量，默认 3
        chunk_type: 搜索类型（facts/ruling_points/ruling_reason/None=综合）

    Returns:
        JSON 格式的相似案例列表
    """
    from app.rag.case_vector_store import CaseVectorStore

    store = CaseVectorStore()

    if chunk_type:
        results = store.search(query=case_description, top_k=top_k, chunk_type=chunk_type)
    else:
        results = store.search_similar_cases(case_description=case_description, top_k=top_k)

    output = [{
        "case_number": r.get("case_number", ""),
        "title": r.get("title", ""),
        "keywords": r.get("keywords", ""),
        "related_laws": r.get("related_laws", ""),
        "relevance_score": round(r.get("score", 0), 4),
        "content_preview": r.get("content", "")[:500],
    } for r in results]

    return json.dumps(output, ensure_ascii=False, indent=2)


@server.tool()
async def get_case_detail(case_id: str) -> str:
    """
    根据案例 ID 获取完整案例信息。

    Args:
        case_id: 案例唯一标识（如 "guiding_279"）

    Returns:
        JSON 格式的完整案例信息
    """
    from app.rag.case_vector_store import CaseVectorStore

    store = CaseVectorStore()
    collection = store.collection

    results = collection.query(
        expr=f'case_id == "{case_id}"',
        output_fields=["case_id", "case_number", "title", "chunk_type", "keywords", "related_laws", "content"],
    )

    if not results:
        return json.dumps({"error": f"案例 {case_id} 未找到"}, ensure_ascii=False)

    case_info = {
        "case_id": case_id,
        "case_number": results[0].get("case_number", ""),
        "title": results[0].get("title", ""),
        "keywords": results[0].get("keywords", ""),
        "related_laws": results[0].get("related_laws", ""),
        "sections": {r.get("chunk_type", "unknown"): r.get("content", "") for r in results},
    }

    return json.dumps(case_info, ensure_ascii=False, indent=2)


@server.tool()
async def analyze_case_relevance(
    current_case_description: str,
    reference_case_id: str,
) -> str:
    """
    分析指定案例与当前案情的关联性。

    Args:
        current_case_description: 当前案情描述
        reference_case_id: 参考案例 ID

    Returns:
        JSON 格式的关联性分析（相似点、不同点、参考价值、预测结果）
    """
    from app.llm.factory1 import get_llm
    from app.llm.base1 import Message
    import re

    case_detail_json = await get_case_detail(reference_case_id)
    case_detail = json.loads(case_detail_json)

    if "error" in case_detail:
        return case_detail_json

    llm = get_llm()
    prompt = f"""分析参考案例与当前案情的关联性。

当前案情：{current_case_description[:600]}

参考案例：{case_detail.get('case_number', '')} - {case_detail.get('title', '')}
案情：{case_detail.get('sections', {}).get('facts', '')[:400]}
裁判要点：{case_detail.get('sections', {}).get('ruling_points', '')[:400]}

输出 JSON：
{{"relevance_score": 0.85, "similar_aspects": [...], "different_aspects": [...], "reference_value": "...", "predicted_outcome": "...", "suggested_strategy": "..."}}"""

    response = await llm.chat(messages=[Message(role="user", content=prompt)], temperature=0.3)

    try:
        json_match = re.search(r'\{.*\}', response.content, re.DOTALL)
        result = json.loads(json_match.group()) if json_match else {"raw": response.content}
    except (json.JSONDecodeError, AttributeError):
        result = {"raw_analysis": response.content}

    result["reference_case_id"] = reference_case_id
    return json.dumps(result, ensure_ascii=False, indent=2)


# ===== 法条检索 Tools =====

@server.tool()
async def search_law_statutes(
    query: str,
    top_k: int = 5,
    law_name: Optional[str] = None,
) -> str:
    """
    根据查询文本搜索相关法条（混合检索：向量 + BM25）。

    Args:
        query: 查询文本（案情描述或法律问题）
        top_k: 返回法条数量，默认 5
        law_name: 限定法律名称（如 "中华人民共和国民法典"）

    Returns:
        JSON 格式的相关法条列表
    """
    from app.rag.retriever2 import get_retriever

    retriever = get_retriever()
    results = retriever.retrieve(query=query, top_k=top_k, filter_law=law_name)

    output = [{
        "article_id": r.article_id,
        "article_number": r.metadata.get("article_number", ""),
        "full_path": r.metadata.get("full_path", ""),
        "content": r.content,
        "score": round(r.score, 4),
        "source": r.source,
    } for r in results]

    return json.dumps(output, ensure_ascii=False, indent=2)


# ===== 启动逻辑 =====

async def run_stdio():
    """stdio 模式启动"""
    await server.run_stdio_async()
    # async with stdio_server() as (read_stream, write_stream):
    #     await server.run(read_stream, write_stream, server.create_initialization_options())


async def run_sse(host: str = "0.0.0.0", port: int = 8001):
    """SSE 模式启动（HTTP）"""
    from mcp.server.sse import SseServerTransport
    from starlette.applications import Starlette
    from starlette.routing import Route, Mount
    import uvicorn

    sse = SseServerTransport("/messages/")

    async def handle_sse(request):
        async with sse.connect_sse(request.scope, request.receive, request._send) as streams:
            await server.run(streams[0], streams[1], server.create_initialization_options())

    starlette_app = Starlette(
        routes=[
            Route("/sse", endpoint=handle_sse),
            Mount("/messages/", app=sse.handle_post_message),
        ],
    )

    config = uvicorn.Config(starlette_app, host=host, port=port)
    server_instance = uvicorn.Server(config)
    print(f"🚀 MCP Server (SSE) running at http://{host}:{port}")
    print(f"   SSE endpoint: http://{host}:{port}/sse")
    print(f"   Tools: search_similar_cases, get_case_detail, analyze_case_relevance, search_law_statutes")
    await server_instance.serve()


def main():
    parser = argparse.ArgumentParser(description="Legal AI MCP Server")
    parser.add_argument("--mode", choices=["stdio", "sse"], default="stdio", help="启动模式")
    parser.add_argument("--host", default="0.0.0.0", help="SSE 模式监听地址")
    parser.add_argument("--port", type=int, default=8001, help="SSE 模式端口")
    args = parser.parse_args()

    if args.mode == "stdio":
        print("🚀 MCP Server (stdio) starting...")
        asyncio.run(run_stdio())
    else:
        asyncio.run(run_sse(host=args.host, port=args.port))


if __name__ == "__main__":
    main()












"""
MCP (Model Context Protocol) Server

将法律 AI Agent 的核心功能封装为 MCP Tools，
供其他 Agent 或 MCP Client 调用。

Tools:
- search_law_articles: 法条搜索
- analyze_case_facts: 案情分析
- get_legal_advice: 法律建议生成
"""
# from mcp.server import Server
# from mcp.server.stdio import stdio_server
# from mcp.types import Tool, TextContent
# import json
# from typing import Any

# 创建 MCP Server 实例
# app = Server("legal-ai-mcp")


# @app.list_tools()
# async def list_tools() -> list[Tool]:
#     """列出所有可用的 MCP Tools"""
#     return [
#         Tool(
#             name="search_law_articles",
#             description="搜索中国法律条文。输入案情描述或法律问题，返回相关法条。支持民法典、刑法等。",
#             inputSchema={
#                 "type": "object",
#                 "properties": {
#                     "query": {
#                         "type": "string",
#                         "description": "搜索查询，可以是案情描述、法律问题或关键词"
#                     },
#                     "law_name": {
#                         "type": "string",
#                         "description": "限定搜索的法律名称，如'中华人民共和国民法典'",
#                         "default": None
#                     },
#                     "top_k": {
#                         "type": "integer",
#                         "description": "返回结果数量",
#                         "default": 5
#                     }
#                 },
#                 "required": ["query"]
#             }
#         ),
#         Tool(
#             name="analyze_case_facts",
#             description="分析案情事实，提取关键法律要素（当事人、法律关系、争议焦点等）",
#             inputSchema={
#                 "type": "object",
#                 "properties": {
#                     "case_description": {
#                         "type": "string",
#                         "description": "案情描述文本"
#                     }
#                 },
#                 "required": ["case_description"]
#             }
#         ),
#         Tool(
#             name="get_legal_advice",
#             description="基于案情和相关法条，生成法律分析意见",
#             inputSchema={
#                 "type": "object",
#                 "properties": {
#                     "case_facts": {
#                         "type": "string",
#                         "description": "结构化的案情事实"
#                     },
#                     "relevant_articles": {
#                         "type": "array",
#                         "items": {"type": "string"},
#                         "description": "相关法条列表"
#                     }
#                 },
#                 "required": ["case_facts", "relevant_articles"]
#             }
#         ),
#     ]
#
#
# @app.call_tool()
# async def call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent]:
#     """处理 Tool 调用"""
#
#     if name == "search_law_articles":
#         # 延迟导入避免循环依赖
#         from app.rag.retriever import HybridRetriever
#         from app.rag.retriever import get_retriever
#
#         retriever = get_retriever()
#         results = retriever.retrieve(
#             query=arguments["query"],
#             top_k=arguments.get("top_k", 5),
#             filter_law=arguments.get("law_name"),
#         )
#
#         formatted = []
#         for r in results:
#             formatted.append({
#                 "article": r.metadata.get("article_number", ""),
#                 "law": r.metadata.get("law_name", ""),
#                 "content": r.content,
#                 "relevance_score": round(r.score, 4),
#                 "path": r.metadata.get("full_path", ""),
#             })
#
#         return [TextContent(
#             type="text",
#             text=json.dumps(formatted, ensure_ascii=False, indent=2)
#         )]
#
#     elif name == "analyze_case_facts":
#         from app.llm.factory import get_llm
#         from app.llm.base import Message
#
#         llm = get_llm()
#         messages = [
#             Message(role="system", content="你是一位专业的法律分析助手。请分析以下案情，提取关键法律要素："
#                     "1. 当事人及其关系"
#                     "2. 案件类型（民事/刑事/行政）"
#                     "3. 关键事实"
#                     "4. 法律关系"
#                     "5. 争议焦点"
#                     "6. 可能适用的法律领域"
#                     "请以 JSON 格式输出。"),
#             Message(role="user", content=arguments["case_description"])
#         ]
#
#         response = await llm.chat(messages, temperature=0.3)
#         return [TextContent(type="text", text=response.content)]
#
#     elif name == "get_legal_advice":
#         from app.llm.factory import get_llm
#         from app.llm.base import Message
#
#         llm = get_llm()
#         articles_text = "".join(arguments["relevant_articles"])
#
#         messages = [
#         Message(role="system", content="你是一位资深法律顾问。基于提供的案情事实和相关法条，给出专业的法律分析意见。请包含："
#                 "1. 法律关系分析"
#                 "2. 各方权利义务"
#                 "3. 法律适用分析（引用具体条文）"
#                 "4. 可能的法律后果"
#                 "5. 建议的解决方案"),
#         Message(role="user", content=f"""案情事实：{arguments["case_facts"]} 相关法条：{articles_text} 请给出法律分析意见。""")
#     ]
#
#         response = await llm.chat(messages, temperature=0.5)
#
#         return [TextContent(type="text", text=response.content)]
#
#     else:
#         return [TextContent(type="text", text=f"Unknown tool: {name}")]
#
#
# async def run_mcp_server():
#     """启动 MCP Server（stdio 模式）"""
#     async with stdio_server() as (read_stream, write_stream):
#         await app.run(read_stream, write_stream, app.create_initialization_options())
#
