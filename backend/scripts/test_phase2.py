import asyncio
import json
from app.agents.graph import create_legal_agent_graph, AgentState


async def test_full_flow():
    print("=" * 70)
    print("🧪 Phase 2 端到端测试")
    print("=" * 70)

    # 创建 Graph
    graph = create_legal_agent_graph()
    print("✅ Graph 创建成功")
    print(f"   节点: {list(graph.get_graph().nodes.keys())}")

    # 初始状态
    initial_state = {
        "session_id": "test-e2e-001",
        "user_id": "test_user",
        "messages": [{"role": "user", "content": "什么情况下可以解除合同？"}],
        "raw_case_description": "",
        "structured_case": {},
        "professional_description": "",
        "intake_score": 0,
        "intake_retry_count": 0,
        "case_confirmed": False,
        "user_modifications": None,
        "retrieved_statutes": [],
        "statute_query": "",
        "retrieved_cases": [],
        "legal_document": "",
        "legal_opinion": "",
        "current_phase": "intake",
        "token_usage": {},
        "total_cost": 0,
        "error": None,
    }

    config = {"configurable": {"thread_id": "test-thread-001"}}

    # ===== Phase 1: Intake =====
    print("" + "=" * 70)
    print("📝 Phase 1: 案情采集")
    print("=" * 70)

    result = await graph.ainvoke(initial_state, config=config)

    print(f"当前阶段: {result.get('current_phase')}")
    print(f"  评分: {result.get('intake_score', 'N/A')}")
    if result.get("professional_description"):
        print(f"  专业化描述: {result['professional_description'][:200]}...")

    # ===== Human Confirm: 模拟用户确认 =====
    # Graph 会在 human_confirm 前 interrupt
    # 我们需要 resume 并传入用户确认
    print("" + "=" * 70)
    print("✋ Human-in-the-Loop: 模拟用户确认")
    print("=" * 70)

    # 获取当前 graph 状态，模拟用户确认
    # 使用 graph.update_state 注入用户确认
    current_state = await graph.aget_state(config)

    if current_state.next:
        print(f"  Graph 暂停在: {current_state.next}")
        print("  模拟用户操作: confirm（直接确认）")

        # Resume graph，传入用户确认
        result = await graph.ainvoke(
            {"action": "confirm"},  # 用户确认
            config=config,
        )
    else:
        # 如果没有 interrupt，说明直接跑完了（可能评分不够没到 confirm）
        print("  ⚠️ Graph 未在 human_confirm 暂停")
        print(f"  当前阶段: {result.get('current_phase')}")
        print(f"  评分: {result.get('intake_score')}")

        # 强制设置确认状态，手动测试后续节点
        print(" 手动测试后续节点...")
        await test_individual_nodes(result)
        return

    # ===== Phase 2: 法条检索 =====
    print("" + "=" * 70)
    print("📜 Phase 2: 法条检索结果")
    print("=" * 70)

    statutes = result.get("retrieved_statutes", [])
    print(f"  检索到 {len(statutes)} 条法条:")
    for i, s in enumerate(statutes[:5], 1):
        meta = s.get("metadata", {})
        print(f"  [{i}] {meta.get('article_number', '?')} (score={s.get('score', 0):.4f})")
        print(f"      {s.get('content', '')[:80]}...")

    # ===== Phase 3: 案例检索 =====
    print("" + "=" * 70)
    print("📋 Phase 3: 案例检索结果")
    print("=" * 70)

    cases = result.get("retrieved_cases", [])
    print(f"  分析了 {len(cases)} 个相关案例方向:")
    for i, c in enumerate(cases, 1):
        if isinstance(c, dict):
            print(f"  [{i}] {c.get('case_type', c.get('type', '未知'))}")
            print(f"      {json.dumps(c, ensure_ascii=False)[:150]}...")

    # ===== Phase 4: 文书生成 =====
    print("" + "=" * 70)
    print("📄 Phase 4: 法律意见书")
    print("=" * 70)

    doc = result.get("legal_document", "")
    if doc:
        print(f"  文书长度: {len(doc)} 字")
        print(f"{doc[:1000]}")
        if len(doc) > 1000:
            print(f"... (共 {len(doc)} 字，已截断)")
    else:
        print("  ❌ 未生成文书")

    # ===== 统计 =====
    print("" + "=" * 70)
    print("📊 统计信息")
    print("=" * 70)
    print(f"  Token 使用: {json.dumps(result.get('token_usage', {}), indent=4)}")
    print(f"  最终阶段: {result.get('current_phase')}")

    print("" + "=" * 70)
    print("✅ Phase 2 端到端测试完成!")
    print("=" * 70)


async def test_individual_nodes(state: dict):
    """
    单独测试各节点（当 Graph 流转不完整时使用）
    """
    from app.agents.graph import statute_retrieval_node, case_search_node, document_generation_node

    # 如果没有 professional_description，用 raw input 代替
    if not state.get("professional_description"):
        state["professional_description"] = state.get("messages", [{}])[-1].get("content", "")

    # 强制设置确认
    state["case_confirmed"] = True

    # 测试法条检索
    print("📜 测试 statute_retrieval_node...")
    retrieval_result = await statute_retrieval_node(state)
    state.update(retrieval_result)

    statutes = retrieval_result.get("retrieved_statutes", [])
    print(f"     检索到 {len(statutes)} 条法条")
    for i, s in enumerate(statutes[:3], 1):
        meta = s.get("metadata", {})
        print(f"     [{i}] {meta.get('article_number', '?')} - {s.get('content', '')[:60]}...")

    # 测试案例检索
    print("📋 测试 case_search_node...")
    case_result = await case_search_node(state)
    state.update(case_result)

    cases = case_result.get("retrieved_cases", [])
    print(f"     分析了 {len(cases)} 个案例方向")

    # 测试文书生成
    print("📄 测试 document_generation_node...")
    doc_result = await document_generation_node(state)

    doc = doc_result.get("legal_document", "")
    print(f"     文书长度: {len(doc)} 字")
    print(f"{doc[:800]}")


if __name__ == "__main__":
    asyncio.run(test_full_flow())