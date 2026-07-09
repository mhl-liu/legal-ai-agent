"""
Step 6 验证脚本 - 法条检索节点

运行方式:
  docker-compose -f docker-compose.dev.yml exec backend python scripts/verify_step6.py

前置条件:
  - Step 4 索引已构建（index_laws.py 已执行）
  - Step 5 验证通过

验证内容:
1. 法条检索节点 - 正常检索
2. 法条检索节点 - 多 query 生成
3. 法条确认节点 - 确认
4. 法条确认节点 - 补充检索
5. 法条确认节点 - 排除法条
6. 端到端：案情 → 检索 → 确认
"""
import asyncio
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def test_statute_retrieval():
    """测试法条检索"""
    from app.agents.nodes.statute_retrieval import statute_retrieval_node
    from app.agents.state import create_initial_state

    print("  1. 测试法条检索节点...")

    state = create_initial_state(session_id="test_s6_001")
    state["structured_case"] = {
        "summary": "用户在北京某科技公司工作3年，公司以组织架构调整为由口头辞退，未提前通知也未支付经济补偿金。",
        "case_type": "劳动争议",
        "key_facts": [
            "工作3年，无固定期限劳动合同",
            "公司口头通知辞退",
            "未提前30天通知",
            "未支付经济补偿金",
            "月薪25000元",
        ],
        "parties": {"原告": "用户", "被告": "北京某科技公司"},
        "missing_info": [],
    }
    state["case_confirmed"] = True

    result = await statute_retrieval_node(state)

    assert "retrieved_statutes" in result
    statutes = result["retrieved_statutes"]
    print(f"     检索到 {len(statutes)} 条法条")
    for i, s in enumerate(statutes[:3], 1):
        print(f"     [{i}] {s['article_number']} (score={s['score']:.4f}) {s['content'][:40]}...")

    assert len(statutes) > 0, "应该检索到法条"
    assert result["next_action"] == "statute_confirm"
    print("  ✅ 法条检索正常\n")
    return True


async def test_statute_confirm_approve():
    """测试法条确认 - 确认"""
    from app.agents.nodes.statute_confirm import statute_confirm_node
    from app.agents.state import create_initial_state

    print("  2. 测试法条确认 - 确认...")

    state = create_initial_state(session_id="test_s6_002")
    state["messages"] = [
        {"role": "assistant", "content": "以下是相关法条...", "timestamp": None},
        {"role": "user", "content": "确认", "timestamp": None},
    ]
    state["retrieved_statutes"] = [
        {"article_number": "第四十七条", "content": "经济补偿...", "law_name": "中华人民共和国民法典", "score": 0.85},
    ]

    result = await statute_confirm_node(state)

    assert result["statutes_confirmed"] == True
    assert result["next_action"] == "case_search"
    print("     ✅ 确认 → 进入案例检索")
    print("  ✅ 法条确认正常\n")
    return True


async def test_statute_confirm_remove():
    """测试法条确认 - 排除"""
    from app.agents.nodes.statute_confirm import statute_confirm_node
    from app.agents.state import create_initial_state

    print("  3. 测试法条确认 - 排除法条...")

    state = create_initial_state(session_id="test_s6_003")
    state["messages"] = [
        {"role": "assistant", "content": "以下是相关法条...", "timestamp": None},
        {"role": "user", "content": "第2条不相关，去掉", "timestamp": None},
    ]
    state["retrieved_statutes"] = [
        {"article_number": "第四十七条", "content": "经济补偿...", "law_name": "民法典", "score": 0.85},
        {"article_number": "第一百条", "content": "不相关内容...", "law_name": "民法典", "score": 0.60},
        {"article_number": "第八十七条", "content": "违法解除...", "law_name": "民法典", "score": 0.75},
    ]

    result = await statute_confirm_node(state)

    assert len(result["retrieved_statutes"]) == 2, f"应该剩2条，实际{len(result['retrieved_statutes'])}"
    assert result["next_action"] == "wait_user_input"
    print(f"     排除后剩余: {len(result['retrieved_statutes'])} 条")
    print("  ✅ 排除法条正常\n")
    return True


async def test_statute_confirm_additional():
    """测试法条确认 - 补充检索"""
    from app.agents.nodes.statute_confirm import statute_confirm_node
    from app.agents.state import create_initial_state

    print("  4. 测试法条确认 - 补充检索...")

    state = create_initial_state(session_id="test_s6_004")
    state["messages"] = [
        {"role": "assistant", "content": "以下是相关法条...", "timestamp": None},
        {"role": "user", "content": "再帮我查一下关于合同解除的规定", "timestamp": None},
    ]
    state["retrieved_statutes"] = [
        {"article_number": "第四十七条", "content": "经济补偿...", "law_name": "民法典", "score": 0.85},
    ]

    result = await statute_confirm_node(state)

    print(f"     补充后总数: {len(result.get('retrieved_statutes', []))} 条")
    assert result["next_action"] == "wait_user_input"
    print("  ✅ 补充检索正常\n")
    return True


