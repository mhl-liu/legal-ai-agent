"""
RAGAS 评估模块 - 两者结合版

结合方式：
1. RAGAS 库：标准四维度评估（Faithfulness, Relevancy, Precision, Recall）
2. 自定义指标：法律领域专属评估
   - statute_citation_accuracy: 法条引用准确率
   - legal_logic_score: 法律逻辑评分
   - risk_coverage: 风险提示覆盖率

使用方式：
    # 完整评估（RAGAS + 自定义）
    docker-compose -f docker-compose.dev.yml exec backend \
        python -m tests.ragas_eval.evaluator --mode both

    # 仅 RAGAS 标准评估
    python -m tests.ragas_eval.evaluator --mode ragas

    # 仅自定义法律指标
    python -m tests.ragas_eval.evaluator --mode custom

    # 指定测试集
    python -m tests.ragas_eval.evaluator --testset tests/ragas_eval/testset.json
"""
import os
import json
import asyncio
import argparse
import re
from typing import List, Dict, Any, Optional
from datetime import datetime
from dataclasses import dataclass, field

from app.core.logger import get_logger

logger = get_logger("ragas_eval.evaluator")


# ============================================================
# 评估结果数据结构
# ============================================================

@dataclass
class EvalResult:
    """单条评估结果"""
    question: str
    generated_answer: str
    ground_truth: str
    retrieved_contexts: List[str]
    ground_truth_contexts: List[str]

    # RAGAS 标准指标
    faithfulness: float = 0.0
    answer_relevancy: float = 0.0
    context_precision: float = 0.0
    context_recall: float = 0.0

    # 自定义法律指标
    statute_citation_accuracy: float = 0.0
    legal_logic_score: float = 0.0
    risk_coverage: float = 0.0

    # 元数据
    evolution_type: str = ""
    metadata: Dict = field(default_factory=dict)


# ============================================================
# Part A: RAGAS 库标准评估
# ============================================================

class RAGASLibEvaluator:
    """
    使用 RAGAS 库进行标准评估

    指标：
    - faithfulness: 回答是否忠实于上下文
    - answer_relevancy: 回答与问题的相关性
    - context_precision: 检索精确度
    - context_recall: 检索召回率
    """

    def __init__(self):
        self._check_dependencies()

    def _check_dependencies(self):
        """检查依赖"""
        try:
            import ragas
            from datasets import Dataset
            logger.info(f"RAGAS 版本: {ragas.__version__}")
        except ImportError:
            raise ImportError(
                "请安装 RAGAS: pip install ragas datasets langchain-openai"
            )

    async def evaluate(
        self,
        questions: List[str],
        answers: List[str],
        contexts: List[List[str]],
        ground_truths: List[str],
    ) -> Dict[str, Any]:
        """
        运行 RAGAS 标准评估

        Args:
            questions: 问题列表
            answers: 生成的回答列表
            contexts: 检索到的上下文列表
            ground_truths: 标准答案列表

        Returns:
            {"scores": {...}, "per_sample": [...]}
        """
        from ragas import evaluate as ragas_evaluate
        from ragas.metrics import (
            faithfulness,
            answer_relevancy,
            context_precision,
            context_recall,
        )
        from datasets import Dataset
        from langchain_openai import ChatOpenAI

        # 构建 Dataset
        eval_dataset = Dataset.from_dict({
            "question": questions,
            "answer": answers,
            "contexts": contexts,
            "ground_truth": ground_truths,
        })

        # 配置 LLM
        base_url = os.getenv("OPENAI_BASE_URL", "https://api.groq.com/openai/v1")
        api_key = os.getenv("OPENAI_API_KEY", "")
        model = os.getenv("OPENAI_MODEL", "openai/gpt-oss-120b").replace("openai/", "")

        llm = ChatOpenAI(
            model=model,
            openai_api_base=base_url,
            openai_api_key=api_key,
            temperature=0.1,
        )

        # 运行评估
        logger.info("开始 RAGAS 标准评估...")

        result = ragas_evaluate(
            dataset=eval_dataset,
            metrics=[
                faithfulness,
                answer_relevancy,
                context_precision,
                context_recall,
            ],
            llm=llm,
        )

        # 提取分数
        scores = {
            "faithfulness": round(result["faithfulness"], 4),
            "answer_relevancy": round(result["answer_relevancy"], 4),
            "context_precision": round(result["context_precision"], 4),
            "context_recall": round(result["context_recall"], 4),
        }

        logger.info(f"RAGAS 评估完成: {scores}")
        return {"scores": scores, "raw_result": result}


