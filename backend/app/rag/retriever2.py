
"""
混合检索器 - Milvus + BM25

结合向量检索和 BM25 关键词检索，使用 RRF 融合：
- Milvus 向量检索：语义相似度，处理同义表达
- BM25：精确关键词匹配，处理法律术语
- RRF (Reciprocal Rank Fusion)：融合两种结果
- Rerank（可选）：使用 Cross-Encoder 精排
"""
from typing import List, Dict, Optional
from dataclasses import dataclass
import jieba
from rank_bm25 import BM25Okapi
import numpy as np
import math
from collections import Counter

from app.rag.vector_store2 import LawVectorStore
from app.rag.document_loader import LawArticle


@dataclass
class RetrievalResult:
    """检索结果"""
    article_id: str
    content: str
    metadata: dict
    score: float
    source: str  # "vector" | "bm25" | "hybrid"

class BM25Index:
    """
    BM25 关键词索引

    使用 rank_bm25 库（BM25Okapi 实现）
    比自建实现的优势：
    - 经过充分测试和优化
    - 支持 BM25Okapi / BM25L / BM25Plus 多种变体
    - 性能更好
    """

    def __init__(self):
        self.bm25: Optional[BM25Okapi] = None
        self.documents: List[Dict] = []
        self.tokenized_corpus: List[List[str]] = []

        # 法律领域停用词
        self.stop_words = set([
            '的', '了', '在', '是', '我', '有', '和', '就', '不', '人', '都',
            '一', '一个', '上', '也', '很', '到', '说', '要', '去', '你', '会',
            '着', '没有', '看', '好', '自己', '这', '那', '被', '把', '从',
            '对', '以', '其', '之', '或', '及', '等', '但', '而', '与',
            '为', '所', '该', '本', '者', '条', '款', '项',
        ])

    def build_index(self, articles: List[LawArticle]):
        """构建 BM25 索引"""
        self.documents = []
        self.tokenized_corpus = []

        for article in articles:
            doc = {
                "id": f"{article.law_name}_{article.article_number_int}",
                "content": f"{article.article_number} {article.content}",
                "metadata": {
                    "law_name": article.law_name,
                    "article_number": article.article_number,
                    "article_number_int": article.article_number_int,
                    "book": article.book,
                    "chapter": article.chapter,
                    "section": article.section,
                    "full_path": article.full_path,
                }
            }
            self.documents.append(doc)

            # 分词
            tokens = self._tokenize(doc["content"])
            self.tokenized_corpus.append(tokens)

        # 使用 rank_bm25 构建索引
        self.bm25 = BM25Okapi(self.tokenized_corpus)
        print(f"✓ BM25 索引构建完成 (rank_bm25 BM25Okapi)，{len(self.documents)} 篇文档")

    def search(self, query: str, top_k: int = 10) -> List[Dict]:
        """BM25 检索"""
        if self.bm25 is None:
            return []

        # 对 query 分词
        query_tokens = self._tokenize(query)

        # 获取所有文档的 BM25 分数
        scores = self.bm25.get_scores(query_tokens)

        # 取 Top-K
        top_indices = np.argsort(scores)[::-1][:top_k]

        results = []
        for idx in top_indices:
            if scores[idx] > 0:
                results.append({
                    "id": self.documents[idx]["id"],
                    "content": self.documents[idx]["content"],
                    "metadata": self.documents[idx]["metadata"],
                    "score": float(scores[idx]),
                })

        return results

    def _tokenize(self, text: str) -> List[str]:
        """中文分词（jieba）+ 过滤停用词"""
        tokens = jieba.cut(text)
        return [
            t for t in tokens
            if t.strip() and t not in self.stop_words and len(t) > 1
        ]


