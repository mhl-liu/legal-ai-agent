"""
Step 8 验证脚本：文书生成 + 评分 + 确认 + 完成

验证内容：
1. 文书生成节点（法律意见书）
2. 文书评分节点
3. 文书确认节点（确认/修改/换类型）
4. 完成节点
5. 端到端：案情 → 法条 → 案例 → 文书 → 完成

运行方式:
  docker-compose -f docker-compose.dev.yml exec backend python scripts/verify_step8.py
"""
import asyncio
import sys
import os
from typing import cast

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.agents.state import GraphState
async def main():
    print("\n" + "=" * 60)
    print("  Step 8 验证：文书生成 + 全链路")
    print("=" * 60 + "\n")

    passed = 0
    failed = 0

    # 公共测试 state
    base_state = {
        "session_id": "test_s8",
        "user_id": "test_user",
        "messages": [
            {"role": "user", "content": "对方公司未经授权使用了我们的软件，我想起诉"},
        ],
        "structured_case": {
            "summary": "原告发现被告公司未经许可，在多台电脑上安装并使用原告享有著作权的NX系列工业设计软件，造成经济损失约260万元。",
            "case_type": "知识产权纠纷",
            "key_facts": [
                "被告未经许可安装使用原告软件",
                "涉及多台电脑（至少13台）",
                "被告在证据保全时暴力阻碍",
                "原告经济损失约260万元",
            ],
            "parties": {"原告": "西某工业软件有限公司", "被告": "广州沃某模具有限公司"},
        },
        "retrieved_statutes": [
            {"article_number": "第四十七条", "content": "有下列侵权行为的，应当根据情况，承担停止侵害、消除影响、赔礼道歉、赔偿损失等民事责任..."},
            {"article_number": "第四十八条", "content": "侵犯著作权或者与著作权有关的权利的，侵权人应当按照权利人因此受到的实际损失..."},
            {"article_number": "第五十三条", "content": "复制品的出版者、制作者不能证明其出版、制作有合法授权的..."},
        ],
        "retrieved_cases": [
            {
                "title": "西某工业软件有限公司诉广州沃某模具有限公司侵害计算机软件著作权纠纷案",
                "case_number": "指导性案例279号",
                "keywords": "计算机软件、著作权、侵权",
                "ruling_points": "在软件著作权侵权案件中，如果著作权人举证证明被诉侵权软件与其软件具有相同的特征性信息，可以认定实质性相似。",
                "relevance_score": 0.92,
                "relevance_reason": "案情高度相似，均为未经许可使用商业软件",
            },
        ],
        "token_usage": {},
    }

    # ============================================================
    # Test 1: 文书生成节点
    # ============================================================
    print("  1. 文书生成节点...")
    try:
        from app.agents.nodes.document_generation import document_generation_node
        base_state1: GraphState = cast(GraphState, base_state)
        result = await document_generation_node(base_state1)


        legal_doc = result.get("legal_document")
        assert legal_doc is not None, "legal_document 为空"
        assert "content" in legal_doc, "缺少 content 字段"
        assert len(legal_doc["content"]) > 100, "内容太短"

        doc_type = result.get("document_type", "")
        print(f"     ✅ 文书生成成功")
        print(f"        类型: {doc_type}")
        print(f"        标题: {legal_doc.get('title', '')[:40]}")
        print(f"        内容长度: {len(legal_doc['content'])} 字")
        print(f"        下一步: {result.get('next_action')}")
        passed += 1

        # 保存给后续测试用
        base_state["legal_document"] = legal_doc
        base_state["document_type"] = doc_type

    except Exception as e:
        print(f"     ❌ 失败: {e}")
        import traceback
        traceback.print_exc()
        failed += 1

    # ============================================================
    # Test 2: 文书评分节点
    # ============================================================
    print("\n  2. 文书评分节点...")
    try:
        from app.agents.nodes.document_scoring import document_scoring_node

        result = await document_scoring_node(base_state)

        score = result.get("doc_score", 0)
        next_action = result.get("next_action", "")
        print(f"     ✅ 评分完成")
        print(f"        分数: {score}/10")
        print(f"        通过: {'是' if next_action == 'document_confirm' else '否'}")
        if result.get("doc_feedback"):
            print(f"        反馈: {result['doc_feedback'][:80]}...")
        passed += 1

        base_state["doc_score"] = score

    except Exception as e:
        print(f"     ❌ 失败: {e}")
        import traceback
        traceback.print_exc()
        failed += 1

    # ============================================================
    # Test 3: 文书确认节点 - 确认场景
    # ============================================================
    print("\n  3. 文书确认节点（确认场景）...")
    try:
        from app.agents.nodes.document_confirm import document_confirm_node

        confirm_state = {
            **base_state,
            "messages": base_state["messages"] + [
                {"role": "assistant", "content": "文书已生成..."},
                {"role": "user", "content": "确认，没问题"},
            ],
        }

        result = await document_confirm_node(confirm_state)
        debug = result.get("document_confirmed")
        print (debug)
        assert result.get("document_confirmed") == True
        assert result.get("next_action") == "proceed_to_complete"
        print(f"     ✅ 确认场景通过: document_confirmed=True")
        passed += 1

    except Exception as e:
        print(f"     ❌ 失败: {e}")
        failed += 1

    # ============================================================
    # Test 4: 文书确认节点 - 修改场景
    # ============================================================
    print("\n  4. 文书确认节点（修改场景）...")
    try:
        modify_state = {
            **base_state,
            "messages": base_state["messages"] + [
                {"role": "assistant", "content": "文书已生成..."},
                {"role": "user", "content": "请修改一下，加上关于证据保全被阻碍的论述"},
            ],
        }

        result = await document_confirm_node(modify_state)
        assert result.get("document_confirmed") == False
        assert result.get("next_action") == "retry_document"
        assert "证据保全" in result.get("doc_feedback", "")
        print(f"     ✅ 修改场景通过: feedback 包含用户意见")
        passed += 1

    except Exception as e:
        print(f"     ❌ 失败: {e}")
        failed += 1

    # ============================================================
    # Test 5: 文书确认节点 - 换类型场景
    # ============================================================
    print("\n  5. 文书确认节点（换类型场景）...")
    try:
        change_state = {
            **base_state,
            "messages": base_state["messages"] + [
                {"role": "assistant", "content": "文书已生成..."},
                {"role": "user", "content": "换成起诉状"},
            ],
        }

        result = await document_confirm_node(change_state)
        assert result.get("document_confirmed") == False
        assert result.get("document_type") == "complaint"
        print(f"     ✅ 换类型场景通过: document_type=complaint")
        passed += 1

    except Exception as e:
        print(f"     ❌ 失败: {e}")
        failed += 1

    # ============================================================
    # Test 6: 完成节点
    # ============================================================
    print("\n  6. 完成节点...")
    try:
        from app.agents.nodes.complete import complete_node

        complete_state = {
            **base_state,
            "doc_score": 8.5,
        }

        result = await complete_node(complete_state)

        assert result.get("current_phase") == "completed"
        assert result.get("next_action") == "end"
        assert result.get("session_summary") is not None

        summary = result["session_summary"]
        final_msg = result["messages"][-1]["content"]

        print(f"     ✅ 完成节点通过")
        print(f"        摘要: {summary.get('one_line_summary', '')}")
        print(f"        标签: {summary.get('tags', [])}")
        print(f"        最终消息长度: {len(final_msg)} 字")
        print(f"        包含免责声明: {'免责声明' in final_msg}")
        passed += 1

    except Exception as e:
        print(f"     ❌ 失败: {e}")
        import traceback
        traceback.print_exc()
        failed += 1

    # ============================================================
    # Test 7: 端到端流程验证（节点串联）
    # ============================================================
    print("\n  7. 端到端节点串联验证...")
    try:
        from app.agents.nodes.case_search import case_search_node
        from app.agents.nodes.document_generation import document_generation_node
        from app.agents.nodes.document_scoring import document_scoring_node
        from app.agents.nodes.complete import complete_node

        # 模拟从案例检索开始
        e2e_state = {
            **base_state,
            "case_confirmed": True,
        }

        # 文书生成
        gen_result = await document_generation_node(e2e_state)
        e2e_state.update(gen_result)
        assert e2e_state.get("legal_document") is not None
        print(f"     → 文书生成: ✅ ({e2e_state['document_type']})")

        # 文书评分
        score_result = await document_scoring_node(e2e_state)
        e2e_state.update(score_result)
        print(f"     → 文书评分: ✅ ({e2e_state.get('doc_score', 0):.1f}/10)")

        # 完成
        complete_result = await complete_node(e2e_state)
        e2e_state.update(complete_result)
        assert e2e_state.get("current_phase") == "completed"
        print(f"     → 会话完成: ✅")

        print(f"     ✅ 端到端验证通过！")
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
        print(f"  🎉 Step 8 全部通过！")
        print(f"     所有节点已就绪，可以输出完整 graph.py 了！")
    else:
        print(f"  ⚠️ 有 {failed} 项失败，请检查")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
