"""
评估系统

选择 RAGAS 而非 LangChain QAEvalChain 的原因：
1. RAGAS 专为 RAG 系统设计，指标更全面
2. 支持无参考答案评估（faithfulness, relevancy）
3. 社区活跃，持续更新
4. 与 LangChain 兼容但更专业

评估维度：
- Faithfulness: 生成答案是否忠实于检索到的法条
- Answer Relevancy: 答案与问题的相关性
- Context Precision: 检索到的法条是否精确
- Context Recall: 是否检索到了所有相关法条
- Legal Accuracy: 自定义 - 法律分析的准确性
"""
from typing import List, Dict, Optional
from dataclasses import dataclass
import json


@dataclass
class EvalSample:
    """评估样本"""
    question: str  # 用户问题/案情
    answer: str  # Agent 生成的回答
    contexts: List[str]  # 检索到的法条
    ground_truth: Optional[str] = None  # 参考答案（可选）
    ground_truth_articles: Optional[List[str]] = None  # 应该检索到的法条


@dataclass
class EvalResult:
    """评估结果"""
    sample_id: str
    faithfulness: float  # 忠实度 [0,1]
    answer_relevancy: float  # 答案相关性 [0,1]
    context_precision: float  # 上下文精确度 [0,1]
    context_recall: float  # 上下文召回率 [0,1]
    legal_accuracy: float  # 法律准确性 [0,1]
    overall_score: float  # 综合分数


class LegalRAGEvaluator:
    """法律 RAG 系统评估器"""

    def __init__(self, llm_provider=None):
        """
        初始化评估器

        Args:
            llm_provider: LLM 提供者（用于 LLM-as-judge 评估）
        """
        self.llm = llm_provider

    async def evaluate_batch(self, samples: List[EvalSample]) -> List[EvalResult]:
        """批量评估"""
        results = []
        for i, sample in enumerate(samples):
            result = await self.evaluate_single(sample, sample_id=f"sample_{i}")
            results.append(result)
        return results

    async def evaluate_single(self, sample: EvalSample, sample_id: str = "") -> EvalResult:
        """评估单个样本"""

        # 1. Faithfulness - 答案是否基于检索到的上下文
        faithfulness = await self._eval_faithfulness(sample)

        # 2. Answer Relevancy - 答案是否回答了问题
        answer_relevancy = await self._eval_answer_relevancy(sample)

        # 3. Context Precision - 检索结果的精确度
        context_precision = self._eval_context_precision(sample)

        # 4. Context Recall - 检索结果的召回率
        context_recall = self._eval_context_recall(sample)

        # 5. Legal Accuracy - 法律分析准确性（LLM-as-judge）
        legal_accuracy = await self._eval_legal_accuracy(sample)

        # 综合分数（加权平均）
        overall = (
                faithfulness * 0.25 +
                answer_relevancy * 0.20 +
                context_precision * 0.20 +
                context_recall * 0.15 +
                legal_accuracy * 0.20
        )

        return EvalResult(
            sample_id=sample_id,
            faithfulness=faithfulness,
            answer_relevancy=answer_relevancy,
            context_precision=context_precision,
            context_recall=context_recall,
            legal_accuracy=legal_accuracy,
            overall_score=overall,
        )

    async def _eval_faithfulness(self, sample: EvalSample) -> float:
        """评估忠实度：答案中的陈述是否都能在上下文中找到依据"""
        if not self.llm or not sample.contexts:
            return 0.0

        from app.llm.base1 import Message

        prompt = f"""请评估以下回答的忠实度。忠实度指回答中的法律陈述是否都能在提供的法条中找到依据。

问题：{sample.question}

检索到的法条：
{chr(10).join(sample.contexts)}

Agent 的回答：
{sample.answer}

请给出 0-1 之间的分数，其中：
- 1.0 = 所有陈述都有法条依据
- 0.5 = 部分陈述有依据
- 0.0 = 完全没有依据

只输出一个数字，不要其他内容。"""

        messages = [Message(role="user", content=prompt)]
        response = await self.llm.chat(messages, temperature=0)

        try:
            return float(response.content.strip())
        except ValueError:
            return 0.5

    async def _eval_answer_relevancy(self, sample: EvalSample) -> float:
        """评估答案相关性"""
        if not self.llm:
            return 0.0

        from app.llm.base1 import Message

        prompt = f"""请评估以下回答与问题的相关性。

问题：{sample.question}

回答：{sample.answer}

评分标准（0-1）：
- 1.0 = 完全回答了问题，内容高度相关
- 0.7 = 基本回答了问题，有少量无关内容
- 0.4 = 部分相关，但遗漏了重要方面
- 0.0 = 完全不相关

只输出一个数字。"""

        messages = [Message(role="user", content=prompt)]
        response = await self.llm.chat(messages, temperature=0)

        try:
            return float(response.content.strip())
        except ValueError:
            return 0.5

    def _eval_context_precision(self, sample: EvalSample) -> float:
        """评估上下文精确度（如果有 ground truth articles）"""
        if not sample.ground_truth_articles or not sample.contexts:
            return 0.5  # 无法评估时返回中间值

        # 检索到的法条中，有多少是真正相关的
        relevant_count = 0
        for ctx in sample.contexts:
            for gt_article in sample.ground_truth_articles:
                if gt_article in ctx:
                    relevant_count += 1
                    break

        return relevant_count / len(sample.contexts) if sample.contexts else 0.0

    def _eval_context_recall(self, sample: EvalSample) -> float:
        """评估上下文召回率"""
        if not sample.ground_truth_articles or not sample.contexts:
            return 0.5

        # 应该检索到的法条中，有多少被检索到了
        found_count = 0
        for gt_article in sample.ground_truth_articles:
            for ctx in sample.contexts:
                if gt_article in ctx:
                    found_count += 1
                    break

        return found_count / len(sample.ground_truth_articles) if sample.ground_truth_articles else 0.0

    async def _eval_legal_accuracy(self, sample: EvalSample) -> float:
        """评估法律分析准确性（LLM-as-judge）"""
        if not self.llm:
            return 0.0

        from app.llm.base1 import Message

        prompt = f"""你是一位资深法律专家。请评估以下法律分析的准确性。

案情：{sample.question}

法律分析：{sample.answer}

评分标准（0-1）：
- 1.0 = 法律分析完全正确，适用法律准确，逻辑严密
- 0.7 = 基本正确，有小的瑕疵但不影响结论
- 0.4 = 部分正确，存在明显错误或遗漏
- 0.0 = 法律分析完全错误

只输出一个数字。"""

        messages = [Message(role="user", content=prompt)]
        response = await self.llm.chat(messages, temperature=0)

        try:
            return float(response.content.strip())
        except ValueError:
            return 0.5


