"""
混合检索器（语义 + BM25 + RRF + Rerank）

v2.1: 加入 OTel Tracing
"""
from typing import List, Optional
from dataclasses import dataclass
import asyncio

from app.core.logging import get_logger
from app.core.tracing import tracer
from app.core.config import settings
from app.rag import embedding as embed_service
from app.rag import vector_store
from app.rag import bm25_store
from app.rag.reranker import Reranker

logger = get_logger("retriever")



@dataclass
class RetrievalResult:
    """检索结果"""
    article_number: str
    content: str
    law_name: str
    score: float
    source: str  # "semantic" | "bm25" | "rrf" | "rerank"
    rerank_score: Optional[float] = None


class Retriever:
    """混合检索器"""

    def __init__(
        self,
        semantic_top_k: int = 15,
        bm25_top_k: int = 15,
        final_top_k: int = 5,
        rrf_k: int = 60,
        semantic_weight: float = 0.6,
        bm25_weight: float = 0.4,
        use_rerank: bool = True,
    ):
        self.semantic_top_k = semantic_top_k
        self.bm25_top_k = bm25_top_k
        self.final_top_k = final_top_k
        self.rrf_k = rrf_k
        self.semantic_weight = semantic_weight
        self.bm25_weight = bm25_weight
        self.use_rerank = use_rerank
        self.reranker = Reranker(mode="auto") if use_rerank else None

    def search(self, query: str, top_k: int = None) -> List[RetrievalResult]:
        """同步混合检索"""
        import asyncio
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as pool:
                    result = pool.submit(
                        asyncio.run, self.async_search(query, top_k)
                    ).result()
                return result
            else:
                return asyncio.run(self.async_search(query, top_k))
        except RuntimeError:
            return asyncio.run(self.async_search(query, top_k))

    async def async_search(self, query: str, top_k: int = None) -> List[RetrievalResult]:
        """异步混合检索（带 OTel Tracing）"""
        final_top_k = top_k or self.final_top_k

        with tracer.start_as_current_span("retriever.search") as span:
            span.set_attribute("retriever.query", query[:100])
            span.set_attribute("retriever.final_top_k", final_top_k)
            span.set_attribute("retriever.use_rerank", self.use_rerank)

            # ============================================================
            # Step 1: 语义检索
            # ============================================================
            with tracer.start_as_current_span("retriever.semantic_search") as sem_span:
                # embed_query 是 CPU 密集的本地模型推理（SentenceTransformer.encode）。
                # embed_query_async 内部用 asyncio.Lock 串行化推理（防止并发 segfault）
                # 并通过 to_thread 放入线程池，避免阻塞事件循环。
                query_embedding = await embed_service.embed_query_async(query)
                semantic_results = vector_store.search(
                    query_embedding, top_k=self.semantic_top_k
                )
                sem_span.set_attribute("retriever.semantic.count", len(semantic_results))

            # ============================================================
            # Step 2: BM25 检索
            # ============================================================
            with tracer.start_as_current_span("retriever.bm25_search") as bm25_span:
                
                bm25_results = bm25_store.search(query, top_k=self.bm25_top_k)
                bm25_span.set_attribute("retriever.bm25.count", len(bm25_results))

            # ============================================================
            # Step 3: RRF 融合
            # ============================================================
            with tracer.start_as_current_span("retriever.rrf_fusion") as rrf_span:
                rrf_results = self._rrf_fusion(semantic_results, bm25_results)
                rrf_span.set_attribute("retriever.rrf.count", len(rrf_results))

            # ============================================================
            # Step 4: Rerank
            # ============================================================
            if self.use_rerank and self.reranker and len(rrf_results) > final_top_k:
                with tracer.start_as_current_span("retriever.rerank") as rerank_span:
                    candidates = rrf_results[:20]
                    rerank_input = [
                        {
                            "content": r.content,
                            "score": r.score,
                            "article_number": r.article_number,
                            "law_name": r.law_name,
                        }
                        for r in candidates
                    ]

                    reranked = await self.reranker.rerank(query, rerank_input, top_k=final_top_k)

                    final_results = []
                    for rr in reranked:
                        final_results.append(RetrievalResult(
                            article_number=rr.metadata.get("article_number", ""),
                            content=rr.content,
                            law_name=rr.metadata.get("law_name", ""),
                            score=rr.rerank_score,
                            source="rerank",
                            rerank_score=rr.rerank_score,
                        ))

                    rerank_span.set_attribute("retriever.rerank.count", len(final_results))
            else:
                final_results = rrf_results[:final_top_k]

            # 记录最终结果
            span.set_attribute("retriever.final.count", len(final_results))
            span.set_attribute(
                "retriever.final.articles",
                ", ".join(r.article_number for r in final_results[:5]),
            )

            logger.info(
                "检索完成",
                query=query[:30],
                semantic=len(semantic_results),
                bm25=len(bm25_results),
                rrf=len(rrf_results),
                final=len(final_results),
                reranked=self.use_rerank,
            )

            return final_results

    def _rrf_fusion(
        self,
        semantic_results: List,
        bm25_results: List,
    ) -> List[RetrievalResult]:
        """RRF (Reciprocal Rank Fusion) 融合"""
        scores = {}

        for rank, result in enumerate(semantic_results):
            key = f"{result['law_name']}:{result['article_number']}"
            rrf_score = self.semantic_weight / (self.rrf_k + rank + 1)
            if key not in scores:
                scores[key] = {
                    "score": 0.0,
                    "article_number": result['article_number'],
                    "content": result['content'],
                    "law_name": result['law_name'],
                    "source": "semantic",
                }
            scores[key]["score"] += rrf_score

        for rank, result in enumerate(bm25_results):
            key = f"{result['law_name']}:{result['article_number']}"
            rrf_score = self.bm25_weight / (self.rrf_k + rank + 1)
            if key not in scores:
                scores[key] = {
                    "score": 0.0,
                    "article_number": result['article_number'],
                    "content": result['content'],
                    "law_name": result['law_name'],
                    "source": "bm25",
                }
            scores[key]["score"] += rrf_score
            if scores[key]["source"] != "bm25":
                scores[key]["source"] = "rrf"

        sorted_results = sorted(scores.values(), key=lambda x: x["score"], reverse=True)

        return [
            RetrievalResult(
                article_number=r["article_number"],
                content=r["content"],
                law_name=r["law_name"],
                score=r["score"],
                source=r["source"],
            )
            for r in sorted_results
        ]




















