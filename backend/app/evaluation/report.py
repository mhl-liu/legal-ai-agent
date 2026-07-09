"""
评估报告生成

将 RAGAS + 法律领域评估结果整合为可读报告。
支持输出 JSON 和 Markdown 格式。
"""
import json
from datetime import datetime
from typing import Dict, Optional
from pathlib import Path

from app.core.logging import get_logger
from app.evaluation.ragas_evaluator import EvalSummary
from app.evaluation.legal_evaluator import LegalEvalResult, LegalEvaluator

logger = get_logger("eval_report")


def generate_report(
    ragas_summary: EvalSummary,
    legal_results: list = None,
    output_dir: str = "data/evaluation/reports",
    run_name: str = None,
) -> str:
    """
    生成评估报告

    Args:
        ragas_summary: RAGAS 评估汇总
        legal_results: 法律领域评估结果
        output_dir: 输出目录
        run_name: 本次评估名称

    Returns:
        报告文件路径
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_name = run_name or f"eval_{timestamp}"

    # 创建输出目录
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    # 生成 JSON 报告
    json_report = _build_json_report(ragas_summary, legal_results, run_name)
    json_path = output_path / f"{run_name}.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(json_report, f, ensure_ascii=False, indent=2)

    # 生成 Markdown 报告
    md_report = _build_markdown_report(ragas_summary, legal_results, run_name)
    md_path = output_path / f"{run_name}.md"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_report)

    logger.info("评估报告已生成", json=str(json_path), md=str(md_path))
    return str(md_path)


def _build_json_report(
    ragas_summary: EvalSummary,
    legal_results: list,
    run_name: str,
) -> Dict:
    """构建 JSON 报告"""
    report = {
        "meta": {
            "run_name": run_name,
            "timestamp": datetime.now().isoformat(),
            "total_cases": ragas_summary.total_cases,
        },
        "ragas_metrics": {
            "context_precision": round(ragas_summary.avg_context_precision, 4),
            "context_recall": round(ragas_summary.avg_context_recall, 4),
            "faithfulness": round(ragas_summary.avg_faithfulness, 4),
            "answer_relevancy": round(ragas_summary.avg_answer_relevancy, 4),
            "overall": round(ragas_summary.avg_overall, 4),
        },
        "by_difficulty": ragas_summary.by_difficulty,
    }

    if legal_results:
        legal_summary = LegalEvaluator.summarize(legal_results)
        report["legal_metrics"] = legal_summary

    # 详细结果
    report["details"] = []
    for r in ragas_summary.results:
        detail = {
            "query": r.query,
            "ground_truth_articles": r.ground_truth_articles,
            "retrieved_articles": r.retrieved_articles,
            "context_precision": round(r.context_precision, 4),
            "context_recall": round(r.context_recall, 4),
            "faithfulness": round(r.faithfulness, 4),
            "answer_relevancy": round(r.answer_relevancy, 4),
            "overall": round(r.overall_score, 4),
        }
        report["details"].append(detail)

    return report


def _build_markdown_report(
    ragas_summary: EvalSummary,
    legal_results: list,
    run_name: str,
) -> str:
    """构建 Markdown 报告"""
    lines = []
    lines.append(f"# 法律 RAG 系统评估报告")
    lines.append(f"")
    lines.append(f"**评估名称：** {run_name}")
    lines.append(f"**评估时间：** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"**测试用例数：** {ragas_summary.total_cases}")
    lines.append(f"")

    # RAGAS 指标
    lines.append(f"## 📊 RAGAS 标准指标")
    lines.append(f"")
    lines.append(f"| 指标 | 分数 | 说明 |")
    lines.append(f"|------|------|------|")
    lines.append(f"| Context Precision | **{ragas_summary.avg_context_precision:.3f}** | 检索结果中相关法条的排序质量 |")
    lines.append(f"| Context Recall | **{ragas_summary.avg_context_recall:.3f}** | 应检索到的法条的召回率 |")
    lines.append(f"| Faithfulness | **{ragas_summary.avg_faithfulness:.3f}** | 回答对法条的忠实度 |")
    lines.append(f"| Answer Relevancy | **{ragas_summary.avg_answer_relevancy:.3f}** | 回答与问题的相关性 |")
    lines.append(f"| **综合得分** | **{ragas_summary.avg_overall:.3f}** | 四项加权平均 |")
    lines.append(f"")

    # 按难度分组
    if ragas_summary.by_difficulty:
        lines.append(f"## 📈 按难度分组")
        lines.append(f"")
        lines.append(f"| 难度 | 数量 | Precision | Recall | Faithfulness | Relevancy | 综合 |")
        lines.append(f"|------|------|-----------|--------|--------------|-----------|------|")
        for diff, metrics in ragas_summary.by_difficulty.items():
            lines.append(
                f"| {diff} | {metrics['count']} | "
                f"{metrics['avg_context_precision']:.3f} | "
                f"{metrics['avg_context_recall']:.3f} | "
                f"{metrics['avg_faithfulness']:.3f} | "
                f"{metrics['avg_answer_relevancy']:.3f} | "
                f"{metrics['avg_overall']:.3f} |"
            )
        lines.append(f"")

    # 法律领域指标
    if legal_results:
        legal_summary = LegalEvaluator.summarize(legal_results)
        lines.append(f"## ⚖️ 法律领域专项指标")
        lines.append(f"")
        lines.append(f"| 指标 | 分数 | 说明 |")
        lines.append(f"|------|------|------|")
        lines.append(f"| 法条引用准确性 | **{legal_summary['avg_citation_accuracy']:.3f}** | 引用法条是否正确 |")
        lines.append(f"| 法律逻辑性 | **{legal_summary['avg_legal_reasoning']:.3f}** | 推理链条是否合理 |")
        lines.append(f"| 实用性 | **{legal_summary['avg_practicality']:.3f}** | 建议是否可操作 |")
        lines.append(f"| 风险提示 | **{legal_summary['avg_risk_awareness']:.3f}** | 是否提醒注意事项 |")
        lines.append(f"| **法律综合** | **{legal_summary['avg_legal_overall']:.3f}** | 加权平均 |")
        lines.append(f"")

        # 最差案例
        if legal_summary.get("worst_cases"):
            lines.append(f"### ⚠️ 需要改进的案例")
            lines.append(f"")
            for wc in legal_summary["worst_cases"]:
                lines.append(f"- {wc['query']}... (得分: {wc['score']:.3f})")
            lines.append(f"")

    # 改进建议
    lines.append(f"## 💡 改进建议")
    lines.append(f"")

    if ragas_summary.avg_context_recall < 0.7:
        lines.append(f"- **检索召回率偏低**：考虑增加检索 top_k、优化切分粒度、或增加同义词扩展")
    if ragas_summary.avg_context_precision < 0.7:
        lines.append(f"- **检索精度偏低**：考虑加入 Rerank 模型、调整 RRF 权重")
    if ragas_summary.avg_faithfulness < 0.7:
        lines.append(f"- **忠实度偏低**：检查 Prompt 是否强调了\"基于法条回答\"、考虑加入引用约束")
    if ragas_summary.avg_answer_relevancy < 0.7:
        lines.append(f"- **相关性偏低**：优化回答生成 Prompt、确保问题理解准确")
    if ragas_summary.avg_overall >= 0.8:
        lines.append(f"- ✅ 整体表现良好，可以进入下一阶段开发")

    lines.append(f"")
    lines.append(f"---")
    lines.append(f"*报告由 Legal AI Agent 评估模块自动生成*")

    return "\n".join(lines)
