"""
Step 5 验证脚本 - 案情采集 + 评分 + 人工确认

运行方式:
  docker-compose -f docker-compose.dev.yml exec backend python scripts/verify_step5.py

验证内容:
1. 案情采集节点 - 欢迎语
2. 案情采集节点 - 追问生成
3. 案情评分节点 - 低分场景
4. 案情评分节点 - 高分场景
5. 人工确认节点 - 确认/修改
"""
import asyncio
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def test_intake_welcome():
    """测试欢迎语"""
    from app.agents.nodes.intake import intake_node
    from app.agents.state import create_initial_state

    print("  1. 测试案情采集 - 欢迎语...")

    state = create_initial_state(session_id="test_001")
    result = await intake_node(state)

    assert "messages" in result
    assert result["next_action"] == "wait_user_input"
    last_msg = result["messages"][-1]
    assert last_msg["role"] == "assistant"
    print(f"     欢迎语: {last_msg['content'][:60]}...")
    print("  ✅ 欢迎语正常\n")
    return True


async def test_intake_followup():
    """测试追问生成"""
    from app.agents.nodes.intake import intake_node
    from app.agents.state import create_initial_state

    print("  2. 测试案情采集 - 追问生成...")

    state = create_initial_state(session_id="test_002")
    state["messages"] = [
        {"role": "assistant", "content": "您好！请描述您的法律问题。", "timestamp": None},
        {"role": "user", "content": "我被公司辞退了，没有给我赔偿金。", "timestamp": None},
    ]
    state["intake_round"] = 1

    result = await intake_node(state)

    assert "messages" in result
    last_msg = result["messages"][-1]
    assert last_msg["role"] == "assistant"
    print(f"     追问: {last_msg['content'][:80]}...")
    print(f"     轮次: {result.get('intake_round', 0)}")
    print("  ✅ 追问生成正常\n")
    return True


async def test_scoring_low():
    """测试评分 - 低分场景"""
    from app.agents.nodes.scoring import scoring_node
    from app.agents.state import create_initial_state

    print("  3. 测试案情评分 - 低分场景...")

    state = create_initial_state(session_id="test_003")
    state["messages"] = [
        {"role": "user", "content": "我被公司辞退了", "timestamp": None},
    ]

    result = await scoring_node(state)

    score = result["intake_score"]
    reason = result["intake_feedback"]
    print(f"     评分: {score}")
    print(f"     理由: {reason}")
    print(f"     下一步: {result['next_action']}")

    assert score < 70, f"期望低分，实际 {score}"
    assert result["next_action"] == "intake"
    print("  ✅ 低分评分正常\n")
    return True


async def test_scoring_high():
    """测试评分 - 高分场景"""
    from app.agents.nodes.scoring import scoring_node
    from app.agents.state import create_initial_state

    print("  4. 测试案情评分 - 高分场景...")

    state = create_initial_state(session_id="test_004")
    state["messages"] = [
        {"role": "user", "content": (
            "我在北京某科技公司工作了3年，签的是无固定期限劳动合同。"
            "2024年3月15日，公司以'组织架构调整'为由口头通知我被辞退，"
            "没有提前30天通知，也没有给任何经济补偿金。"
            "我的月薪是25000元，公司没有给我出具解除劳动合同证明。"
            "我想要求公司支付违法解除劳动合同的双倍赔偿金，"
            "也就是 25000 × 3 × 2 = 150000 元。"
            "我有劳动合同、工资流水、辞退当天的录音作为证据。"
        ), "timestamp": None},
    ]

    result = await scoring_node(state)

    score = result["intake_score"]
    reason = result["intake_feedback"]
    print(f"     评分: {score}")
    print(f"     理由: {reason}")
    print(f"     下一步: {result['next_action']}")

    assert score >= 70, f"期望高分，实际 {score}"
    assert result["next_action"] == "generate_summary"
    print("  ✅ 高分评分正常\n")
    return True


async def test_human_confirm():
    """测试人工确认"""
    from app.agents.nodes.human_confirm import human_confirm_node
    from app.agents.state import create_initial_state

    print("  5. 测试人工确认...")

    # 测试确认
    state = create_initial_state(session_id="test_005")
    state["messages"] = [
        {"role": "assistant", "content": "请确认案情摘要...", "timestamp": None},
        {"role": "user", "content": "确认", "timestamp": None},
    ]

    result = await human_confirm_node(state)
    assert result["case_confirmed"] == True
    assert result["next_action"] == "statute_retrieval"
    print("     确认场景: ✅ intake_confirmed=True, next=statute_retrieval")

    # 测试修改
    state2 = create_initial_state(session_id="test_006")
    state2["messages"] = [
        {"role": "assistant", "content": "请确认案情摘要...", "timestamp": None},
        {"role": "user", "content": "不对，公司名字写错了，应该是XX科技", "timestamp": None},
    ]

    result2 = await human_confirm_node(state2)
    assert result2["case_confirmed"] == False
    assert result2["current_phase"] == "intake"
    print("     修改场景: ✅ intake_confirmed=False, back to intake")

    print("  ✅ 人工确认正常\n")
    return True


async def main():
    print("\n" + "=" * 60)
    print("  Legal AI Agent - Step 5 验证 (案情采集 + 评分)")
    print("=" * 60 + "\n")

    results = []

    try:
        results.append(await test_intake_welcome())
        results.append(await test_intake_followup())
        results.append(await test_scoring_low())
        results.append(await test_scoring_high())
        results.append(await test_human_confirm())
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
        print("  🎉 Step 5 全部通过！可以进入 Step 6")
    else:
        print("  ⚠️  部分测试未通过")

    print()
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    asyncio.run(main())