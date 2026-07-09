"""
A2A HTTP 路由

端点：
- GET  /.well-known/agent.json  → Agent Card
- POST /a2a                     → JSON-RPC 任务处理
"""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
import uuid
from typing import Dict, Any

from app.a2a.agent_card import AgentCard

router = APIRouter()
agent_card = AgentCard()

# 任务存储（生产环境应使用 Redis/DB）
tasks: Dict[str, Dict] = {}


@router.get("/.well-known/agent.json")
async def get_agent_card():
    """返回 Agent Card（A2A 服务发现）"""
    return JSONResponse(content=agent_card.to_dict())


@router.post("/a2a")
async def handle_a2a_request(request: Request):
    """
    处理 A2A JSON-RPC 请求

    支持的方法：
    - tasks/send: 发送新任务
    - tasks/get: 获取任务状态
    - tasks/cancel: 取消任务
    """
    body = await request.json()

    method = body.get("method", "")
    params = body.get("params", {})
    request_id = body.get("id", str(uuid.uuid4()))

    if method == "tasks/send":
        return await handle_task_send(params, request_id)
    elif method == "tasks/get":
        return await handle_task_get(params, request_id)
    elif method == "tasks/cancel":
        return await handle_task_cancel(params, request_id)
    else:
        return JSONResponse(content={
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"}
        })


async def handle_task_send(params: dict, request_id: str) -> JSONResponse:
    """处理 tasks/send - 创建并执行任务"""
    task_id = str(uuid.uuid4())

    # 提取任务信息
    message = params.get("message", {})
    skill_id = params.get("skillId", "case_analysis")

    # 创建任务记录
    tasks[task_id] = {
        "id": task_id,
        "status": "processing",
        "skill": skill_id,
        "input": message,
        "output": None,
    }

    try:
        # 根据 skill 路由到对应处理逻辑
        if skill_id == "case_analysis":
            result = await _execute_case_analysis(message)
        elif skill_id == "law_search":
            result = await _execute_law_search(message)
        elif skill_id == "legal_opinion":
            result = await _execute_legal_opinion(message)
        else:
            result = {"error": f"Unknown skill: {skill_id}"}

        tasks[task_id]["status"] = "completed"
        tasks[task_id]["output"] = result

    except Exception as e:
        tasks[task_id]["status"] = "failed"
        tasks[task_id]["output"] = {"error": str(e)}

    return JSONResponse(content={
        "jsonrpc": "2.0",
        "id": request_id,
        "result": tasks[task_id]
    })


async def handle_task_get(params: dict, request_id: str) -> JSONResponse:
    """获取任务状态"""
    task_id = params.get("taskId", "")
    task = tasks.get(task_id)

    if not task:
        return JSONResponse(content={
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32602, "message": f"Task not found: {task_id}"}
        })

    return JSONResponse(content={
        "jsonrpc": "2.0",
        "id": request_id,
        "result": task
    })


async def handle_task_cancel(params: dict, request_id: str) -> JSONResponse:
    """取消任务"""
    task_id = params.get("taskId", "")
    if task_id in tasks:
        tasks[task_id]["status"] = "cancelled"

    return JSONResponse(content={
        "jsonrpc": "2.0",
        "id": request_id,
        "result": {"taskId": task_id, "status": "cancelled"}
    })


# ===== 内部执行函数 =====

async def _execute_case_analysis(message: dict) -> dict:
    """执行案情分析"""
    from app.agents.graph import run_intake

    text = message.get("text", "") or message.get("content", "")
    result = await run_intake(text)
    return result


async def _execute_law_search(message: dict) -> dict:
    """执行法条搜索"""
    from app.rag.retriever2 import get_retriever

    query = message.get("text", "") or message.get("content", "")
    retriever = get_retriever()
    results = retriever.retrieve(query=query, top_k=5)

    return {
        "articles": [
            {
                "id": r.article_id,
                "content": r.content,
                "score": round(r.score, 4),
                "metadata": r.metadata,
            }
            for r in results
        ]
    }


async def _execute_legal_opinion(message: dict) -> dict:
    """执行法律意见生成"""
    from app.agents.graph import run_full_analysis

    text = message.get("text", "") or message.get("content", "")
    result = await run_full_analysis(text)
    return result