class TestDatasetGenerator:
    """测试数据集生成器"""

    def __init__(self, llm_provider=None):
        self.llm = llm_provider

    async def generate_test_cases(self, num_cases: int = 20) -> List[Dict]:
        """
        生成测试案例

        比 LangChain QAGenerateChain 更适合法律场景：
        - 覆盖不同法律领域（合同、侵权、婚姻等）
        - 包含预期应检索到的法条
        - 难度分级
        """
        from app.llm.base1 import Message

        if not self.llm:
            return self._get_builtin_test_cases()

        prompt = f"""请生成 {num_cases} 个中国法律咨询测试案例，用于评估法律 AI 系统。

要求：
1. 覆盖民法典的不同编（总则、物权、合同、人格权、婚姻家庭、继承、侵权责任）
2. 每个案例包含：
   - question: 用户的案情描述或法律问题
   - expected_articles: 应该检索到的法条编号列表（如 ["第577条", "第584条"]）
   - difficulty: 难度（easy/medium/hard）
   - category: 法律类别

请以 JSON 数组格式输出。"""

        messages = [Message(role="user", content=prompt)]
        response = await self.llm.chat(messages, temperature=0.7)

        try:
            cases = json.loads(response.content)
            return cases
        except json.JSONDecodeError:
            return self._get_builtin_test_cases()

    @staticmethod
    def _get_builtin_test_cases() -> List[Dict]:
        """内置测试案例（兜底）"""
        return [
            {
                "question": "张三向李四借款10万元，约定年利率8%，借期一年。到期后李四拒不还款，张三应如何维权？",
                "expected_articles": ["第六百七十四条", "第六百七十五条", "第六百七十六条"],
                "difficulty": "easy",
                "category": "合同-借款"
            },
            {
                "question": "我在网上购买了一台笔记本电脑，收到后发现是翻新机，商家拒绝退货。我该怎么办？",
                "expected_articles": ["第一百四十八条", "第五百七十七条", "第五百八十二条"],
                "difficulty": "",
                "category": "消费-网购"
            }]