# class BM25Index:
#     """BM25 关键词索引"""


    # def __init__(self, k1: float = 1.5, b: float = 0.75):
    #     self.k1 = k1
    #     self.b = b
    #     self.documents: List[Dict] = []
    #     self.doc_freqs: List[Counter] = []
    #     self.idf: Dict[str, float] = {}
    #     self.avg_dl: float = 0
    #     self.doc_count: int = 0
    #
    #     # 法律领域停用词
    #     self.stop_words = set([ '的', '了', '在', '是', '我', '有', '和', '就', '不', '人', '都',
    #         '一', '一个', '上', '也', '很', '到', '说', '要', '去', '你', '会',
    #         '着', '没有', '看', '好', '自己', '这', '那', '被', '把', '从',
    #         '对', '以', '其', '之', '或', '及', '等', '但', '而', '与',
    #     ])
    #
    # def build_index(self, articles: List[LawArticle]):
    #     """构建 BM25 索引"""
    #     self.documents = []
    #     self.doc_freqs = []
    #
    #     for article in articles:
    #         doc = {
    #             "id": f"{article.law_name}_{article.article_number_int}",
    #             "content": f"{article.article_number} {article.content}",
    #             "metadata": {
    #                 "law_name": article.law_name,
    #                 "article_number": article.article_number,
    #                 "article_number_int": article.article_number_int,
    #                 "book": article.book,
    #                 "chapter": article.chapter,
    #                 "section": article.section,
    #                 "full_path": article.full_path,
    #             }
    #         }
    #         self.documents.append(doc)
    #
    #         # 分词并统计词频
    #         tokens = self._tokenize(doc["content"])
    #         freq = Counter(tokens)
    #         self.doc_freqs.append(freq)
    #
    #     self.doc_count = len(self.documents)
    #     self.avg_dl = (
    #         sum(sum(f.values()) for f in self.doc_freqs) / self.doc_count
    #         if self.doc_count > 0 else 0
    #     )
    #
    #     # 计算 IDF
    #     df = Counter()
    #     for freq in self.doc_freqs:
    #         for word in freq:
    #             df[word] += 1
    #
    #     for word, freq in df.items():
    #         self.idf[word] = math.log(
    #             (self.doc_count - freq + 0.5) / (freq + 0.5) + 1
    #         )
    #
    #     print(f"✓ BM25 索引构建完成，{self.doc_count} 篇文档，{len(self.idf)} 个词项")
    #
    # def search(self, query: str, top_k: int = 10) -> List[Dict]:
    #     """BM25 检索"""
    #     query_tokens = self._tokenize(query)
    #     scores = []
    #
    #     for i, doc_freq in enumerate(self.doc_freqs):
    #         score = 0
    #         dl = sum(doc_freq.values())
    #
    #         for token in query_tokens:
    #             if token not in doc_freq:
    #                 continue
    #             tf = doc_freq[token]
    #             idf = self.idf.get(token, 0)
    #
    #             # BM25 公式
    #             numerator = tf * (self.k1 + 1)
    #             denominator = tf + self.k1 * (1 - self.b + self.b * dl / self.avg_dl)
    #             score += idf * numerator / denominator
    #
    #         scores.append((i, score))
    #
    #     # 排序取 top_k
    #     scores.sort(key=lambda x: x[1], reverse=True)
    #
    #     results = []
    #     for idx, score in scores[:top_k]:
    #         if score > 0:
    #             results.append({
    #                 "id": self.documents[idx]["id"],
    #                 "content": self.documents[idx]["content"],
    #                 "metadata": self.documents[idx]["metadata"],
    #                 "score": score,
    #             })
    #
    #     return results

    # def _tokenize(self, text: str) -> List[str]:
    #     """中文分词（jieba）+ 过滤停用词"""
    #     tokens = jieba.cut(text)
    #     return [
    #         t for t in tokens
    #         if t.strip() and t not in self.stop_words and len(t) > 1
    #     ]


