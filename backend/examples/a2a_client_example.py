
"""
A2A 客户端示例 - 其他 Agent 如何调用法律智能客服

演示三种调用方式：
1. 单技能调用（仅法条检索）
2. 全链路调用（完整法律咨询）
3. 流式调用（SSE 实时获取进度）

使用方式：
    python examples/a2a_client_example.py
"""
import asyncio
import json
import uuid
import httpx


# ============================================================
# 配置
# ============================================================

AGENT_BASE_URL = "http://localhost:8000"
A2A_ENDPOINT = f"{AGENT_BASE_URL}/a2a"
AGENT_CARD_URL = f"{AGENT_BASE_URL}/.well-known/agent.json"


# ============================================================
# Step 0: 服务发现 - 获取 Agent Card
# ============================================================

async def discover_agent():
    """
    发现 Agent 能力

    任何 A2A 客户端的第一步：获取 Agent Card
    """
    print("=" * 60)
    print("  Step 0: 服务发现")
    print("=" * 60)

    async with httpx.AsyncClient() as client:
        resp = await client.get(AGENT_CARD_URL)
        card = resp.json()

    print(f"Agent: {card['name']}")
    print(f"  Version: {card['version']}")
    print(f"  Description: {card['description']}")
    print(f"Skills:")
    for skill in card["skills"]:
        print(f"    - {skill['id']}: {skill['name']}")
        print(f"      {skill['description']}")
    print(f"Endpoint: {card['url']}")
    print(f"  Auth: {card['authentication']['schemes']}")

    return card


# ============================================================
# 示例 1: 单技能调用 - 法条检索
# ============================================================

async def example_statute_retrieval():
    """
    调用法条检索技能

    场景：另一个 Agent（如客服 Bot）需要查询相关法条
    """
    print("" + "=" * 60)
    print("  示例 1: 单技能调用 - 法条检索")
    print("=" * 60)

    request = {
        "id": str(uuid.uuid4()),
        "method": "tasks/send",
        "params": {
            "id": f"task-{uuid.uuid4().hex[:8]}",
            "skill_id": "statute_retrieval",
            "message": {
                "parts": [
                    {
                        "type": "text",
                        "text": "公司以组织架构调整为由辞退员工，未提前30天通知也未支付经济补偿",
                    }
                ]
            },
            "metadata": {
                "caller_agent": "customer_service_bot",
                "priority": "normal",
            },
        },
    }

    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(A2A_ENDPOINT, json=request)
        result = resp.json()

    task = result["result"]
    print(f"Task ID: {task['id']}")
    print(f"  Status: {task['status']['state']}")

    # 等待任务完成（轮询）
    task = await _poll_task(task["id"])

    print(f"最终状态: {task['status']['state']}")
    if task.get("artifacts"):
        print(f"  产出物: {len(task['artifacts'])} 个")
        for art in task["artifacts"]:
            print(f"    - {art['name']}")
    if task.get("messages"):
        agent_msgs = [m for m in task["messages"] if m["role"] == "agent"]
        if agent_msgs:
            print(f"Agent 回复:")
            text = agent_msgs[-1]["parts"][0].get("text", "")
            print(f"    {text[:300]}...")

    return task


# ============================================================
# 示例 2: 全链路调用 - 完整法律咨询
# ============================================================

async def example_full_pipeline():
    """
    调用全链路法律咨询

    场景：企业内部系统需要自动生成法律意见书
    """
    print("" + "=" * 60)
    print("  示例 2: 全链路调用 - 完整法律咨询")
    print("=" * 60)

    request = {
        "id": str(uuid.uuid4()),
        "method": "tasks/send",
        "params": {
            "id": f"task-{uuid.uuid4().hex[:8]}",
            "skill_id": "full_pipeline",
            "message": {
                "parts": [
                    {
                        "type": "text",
                        "text": """
                        原告张三，男，1990年出生。
                        被告：北京某某科技有限公司。
                        张三于2021年1月入职，月薪25000元，担任高级工程师。
                        2024年3月15日，公司以"组织架构调整"为由口头辞退张三，
                        未提前30天通知，未支付经济补偿。
                        证据：劳动合同、工资流水、辞退录音。
                        诉求：违法解除赔偿金2N + 代通知金。
                        """,
                    }
                ]
            },
            "metadata": {
                "caller_agent": "enterprise_legal_system",
                "user_id": "emp_001",
                "auto_mode": True,  # 自动模式，跳过 human confirm
            },
        },
    }

    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(A2A_ENDPOINT, json=request)
        result = resp.json()

    task_id = result["result"]["id"]
    print(f"Task ID: {task_id}")
    print(f"  等待全链路处理...")

    # 轮询等待完成
    task = await _poll_task(task_id, timeout=120)

    print(f"最终状态: {task['status']['state']}")
    print(f"  产出物: {len(task.get('artifacts', []))} 个")

    for art in task.get("artifacts", []):
        print(f" 📄 {art['name']}:")
        content = art["parts"][0].get("text", "") if art.get("parts") else ""
        print(f"    {content[:200]}...")

    return task


