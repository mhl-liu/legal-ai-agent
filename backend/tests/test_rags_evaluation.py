
"""
RAGAS 评估模块

评估维度：
1. Faithfulness（忠实度）：生成的回答是否忠实于检索到的上下文
2. Answer Relevancy（答案相关性）：回答与问题的相关程度
3. Context Precision（上下文精确度）：检索到的上下文中有多少是相关的
4. Context Recall（上下文召回率）：相关上下文是否被检索到

使用方式：
    # 运行完整评估
    docker-compose -f docker-compose.dev.yml exec backend python -m tests.test_ragas_evaluation

    # 仅评估法条检索
    docker-compose -f docker-compose.dev.yml exec backend python -m tests.test_ragas_evaluation --mode statute

    # 仅评估案例检索
    docker-compose -f docker-compose.dev.yml exec backend python -m tests.test_ragas_evaluation --mode case

依赖：
    pip install ragas datasets
"""
import asyncio
import json
import argparse
from typing import List, Dict, Any
from datetime import datetime
from dataclasses import dataclass, field

from app.core.logger import get_logger

logger = get_logger("tests.ragas")


# ============================================================
# 测试数据集定义
# ============================================================

@dataclass
class EvalSample:
    """单条评估样本"""
    question: str                    # 用户问题/案情描述
    ground_truth: str                # 标准答案（人工标注）
    ground_truth_contexts: List[str] # 标准答案对应的法条/案例（人工标注）
    metadata: Dict[str, Any] = field(default_factory=dict)


# ----- 法条检索评估数据集 -----

STATUTE_EVAL_DATASET = [
    EvalSample(
        question="公司没有提前30天通知就把我辞退了，我能要求什么赔偿？",
        ground_truth="根据劳动合同法第四十条，用人单位未提前三十日书面通知解除合同的，应额外支付一个月工资作为代通知金。根据第八十七条，违法解除的应支付双倍经济补偿金（2N）。",
        ground_truth_contexts=[
            "劳动合同法第四十条",
            "劳动合同法第四十七条",
            "劳动合同法第八十七条",
        ],
        metadata={"category": "劳动纠纷", "difficulty": "medium"},
    ),
    EvalSample(
        question="我买的房子有质量问题，开发商不肯修，我该怎么办？",
        ground_truth="根据民法典第六百一十七条，出卖人交付的标的物不符合质量要求的，买受人可以要求修理、重作、更换、退货、减少价款或报酬。",
        ground_truth_contexts=[
            "民法典第六百一十七条",
            "民法典第五百七十七条",
            "民法典第五百八十二条",
        ],
        metadata={"category": "合同纠纷", "difficulty": "medium"},
    ),
    EvalSample(
        question="邻居装修把我家墙壁弄裂了，我能要求赔偿吗？",
        ground_truth="根据民法典第一千一百六十五条，行为人因过错侵害他人民事权益造成损害的，应当承担侵权责任。根据第一千一百八十四条，侵害他人财产的，按照损失发生时的市场价格或其他合理方式计算。",
        ground_truth_contexts=[
            "民法典第一千一百六十五条",
            "民法典第一千一百八十四条",
            "民法典第二百八十八条",
        ],
        metadata={"category": "侵权纠纷", "difficulty": "easy"},
    ),
    EvalSample(
        question="朋友借了我10万块钱，写了借条但到期不还，我该怎么起诉？",
        ground_truth="根据民法典第六百七十五条，借款人应当按照约定的期限返还借款。根据第一百八十八条，向人民法院请求保护民事权利的诉讼时效期间为三年。",
        ground_truth_contexts=[
            "民法典第六百七十五条",
            "民法典第六百七十六条",
            "民法典第一百八十八条",
        ],
        metadata={"category": "借贷纠纷", "difficulty": "easy"},
    ),
    EvalSample(
        question="我在网上买到假货，商家拒绝退款，我有什么权利？",
        ground_truth="根据民法典第一百四十八条，一方以欺诈手段使对方在违背真实意思的情况下实施的民事法律行为，受欺诈方有权请求撤销。消费者可要求退一赔三。",
        ground_truth_contexts=[
            "民法典第一百四十八条",
            "民法典第五百七十七条",
            "消费者权益保护法第五十五条",
        ],
        metadata={"category": "消费纠纷", "difficulty": "medium"},
    ),
    EvalSample(
        question="离婚时房子是婚前买的，对方能分吗？",
        ground_truth="根据民法典第一千零六十三条，一方的婚前财产为夫妻一方的个人财产。婚前购买的房产属于个人财产，离婚时对方无权分割。",
        ground_truth_contexts=[
            "民法典第一千零六十三条",
            "民法典第一千零六十二条",
            "民法典第一千零八十七条",
        ],
        metadata={"category": "婚姻家庭", "difficulty": "easy"},
    ),
    EvalSample(
        question="公司拖欠工资三个月了，我可以直接解除劳动合同吗？",
        ground_truth="根据劳动合同法第三十八条，用人单位未及时足额支付劳动报酬的，劳动者可以解除劳动合同。根据第四十六条，劳动者依照第三十八条解除合同的，用人单位应当支付经济补偿。",
        ground_truth_contexts=[
            "劳动合同法第三十八条",
            "劳动合同法第四十六条",
            "劳动合同法第四十七条",
        ],
        metadata={"category": "劳动纠纷", "difficulty": "medium"},
    ),
    EvalSample(
        question="我父亲去世没有留遗嘱，遗产应该怎么分配？",
        ground_truth="根据民法典第一千一百二十七条，遗产按照下列顺序继承：第一顺序为配偶、子女、父母。同一顺序继承人继承遗产的份额一般应当均等。",
        ground_truth_contexts=[
            "民法典第一千一百二十七条",
            "民法典第一千一百三十条",
            "民法典第一千一百二十二条",
        ],
        metadata={"category": "继承纠纷", "difficulty": "easy"},
    ),
]


