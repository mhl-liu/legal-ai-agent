"""
RAGAS 评估器

结合 ragas 库标准指标 + 自定义 LLM-as-Judge 评估。

标准指标：
- Context Precision: 检索到的法条中，相关的排在前面的比例
- Context Recall: 应该检索到的法条，实际检索到了多少
- Faithfulness: 回答是否忠实于检索到的法条（不编造）
- Answer Relevancy: 回答与问题的相关性

评估流程：
1. 对每个测试用例，执行检索
2. 对每个测试用例，生成回答
3. 计算各项指标
"""
import json
import asyncio
from typing import List, Dict, Optional
from dataclasses import dataclass, field

from app.core.logging import get_logger
from app.llm import get_llm
from app.rag.retriever import Retriever

logger = get_logger("ragas_evaluator")


@dataclass
class EvalResult:
    """单条评估结果"""
    query: str
    ground_truth: str
    ground_truth_articles: List[str]
    retrieved_articles: List[str]
    retrieved_contents: List[str]
    generated_answer: str
    # 指标
    context_precision: float = 0.0
    context_recall: float = 0.0
    faithfulness: float = 0.0
    answer_relevancy: float = 0.0
    # 综合分
    overall_score: float = 0.0


@dataclass
class EvalSummary:
    """评估汇总"""
    total_cases: int = 0
    avg_context_precision: float = 0.0
    avg_context_recall: float = 0.0
    avg_faithfulness: float = 0.0
    avg_answer_relevancy: float = 0.0
    avg_overall: float = 0.0
    results: List[EvalResult] = field(default_factory=list)
    # 按难度分组
    by_difficulty: Dict[str, Dict] = field(default_factory=dict)