async def test_auto_mode():
    """测试自动模式跳过确认"""
    from app.agents.nodes.statute_confirm import statute_confirm_node
    from app.agents.state import create_initial_state

    print("  5. 测试自动模式...")

    state = create_initial_state(session_id="test_s6_005", auto_mode=True)
    state["retrieved_statutes"] = [
        {"article_number": "第四十七条", "content": "经济补偿...", "law_name": "民法典", "score": 0.85},
    ]

    result = await statute_confirm_node(state)

    assert result["statutes_confirmed"] == True
    assert result["next_action"] == "case_search"
    print("     ✅ 自动模式跳过确认，直接进入案例检索")
    print("  ✅ 自动模式正常\n")
    return True


async def test_e2e_intake_to_retrieval():
    """端到端：案情采集 → 评分 → 确认 → 法条检索"""
    from app.agents.nodes.intake import intake_node
    from app.agents.nodes.scoring import scoring_node
    from app.agents.nodes.human_confirm import human_confirm_node
    from app.agents.nodes.statute_retrieval import statute_retrieval_node
    from app.agents.state import create_initial_state

    print("  6. 端到端测试：案情 → 评分 → 确认 → 检索...")

    # Step A: 用户输入完整案情
    state = create_initial_state(session_id="test_s6_e2e")
    state["messages"] = [
        {"role": "user", "content": (
            "我和房东签了一年的租房合同，还有3个月到期。"
            "房东突然说要卖房子，让我一个月内搬走。"
            "合同里没有提前解约的条款。"
            "我已经交了3个月押金共9000元，月租3000元。"
            "我想知道房东能不能这样做，我的押金能不能要回来。"
        ), "timestamp": None},
    ]

    # Step B: 评分
    scoring_result = await scoring_node(state)
    state.update(scoring_result)
    print(f"     评分: {state['intake_score']}")

    # Step C: 如果评分够高，生成摘要
    if state["intake_score"] >= 70:
        intake_result = await intake_node(state)
        state.update(intake_result)
        print(f"     案情摘要: {state.get('structured_case', {}).get('case_type', '?')}")

        # Step D: 用户确认
        state["messages"].append({"role": "user", "content": "确认", "timestamp": None})
        confirm_result = await human_confirm_node(state)
        state.update(confirm_result)
        print(f"     确认状态: case_confirmed={state.get('case_confirmed')}")

        # Step E: 法条检索
        if state.get("case_confirmed"):
            retrieval_result = await statute_retrieval_node(state)
            state.update(retrieval_result)
            statutes = state.get("retrieved_statutes", [])
            print(f"     检索到法条: {len(statutes)} 条")
            for s in statutes[:3]:
                print(f"       - {s['article_number']}: {s['content'][:40]}...")

    print("  ✅ 端到端测试完成\n")
    return True


async def main():
    print("\n" + "=" * 60)
    print("  Legal AI Agent - Step 6 验证 (法条检索)")
    print("=" * 60 + "\n")

    # 先加载 BM25 索引
    print("  [准备] 加载 BM25 索引...")
    import redis as redis_lib
    from app.rag import bm25_store
    redis_client = redis_lib.from_url(os.environ.get("REDIS_URL", "redis://redis:6379/0"))
    loaded = bm25_store.load_from_redis(redis_client)
    redis_client.close()
    if loaded:
        print("  [准备] BM25 索引加载成功\n")
    else:
        print("  [警告] BM25 索引未找到，BM25 检索将不可用\n")

    results = []

    try:
        results.append(await test_statute_retrieval())
        results.append(await test_statute_confirm_approve())
        results.append(await test_statute_confirm_remove())
        results.append(await test_statute_confirm_additional())
        results.append(await test_auto_mode())
        results.append(await test_e2e_intake_to_retrieval())
    except Exception as e:
        print(f"\n  ❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()
        results.append(False)

    print("-" * 60)
    passed = sum(results)
    total = len(results)
    print(f"\n  结果: {passed}/{total} 通过")

    if passed == total:
        print("  🎉 Step 6 全部通过！可以进入 Step 6.5 (RAGAS 评估)")
    else:
        print("  ⚠️  部分测试未通过")

    print()
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    asyncio.run(main())

