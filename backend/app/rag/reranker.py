"""
Reranker 模块

两种模式：
1. Cross-Encoder 本地模型（精度高，需要 GPU/大内存）
2. LLM-based Rerank（用 Groq API，精度稍低但不需要本地模型）

推荐：先用 LLM-based，效果不够再换 Cross-Encoder
"""
import asyncio
from typing import List, Tuple
from dataclasses import dataclass

from app.core.logging import get_logger
from app.core.config import settings
from app.llm import get_llm

logger = get_logger("reranker")

# 尝试加载 Cross-Encoder
CROSS_ENCODER_AVAILABLE = False
_cross_encoder_model = None

# 模型推理锁：CrossEncoder 单实例并非线程安全，
# 高并发下并发 predict 可能导致内存段错误（segfault）。
# 用 asyncio.Lock 将推理串行化，保证线程安全。
_cross_encoder_lock = asyncio.Lock()

try:
    from sentence_transformers import CrossEncoder
    CROSS_ENCODER_AVAILABLE = True
except ImportError:
    pass


@dataclass
class RerankResult:
    """Rerank 结果"""
    content: str
    original_score: float
    rerank_score: float
    metadata: dict


class Reranker:
    """
    Reranker

    自动选择模式：
    - 本地有 Cross-Encoder 模型 → 用本地模型
    - 没有 → 用 LLM-based rerank
    """

    def __init__(self, mode: str = "auto"):
        """
        Args:
            mode: "auto" | "cross_encoder" | "llm"
        """
        self.mode = mode
        self.llm = None

        if mode == "auto":
            if CROSS_ENCODER_AVAILABLE and self._check_local_model():
                self.mode = "cross_encoder"
            else:
                self.mode = "llm"

        logger.info("Reranker 初始化", mode=self.mode)

    def _check_local_model(self) -> bool:
        """检查本地是否有 Cross-Encoder 模型"""
        import os
        model_path = getattr(settings, 'rerank_model_path', '/app/models/bge-reranker-v2-m3')
        return os.path.isdir(model_path)

    async def rerank(
        self,
        query: str,
        documents: List[dict],
        top_k: int = 5,
    ) -> List[RerankResult]:
        """
        对检索结果重排序

        Args:
            query: 用户查询
            documents: 检索结果列表，每个 dict 需要有 "content" 字段
            top_k: 返回前 K 个

        Returns:
            重排序后的结果
        """
        if not documents:
            return []

        if self.mode == "cross_encoder":
            # CrossEncoder.predict 是 CPU 密集的本地推理。
            # 用 _cross_encoder_lock 串行化推理（防止并发 segfault），
            # 并通过 asyncio.to_thread 放入线程池，避免阻塞事件循环。
            async with _cross_encoder_lock:
                return await asyncio.to_thread(
                    self._rerank_cross_encoder, query, documents, top_k
                )
        # else:
            
        
            # return await self._rerank_llm(query, documents, top_k)

    def _rerank_cross_encoder(
        self, query: str, documents: List[dict], top_k: int
    ) -> List[RerankResult]:
        """Cross-Encoder 本地模型 Rerank"""
        global _cross_encoder_model

        if _cross_encoder_model is None:
            import os
            model_path = getattr(settings, 'rerank_model_path', '/app/models/bge-reranker-v2-m3')
            _cross_encoder_model = CrossEncoder(model_path)
            logger.info("Cross-Encoder 模型加载完成", path=model_path)

        # 构建 query-document pairs
        pairs = [(query, doc["content"][:512]) for doc in documents]

        # 计算相关性分数
        scores = _cross_encoder_model.predict(pairs)

        # 组合结果
        results = []
        for i, (doc, score) in enumerate(zip(documents, scores)):
            results.append(RerankResult(
                content=doc["content"],
                original_score=doc.get("score", 0.0),
                rerank_score=float(score),
                metadata=doc,
            ))

        # 按 rerank_score 排序
        results.sort(key=lambda x: x.rerank_score, reverse=True)
        return results[:top_k]

    # async def _rerank_llm(
    #     self, query: str, documents: List[dict], top_k: int
    # ) -> List[RerankResult]:
    #     """LLM-based Rerank（用 Groq API）"""
    #     if self.llm is None:
    #         self.llm = get_llm("scoring")

    #     # 批量评分（每次最多评 10 条，避免 prompt 太长）
    #     batch_size = 10
    #     all_scored = []

    #     for batch_start in range(0, len(documents), batch_size):
    #         batch = documents[batch_start:batch_start + batch_size]
    #         scored = await self._score_batch(query, batch)
    #         all_scored.extend(scored)
    #         if batch_start + batch_size < len(documents):
    #             await asyncio.sleep(1)  # rate limit

    #     # 按分数排序
    #     all_scored.sort(key=lambda x: x.rerank_score, reverse=True)
    #     return all_scored[:top_k]

    async def _score_batch(
        self, query: str, documents: List[dict]
    ) -> List[RerankResult]:
        """对一批文档评分"""
        # 构建 prompt
        doc_list = ""
        for i, doc in enumerate(documents):
            content = doc["content"][:200]  # 截取前 200 字
            doc_list += f"[{i+1}] {content}\n\n"

        prompt = f"""请判断以下法条与用户问题的相关性，为每条法条打分（0-10分）。

                ## 用户问题：
                {query}
                
                ## 法条列表：
                {doc_list}
                
                ## 请以 JSON 格式输出：
                {{
                    "scores": [
                        {{"index": 1, "score": 0-10, "reason": "简短理由"}},
                        {{"index": 2, "score": 0-10, "reason": "简短理由"}}
                    ]
                }}
                
                评分标准：
                - 9-10: 直接回答了用户问题
                - 7-8: 高度相关，是解决问题的关键法条
                - 4-6: 有一定相关性
                - 1-3: 相关性很低
                - 0: 完全不相关
                """
        import json
        try:
            response = await self.llm.chat([
                {"role": "system", "content": "你是法律检索专家，严格 JSON 输出。"},
                {"role": "user", "content": prompt},
            ], temperature=0.1, max_tokens=500, json_mode=True)

            result = json.loads(response.content)
            scores_list = result.get("scores", [])

            # 构建结果
            results = []
            for doc in documents:
                idx = documents.index(doc)
                # 找到对应的分数
                score_entry = next(
                    (s for s in scores_list if s.get("index") == idx + 1),
                    {"score": 5}
                )
                rerank_score = float(score_entry.get("score", 5)) / 10.0

                results.append(RerankResult(
                    content=doc["content"],
                    original_score=doc.get("score", 0.0),
                    rerank_score=rerank_score,
                    metadata=doc,
                ))

            return results

        except Exception as e:
            logger.warning("LLM Rerank 失败，保持原始排序", error=str(e))
            return [
                RerankResult(
                    content=doc["content"],
                    original_score=doc.get("score", 0.0),
                    rerank_score=doc.get("score", 0.0),
                    metadata=doc,
                )
                for doc in documents
            ]