class RagasEvaluator:
    """RAGAS 评估器"""

    def __init__(self, top_k: int = 5):
        self.retriever = Retriever()
        self.llm = get_llm("scoring")  # 用于生成回答和评分
        self.top_k = top_k

    async def evaluate(self, testset: List[Dict]) -> EvalSummary:
        """
        运行完整评估

        Args:
            testset: 测试集列表

        Returns:
            EvalSummary
        """
        logger.info("开始 RAGAS 评估", total_cases=len(testset))

        results = []
        for i, case in enumerate(testset):
            logger.debug("评估进度", current=i + 1, total=len(testset))

            result = await self._evaluate_single(case)
            results.append(result)

            # 避免 API 限流
            await asyncio.sleep(0.5)

        # 汇总
        summary = self._summarize(results, testset)
        logger.info(
            "RAGAS 评估完成",
            total=summary.total_cases,
            precision=f"{summary.avg_context_precision:.3f}",
            recall=f"{summary.avg_context_recall:.3f}",
            faithfulness=f"{summary.avg_faithfulness:.3f}",
            relevancy=f"{summary.avg_answer_relevancy:.3f}",
            overall=f"{summary.avg_overall:.3f}",
        )

        return summary

    async def _evaluate_single(self, case: Dict) -> EvalResult:
        """评估单条用例"""
        query = case["query"]
        ground_truth = case["ground_truth"]
        ground_truth_articles = case.get("ground_truth_articles", [])

        # Step 1: 检索
        retrieval_results = self.retriever.search(query, top_k=self.top_k)
        retrieved_articles = [r.article_number for r in retrieval_results]
        retrieved_contents = [r.content for r in retrieval_results]

        # Step 2: 生成回答
        generated_answer = await self._generate_answer(query, retrieved_contents)

        # Step 3: 计算指标
        context_precision = self._calc_context_precision(
            retrieved_articles, ground_truth_articles
        )
        context_recall = self._calc_context_recall(
            retrieved_articles, ground_truth_articles
        )
        faithfulness = await self._calc_faithfulness(
            generated_answer, retrieved_contents
        )
        answer_relevancy = await self._calc_answer_relevancy(
            query, generated_answer
        )

        overall = (
            context_precision * 0.25 +
            context_recall * 0.25 +
            faithfulness * 0.25 +
            answer_relevancy * 0.25
        )

        return EvalResult(
            query=query,
            ground_truth=ground_truth,
            ground_truth_articles=ground_truth_articles,
            retrieved_articles=retrieved_articles,
            retrieved_contents=retrieved_contents,
            generated_answer=generated_answer,
            context_precision=context_precision,
            context_recall=context_recall,
            faithfulness=faithfulness,
            answer_relevancy=answer_relevancy,
            overall_score=overall,
        )

    async def _generate_answer(self, query: str, contexts: List[str]) -> str:
        """基于检索结果生成回答"""
        context_text = "\n\n".join(contexts[:5])

        prompt = f"""请根据以下法条内容，回答用户的法律问题。

                    ## 相关法条：
                    {context_text}
                    
                    ## 用户问题：
                    {query}
                    
                    ## 要求：
                    - 引用具体法条条号
                    - 用通俗语言解释
                    - 如果法条不足以回答，说明需要补充什么信息
                    """
        response = await self.llm.chat([
            {"role": "system", "content": "你是专业法律顾问，请基于提供的法条回答问题。"},
            {"role": "user", "content": prompt},
        ], temperature=0.3, max_tokens=500)

        return response.content.strip()

    def _calc_context_precision(
        self, retrieved: List[str], ground_truth: List[str]
    ) -> float:
        """
        Context Precision: 检索结果中相关法条的加权精度

        使用 Precision@K with position weighting:
        score = Σ (is_relevant_i * precision@i) / num_relevant_in_top_k
        """
        if not ground_truth or not retrieved:
            return 0.0

        gt_set = set(ground_truth)
        relevant_count = 0
        precision_sum = 0.0

        for i, article in enumerate(retrieved):
            if article in gt_set:
                relevant_count += 1
                precision_sum += relevant_count / (i + 1)

        if relevant_count == 0:
            return 0.0

        return precision_sum / relevant_count

    def _calc_context_recall(
        self, retrieved: List[str], ground_truth: List[str]
    ) -> float:
        """
        Context Recall: 应该检索到的法条中，实际检索到的比例
        """
        if not ground_truth:
            return 1.0  # 没有标准答案时默认满分

        gt_set = set(ground_truth)
        retrieved_set = set(retrieved)

        hits = len(gt_set & retrieved_set)
        return hits / len(gt_set)

    async def _calc_faithfulness(
        self, answer: str, contexts: List[str]
    ) -> float:
        """
        Faithfulness: 回答是否忠实于检索到的法条

        用 LLM 判断回答中的每个声明是否能从 context 中找到依据
        """
        context_text = "\n".join(contexts[:5])

        prompt = f"""请判断以下回答是否忠实于提供的法条内容（不编造、不歪曲）。

## 法条内容：
{context_text}

## 回答：
{answer}

## 请以 JSON 格式输出：
{{
    "score": 0.0-1.0的浮点数,
    "reason": "评分理由（30字以内）",
    "hallucinations": ["编造的内容（如果有）"]
}}

评分标准：
- 1.0: 完全忠实，所有声明都有法条依据
- 0.7-0.9: 基本忠实，有少量推理但合理
- 0.4-0.6: 部分忠实，有一些无依据的声明
- 0.0-0.3: 大量编造，与法条内容不符
"""
        try:
            response = await self.llm.chat([
                {"role": "system", "content": "你是法律文本审核专家，请严格以 JSON 格式输出。"},
                {"role": "user", "content": prompt},
            ], temperature=0.1, max_tokens=200, json_mode=True)

            result = json.loads(response.content)
            return float(result.get("score", 0.5))
        except Exception:
            return 0.5  # 解析失败给中间分

    async def _calc_answer_relevancy(self, query: str, answer: str) -> float:
        """
        Answer Relevancy: 回答与问题的相关性

        用 LLM 判断回答是否切题
        """
        prompt = f"""请判断以下回答与用户问题的相关性。

## 用户问题：
{query}

## 回答：
{answer}

## 请以 JSON 格式输出：
{{
    "score": 0.0-1.0的浮点数,
    "reason": "评分理由（30字以内）"
}}

评分标准：
- 1.0: 完全切题，直接回答了用户问题
- 0.7-0.9: 基本切题，回答了主要问题
- 0.4-0.6: 部分相关，但有偏题
- 0.0-0.3: 完全不相关
"""
        try:
            response = await self.llm.chat([
                {"role": "system", "content": "你是回答质量评估专家，请严格以 JSON 格式输出。"},
                {"role": "user", "content": prompt},
            ], temperature=0.1, max_tokens=150, json_mode=True)

            result = json.loads(response.content)
            return float(result.get("score", 0.5))
        except Exception:
            return 0.5

    def _summarize(self, results: List[EvalResult], testset: List[Dict]) -> EvalSummary:
        """汇总评估结果"""
        n = len(results)
        if n == 0:
            return EvalSummary()

        summary = EvalSummary(
            total_cases=n,
            avg_context_precision=sum(r.context_precision for r in results) / n,
            avg_context_recall=sum(r.context_recall for r in results) / n,
            avg_faithfulness=sum(r.faithfulness for r in results) / n,
            avg_answer_relevancy=sum(r.answer_relevancy for r in results) / n,
            avg_overall=sum(r.overall_score for r in results) / n,
            results=results,
        )

        # 按难度分组
        difficulty_groups = {}
        for i, result in enumerate(results):
            diff = testset[i].get("difficulty", "unknown") if i < len(testset) else "unknown"
            if diff not in difficulty_groups:
                difficulty_groups[diff] = []
            difficulty_groups[diff].append(result)

        for diff, group in difficulty_groups.items():
            gn = len(group)
            summary.by_difficulty[diff] = {
                "count": gn,
                "avg_context_precision": sum(r.context_precision for r in group) / gn,
                "avg_context_recall": sum(r.context_recall for r in group) / gn,
                "avg_faithfulness": sum(r.faithfulness for r in group) / gn,
                "avg_answer_relevancy": sum(r.answer_relevancy for r in group) / gn,
                "avg_overall": sum(r.overall_score for r in group) / gn,
            }

        return summary