class LegalCustomEvaluator:
    """
    法律领域自定义评估指标

    指标：
    1. statute_citation_accuracy: 法条引用准确率
       - 回答中引用的法条号是否真实存在
       - 引用的法条内容是否与实际法条一致

    2. legal_logic_score: 法律逻辑评分
       - 是否有明确的法律关系认定
       - 是否有因果论证链
       - 结论是否有法条支撑

    3. risk_coverage: 风险提示覆盖率
       - 是否提示诉讼时效
       - 是否提示举证责任
       - 是否提示败诉风险
       - 是否提示执行风险
    """

    def __init__(self):
        self.known_statutes = set()  # 已知法条集合（用于验证引用）

    async def load_statute_index(self, docs_dir: str = "data/laws"):
        """加载法条索引，用于验证引用准确性"""
        from tests.ragas_eval.generator import load_law_documents

        documents = load_law_documents(docs_dir)
        for doc in documents:
            article_num = doc["metadata"].get("article_number", "")
            source = doc["metadata"].get("source", "")
            if article_num:
                self.known_statutes.add(f"{source}{article_num}")
                self.known_statutes.add(article_num)

        logger.info(f"已加载 {len(self.known_statutes)} 条法条索引")

    async def evaluate_citation_accuracy(
            self,
            answer: str,
            retrieved_contexts: List[str],
    ) -> Dict[str, Any]:
        """
        评估法条引用准确率

        检查：
        1. 回答中提到的法条号是否真实存在
        2. 引用的法条内容是否与检索到的一致
        """
        # 提取回答中的法条引用
        pattern = r'第[一二三四五六七八九十百千零\d]+条'
        cited_articles = re.findall(pattern, answer)

        if not cited_articles:
            return {
                "score": 0.5,  # 没有引用法条，给中间分
                "cited_count": 0,
                "valid_count": 0,
                "detail": "回答中未引用具体法条",
            }

        # 验证每条引用
        valid_count = 0
        invalid_articles = []

        for article in cited_articles:
            # 检查是否在已知法条中
            if article in self.known_statutes:
                valid_count += 1
            else:
                # 也检查是否在检索到的上下文中出现
                found_in_context = any(article in ctx for ctx in retrieved_contexts)
                if found_in_context:
                    valid_count += 1
                else:
                    invalid_articles.append(article)

        accuracy = valid_count / len(cited_articles) if cited_articles else 0

        return {
            "score": round(accuracy, 4),
            "cited_count": len(cited_articles),
            "valid_count": valid_count,
            "invalid_articles": invalid_articles,
            "detail": f"引用 {len(cited_articles)} 条法条，{valid_count} 条有效",
        }

    async def evaluate_legal_logic(
            self,
            question: str,
            answer: str,
            llm,
    ) -> Dict[str, Any]:
        """
        评估法律逻辑评分

        维度：
        - 法律关系认定 (30分)
        - 因果论证链 (30分)
        - 法条支撑结论 (25分)
        - 逻辑自洽性 (15分)
        """
        from app.llm.base1 import Message

        prompt = f"""你是一位资深法律文书审核专家。请评估以下法律回答的逻辑质量。

                    ## 用户问题
                    {question}

                    ## 法律回答
                    {answer[:2000]}

                    ## 评分维度（总分 100）

                    | 维度 | 分值 | 标准 |
                    |------|------|------|
                    | 法律关系认定 | 30 | 是否明确指出法律关系类型（合同、侵权、劳动等） |
                    | 因果论证链 | 30 | 是否有"因为A→所以B→因此C"的逻辑链 |
                    | 法条支撑结论 | 25 | 每个结论是否有对应法条支撑 |
                    | 逻辑自洽性 | 15 | 前后是否矛盾，论证是否完整 |

                    请输出 JSON：
                    ```json
                    {{
                        "total_score": 75,
                        "breakdown": {{
                            "legal_relationship": {{"score": 25, "max": 30, "comment": ""}},
                            "causal_chain": {{"score": 20, "max": 30, "comment": ""}},
                            "statute_support": {{"score": 18, "max": 25, "comment": ""}},
                            "consistency": {{"score": 12, "max": 15, "comment": ""}}
                        }},
                        "strengths": ["优点1"],
                        "weaknesses": ["不足1"]
                    }}
                    ```"""

        try:
            resp = await llm.chat(
                messages=[Message(role="user", content=prompt)],
                temperature=0.1,
            )
            match = re.search(r'\{.*\}', resp.content, re.DOTALL)
            if match:
                parsed = json.loads(match.group())
                score = parsed.get("total_score", 50) / 100  # 归一化到 0-1
                return {
                    "score": round(min(1.0, max(0.0, score)), 4),
                    "breakdown": parsed.get("breakdown", {}),
                    "strengths": parsed.get("strengths", []),
                    "weaknesses": parsed.get("weaknesses", []),
                }
        except Exception as e:
            logger.warning(f"法律逻辑评估失败: {e}")

        return {"score": 0.5, "breakdown": {}, "detail": "评估失败"}

    async def evaluate_risk_coverage(
            self,
            answer: str,
            llm,
    ) -> Dict[str, Any]:
        """
        评估风险提示覆盖率

        检查是否覆盖以下风险维度：
        1. 诉讼时效提醒
        2. 举证责任说明
        3. 败诉风险提示
        4. 执行风险提示
        5. 费用风险提示
        """
        from app.llm.base1 import Message

        prompt = f"""请检查以下法律回答是否包含了必要的风险提示。

                ## 法律回答
                {answer[:2000]}

                ## 需要检查的风险维度

                | 维度 | 说明 |
                |------|------|
                | 诉讼时效 | 是否提醒注意诉讼时效期限 |
                | 举证责任 | 是否说明需要准备什么证据 |
                | 败诉风险 | 是否提示可能败诉的情况 |
                | 执行风险 | 是否提示胜诉后执行可能遇到的问题 |
                | 费用风险 | 是否提示诉讼费、律师费等成本 |

                请输出 JSON：
                ```json
                {{
                    "covered": ["诉讼时效", "举证责任"],
                    "missing": ["败诉风险", "执行风险", "费用风险"],
                    "coverage_rate": 0.4,
                    "comment": "简短评价"
                }}
                ```"""

        try:
            resp = await llm.chat(
                messages=[Message(role="user", content=prompt)],
                temperature=0.1,
            )
            match = re.search(r'\{.*\}', resp.content, re.DOTALL)
            if match:
                parsed = json.loads(match.group())
                return {
                    "score": round(min(1.0, max(0.0, parsed.get("coverage_rate", 0.5))), 4),
                    "covered": parsed.get("covered", []),
                    "missing": parsed.get("missing", []),
                    "comment": parsed.get("comment", ""),
                }
        except Exception as e:
            logger.warning(f"风险覆盖评估失败: {e}")

        return {"score": 0.5, "covered": [], "missing": [], "comment": "评估失败"}


