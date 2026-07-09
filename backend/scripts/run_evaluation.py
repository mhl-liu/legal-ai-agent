"""
运行 RAGAS + 法律领域评估

运行方式:
  docker-compose -f docker-compose.dev.yml exec backend python scripts/run_evaluation.py

参数:
  --testset     测试集路径 (默认 data/evaluation/testset.json)
  --top-k       检索 top_k (默认 5)
  --run-name    本次评估名称
  --skip-legal  跳过法律领域评估（节省 API 调用）
"""
import asyncio
import argparse
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def main():
    parser = argparse.ArgumentParser(description="运行 RAGAS 评估")
    parser.add_argument("--testset", type=str, default="data/evaluation/testset.json", help="测试集路径")
    parser.add_argument("--top-k", type=int, default=5, help="检索 top_k")
    parser.add_argument("--run-name", type=str, default=None, help="评估名称")
    parser.add_argument("--skip-legal", action="store_true", help="跳过法律领域评估")
    args = parser.parse_args()

    print("\n" + "=" * 60)
    print("  Legal AI Agent - RAG 系统评估")
    print("=" * 60 + "\n")

    # 加载 BM25 索引
    print("  [准备] 加载 BM25 索引...")
    import redis as redis_lib
    from app.rag import bm25_store
    redis_client = redis_lib.from_url(os.environ.get("REDIS_URL", "redis://redis:6379/0"))
    loaded = bm25_store.load_from_redis(redis_client)
    redis_client.close()
    if loaded:
        print("  [准备] BM25 索引加载成功")
    else:
        print("  [警告] BM25 索引未找到，仅使用语义检索")
    print()

    # 加载测试集
    from app.evaluation.testset_generator import TestsetGenerator

    if not os.path.exists(args.testset):
        print(f"  ❌ 测试集不存在: {args.testset}")
        print(f"     请先运行: python scripts/generate_testset.py")
        sys.exit(1)

    testset = TestsetGenerator.load_testset(args.testset)
    print(f"  📋 测试集: {args.testset} ({len(testset)} 条)")
    print(f"  🔍 检索 top_k: {args.top_k}")
    print()

    start_time = time.time()

    # ============================================================
    # RAGAS 评估
    # ============================================================
    print("  📊 运行 RAGAS 标准评估...")
    print("  " + "-" * 40)

    from app.evaluation.ragas_evaluator import RagasEvaluator

    ragas_eval = RagasEvaluator(top_k=args.top_k)
    ragas_summary = await ragas_eval.evaluate(testset)

    print(f"\n  RAGAS 结果:")
    print(f"    Context Precision:  {ragas_summary.avg_context_precision:.3f}")
    print(f"    Context Recall:     {ragas_summary.avg_context_recall:.3f}")
    print(f"    Faithfulness:       {ragas_summary.avg_faithfulness:.3f}")
    print(f"    Answer Relevancy:   {ragas_summary.avg_answer_relevancy:.3f}")
    print(f"    综合得分:           {ragas_summary.avg_overall:.3f}")
    print()

    # ============================================================
    # 法律领域评估
    # ============================================================
    legal_results = None
    if not args.skip_legal:
        print("  ⚖️ 运行法律领域专项评估...")
        print("  " + "-" * 40)

        from app.evaluation.legal_evaluator import LegalEvaluator

        legal_eval = LegalEvaluator()
        # 用 RAGAS 阶段生成的回答
        answers = [r.generated_answer for r in ragas_summary.results]
        legal_results = await legal_eval.evaluate(testset, answers)

        legal_summary = LegalEvaluator.summarize(legal_results)
        print(f"\n  法律领域结果:")
        print(f"    法条引用准确性:  {legal_summary['avg_citation_accuracy']:.3f}")
        print(f"    法律逻辑性:      {legal_summary['avg_legal_reasoning']:.3f}")
        print(f"    实用性:          {legal_summary['avg_practicality']:.3f}")
        print(f"    风险提示:        {legal_summary['avg_risk_awareness']:.3f}")
        print(f"    法律综合:        {legal_summary['avg_legal_overall']:.3f}")
        print()

    # ============================================================
    # 生成报告
    # ============================================================
    from app.evaluation.report import generate_report

    report_path = generate_report(
        ragas_summary=ragas_summary,
        legal_results=legal_results,
        run_name=args.run_name,
    )

    elapsed = time.time() - start_time

    print("=" * 60)
    print(f"  🎉 评估完成！")
    print(f"     耗时: {elapsed:.1f} 秒")
    print(f"     报告: {report_path}")
    print(f"     综合得分: {ragas_summary.avg_overall:.3f}")
    if ragas_summary.avg_overall >= 0.8:
        print(f"     ✅ 质量良好，可以进入下一阶段")
    elif ragas_summary.avg_overall >= 0.6:
        print(f"     ⚠️ 质量一般，建议优化检索策略")
    else:
        print(f"     ❌ 质量较差，需要重点优化")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