# ============================================================
# 示例 3: 流式调用（SSE）
# ============================================================

async def example_streaming():
    """
    流式调用 - 实时获取处理进度

    场景：前端需要实时显示处理状态
    """
    print("" + "=" * 60)
    print("  示例 3: 流式调用 (SSE)")
    print("=" * 60)

    request = {
        "id": str(uuid.uuid4()),
        "method": "tasks/sendSubscribe",
        "params": {
            "id": f"task-{uuid.uuid4().hex[:8]}",
            "skill_id": "statute_retrieval",
            "message": {
                "parts": [{"type": "text", "text": "租房合同到期房东不退押金怎么办"}]
            },
        },
    }

    print("发送流式请求...")

    async with httpx.AsyncClient(timeout=60) as client:
        async with client.stream("POST", A2A_ENDPOINT, json=request) as response:
            print(f"  连接成功，接收事件流...")

            async for line in response.aiter_lines():
                if line.startswith("data: "):
                    data = json.loads(line[6:])

                    if "status" in data:
                        print(f"  📡 状态更新: {data['status']['state']} - {data['status'].get('message', '')}")
                        if data.get("final"):
                            print("  ✅ 流结束")
                            break
                    elif "artifact" in data:
                        print(f"  📦 收到产出物: {data['artifact']['name']}")
                elif line.startswith(": heartbeat"):
                    print("  💓 heartbeat")


# ============================================================
# 示例 4: 多轮交互（Human-in-the-Loop via A2A）
# ============================================================

async def example_multi_turn():
    """
    多轮交互 - 模拟 Human-in-the-Loop

    场景：调用方 Agent 代替用户进行多轮对话
    """
    print("" + "=" * 60)
    print("  示例 4: 多轮交互")
    print("=" * 60)

    task_id = f"task-{uuid.uuid4().hex[:8]}"

    # 第一轮：发送不完整案情
    print("[Round 1] 发送不完整案情...")
    request1 = {
        "id": str(uuid.uuid4()),
        "method": "tasks/send",
        "params": {
            "id": task_id,
            "skill_id": "case_intake",
            "message": {
                "parts": [{"type": "text", "text": "我被公司辞退了想要赔偿"}]
            },
        },
    }

    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(A2A_ENDPOINT, json=request1)
        result = resp.json()

    task = await _poll_task(task_id)
    print(f"  状态: {task['status']['state']}")

    # 如果需要补充信息
    if task["status"]["state"] == "input_required":
        print(f"  Agent 追问: {task['status'].get('message', '')}")

        # 第二轮：补充信息
        print("[Round 2] 补充详细信息...")
        request2 = {
            "id": str(uuid.uuid4()),
            "method": "tasks/send",
            "params": {
                "id": task_id,  # 同一个 task_id，续接对话
                "skill_id": "case_intake",
                "message": {
                    "parts": [{
                        "type": "text",
                        "text": "公司是北京某某科技有限公司，我工作了3年，月薪25000，"
                                "2024年3月被口头辞退，没有提前通知也没有补偿。"
                    }]
                },
            },
        }

        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(A2A_ENDPOINT, json=request2)

        task = await _poll_task(task_id)
        print(f"  最终状态: {task['status']['state']}")

        if task.get("artifacts"):
            print(f"  产出物: {task['artifacts'][0]['name']}")


# ============================================================
# 辅助函数
# ============================================================

async def _poll_task(task_id: str, timeout: int = 60, interval: float = 2) -> dict:
    """轮询任务状态直到完成"""
    import time
    start = time.time()

    async with httpx.AsyncClient() as client:
        while time.time() - start < timeout:
            resp = await client.get(f"{AGENT_BASE_URL}/a2a/tasks/{task_id}")
            task = resp.json()

            state = task["status"]["state"]
            if state in ["completed", "failed", "canceled", "input_required"]:
                return task

            await asyncio.sleep(interval)

    return task  # 超时返回最后状态


# ============================================================
# 主入口
# ============================================================

async def main():
    print("" + "#" * 60)
    print("  A2A 客户端示例 - 调用法律智能客服 Agent")
    print("#" * 60)

    # Step 0: 发现 Agent
    card = await discover_agent()

    # 示例 1: 单技能调用
    await example_statute_retrieval()

    # 示例 2: 全链路调用
    await example_full_pipeline()

    # 示例 3: 流式调用
    await example_streaming()

    # 示例 4: 多轮交互
    await example_multi_turn()

    print("" + "#" * 60)
    print("  ✅ 所有示例执行完成！")
    print("#" * 60 + "")


if __name__ == "__main__":
    asyncio.run(main())
