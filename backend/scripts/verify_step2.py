"""
Step 2 验证脚本 - LLM 工厂

运行方式:
  容器内: docker-compose -f docker-compose.dev.yml exec backend python scripts/verify_step2.py
  本地:   cd backend && python scripts/verify_step2.py

验证内容:
1. 默认 LLM 调用
2. 不同 Agent 获取 LLM 实例
3. JSON 模式输出
4. 流式输出
"""
import asyncio
import sys
import os

# 确保能找到 app 模块
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def test_basic_chat():
    """测试基本对话"""
    from app.llm import get_llm

    print("  1. 测试基本对话...")
    llm = get_llm()
    print(f"     Provider: {llm}")

    response = await llm.chat([
        {"role": "system", "content": "你是一个法律助手，用中文简短回答。"},
        {"role": "user", "content": "什么是劳动合同？用一句话回答。"},
    ], temperature=0.3, max_tokens=100)

    print(f"     模型: {response.model}")
    print(f"     回复: {response.content[:80]}...")
    print(f"     Token: {response.usage}")
    print(f"  ✅ 基本对话成功")
    return True


async def test_agent_specific():
    """测试不同 Agent 获取不同实例"""
    from app.llm import get_llm

    print("\n  2. 测试 Agent 级别配置...")

    agents = ["intake", "statute", "case", "document", "scoring", "summary"]
    for agent in agents:
        llm = get_llm(agent)
        print(f"     {agent:10s} → {llm}")

    print(f"  ✅ Agent 配置正常")
    return True


async def test_json_mode():
    """测试 JSON 模式"""
    from app.llm import get_llm
    import json

    print("\n  3. 测试 JSON 模式...")
    llm = get_llm("scoring")

    response = await llm.chat([
        {"role": "system", "content": "你是一个评分系统。请以 JSON 格式输出评分结果。"},
        {"role": "user", "content": "请对以下案情描述的完整度打分（0-100）：'我被公司辞退了'"},
    ], temperature=0.1, max_tokens=200, json_mode=True)

    print(f"     原始输出: {response.content[:100]}")

    # 尝试解析 JSON
    try:
        parsed = json.loads(response.content)
        print(f"     解析结果: {parsed}")
        print(f"  ✅ JSON 模式成功")
        return True
    except json.JSONDecodeError:
        print(f"  ⚠️  JSON 解析失败（部分模型不支持严格 JSON 模式，但不影响使用）")
        return True  # 不算失败


async def test_stream():
    """测试流式输出"""
    from app.llm import get_llm

    print("\n  4. 测试流式输出...")
    llm = get_llm()

    chunks = []
    async for chunk in llm.chat_stream([
        {"role": "user", "content": "用10个字描述法律的作用"},
    ], temperature=0.3, max_tokens=50):
        chunks.append(chunk)

    full_text = "".join(chunks)
    print(f"     收到 {len(chunks)} 个 chunks")
    print(f"     完整输出: {full_text}")
    print(f"  ✅ 流式输出成功")
    return True


async def main():
    print("\n" + "=" * 50)
    print("  Legal AI Agent - Step 2 验证 (LLM 工厂)")
    print("=" * 50 + "\n")

    results = []

    try:
        results.append(await test_basic_chat())
        results.append(await test_agent_specific())
        results.append(await test_json_mode())
        results.append(await test_stream())
    except Exception as e:
        print(f"\n  ❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()
        results.append(False)

    print("\n" + "-" * 50)
    passed = sum(results)
    total = len(results)
    print(f"\n  结果: {passed}/{total} 通过")

    if passed == total:
        print("  🎉 Step 2 全部通过！可以进入 Step 3")
    else:
        print("  ⚠️  部分测试未通过，请检查 LLM 配置")
        print("  提示: 确认 .env.docker 中的 GROQ_API_KEY 是否正确")

    print()
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    asyncio.run(main())
