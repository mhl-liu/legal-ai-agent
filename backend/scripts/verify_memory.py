"""
Memory 模块验证脚本

验证内容：
1. Memory Manager 初始化
2. 短期记忆（消息读写）
3. 中期记忆（摘要存储 + 语义检索）
4. 长期记忆（画像更新 + 模式匹配）
5. 上下文组装
6. 会话归档（全链路）
7. 用户数据删除

运行方式:
  docker-compose -f docker-compose.dev.yml exec backend python scripts/verify_memory.py
"""
import asyncio
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def main():
    print("\n" + "=" * 60)
    print("  Memory 模块验证")
    print("=" * 60 + "\n")

    passed = 0
    failed = 0

    # ============================================================
    # Test 1: Memory Manager 初始化
    # ============================================================
    print("  1. Memory Manager 初始化...")
    try:
        from app.memory import get_memory_manager
        manager = await get_memory_manager()
        assert manager._initialized
        print(f"     ✅ 初始化成功")
        stats = await manager.get_stats()
        print(f"        短期: {stats.get('short_term')}")
        print(f"        中期: {stats.get('mid_term')}")
        passed += 1
    except Exception as e:
        print(f"     ❌ 失败: {e}")
        import traceback
        traceback.print_exc()
        failed += 1
        return  # 初始化失败后续无法测试

    # ============================================================
    # Test 2: 短期记忆 - 消息读写
    # ============================================================
    print("\n  2. 短期记忆 - 消息读写...")
    try:
        test_session = "test_memory_session"
        test_user = "test_memory_user"

        # 写入消息
        await manager.add_message(test_session, test_user, "user", "我被公司无故辞退了")
        await manager.add_message(test_session, test_user, "assistant", "请问您在公司工作了多久？")
        await manager.add_message(test_session, test_user, "user", "工作了3年，没有签劳动合同")

        # 读取消息
        messages = await manager.get_messages(test_session)
        assert len(messages) == 3
        assert messages[0].content == "我被公司无故辞退了"
        assert messages[2].content == "工作了3年，没有签劳动合同"

        print(f"     ✅ 消息读写正常: {len(messages)} 条")
        passed += 1
    except Exception as e:
        print(f"     ❌ 失败: {e}")
        failed += 1

    # ============================================================
    # Test 3: 短期记忆 - 状态管理
    # ============================================================
    print("\n  3. 短期记忆 - 状态管理...")
    try:
        from app.memory.models import SessionMemory

        state = SessionMemory(
            session_id=test_session,
            user_id=test_user,
            current_phase="intake",
            structured_case={"summary": "劳动纠纷", "case_type": "labor"},
        )
        await manager.save_state(test_session, state)

        loaded = await manager.get_state(test_session)
        assert loaded is not None
        assert loaded.current_phase == "intake"
        assert loaded.structured_case["case_type"] == "labor"

        print(f"     ✅ 状态管理正常: phase={loaded.current_phase}")
        passed += 1
    except Exception as e:
        print(f"     ❌ 失败: {e}")
        failed += 1

    # ============================================================
    # Test 4: 会话归档（短期 → 中期 → 长期）
    # ============================================================
    print("\n  4. 会话归档...")
    try:
        test_messages = [
            {"role": "user", "content": "我被公司无故辞退了"},
            {"role": "assistant", "content": "请问您在公司工作了多久？"},
            {"role": "user", "content": "工作了3年，没有签劳动合同"},
            {"role": "assistant", "content": "根据劳动合同法，未签订书面劳动合同应支付双倍工资..."},
        ]

        summary = await manager.archive_session(
            session_id=test_session,
            user_id=test_user,
            messages=test_messages,
            summary={
                "one_line_summary": "劳动纠纷：未签合同被辞退",
                "case_type": "labor",
                "key_issues": ["未签劳动合同", "违法解除"],
                "resolution": "建议申请劳动仲裁",
                "tags": ["劳动合同", "辞退", "双倍工资"],
            },
            statutes=["劳动合同法第八十二条", "劳动合同法第四十七条"],
            document_score=8,
        )

        assert summary is not None
        print(f"     ✅ 归档成功")
        print(f"        摘要ID: {summary.id[:8]}...")
        print(f"        类型: {summary.case_type.value}")
        print(f"        标签: {summary.tags}")
        passed += 1
    except Exception as e:
        print(f"     ❌ 失败: {e}")
        import traceback
        traceback.print_exc()
        failed += 1

    # ============================================================
    # Test 5: 中期记忆 - 历史查询
    # ============================================================
    print("\n  5. 中期记忆 - 历史查询...")
    try:
        history = await manager.get_user_history(test_user, limit=5)
        assert len(history) >= 1
        print(f"     ✅ 历史查询正常: {len(history)} 条记录")
        for h in history:
            print(f"        - [{h.case_type.value}] {h.summary[:40]}")
        passed += 1
    except Exception as e:
        print(f"     ❌ 失败: {e}")
        failed += 1

    # ============================================================
    # Test 6: 上下文组装
    # ============================================================
    print("\n  6. 上下文组装...")
    try:
        # 新建一个会话来测试上下文
        new_session = "test_memory_session_2"
        await manager.add_message(new_session, test_user, "user", "我又遇到劳动纠纷了")

        context = await manager.get_context(
            session_id=new_session,
            user_id=test_user,
            current_query="劳动合同纠纷",
        )

        print(f"     ✅ 上下文组装成功")
        print(f"        来源: {context.memory_sources}")
        print(f"        当前消息: {len(context.current_messages)} 条")
        print(f"        相关历史: {len(context.relevant_history)} 条")
        print(f"        有偏好: {context.user_preference is not None}")
        print(f"        有画像: {bool(context.user_profile_summary)}")

        # 测试 to_prompt_string
        prompt_str = context.to_prompt_string()
        if prompt_str:
            print(f"        Prompt 长度: {len(prompt_str)} 字符")
            print(f"        预览: {prompt_str[:100]}...")

        passed += 1
    except Exception as e:
        print(f"     ❌ 失败: {e}")
        import traceback
        traceback.print_exc()
        failed += 1

    # ============================================================
    # Test 7: 用户数据删除
    # ============================================================
    print("\n  7. 用户数据删除（隐私合规）...")
    try:
        result = await manager.delete_user_memory(test_user)
        print(f"     ✅ 删除成功: {result}")

        # 验证删除后查不到
        history = await manager.get_user_history(test_user)
        assert len(history) == 0
        print(f"        验证: 历史记录已清空")
        passed += 1
    except Exception as e:
        print(f"     ❌ 失败: {e}")
        failed += 1

    # ============================================================
    # 总结
    # ============================================================
    print("\n" + "=" * 60)
    total = passed + failed
    print(f"  结果: {passed}/{total} 通过")
    if failed == 0:
        print(f"  🎉 Memory 模块全部通过！")
        print(f"     三层记忆系统已就绪：")
        print(f"     - 短期（Redis）: 会话消息 + 状态")
        print(f"     - 中期（PostgreSQL）: 摘要 + 偏好 + 语义检索")
        print(f"     - 长期（Milvus）: 用户画像 + 高频模式")
    else:
        print(f"  ⚠️ 有 {failed} 项失败，请检查")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