# ----- 案例检索评估数据集 -----

CASE_EVAL_DATASET = [
    EvalSample(
        question="软件公司发现另一家公司未经授权使用了自己的软件，对方还阻挠证据保全，应该如何维权？",
        ground_truth="参考指导性案例279号，在软件著作权侵权案中，如果被告阻挠证据保全，法院可以作出不利推定，推定未保全的设备也安装了侵权软件，并将阻挠行为作为加重赔偿的考量因素。",
        ground_truth_contexts=[
            "指导性案例279号",
            "计算机软件著作权侵权",
            "证据保全阻挠",
        ],
        metadata={"category": "知识产权", "difficulty": "hard"},
    ),
    EvalSample(
        question="我的软件界面设计和对方的高度相似，但没有源代码对比，能认定侵权吗？",
        ground_truth="参考指导性案例279号裁判要旨，如果软件具有相同的特有名称、版本号、权利人信息或高度近似的界面设计，法院可以不经源代码比对直接认定实质性相似。",
        ground_truth_contexts=[
            "指导性案例279号",
            "实质性相似认定",
            "界面设计比对",
        ],
        metadata={"category": "知识产权", "difficulty": "hard"},
    ),
]


# ============================================================
# RAGAS 评估器
# ============================================================

class RAGASEvaluator:
    """
    RAGAS 评估器

    支持两种模式：
    1. 使用 ragas 库（需要 pip install ragas）
    2. 自定义评估（不依赖 ragas 库，用 LLM 打分）
    """

    def __init__(self, use_ragas_lib: bool = True):
        self.use_ragas_lib = use_ragas_lib
        self.results: List[Dict] = []

    async def evaluate_statute_retrieval(
        self,
        dataset: List[EvalSample] = None,
         ) -> Dict[str, Any]:
        """
        评估法条检索质量

        Returns:
            {
                "overall_scores": {
                    "context_precision": 0.85,
                    "context_recall": 0.78,
                    "faithfulness": 0.90,
                    "answer_relevancy": 0.82,
                },
                "per_sample": [...],
                "summary": "..."
            }
        """
        if dataset is None:
            dataset = STATUTE_EVAL_DATASET

        logger.info(f"开始法条检索评估，共 {len(dataset)} 条样本")

        # 获取检索器和 LLM
        from app.rag.retriever2 import get_retriever
        from app.llm.factory1 import get_llm
        from app.llm.base1 import Message

        retriever = get_retriever()
        llm = get_llm()

        per_sample_results = []

        for i, sample in enumerate(dataset):
            logger.info(f"评估样本 [{i+1}/{len(dataset)}]: {sample.question[:30]}...")

            # Step 1: 检索
            retrieved_docs = retriever.retrieve(query=sample.question, top_k=10)
            retrieved_contexts = [doc.content for doc in retrieved_docs]

            # Step 2: 生成回答
            context_text = "".join(retrieved_contexts[:5])
            answer_prompt = f"""基于以下法条内容，回答用户的法律问题。

                                ## 相关法条
                                {context_text}
                                
                                ## 用户问题
                                {sample.question}
                                
                                请给出专业的法律分析和建议："""

            response = await llm.chat(
                messages=[Message(role="user", content=answer_prompt)],
                temperature=0.3,
            )
            generated_answer = response.content

            # Step 3: 计算各维度分数
            scores = await self._compute_scores(
                question=sample.question,
                answer=generated_answer,
                contexts=retrieved_contexts,
                ground_truth=sample.ground_truth,
                ground_truth_contexts=sample.ground_truth_contexts,
                llm=llm,
            )

            per_sample_results.append({
                "question": sample.question,
                "category": sample.metadata.get("category", ""),
                "difficulty": sample.metadata.get("difficulty", ""),
                "generated_answer": generated_answer[:200],
                "retrieved_count": len(retrieved_docs),
                "scores": scores,
            })

        # 汇总
        overall = self._aggregate_scores(per_sample_results)

        result = {
            "eval_type": "statute_retrieval",
            "timestamp": datetime.now().isoformat(),
            "sample_count": len(dataset),
            "overall_scores": overall,
            "per_sample": per_sample_results,
            "summary": self._generate_summary(overall, "法条检索"),
        }

        self.results.append(result)
        return result

    async def evaluate_case_retrieval(
        self,
        dataset: List[EvalSample] = None,
    ) -> Dict[str, Any]:
        """评估案例检索质量"""
        if dataset is None:
            dataset = CASE_EVAL_DATASET

        logger.info(f"开始案例检索评估，共 {len(dataset)} 条样本")

        from app.rag.case_vector_store import CaseVectorStore
        from app.llm.factory1 import get_llm
        from app.llm.base1 import Message

        case_store = CaseVectorStore()
        llm = get_llm()

        per_sample_results = []

        for i, sample in enumerate(dataset):
            logger.info(f"评估样本 [{i+1}/{len(dataset)}]: {sample.question[:30]}...")

            # Step 1: 检索案例
            retrieved_cases = case_store.search(query=sample.question, top_k=5)
            retrieved_contexts = [case.get("content", "") for case in retrieved_cases]

            # Step 2: 生成回答
            context_text = "".join([c[:500] for c in retrieved_contexts[:3]])
            answer_prompt = f"""基于以下案例，分析用户的法律问题。

                                ## 相关案例
                                {context_text}
                                
                                ## 用户问题
                                {sample.question}
                                
                                请给出基于案例的法律分析："""

            response = await llm.chat(
                messages=[Message(role="user", content=answer_prompt)],
                temperature=0.3,
            )
            generated_answer = response.content

            # Step 3: 计算分数
            scores = await self._compute_scores(
                question=sample.question,
                answer=generated_answer,
                contexts=retrieved_contexts,
                ground_truth=sample.ground_truth,
                ground_truth_contexts=sample.ground_truth_contexts,
                llm=llm,
            )

            per_sample_results.append({
                "question": sample.question,
                "category": sample.metadata.get("category", ""),
                "difficulty": sample.metadata.get("difficulty", ""),
                "generated_answer": generated_answer[:200],
                "retrieved_count": len(retrieved_cases),
                "scores": scores,
            })

        overall = self._aggregate_scores(per_sample_results)

        result = {
            "eval_type": "case_retrieval",
            "timestamp": datetime.now().isoformat(),
            "sample_count": len(dataset),
            "overall_scores": overall,
            "per_sample": per_sample_results,
            "summary": self._generate_summary(overall, "案例检索"),
        }

        self.results.append(result)
        return result

    async def _compute_scores(
        self,
        question: str,
        answer: str,
        contexts: List[str],
        ground_truth: str,
        ground_truth_contexts: List[str],
        llm,
    ) -> Dict[str, float]:
        """
        计算 RAGAS 四个维度的分数

        使用 LLM-as-Judge 方式评估
        """
        from app.llm.base1 import Message

        scores = {}

        # ----- 1. Context Precision（上下文精确度）-----
        # 检索到的内容中，有多少是真正相关的
        precision_prompt = f"""请评估以下检索结果与问题的相关性。

                问题：{question}
                
                标准答案涉及的法条/案例：{json.dumps(ground_truth_contexts, ensure_ascii=False)}
                
                检索到的内容（前5条）：
                {chr(10).join([f"[{i+1}] {ctx[:100]}" for i, ctx in enumerate(contexts[:5])])}
                
                请判断检索到的5条内容中，有几条与标准答案涉及的法条/案例相关。
                只输出一个 JSON：{{"relevant_count": 数字, "total": 5, "precision": 0.0到1.0}}"""

        try:
            resp = await llm.chat(
                messages=[Message(role="user", content=precision_prompt)],
                temperature=0.1,
            )
            import re
            match = re.search(r'\{.*?\}', resp.content, re.DOTALL)
            if match:
                parsed = json.loads(match.group())
                scores["context_precision"] = min(1.0, max(0.0, parsed.get("precision", 0.5)))
            else:
                scores["context_precision"] = 0.5
        except Exception:
            scores["context_precision"] = 0.5

        # ----- 2. Context Recall（上下文召回率）-----
        # 标准答案中的法条，有多少被检索到了
        recall_prompt = f"""请评估检索的召回率。

        标准答案涉及的法条/案例：{json.dumps(ground_truth_contexts, ensure_ascii=False)}
        
        检索到的所有内容：
        {chr(10).join([f"[{i+1}] {ctx[:80]}" for i, ctx in enumerate(contexts[:10])])}
        
        请判断标准答案中的法条/案例，有几条出现在了检索结果中（内容匹配即可，不要求完全一致）。
        只输出一个 JSON：{{"found_count": 数字, "total_ground_truth": {len(ground_truth_contexts)}, "recall": 0.0到1.0}}"""

        try:
            resp = await llm.chat(
                messages=[Message(role="user", content=recall_prompt)],
                temperature=0.1,
            )
            match = re.search(r'\{.*?\}', resp.content, re.DOTALL)
            if match:
                parsed = json.loads(match.group())
                scores["context_recall"] = min(1.0, max(0.0, parsed.get("recall", 0.5)))
            else:
                scores["context_recall"] = 0.5
        except Exception:
            scores["context_recall"] = 0.5

        # ----- 3. Faithfulness（忠实度）-----
        # 生成的回答是否忠实于检索到的上下文（没有幻觉）
        faith_prompt = f"""请评估以下回答的忠实度（是否忠实于给定的上下文，没有编造信息）。
                    上下文：
                    {chr(10).join([ctx[:150] for ctx in contexts[:3]])}
                    
                    生成的回答：
                    {answer[:500]}
                    
                    评分标准：
                    - 1.0：回答完全基于上下文，没有编造
                    - 0.7-0.9：大部分基于上下文，少量推理
                    - 0.4-0.6：部分基于上下文，部分可能是编造
                    - 0.0-0.3：大量编造，与上下文不符
                    
                    只输出一个 JSON：{{"faithfulness": 0.0到1.0, "reason": "简短理由"}}"""

        try:
            resp = await llm.chat(
                messages=[Message(role="user", content=faith_prompt)],
                temperature=0.1,
            )
            match = re.search(r'\{.*?\}', resp.content, re.DOTALL)
            if match:
                parsed = json.loads(match.group())
                scores["faithfulness"] = min(1.0, max(0.0, parsed.get("faithfulness", 0.5)))
            else:
                scores["faithfulness"] = 0.5
        except Exception:
            scores["faithfulness"] = 0.5

        # ----- 4. Answer Relevancy（答案相关性）-----
        # 回答与问题的相关程度
        relevancy_prompt = f"""请评估以下回答与问题的相关性。

                    问题：{question}
                    
                    标准答案：{ground_truth[:200]}
                    
                    生成的回答：{answer[:500]}
                    
                    评分标准：
                    - 1.0：完全回答了问题，与标准答案一致
                    - 0.7-0.9：基本回答了问题，覆盖了主要要点
                    - 0.4-0.6：部分回答了问题，遗漏了重要内容
                    - 0.0-0.3：答非所问
                    
                    只输出一个 JSON：{{"answer_relevancy": 0.0到1.0, "reason": "简短理由"}}"""

        try:
            resp = await llm.chat(
                messages=[Message(role="user", content=relevancy_prompt)],
                temperature=0.1,
            )
            match = re.search(r'\{.*?\}', resp.content, re.DOTALL)
            if match:
                parsed = json.loads(match.group())
                scores["answer_relevancy"] = min(1.0, max(0.0, parsed.get("answer_relevancy", 0.5)))
            else:
                scores["answer_relevancy"] = 0.5
        except Exception:
            scores["answer_relevancy"] = 0.5

        return scores

    def _aggregate_scores(self, per_sample_results: List[Dict]) -> Dict[str, float]:
        """汇总所有样本的分数"""
        metrics = ["context_precision", "context_recall", "faithfulness", "answer_relevancy"]
        overall = {}

        for metric in metrics:
            values = [
                s["scores"].get(metric, 0)
                for s in per_sample_results
                if metric in s.get("scores", {})
            ]
            overall[metric] = round(sum(values) / len(values), 4) if values else 0

        # 综合分数
        overall["overall"] = round(sum(overall.values()) / len(overall), 4)

        return overall

    def _generate_summary(self, overall: Dict[str, float], eval_name: str) -> str:
        """生成评估总结"""
        lines = [
            f"=== {eval_name} RAGAS 评估报告 ===",
            f"",
            f"综合得分: {overall.get('overall', 0):.2%}",
            f"",
            f"各维度得分:",
            f"  Context Precision (精确度): {overall.get('context_precision', 0):.2%}",
            f"  Context Recall (召回率):    {overall.get('context_recall', 0):.2%}",
            f"  Faithfulness (忠实度):      {overall.get('faithfulness', 0):.2%}",
            f"  Answer Relevancy (相关性):  {overall.get('answer_relevancy', 0):.2%}",
            f"",
        ]

        # 评级
        score = overall.get("overall", 0)
        if score >= 0.85:
            lines.append("评级: 🟢 优秀 - RAG 系统表现良好")
        elif score >= 0.70:
            lines.append("评级: 🟡 良好 - 有改进空间")
        elif score >= 0.50:
            lines.append("评级: 🟠 一般 - 需要优化检索策略或 Prompt")
        else:
            lines.append("评级: 🔴 较差 - 需要重新审视索引和检索方案")

        # 建议
        lines.append("")
        lines.append("改进建议:")
        if overall.get("context_precision", 1) < 0.7:
            lines.append("  - 精确度不足：考虑加强 Rerank 或调整相似度阈值")
        if overall.get("context_recall", 1) < 0.7:
            lines.append("  - 召回率不足：考虑增加 top_k 或优化切分粒度")
        if overall.get("faithfulness", 1) < 0.7:
            lines.append("  - 忠实度不足：加强 Prompt 约束，减少 LLM 幻觉")
        if overall.get("answer_relevancy", 1) < 0.7:
            lines.append("  - 相关性不足：优化 Query 改写或增加案情理解步骤")

        return "".join(lines)

    def export_report(self, output_path: str = "ragas_report.json"):
        """导出评估报告为 JSON"""
        report = {
            "generated_at": datetime.now().isoformat(),
            "evaluations": self.results,
        }
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        logger.info(f"评估报告已导出: {output_path}")
        return output_path