class HybridRetriever:
    """
    混合检索器

    架构：
    ┌─────────────┐     ┌─────────────┐
    │  Milvus     │     │   BM25      │
    │  向量检索    │     │  关键词检索  │
    └──────┬──────┘     └──────┬──────┘
           │                    │
           └────────┬───────────┘
                    │
              ┌─────▼─────┐
              │  RRF 融合  │
              └─────┬─────┘
                    │
              ┌─────▼─────┐
              │  Rerank   │ (可选)
              └─────┬─────┘
                    │
              ┌─────▼─────┐
              │  Top-K    │
              └───────────┘
    """

    def __init__(
        self,
        vector_store: LawVectorStore,
        bm25_index: BM25Index,
        vector_weight: float = 0.6,
        bm25_weight: float = 0.4,
        use_rerank: bool = False,
    ):
        self.vector_store = vector_store
        self.bm25_index = bm25_index
        self.vector_weight = vector_weight
        self.bm25_weight = bm25_weight
        self.use_rerank = use_rerank
        self._reranker = None

    @property
    def reranker(self):
        """懒加载 Cross-Encoder Reranker"""
        if self._reranker is None and self.use_rerank:
            from sentence_transformers import CrossEncoder
            model_path = "/app/models/bge-base-zh-v1.5"
            self._reranker = CrossEncoder(
                model_path,
                max_length=512,
            )
            print("✓ Reranker loaded: BAAI/bge-reranker-v2-m3")
        return self._reranker

    def retrieve(
        self,
        query: str,
        top_k: int = 10,
        filter_law: Optional[str] = None,
        rerank: Optional[bool] = None,
    ) -> List[RetrievalResult]:
        """
        混合检索，使用 RRF (Reciprocal Rank Fusion) 融合结果

        Args:
            query: 查询文本（案情描述或法律问题）
            top_k: 返回结果数量
            filter_law: 限定法律名称
            rerank: 是否使用 rerank（覆盖默认设置）

        Returns:
            排序后的检索结果列表
        """
        # 多取一些候选，用于融合后筛选
        candidate_k = top_k * 3

        # 1. Milvus 向量检索
        vector_results = self.vector_store.search(
            query=query,
            top_k=candidate_k,
            filter_law=filter_law,
        )

        # 2. BM25 关键词检索
        bm25_results = self.bm25_index.search(
            query=query,
            top_k=candidate_k,
        )

        # 如果指定了 filter_law，BM25 结果也需要过滤
        if filter_law:
            bm25_results = [
                r for r in bm25_results
                if r["metadata"].get("law_name") == filter_law
            ]

        # 3. RRF 融合
        fused_results = self._rrf_fusion(vector_results, bm25_results)

        # 4. 可选 Rerank
        should_rerank = rerank if rerank is not None else self.use_rerank
        if should_rerank and self.reranker and fused_results:
            fused_results = self._rerank_results(query, fused_results)

        # 5. 取 Top-K
        return fused_results[:top_k]

    def _rrf_fusion(
        self,
        vector_results: List[Dict],
        bm25_results: List[Dict],
        k: int = 60,
    ) -> List[RetrievalResult]:
        """
        RRF (Reciprocal Rank Fusion) 融合

        公式: RRF_score(d) = Σ weight_i / (k + rank_i(d))
        k=60 是论文推荐的默认值
        """
        rrf_scores: Dict[str, float] = {}
        doc_map: Dict[str, Dict] = {}

        # 向量结果贡献
        for rank, result in enumerate(vector_results):
            doc_id = result["id"]
            rrf_scores[doc_id] = rrf_scores.get(doc_id, 0) + (
                self.vector_weight / (k + rank + 1)
            )
            doc_map[doc_id] = result

        # BM25 结果贡献
        for rank, result in enumerate(bm25_results):
            doc_id = result["id"]
            rrf_scores[doc_id] = rrf_scores.get(doc_id, 0) + (
                self.bm25_weight / (k + rank + 1)
            )
            if doc_id not in doc_map:
                doc_map[doc_id] = result

        # 按 RRF 分数排序
        sorted_ids = sorted(
            rrf_scores.keys(),
            key=lambda x: rrf_scores[x],
            reverse=True,
        )

        # 构建结果
        results = []
        for doc_id in sorted_ids:
            doc = doc_map[doc_id]
            results.append(RetrievalResult(
                article_id=doc_id,
                content=doc["content"],
                metadata=doc["metadata"],
                score=rrf_scores[doc_id],
                source="hybrid",
            ))

        return results

    def _rerank_results(
        self,
        query: str,
        results: List[RetrievalResult],
        top_n: int = 20,
    ) -> List[RetrievalResult]:
        """
        Cross-Encoder Rerank 精排

        对 RRF 融合后的 Top-N 结果进行精排，
        使用 Cross-Encoder 计算 query-document 对的相关性分数
        """
        if not results or not self.reranker:
            return results

        # 只对前 top_n 个结果做 rerank（控制延迟）
        candidates = results[:top_n]

        # 构建 query-document pairs
        pairs = [(query, r.content) for r in candidates]

        # Cross-Encoder 打分
        scores = self.reranker.predict(pairs)

        # 按新分数排序
        scored_results = list(zip(candidates, scores))
        scored_results.sort(key=lambda x: x[1], reverse=True)

        # 更新分数
        reranked = []
        for result, new_score in scored_results:
            result.score = float(new_score)
            result.source = "hybrid+rerank"
            reranked.append(result)

        return reranked


# ===== 工厂函数 =====

_retriever_instance: Optional[HybridRetriever] = None


def get_retriever() -> HybridRetriever:
    """
    获取全局检索器实例（单例）

    首次调用时初始化 Milvus 连接和 BM25 索引
    """
    global _retriever_instance

    if _retriever_instance is None:
        from app.rag.document_loader import LawDocumentLoader

        # 初始化向量存储（连接 Milvus）
        vector_store = LawVectorStore()

        # 加载法条并构建 BM25 索引
        loader = LawDocumentLoader()
        articles = loader.load_all()

        bm25_index = BM25Index()
        bm25_index.build_index(articles)

        # 创建混合检索器
        _retriever_instance = HybridRetriever(
            vector_store=vector_store,
            bm25_index=bm25_index,
            vector_weight=0.5,
            bm25_weight=0.5,
            use_rerank=True,  # 默认关闭 rerank，需要时手动开启
        )

        print("✓ HybridRetriever initialized (Milvus + BM25)")

    return _retriever_instance

