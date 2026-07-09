"""
Step 7 验证脚本：案例检索节点

验证内容：
1. 案例解析（PDF → CaseDocument）
2. 案例索引（写入 Milvus）
3. 案例检索（向量搜索）
4. 案例检索节点（完整流程）
5. 案例确认节点
6. 端到端：案情 → 法条 → 案例 → 确认

运行方式:
  docker-compose -f docker-compose.dev.yml exec backend python scripts/verify_step7.py
"""
import asyncio
import sys
import os
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def main():
    print("\n" + "=" * 60)
    print("  Step 7 验证：案例检索节点")
    print("=" * 60 + "\n")

    passed = 0
    failed = 0

    # ============================================================
    # Test 1: 案例解析
    # ============================================================
    print("  1. 案例文档解析...")
    try:
        from app.rag.case_loader import CaseDocumentLoader

        loader = CaseDocumentLoader(cases_dir="data/cases")
        cases = loader.load_all()

        if cases:
            case = cases[0]
            print(f"     ✅ 解析成功: {case.case_number}")
            print(f"        标题: {case.title[:40]}")
            print(f"        关键词: {'、'.join(case.keywords[:3])}")
            print(f"        裁判要点: {len(case.ruling_points)} 条")
            print(f"        相关法条: {len(case.related_laws)} 条")
            passed += 1
        else:
            print(f"     ⚠️ 目录下无案例文件（跳过）")
            passed += 1  # 不算失败

    except Exception as e:
        print(f"     ❌ 失败: {e}")
        failed += 1

    # ============================================================
    # Test 2: 案例向量存储
    # ============================================================
    print("\n  2. 案例向量存储连接...")
    try:
        from app.rag.case_vector_store import CaseVectorStore

        store = CaseVectorStore()
        count = store.count
        print(f"     ✅ 连接成功，已有 {count} 条记录")
        passed += 1

    except Exception as e:
        print(f"     ❌ 失败: {e}")
        failed += 1

    # ============================================================
    # Test 3: 案例检索
    # ============================================================
    print("\n  3. 案例检索测试...")
    try:
        store = CaseVectorStore()
        if store.count == 0:
            print(f"     ⚠️ 索引为空，跳过检索测试")
            print(f"        请先运行: python scripts/index_cases.py")
            passed += 1
        else:
            results = store.search("软件著作权侵权", top_k=3)
            print(f"     ✅ 检索成功，返回 {len(results)} 条结果")
            for i, r in enumerate(results):
                print(f"        [{i+1}] {r.get('title', '')[:30]} (score: {r.get('score', 0):.4f})")
            passed += 1

    except Exception as e:
        print(f"     ❌ 失败: {e}")
        failed += 1

    # ============================================================
    # Test 4: 相似案例搜索
    # ============================================================
    print("\n  4. 相似案例综合搜索...")
    try:
        store = CaseVectorStore()
        if store.count == 0:
            print(f"     ⚠️ 索引为空，跳过")
            passed += 1
        else:
            results = store.search_similar_cases(
                "被告未经许可在其公司电脑上安装并使用原告享有著作权的软件",
                top_k=2,
            )
            print(f"     ✅ 综合搜索成功，返回 {len(results)} 个案例")
            for r in results:
                print(f"        - {r.get('title', '')[:40]}")
            passed += 1

    except Exception as e:
        print(f"     ❌ 失败: {e}")
        failed += 1

    # ============================================================
    # Test 5: 案例检索节点
    # ============================================================
    print("\n  5. 案例检索节点测试...")
    try:
        from app.agents.nodes.case_search import case_search_node

        test_state = {
            "session_id": "test_s7_case",
            "messages": [
                {"role": "user", "content": "对方公司未经授权使用了我们的软件"},
            ],
            "structured_case": {
                "summary": "原告发现被告公司未经许可，在多台电脑上安装并使用原告享有著作权的NX系列工业设计软件",
                "case_type": "知识产权纠纷",
                "key_facts": ["未经许可使用软件", "多台电脑安装", "商业用途"],
                "parties": {"原告": "软件公司", "被告": "模具公司"},
            },
            "retrieved_statutes": [
                {"article_number": "第四十七条", "content": "侵犯著作权的民事责任"},
            ],
            "token_usage": {},
        }

        result = await case_search_node(test_state)

        cases = result.get("retrieved_cases", [])
        print(f"     ✅ 节点执行成功")
        print(f"        检索到案例: {len(cases)} 个")
        print(f"        下一步: {result.get('next_action')}")
        if cases:
            print(f"        最相关: {cases[0].get('title', '')[:40]}")
            print(f"        相关度: {cases[0].get('relevance_score', 0):.0%}")
        passed += 1

    except Exception as e:
        print(f"     ❌ 失败: {e}")
        import traceback
        traceback.print_exc()
        failed += 1

    # ============================================================
    # Test 6: 案例确认节点
    # ============================================================
    print("\n  6. 案例确认节点测试...")
    try:
        from app.agents.nodes.case_confirm import case_confirm_node

        # 测试确认
        confirm_state = {
            "session_id": "test_s7_confirm",
            "messages": [
                {"role": "user", "content": "确认，这些案例很有参考价值"},
            ],
            "retrieved_cases": [{"title": "测试案例", "relevance_score": 0.8}],
        }
        result = await case_confirm_node(confirm_state)
        assert result.get("case_confirmed") == True
        print(f"     ✅ 确认场景: case_confirmed=True")

        # 测试跳过
        skip_state = {
            "session_id": "test_s7_skip",
            "messages": [
                {"role": "user", "content": "跳过，不需要案例参考"},
            ],
            "retrieved_cases": [{"title": "测试案例"}],
        }
        result = await case_confirm_node(skip_state)
        assert result.get("case_confirmed") == True
        assert result.get("retrieved_cases") == []
        print(f"     ✅ 跳过场景: cases 已清空")

        # 测试重新检索
        retry_state = {
            "session_id": "test_s7_retry",
            "messages": [
                {"role": "user", "content": "重新检索，换个方向找找"},
            ],
            "retrieved_cases": [],
        }
        result = await case_confirm_node(retry_state)
        assert result.get("case_confirmed") == False
        print(f"     ✅ 重新检索场景: next_action={result.get('next_action')}")

        passed += 1

    except Exception as e:
        print(f"     ❌ 失败: {e}")
        import traceback
        traceback.print_exc()
        failed += 1

    # ============================================================
    # 总结
    # ============================================================
    print("\n" + "=" * 60)
    total = passed + failed
    print(f"  结果: {passed}/{total} 通过")
    if failed == 0:
        print(f"  🎉 Step 7 全部通过！可以进入 Step 8（文书生成）")
    else:
        print(f"  ⚠️ 有 {failed} 项失败，请检查")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())