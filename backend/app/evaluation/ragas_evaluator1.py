
"""
RAGAS 评估器

两种模式：
1. 使用 ragas 库（推荐，指标更严谨）
2. 降级为自定义 LLM-as-Judge（ragas 库不可用时自动降级）

安装 ragas: pip install ragas>=0.2.0
"""
import json
import asyncio
from typing import List, Dict, Optional
from dataclasses import dataclass, field

from app.core.logging import get_logger
from app.core.config import settings
from app.llm import get_llm
from app.rag.retriever import Retriever

logger = get_logger("ragas_evaluator")

# 尝试导入 ragas
RAGAS_AVAILABLE = False
try:
    from ragas import evaluate as ragas_evaluate
    from ragas.metrics import (
        context_precision,
        context_recall,
        faithfulness,
        answer_relevancy,
    )
    from ragas.llms import LangchainLLMWrapper
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from datasets import Dataset
    RAGAS_AVAILABLE = True
    logger.info("ragas 库可用，使用标准评估")
except ImportError:
    logger.warning("ragas 库未安装，将使用自定义 LLM-as-Judge 降级评估")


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
    by_difficulty: Dict[str, Dict] = field(default_factory=dict)
    evaluation_mode: str = "unknown"  # "ragas" or "custom"


class RagasEvaluator:
    """RAGAS 评估器（自动选择 ragas 库或降级模式）"""

    def __init__(self, top_k: int = 5):
        self.retriever = Retriever()
        self.llm = get_llm("scoring")
        self.top_k = top_k

    async def evaluate(self, testset: List[Dict]) -> EvalSummary:
        """
        运行评估

        自动选择：
        - ragas 库可用 → 用 ragas 标准评估
        - ragas 库不可用 → 降级为自定义 LLM-as-Judge
        """
        logger.info("开始评估", total_cases=len(testset), ragas_available=RAGAS_AVAILABLE)

        # Step 1: 对所有用例执行检索 + 生成回答
        eval_data = await self._prepare_eval_data(testset)

        # Step 2: 计算指标
        if RAGAS_AVAILABLE:
            return await self._evaluate_with_ragas(eval_data, testset)
        else:
            return await self._evaluate_with_custom(eval_data, testset)

    async def _prepare_eval_data(self, testset: List[Dict]) -> List[Dict]:
        """准备评估数据：检索 + 生成回答"""
        eval_data = []

        for i, case in enumerate(testset):
            query = case["query"]

            # 检索
            results = self.retriever.search(query, top_k=self.top_k)
            retrieved_articles = [r.article_number for r in results]
            retrieved_contents = [r.content for r in results]

            # 生成回答
            answer = await self._generate_answer(query, retrieved_contents)

            eval_data.append({
                "query": query,
                "ground_truth": case.get("ground_truth", ""),
                "ground_truth_articles": case.get("ground_truth_articles", []),
                "retrieved_articles": retrieved_articles,
                "contexts": retrieved_contents,
                "answer": answer,
            })

            # Groq rate limit: 最多 30 req/min
            await asyncio.sleep(2)

            if (i + 1) % 5 == 0:
                logger.info("数据准备进度", current=i + 1, total=len(testset))

        return eval_data

    # ============================================================
    # 方式 1: 使用 ragas 库
    # ============================================================
    async def _evaluate_with_ragas(
        self, eval_data: List[Dict], testset: List[Dict]
    ) -> EvalSummary:
        """使用 ragas 库进行标准评估"""
        logger.info("使用 ragas 库评估")

        from langchain_openai import ChatOpenAI, OpenAIEmbeddings

        # 配置 ragas 使用 Groq API
        llm = ChatOpenAI(
            model=settings.agent_models.get("scoring", settings.openai_model),
            openai_api_key=settings.openai_api_key,
            openai_api_base=settings.openai_base_url,
            temperature=0.1,
            max_tokens=500,
        )

        # 构建 ragas Dataset
        dataset_dict = {
            "question": [d["query"] for d in eval_data],
            "answer": [d["answer"] for d in eval_data],
            "contexts": [d["contexts"] for d in eval_data],
            "ground_truth": [d["ground_truth"] for d in eval_data],
        }
        dataset = Dataset.from_dict(dataset_dict)

        # 运行 ragas 评估
        try:
            result = ragas_evaluate(
                dataset=dataset,
                metrics=[
                    context_precision,
                    context_recall,
                    faithfulness,
                    answer_relevancy,
                ],
                llm=LangchainLLMWrapper(llm),
                raise_exceptions=False,
            )

            # 解析结果
            scores = result.to_pandas()
            results = []
            for i, row in scores.iterrows():
                results.append(EvalResult(
                    query=eval_data[i]["query"],
                    ground_truth=eval_data[i]["ground_truth"],
                    ground_truth_articles=eval_data[i]["ground_truth_articles"],
                    retrieved_articles=eval_data[i]["retrieved_articles"],
                    retrieved_contents=eval_data[i]["contexts"],
                    generated_answer=eval_data[i]["answer"],
                    context_precision=float(row.get("context_precision", 0)),
                    context_recall=float(row.get("context_recall", 0)),
                    faithfulness=float(row.get("faithfulness", 0)),
                    answer_relevancy=float(row.get("answer_relevancy", 0)),
                    overall_score=float(row[["context_precision", "context_recall",
                                            "faithfulness", "answer_relevancy"]].mean()),
                ))

            summary = self._summarize(results, testset)
            summary.evaluation_mode = "ragas"
            return summary

        except Exception as e:
            logger.error("ragas 评估失败，降级为自定义评估", error=str(e))
            return await self._evaluate_with_custom(eval_data, testset)

    # ============================================================
    # 方式 2: 自定义 LLM-as-Judge（降级方案）
    # ============================================================
    async def _evaluate_with_custom(
        self, eval_data: List[Dict], testset: List[Dict]
    ) -> EvalSummary:
        """自定义 LLM-as-Judge 评估（降级方案）"""
        logger.info("使用自定义 LLM-as-Judge 评估")

        results = []
        for i, data in enumerate(eval_data):
            # Context Precision（精确计算，不需要 LLM）
            cp = self._calc_context_precision(
                data["retrieved_articles"],
                data["ground_truth_articles"],
            )

            # Context Recall（精确计算）
            cr = self._calc_context_recall(
                data["retrieved_articles"],
                data["ground_truth_articles"],
            )

            # Faithfulness（LLM 评分）
            faith = await self._calc_faithfulness(data["answer"], data["contexts"])

            # Answer Relevancy（LLM 评分）
            relevancy = await self._calc_answer_relevancy(data["query"], data["answer"])

            overall = (cp * 0.25 + cr * 0.25 + faith * 0.25 + relevancy * 0.25)

            results.append(EvalResult(
                query=data["query"],
                ground_truth=data["ground_truth"],
                ground_truth_articles=data["ground_truth_articles"],
                retrieved_articles=data["retrieved_articles"],
                retrieved_contents=data["contexts"],
                generated_answer=data["answer"],
                context_precision=cp,
                context_recall=cr,
                faithfulness=faith,
                answer_relevancy=relevancy,
                overall_score=overall,
            ))

            await asyncio.sleep(1)

        summary = self._summarize(results, testset)
        summary.evaluation_mode = "custom"
        return summary

    # ============================================================
    # 辅助方法
    # ============================================================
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

    def _calc_context_precision(self, retrieved: List[str], ground_truth: List[str]) -> float:
        """Context Precision: 加权精度"""
        if not ground_truth or not retrieved:
            return 0.0

        gt_set = set(ground_truth)
        relevant_count = 0
        precision_sum = 0.0

        for i, article in enumerate(retrieved):
            if article in gt_set:
                relevant_count += 1
                precision_sum += relevant_count / (i + 1)

        return precision_sum / relevant_count if relevant_count > 0 else 0.0

    def _calc_context_recall(self, retrieved: List[str], ground_truth: List[str]) -> float:
        """Context Recall: 召回率"""
        if not ground_truth:
            return 1.0
        gt_set = set(ground_truth)
        retrieved_set = set(retrieved)
        hits = len(gt_set & retrieved_set)
        return hits / len(gt_set)

    async def _calc_faithfulness(self, answer: str, contexts: List[str]) -> float:
        """Faithfulness: LLM 判断忠实度"""
        context_text = "\n".join(contexts[:5])
        prompt = f"""判断回答是否忠实于法条内容（不编造）。

法条：
{context_text[:1500]}

回答：
{answer}

以 JSON 输出：{{"score": 0.0-1.0, "reason": "理由"}}
"""
        try:
            response = await self.llm.chat([
                {"role": "system", "content": "你是法律审核专家，严格 JSON 输出。"},
                {"role": "user", "content": prompt},
            ], temperature=0.1, max_tokens=150, json_mode=True)
            result = json.loads(response.content)
            return float(result.get("score", 0.5))
        except Exception:
            return 0.5

    async def _calc_answer_relevancy(self, query: str, answer: str) -> float:
        """Answer Relevancy: LLM 判断相关性"""
        prompt = f"""判断回答与问题的相关性。

问题：{query}
回答：{answer}

以 JSON 输出：{{"score": 0.0-1.0, "reason": "理由"}}
"""
        try:
            response = await self.llm.chat([
                {"role": "system", "content": "你是评估专家，严格 JSON 输出。"},
                {"role": "user", "content": prompt},
            ], temperature=0.1, max_tokens=150, json_mode=True)
            result = json.loads(response.content)
            return float(result.get("score", 0.5))
        except Exception:
            return 0.5

    def _summarize(self, results: List[EvalResult], testset: List[Dict]) -> EvalSummary:
        """汇总"""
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
