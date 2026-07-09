
"""
案例检索 MCP Tool

将案例检索能力封装为 MCP Server，供其他 Agent/Client 调用。

支持的 Tools：
1. search_similar_cases - 根据案情描述搜索相似案例
2. get_case_detail - 根据案例 ID 获取完整案例信息
3. analyze_case_relevance - 分析案例与当前案情的关联性

启动方式：
    python -m app.mcp.case_search_tool

其他 Agent 调用方式（MCP Client）：
    通过 stdio 或 SSE 连接此 MCP Server
"""
from mcp.server import Server
from mcp.server.fastmcp import FastMCP
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent
import json
import asyncio
from typing import Optional


# 创建 MCP Server 实例
server = FastMCP("legal-case-search")


# ===== Tool 1: 搜索相似案例 =====

@server.tool()
async def search_similar_cases(
    case_description: str,
    top_k: int = 3,
    chunk_type: Optional[str] = None,
) -> str:
    """
    根据案情描述搜索相似案例

    Args:
        case_description: 案情描述文本（越详细越好）
        top_k: 返回案例数量（默认 3）
        chunk_type: 限定搜索类型
            - "facts": 只搜索案情相似的
            - "ruling_points": 只搜索裁判要点相似的
            - "ruling_reason": 只搜索裁判理由相似的
            - None: 综合搜索（默认）

    Returns:
        JSON 格式的相似案例列表
    """
    from app.rag.case_vector_store import CaseVectorStore

    store = CaseVectorStore()

    if chunk_type:
        results = store.search(
            query=case_description,
            top_k=top_k,
            chunk_type=chunk_type,
        )
    else:
        results = store.search_similar_cases(
            case_description=case_description,
            top_k=top_k,
        )

    # 格式化输出
    output = []
    for r in results:
        output.append({
            "case_number": r.get("case_number", ""),
            "title": r.get("title", ""),
            "keywords": r.get("keywords", ""),
            "related_laws": r.get("related_laws", ""),
            "chunk_type": r.get("chunk_type", ""),
            "relevance_score": round(r.get("score", 0), 4),
            "content_preview": r.get("content", "")[:500],
        })

    return json.dumps(output, ensure_ascii=False, indent=2)


# ===== Tool 2: 获取案例详情 =====

@server.tool()
async def get_case_detail(case_id: str) -> str:
    """
    根据案例 ID 获取完整案例信息

    Args:
        case_id: 案例唯一标识（如 "guiding_279"）

    Returns:
        JSON 格式的完整案例信息（包含案情、裁判要点、裁判理由等）
    """
    from app.rag.case_vector_store import CaseVectorStore

    store = CaseVectorStore()

    # 搜索该案例的所有 chunk
    from pymilvus import Collection
    collection = store.collection

    results = collection.query(
        expr=f'case_id == "{case_id}"',
        output_fields=[
            "case_id", "case_number", "title", "chunk_type",
            "keywords", "related_laws", "content",
        ],
    )

    if not results:
        return json.dumps({"error": f"案例 {case_id} 未找到"}, ensure_ascii=False)

    # 组装完整案例
    case_info = {
        "case_id": case_id,
        "case_number": results[0].get("case_number", ""),
        "title": results[0].get("title", ""),
        "keywords": results[0].get("keywords", ""),
        "related_laws": results[0].get("related_laws", ""),
        "sections": {},
    }

    for r in results:
        chunk_type = r.get("chunk_type", "unknown")
        case_info["sections"][chunk_type] = r.get("content", "")

    return json.dumps(case_info, ensure_ascii=False, indent=2)


# ===== Tool 3: 分析案例关联性 =====

@server.tool()
async def analyze_case_relevance(
    current_case_description: str,
    reference_case_id: str,
) -> str:
    """
    分析指定案例与当前案情的关联性

    Args:
        current_case_description: 当前案情描述
        reference_case_id: 参考案例 ID

    Returns:
        JSON 格式的关联性分析结果，包含：
        - relevance_score: 关联度评分 (0-1)
        - similar_aspects: 相似点
        - different_aspects: 不同点
        - reference_value: 参考价值说明
        - predicted_outcome: 基于此案例的预测结果
    """
    from app.llm.factory1 import get_llm
    from app.llm.base1 import Message

    # 获取参考案例详情
    case_detail_json = await get_case_detail(reference_case_id)
    case_detail = json.loads(case_detail_json)

    if "error" in case_detail:
        return case_detail_json

    # LLM 分析
    llm = get_llm()

    prompt = f"""请分析以下参考案例与当前案情的关联性。

## 当前案情
{current_case_description[:800]}

## 参考案例
案例编号：{case_detail.get('case_number', '')}
标题：{case_detail.get('title', '')}
关键词：{case_detail.get('keywords', '')}
案情：{case_detail.get('sections', {}).get('facts', '')[:500]}
裁判要点：{case_detail.get('sections', {}).get('ruling_points', '')[:500]}

## 请输出 JSON 格式

```json
{{
    "relevance_score": 0.85,
    "similar_aspects": ["相似点1", "相似点2"],
    "different_aspects": ["不同点1"],
    "key_ruling_points_applicable": ["适用于当前案情的裁判要旨"],
    "reference_value": "对当前案情的参考价值说明",
    "predicted_outcome": "基于此案例的预测结果",
    "risk_factors": ["需要注意的风险点"],
    "suggested_strategy": "建议的诉讼策略"
}}
```"""

    response = await llm.chat(
        messages=[Message(role="user", content=prompt)],
        temperature=0.3,
    )

    # 解析 JSON
    import re
    try:
        json_match = re.search(r'\{.*\}', response.content, re.DOTALL)
        if json_match:
            result = json.loads(json_match.group())
        else:
            result = {"raw_analysis": response.content}
    except json.JSONDecodeError:
        result = {"raw_analysis": response.content}

    result["reference_case_id"] = reference_case_id
    result["reference_case_number"] = case_detail.get("case_number", "")

    return json.dumps(result, ensure_ascii=False, indent=2)


# ===== MCP Server 启动入口 =====

async def main():
    """启动 MCP Server（stdio 模式）"""
    # await server.run_async(transport="stdio")
    await server.run_stdio_async()
    # await server.run_sse_async()
    # async with stdio_server() as (read_stream, write_stream):
        # await server.run(
        #     read_stream,
        #     write_stream,
        #     server.create_initialization_options(),
        # )


if __name__ == "__main__":
    asyncio.run(main())