# ============================================================
# 主评估器（两者结合）
# ============================================================

class CombinedEvaluator:
    """
    组合评估器 - RAGAS 标准 + 自定义法律指标

    输出：
    - RAGAS 标准四维度分数
    - 法律领域三维度分数
    - 综合评分
    - 改进建议
    """

    def __init__(self):
        self.ragas_evaluator: Optional[RAGASLibEvaluator] = None
        self.custom_evaluator = LegalCustomEvaluator()
        self.results: List[EvalResult] = []

    async def initialize(self, docs_dir: str = "data/laws"):
        """初始化（加载法条索引）"""
        await self.custom_evaluator.load_statute_index(docs_dir)

        # 尝试加载 RAGAS 库
        try:
            self.ragas_evaluator = RAGASLibEvaluator()
            logger.info("✓ RAGAS 库已加载")
        except ImportError:
            logger.warning("⚠️ RAGAS 库未安装，将仅使用自定义评估")
            self.ragas_evaluator = None

    async def evaluate(
        self,
        testset_path: str = "tests/ragas_eval/testset.json",
        mode: str = "both",  # "ragas", "custom", "both"
    ) -> Dict[str, Any]:
        """
        运行完整评估

        Args:
            testset_path: 测试集路径
            mode: 评估模式

        Returns:
            完整评估报告
        """
        # 加载测试集
        with open(testset_path, "r", encoding="utf-8") as f:
            testset = json.load(f)

        logger.info(f"加载测试集: {len(testset)} 条样本")

        # 获取检索器和 LLM
        from app.rag.retriever2 import get_retriever
        from app.llm.factory1 import get_llm
        from app.llm.base1 import Message

        retriever = get_retriever()
        llm = get_llm()

        # Step 1: 对每条样本进行检索 + 生成
        questions = []
        answers = []
        all_contexts = []
        ground_truths = []
        eval_results = []

        for i, sample in enumerate(testset):
            question = sample["question"]
            ground_truth = sample["ground_truth"]

            logger.info(f"[{i+1}/{len(testset)}] 处理: {question[:40]}...")

            # 检索
            retrieved_docs = retriever.retrieve(query=question, top_k=10)
            retrieved_contexts = [doc.content for doc in retrieved_docs]

            # 生成回答
            context_text = "".join(retrieved_contexts[:5])
            gen_prompt = f"""基于以下法条内容，回答用户的法律问题。要求：
                            1. 引用具体法条条款号
                            2. 给出明确的法律分析
                            3. 提示相关风险
                            
                            ## 相关法条
                            {context_text[:3000]}
                            
                            ## 用户问题
                            {question}
                            
                            请给出专业的法律分析和建议："""

            response = await llm.chat(
                messages=[Message(role="user", content=gen_prompt)],
                temperature=0.3,
            )
            generated_answer = response.content

            questions.append(question)
            answers.append(generated_answer)
            all_contexts.append(retrieved_contexts[:5])
            ground_truths.append(ground_truth)

            # 自定义评估（逐条）
            eval_result = EvalResult(
                question=question,
                generated_answer=generated_answer,
                ground_truth=ground_truth,
                retrieved_contexts=retrieved_contexts,
                ground_truth_contexts=sample.get("contexts", []),
                evolution_type=sample.get("evolution_type", ""),
                metadata=sample.get("metadata", {}),
            )

            if mode in ["custom", "both"]:
                # 法条引用准确率
                citation_result = await self.custom_evaluator.evaluate_citation_accuracy(
                    answer=generated_answer,
                    retrieved_contexts=retrieved_contexts,
                )
                eval_result.statute_citation_accuracy = citation_result["score"]

                # 法律逻辑评分
                logic_result = await self.custom_evaluator.evaluate_legal_logic(
                    question=question,
                    answer=generated_answer,
                    llm=llm,
                )
                eval_result.legal_logic_score = logic_result["score"]

                # 风险提示覆盖率
                risk_result = await self.custom_evaluator.evaluate_risk_coverage(
                    answer=generated_answer,
                    llm=llm,
                )
                eval_result.risk_coverage = risk_result["score"]

            eval_results.append(eval_result)

        # Step 2: RAGAS 库批量评估
        ragas_scores = {}
        if mode in ["ragas", "both"] and self.ragas_evaluator:
            try:
                ragas_result = await self.ragas_evaluator.evaluate(
                    questions=questions,
                    answers=answers,
                    contexts=all_contexts,
                    ground_truths=ground_truths,
                )
                ragas_scores = ragas_result["scores"]
            except Exception as e:
                logger.error(f"RAGAS 库评估失败: {e}")
                # 降级为自定义评估
                ragas_scores = await self._fallback_ragas_eval(
                    questions, answers, all_contexts, ground_truths, llm
                )
        elif mode in ["ragas", "both"]:
            # RAGAS 库不可用，使用自定义实现
            ragas_scores = await self._fallback_ragas_eval(
                questions, answers, all_contexts, ground_truths, llm
            )

        # Step 3: 汇总结果
        custom_scores = {}
        if mode in ["custom", "both"]:
            custom_scores = {
                "statute_citation_accuracy": round(
                    sum(r.statute_citation_accuracy for r in eval_results) / len(eval_results), 4
                ),
                "legal_logic_score": round(
                    sum(r.legal_logic_score for r in eval_results) / len(eval_results), 4
                ),
                "risk_coverage": round(
                    sum(r.risk_coverage for r in eval_results) / len(eval_results), 4
                ),
            }

        # 综合报告
        report = self._build_report(
            ragas_scores=ragas_scores,
            custom_scores=custom_scores,
            eval_results=eval_results,
            mode=mode,
        )

        self.results = eval_results
        return report

    async def _fallback_ragas_eval(
        self,
        questions: List[str],
        answers: List[str],
        contexts: List[List[str]],
        ground_truths: List[str],
        llm,
    ) -> Dict[str, float]:
        """
        RAGAS 库不可用时的降级评估（LLM-as-Judge）
        """
        from app.llm.base1 import Message

        logger.info("使用 LLM-as-Judge 降级评估 RAGAS 指标...")

        all_scores = {
            "faithfulness": [],
            "answer_relevancy": [],
            "context_precision": [],
            "context_recall": [],
        }

        for i in range(len(questions)):
            ctx_text = "".join([c[:100] for c in contexts[i][:5]])

            prompt = f"""请评估以下 RAG 系统的输出质量。

                    问题：{questions[i]}
                    标准答案：{ground_truths[i][:200]}
                    检索到的上下文：{ctx_text[:500]}
                    生成的回答：{answers[i][:500]}
                    
                    请对以下四个维度打分（0.0-1.0）：
                    1. faithfulness（忠实度）：回答是否忠实于检索到的上下文
                    2. answer_relevancy（答案相关性）：回答与问题的相关程度
                    3. context_precision（上下文精确度）：检索到的内容有多少是相关的
                    4. context_recall（上下文召回率）：标准答案的信息是否被检索到
                    
                    只输出 JSON：
                    ```json
                    {{"faithfulness": 0.8, "answer_relevancy": 0.7, "context_precision": 0.6, "context_recall": 0.5}}
                    ```"""

            try:
                resp = await llm.chat(
                    messages=[Message(role="user", content=prompt)],
                    temperature=0.1,
                )
                match = re.search(r'\{.*?\}', resp.content, re.DOTALL)
                if match:
                    parsed = json.loads(match.group())
                    for key in all_scores:
                        val = min(1.0, max(0.0, parsed.get(key, 0.5)))
                        all_scores[key].append(val)
            except Exception:
                for key in all_scores:
                    all_scores[key].append(0.5)

        # 取平均
        return {
            key: round(sum(vals) / len(vals), 4) if vals else 0.5
            for key, vals in all_scores.items()
        }

    def _build_report(
        self,
        ragas_scores: Dict[str, float],
        custom_scores: Dict[str, float],
        eval_results: List[EvalResult],
        mode: str,
    ) -> Dict[str, Any]:
        """构建完整评估报告"""

        # 综合分数
        all_scores = {**ragas_scores, **custom_scores}
        overall_score = round(sum(all_scores.values()) / len(all_scores), 4) if all_scores else 0

        # 按题型分组统计
        by_type = {}
        for r in eval_results:
            etype = r.evolution_type or "unknown"
            if etype not in by_type:
                by_type[etype] = []
            by_type[etype].append(r)

        type_scores = {}
        for etype, results in by_type.items():
            type_scores[etype] = {
                "count": len(results),
                "avg_citation_accuracy": round(
                    sum(r.statute_citation_accuracy for r in results) / len(results), 4
                ) if results else 0,
                "avg_logic_score": round(
                    sum(r.legal_logic_score for r in results) / len(results), 4
                ) if results else 0,
            }

        # 生成建议
        suggestions = self._generate_suggestions(ragas_scores, custom_scores)

        # 评级
        if overall_score >= 0.85:
            grade = "🟢 优秀"
            grade_desc = "RAG 系统表现优异，可以上线"
        elif overall_score >= 0.70:
            grade = "🟡 良好"
            grade_desc = "基本可用，建议优化薄弱环节后上线"
        elif overall_score >= 0.50:
            grade = "🟠 一般"
            grade_desc = "需要较大优化，不建议直接上线"
        else:
            grade = "🔴 较差"
            grade_desc = "需要重新审视方案"

        report = {
            "timestamp": datetime.now().isoformat(),
            "mode": mode,
            "sample_count": len(eval_results),
            "overall_score": overall_score,
            "grade": grade,
            "grade_description": grade_desc,
            "ragas_scores": ragas_scores,
            "custom_scores": custom_scores,
            "by_evolution_type": type_scores,
            "suggestions": suggestions,
            "per_sample": [
                {
                    "question": r.question[:80],
                    "evolution_type": r.evolution_type,
                    "ragas": {
                        "faithfulness": r.faithfulness,
                        "answer_relevancy": r.answer_relevancy,
                        "context_precision": r.context_precision,
                        "context_recall": r.context_recall,
                    },
                    "custom": {
                        "citation_accuracy": r.statute_citation_accuracy,
                        "logic_score": r.legal_logic_score,
                        "risk_coverage": r.risk_coverage,
                    },
                }
                for r in eval_results
            ],
        }

        return report

    def _generate_suggestions(
        self,
        ragas_scores: Dict[str, float],
        custom_scores: Dict[str, float],
    ) -> List[str]:
        """根据分数生成改进建议"""
        suggestions = []

        # RAGAS 指标建议
        if ragas_scores.get("context_precision", 1) < 0.7:
            suggestions.append(
                "📌 检索精确度不足 → 建议：加强 Cross-Encoder Rerank，"
                "提高相似度阈值过滤不相关结果"
            )
        if ragas_scores.get("context_recall", 1) < 0.7:
            suggestions.append(
                "📌 检索召回率不足 → 建议：增大 top_k，优化法条切分粒度，"
                "考虑 Query 扩展（同义词/上位概念）"
            )
        if ragas_scores.get("faithfulness", 1) < 0.7:
            suggestions.append(
                "📌 忠实度不足（存在幻觉）→ 建议：在 Prompt 中强调"
                "'仅基于提供的法条回答，不要编造'，降低 temperature"
            )
        if ragas_scores.get("answer_relevancy", 1) < 0.7:
            suggestions.append(
                "📌 答案相关性不足 → 建议：优化案情理解（intake）环节，"
                "确保 Query 改写准确反映用户意图"
            )

        # 自定义指标建议
        if custom_scores.get("statute_citation_accuracy", 1) < 0.7:
            suggestions.append(
                "⚖️ 法条引用准确率低 → 建议：在生成 Prompt 中要求"
                "'只引用检索结果中出现的法条'，加入后处理验证"
            )
        if custom_scores.get("legal_logic_score", 1) < 0.7:
            suggestions.append(
                "⚖️ 法律逻辑评分低 → 建议：优化文书生成 Prompt，"
                "要求按'法律关系→事实认定→法条适用→结论'结构输出"
            )
        if custom_scores.get("risk_coverage", 1) < 0.7:
            suggestions.append(
                "⚖️ 风险提示覆盖不足 → 建议：在文书生成 Prompt 中"
                "增加'必须包含诉讼时效、举证责任、败诉风险提示'的要求"
            )

        if not suggestions:
            suggestions.append("✅ 各项指标表现良好，继续保持！")

        return suggestions

    def export_report(
        self,
        report: Dict[str, Any],
        output_path: str = "tests/ragas_eval/report.json",
    ):
        """导出评估报告"""
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        logger.info(f"✓ 评估报告已导出: {output_path}")

    def print_report(self, report: Dict[str, Any]):
        """打印评估报告到终端"""
        print(f"{'='*60}")
        print(f"  RAGAS + 法律领域 综合评估报告")
        print(f"  {report['timestamp']}")
        print(f"{'='*60}")

        print(f"  综合评分: {report['overall_score']:.2%}  {report['grade']}")
        print(f"  {report['grade_description']}")
        print(f"  样本数量: {report['sample_count']}")

        if report.get("ragas_scores"):
            print(f"{'─'*40}")
            print(f"  RAGAS 标准指标:")
            print(f"  {'─'*40}")
            for key, val in report["ragas_scores"].items():
                bar = "█" * int(val * 20) + "░" * (20 - int(val * 20))
                print(f"    {key:<22} {bar} {val:.2%}")

        if report.get("custom_scores"):
            print(f"{'─'*40}")
            print(f"  法律领域自定义指标:")
            print(f"  {'─'*40}")
            labels = {
                "statute_citation_accuracy": "法条引用准确率",
                "legal_logic_score": "法律逻辑评分",
                "risk_coverage": "风险提示覆盖率",
            }
            for key, val in report["custom_scores"].items():
                label = labels.get(key, key)
                bar = "█" * int(val * 20) + "░" * (20 - int(val * 20))
                print(f"    {label:<16} {bar} {val:.2%}")

        if report.get("by_evolution_type"):
            print(f"{'─'*40}")
            print(f"  按题型分组:")
            print(f"  {'─'*40}")
            for etype, data in report["by_evolution_type"].items():
                print(f"    {etype}: {data['count']} 条 | "
                      f"引用准确率={data['avg_citation_accuracy']:.2%} | "
                      f"逻辑分={data['avg_logic_score']:.2%}")

        if report.get("suggestions"):
            print(f"{'─'*40}")
            print(f"  改进建议:")
            print(f"  {'─'*40}")
            for s in report["suggestions"]:
                print(f"    {s}")

        print(f"{'='*60}")


