"""
法律领域自定义评估指标

标准 RAGAS 指标不够用，法律场景需要额外评估：
1. 法条引用准确性：回答中引用的法条是否真实存在且引用正确
2. 法律逻辑性：法律推理是否合理
3. 实用性：回答是否对用户有实际帮助（可操作性）
4. 风险提示：是否提醒了用户注意事项和风险
"""
import json
import asyncio
from typing import List, Dict
from dataclasses import dataclass

from app.core.logging import get_logger
from app.llm import get_llm

logger = get_logger("legal_evaluator")


@dataclass
class LegalEvalResult:
    """法律领域评估结果"""
    query: str
    answer: str
    # 自定义指标
    citation_accuracy: float = 0.0      # 法条引用准确性
    legal_reasoning: float = 0.0        # 法律逻辑性
    practicality: float = 0.0           # 实用性
    risk_awareness: float = 0.0         # 风险提示
    # 综合
    legal_overall: float = 0.0
    details: Dict = None


LEGAL_EVAL_PROMPT = """你是一位资深法律专家和法律 AI 系统评估师。请从以下四个维度评估这个法律回答的质量。

## 用户问题：
{query}

## AI 回答：
{answer}

## 参考法条（标准答案应引用的法条）：
{ground_truth_articles}

## 评估维度：

### 1. 法条引用准确性 (citation_accuracy)
- 回答中引用的法条条号是否正确
- 引用的法条内容是否与原文一致（不歪曲）
- 是否遗漏了关键法条

### 2. 法律逻辑性 (legal_reasoning)
- 法律推理链条是否完整
- 因果关系是否正确
- 法律概念使用是否准确

### 3. 实用性 (practicality)
- 是否给出了具体可操作的建议
- 是否说明了维权途径和步骤
- 是否提供了时效、管辖等实务信息

### 4. 风险提示 (risk_awareness)
- 是否提醒了可能的法律风险
- 是否说明了举证责任
- 是否提示了需要注意的时间节点

## 请以 JSON 格式输出：
{{
    "citation_accuracy": {{
        "score": 0.0-1.0,
        "reason": "评分理由",
        "issues": ["问题1", "问题2"]
    }},
    "legal_reasoning": {{
        "score": 0.0-1.0,
        "reason": "评分理由",
        "issues": ["问题1"]
    }},
    "practicality": {{
        "score": 0.0-1.0,
        "reason": "评分理由",
        "suggestions": ["改进建议1"]
    }},
    "risk_awareness": {{
        "score": 0.0-1.0,
        "reason": "评分理由",
        "missing_risks": ["遗漏的风险提示"]
    }}
}}
"""


class LegalEvaluator:
    """法律领域自定义评估器"""

    def __init__(self):
        self.llm = get_llm("scoring")

    async def evaluate(
        self,
        testset: List[Dict],
        answers: List[str],
    ) -> List[LegalEvalResult]:
        """
        运行法律领域评估

        Args:
            testset: 测试集
            answers: 对应的 AI 回答

        Returns:
            评估结果列表
        """
        logger.info("开始法律领域评估", total=len(testset))

        results = []
        for i, (case, answer) in enumerate(zip(testset, answers)):
            result = await self._evaluate_single(case, answer)
            results.append(result)
            await asyncio.sleep(0.5)

            if (i + 1) % 5 == 0:
                logger.info("法律评估进度", current=i + 1, total=len(testset))

        return results

    async def _evaluate_single(self, case: Dict, answer: str) -> LegalEvalResult:
        """评估单条"""
        query = case["query"]
        ground_truth_articles = case.get("ground_truth_articles", [])

        prompt = LEGAL_EVAL_PROMPT.format(
            query=query,
            answer=answer,
            ground_truth_articles=", ".join(ground_truth_articles) if ground_truth_articles else "未提供",
        )

        try:
            response = await self.llm.chat([
                {"role": "system", "content": "你是资深法律评估专家，请严格以 JSON 格式输出。"},
                {"role": "user", "content": prompt},
            ], temperature=0.1, max_tokens=600, json_mode=True)

            result = json.loads(response.content)

            citation = float(result.get("citation_accuracy", {}).get("score", 0.5))
            reasoning = float(result.get("legal_reasoning", {}).get("score", 0.5))
            practicality = float(result.get("practicality", {}).get("score", 0.5))
            risk = float(result.get("risk_awareness", {}).get("score", 0.5))

            overall = (citation * 0.3 + reasoning * 0.3 + practicality * 0.25 + risk * 0.15)

            return LegalEvalResult(
                query=query,
                answer=answer,
                citation_accuracy=citation,
                legal_reasoning=reasoning,
                practicality=practicality,
                risk_awareness=risk,
                legal_overall=overall,
                details=result,
            )

        except Exception as e:
            logger.warning("法律评估失败", query=query[:30], error=str(e))
            return LegalEvalResult(
                query=query,
                answer=answer,
                citation_accuracy=0.5,
                legal_reasoning=0.5,
                practicality=0.5,
                risk_awareness=0.5,
                legal_overall=0.5,
                details={"error": str(e)},
            )

    @staticmethod
    def summarize(results: List[LegalEvalResult]) -> Dict:
        """汇总法律评估结果"""
        n = len(results)
        if n == 0:
            return {}

        return {
            "total_cases": n,
            "avg_citation_accuracy": sum(r.citation_accuracy for r in results) / n,
            "avg_legal_reasoning": sum(r.legal_reasoning for r in results) / n,
            "avg_practicality": sum(r.practicality for r in results) / n,
            "avg_risk_awareness": sum(r.risk_awareness for r in results) / n,
            "avg_legal_overall": sum(r.legal_overall for r in results) / n,
            # 找出最差的案例
            "worst_cases": sorted(
                [{"query": r.query[:50], "score": r.legal_overall} for r in results],
                key=lambda x: x["score"],
            )[:3],
        }
