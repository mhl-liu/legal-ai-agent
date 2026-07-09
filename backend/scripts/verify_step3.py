"""
Step 3 验证脚本 - Logger + OpenTelemetry

运行方式:
  docker-compose -f docker-compose.dev.yml exec backend python scripts/verify_step3.py

验证内容:
1. 结构化日志输出
2. 日志上下文传递
3. OTel Span 创建
4. LLM 调用追踪
"""
import asyncio
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def test_logger():
    """测试结构化日志"""
    from app.core.logging import get_logger, set_context, clear_context

    print("\n  1. 测试结构化日志...\n")

    logger = get_logger("test")

    # 基本日志
    logger.info("这是一条 INFO 日志")
    logger.warning("这是一条 WARNING 日志", reason="测试")
    logger.debug("这是一条 DEBUG 日志", detail="只在 debug 级别显示")

    # 带上下文
    set_context(trace_id="abc123def456", session_id="session_001", user_id="user_jin")
    logger.info("带上下文的日志", agent="intake", score=85)
    clear_context()

    logger.info("上下文已清除")

    print("\n  ✅ 结构化日志正常\n")
    return True


async def test_tracing():
    """测试 OTel 追踪"""
    from app.core.tracing import tracer, get_current_trace_id

    print("  2. 测试 OpenTelemetry 追踪...\n")

    # 创建 Span
    with tracer.start_as_current_span("test_operation") as span:
        span.set_attribute("test.key", "test_value")
        trace_id = get_current_trace_id()
        print(f"     当前 Trace ID: {trace_id}")

        # 嵌套 Span
        with tracer.start_as_current_span("nested_operation") as child_span:
            child_span.set_attribute("nested.key", "nested_value")
            await asyncio.sleep(0.1)  # 模拟耗时操作

    print("\n  ✅ OTel 追踪正常\n")
    return True


async def test_decorated_function():
    """测试装饰器追踪"""
    from app.core.tracing import trace_agent_node, trace_llm_call


    print("  3. 测试装饰器追踪...\n")

    # 模拟一个 Agent 节点
    @trace_agent_node("test_agent")
    async def mock_agent_node(state: dict) -> dict:
        await asyncio.sleep(0.05)
        return {**state, "intake_score": 85}

    # 执行
    result = await mock_agent_node({"session_id": "test_session", "messages": []})
    print(f"     Agent 节点返回: score={result['intake_score']}")

    print("\n  ✅ 装饰器追踪正常\n")
    return True


async def test_llm_with_tracing():
    """测试 LLM 调用带追踪"""
    from app.llm import get_llm
    from app.core.tracing import tracer

    print("  4. 测试 LLM 调用追踪...\n")

    with tracer.start_as_current_span("test_llm_flow") as span:
        llm = get_llm()

        response = await llm.chat([
            {"role": "user", "content": "用5个字回答：法律是什么？"},
        ], temperature=0.1, max_tokens=20)

        span.set_attribute("llm.model", response.model)
        span.set_attribute("llm.tokens", response.total_tokens)

        print(f"     模型: {response.model}")
        print(f"     回复: {response.content}")
        print(f"     Token: {response.total_tokens}")

    print("\n  ✅ LLM 追踪正常\n")
    return True


async def main():
    print("\n" + "=" * 50)
    print("  Legal AI Agent - Step 3 验证 (Logger + OTel)")
    print("=" * 50)

    results = []

    try:
        results.append(await test_logger())
        results.append(await test_tracing())
        results.append(await test_decorated_function())
        results.append(await test_llm_with_tracing())
    except Exception as e:
        print(f"\n  ❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()
        results.append(False)

    print("-" * 50)
    passed = sum(results)
    total = len(results)
    print(f"\n  结果: {passed}/{total} 通过")

    if passed == total:
        print("  🎉 Step 3 全部通过！可以进入 Step 4")
    else:
        print("  ⚠️  部分测试未通过")

    print()
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    asyncio.run(main())