# ============================================================
# 主入口
# ============================================================

async def main():
    parser = argparse.ArgumentParser(description="RAGAS + 法律领域 综合评估")
    parser.add_argument(
        "--mode", choices=["ragas", "custom", "both"], default="both",
        help="评估模式",
    )
    parser.add_argument(
        "--testset", default="tests/ragas_eval/testset.json",
        help="测试集路径",
    )
    parser.add_argument(
        "--docs-dir", default="data/laws",
        help="法条文档目录（用于验证引用）",
    )
    parser.add_argument(
        "--output", default="tests/ragas_eval/report.json",
        help="报告输出路径",
    )
    parser.add_argument(
        "--generate-testset", action="store_true",
        help="先自动生成测试集再评估",
    )
    parser.add_argument(
        "--testset-size", type=int, default=20,
        help="自动生成测试集的数量",
    )
    args = parser.parse_args()

    # 如果需要先生成测试集
    if args.generate_testset or not os.path.exists(args.testset):
        print("📝 测试集不存在或指定了 --generate-testset，先生成测试集...")
        from tests.ragas_eval.generator import load_law_documents, generate_with_llm

        documents = load_law_documents(args.docs_dir)
        if documents:
            await generate_with_llm(documents, args.testset_size, args.testset)
        else:
            print("❌ 未找到法条文档")
            return

    # 初始化评估器
    evaluator = CombinedEvaluator()
    await evaluator.initialize(args.docs_dir)

    # 运行评估
    print(f"🚀 开始评估 (mode={args.mode})...")
    report = await evaluator.evaluate(
        testset_path=args.testset,
        mode=args.mode,
    )

    # 输出报告
    evaluator.print_report(report)
    evaluator.export_report(report, args.output)

    print(f"📄 详细报告已保存: {args.output}")


if __name__ == "__main__":
    asyncio.run(main())