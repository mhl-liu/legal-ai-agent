"""
RAGAS 评估模块

两者结合的评估方案：
1. RAGAS 库标准评估（Faithfulness, Relevancy, Precision, Recall）
2. 自定义法律领域指标（法条引用准确率, 法律逻辑评分, 风险提示覆盖率）

模块结构：
    tests/ragas_eval/
    ├── __init__.py          # 本文件
    ├── generator.py         # 测试集自动生成器
    ├── evaluator.py         # 评估器（RAGAS + 自定义）
    ├── testset.json         # 自动生成的测试集（运行后产生）
    └── report.json          # 评估报告（运行后产生）

快速使用：
    from tests.ragas_eval.generator import generate_with_llm, load_law_documents
    from tests.ragas_eval.evaluator import CombinedEvaluator

    # 生成测试集
    docs = load_law_documents("data/laws")
    await generate_with_llm(docs, test_size=20, output_path="testset.json")

    # 运行评估
    evaluator = CombinedEvaluator()
    await evaluator.initialize()
    report = await evaluator.evaluate(testset_path="testset.json", mode="both")
    evaluator.print_report(report)
"""
from tests.ragas_eval.evaluator import CombinedEvaluator, LegalCustomEvaluator
from tests.ragas_eval.generator import (
    load_law_documents,
    generate_with_llm,
    generate_with_ragas_lib,
)

__all__ = [
    "CombinedEvaluator",
    "LegalCustomEvaluator",
    "load_law_documents",
    "generate_with_llm",
    "generate_with_ragas_lib",
]