# """
# 混合检索器（统一入口）
#
# 策略：
# 1. 语义检索（Milvus）→ 召回候选
# 2. BM25 关键词检索 → 召回候选
# 3. RRF（Reciprocal Rank Fusion）融合排序
# 4. （可选）Rerank 精排
#
# RRF 公式：score = Σ 1/(k + rank_i)，k=60
# """
# from typing import List, Dict, Optional
# from dataclasses import dataclass
#
# from app.core.logging import get_logger
# from app.core.tracing import tracer
# from app.rag import embedding as embed_service
# from app.rag import vector_store
# from app.rag import bm25_store
#
# logger = get_logger("retriever")
#
# # RRF 参数
# RRF_K = 60
#
#
# @dataclass
# class RetrievalResult:
#     """检索结果"""
#     content: str
#     article_number: str
#     law_name: str
#     score: float
#     source: str           # "semantic" | "bm25" | "hybrid"
#     rank: int = 0
#
#
# class Retriever:
#     """
#     混合检索器
#
#     Usage:
#         retriever = Retriever()
#         results = retriever.search("合同解除的条件", top_k=5)
#     """
#
#     def __init__(self, semantic_weight: float = 0.6, bm25_weight: float = 0.4):
#         """
#         Args:
#             semantic_weight: 语义检索权重
#             bm25_weight: BM25 检索权重
#         """
#         self.semantic_weight = semantic_weight
#         self.bm25_weight = bm25_weight
#
#     def search(
#         self,
#         query: str,
#         top_k: int = 5,
#         semantic_top_k: int = 15,
#         bm25_top_k: int = 15,
#         score_threshold: float = 0.0,
#     ) -> List[RetrievalResult]:
#         """
#         混合检索
#
#         Args:
#             query: 查询文本
#             top_k: 最终返回数量
#             semantic_top_k: 语义检索召回数量
#             bm25_top_k: BM25 召回数量
#             score_threshold: 最低分数阈值
#
#         Returns:
#             List[RetrievalResult] 按相关性排序
#         """
#         with tracer.start_as_current_span("retriever.search") as span:
#             span.set_attribute("query", query[:100])
#             span.set_attribute("top_k", top_k)
#
#             # 1. 语义检索
#             semantic_results = self._semantic_search(query, semantic_top_k)
#             span.set_attribute("semantic.count", len(semantic_results))
#
#             # 2. BM25 检索
#             bm25_results = self._bm25_search(query, bm25_top_k)
#             span.set_attribute("bm25.count", len(bm25_results))
#
#             # 3. RRF 融合
#             fused = self._rrf_fusion(semantic_results, bm25_results)
#
#             # 4. 过滤 + 截断
#             results = [r for r in fused if r.score >= score_threshold][:top_k]
#
#             # 设置 rank
#             for i, r in enumerate(results):
#                 r.rank = i + 1
#
#             span.set_attribute("final.count", len(results))
#             logger.info(
#                 "混合检索完成",
#                 query=query[:50],
#                 semantic=len(semantic_results),
#                 bm25=len(bm25_results),
#                 final=len(results),
#             )
#
#             return results
#
#     def _semantic_search(self, query: str, top_k: int) -> List[Dict]:
#         """语义检索"""
#         try:
#             query_embedding = embed_service.embed_query(query)
#             results = vector_store.search(query_embedding, top_k=top_k)
#             return results
#         except Exception as e:
#             logger.error("语义检索失败", error=str(e))
#             return []
#
#     def _bm25_search(self, query: str, top_k: int) -> List[Dict]:
#         """BM25 检索"""
#         try:
#             results = bm25_store.search(query, top_k=top_k)
#             return results
#         except Exception as e:
#             logger.error("BM25 检索失败", error=str(e))
#             return []
#
#     def _rrf_fusion(
#         self,
#         semantic_results: List[Dict],
#         bm25_results: List[Dict],
#     ) -> List[RetrievalResult]:
#         """
#         RRF 融合排序
#
#         对每个文档，计算：
#         rrf_score = w1 * 1/(k + rank_semantic) + w2 * 1/(k + rank_bm25)
#         """
#         # 用 article_number + law_name 作为去重 key
#         def doc_key(doc: Dict) -> str:
#             return f"{doc.get('law_name', '')}:{doc.get('article_number', '')}"
#
#         # 收集所有文档的 RRF 分数
#         rrf_scores: Dict[str, float] = {}
#         doc_map: Dict[str, Dict] = {}
#
#         # 语义检索的排名
#         for rank, doc in enumerate(semantic_results, 1):
#             key = doc_key(doc)
#             rrf_scores[key] = rrf_scores.get(key, 0) + self.semantic_weight * (1.0 / (RRF_K + rank))
#             doc_map[key] = doc
#
#         # BM25 的排名
#         for rank, doc in enumerate(bm25_results, 1):
#             key = doc_key(doc)
#             rrf_scores[key] = rrf_scores.get(key, 0) + self.bm25_weight * (1.0 / (RRF_K + rank))
#             if key not in doc_map:
#                 doc_map[key] = doc
#
#         # 按 RRF 分数排序
#         sorted_keys = sorted(rrf_scores.keys(), key=lambda k: rrf_scores[k], reverse=True)
#
#         results = []
#         for key in sorted_keys:
#             doc = doc_map[key]
#             results.append(RetrievalResult(
#                 content=doc["content"],
#                 article_number=doc["article_number"],
#                 law_name=doc["law_name"],
#                 score=round(rrf_scores[key], 6),
#                 source="hybrid",
#             ))
#
#         return results
