"""
BM25 关键词检索

使用 rank_bm25 库构建倒排索引。
支持中文分词（jieba）。
索引持久化到 Redis，避免每次重启重建。

架构说明：
- 核心逻辑封装在 ``BM25Store`` 类中，内部使用锁保证线程安全，
  并为未来的多租户扩展预留空间。
- 文件底部实例化了一个全局单例 ``_store``，并导出与旧版本兼容的
  模块级函数（build_index / search / save_to_redis / load_from_redis /
  is_ready），保证现有依赖模块（routes / graphs / executors 等）无需改动。
"""
import asyncio
import json
import re
import threading
from typing import List, Dict, Optional

import numpy as np
from rank_bm25 import BM25Okapi

from app.core.logging import get_logger

logger = get_logger("bm25_store")

# ---------------------------------------------------------------------------
# 模块级一次性初始化
# ---------------------------------------------------------------------------
# jieba 的导入与日志配置开销较大，放在模块顶层只执行一次，
# 避免在每次 _tokenize 调用时重复设置。
try:
    import jieba

    jieba.setLogLevel(20)  # 关闭 jieba 日志，仅执行一次
    _JIEBA_AVAILABLE = True
except ImportError:  # pragma: no cover - 环境未安装 jieba 时的降级路径
    jieba = None
    _JIEBA_AVAILABLE = False

# 简单的中文停用词表，过滤高频噪声词，提升 BM25 精度
_STOPWORDS = {"的", "了", "在", "是", "我", "你", "他", "她", "它",
              "和", "与", "或", "也", "就", "都", "而", "及", "着",
              "之", "其", "为", "以", "于"}

# Redis 中缓存的键名（新版本存储 documents + tokenized_corpus 的组合包）
_REDIS_KEY = "bm25:documents"


def _tokenize(text: str) -> List[str]:
    """
    中文分词

    优先用 jieba（模块加载时已初始化），否则用正则简单切分。
    同时过滤空白与停用词。
    """
    if _JIEBA_AVAILABLE:
        tokens = jieba.cut_for_search(text)
    else:
        # 没有 jieba，用正则简单切分（中文按字，英文按词）
        tokens = re.findall(r'[\u4e00-\u9fff]|[a-zA-Z]+|\d+', text)

    # 过滤空白、单字符标点以及停用词
    return [
        t for t in (tok.strip() for tok in tokens)
        if t and t not in _STOPWORDS
    ]


class BM25Store:
    """
    线程安全的 BM25 索引存储。

    内部维护倒排索引、原始文档以及预分词语料，所有对共享状态的读写
    都通过 ``_lock`` 保护，可安全地在多线程环境下使用。
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._bm25_index: Optional[BM25Okapi] = None
        self._documents: List[Dict] = []
        self._tokenized_corpus: List[List[str]] = []

    # ------------------------------------------------------------------
    # 索引构建
    # ------------------------------------------------------------------
    def build_index(self, documents: List[Dict]) -> None:
        """
        构建 BM25 索引

        Args:
            documents: [{"content": "...", "article_number": "...", "law_name": "..."}, ...]
        """
        tokenized_corpus = [_tokenize(doc["content"]) for doc in documents]
        self._build_from_tokens(documents, tokenized_corpus)
        logger.info("BM25 索引构建完成", doc_count=len(documents))

    def _build_from_tokens(
        self, documents: List[Dict], tokenized_corpus: List[List[str]]
    ) -> None:
        """使用给定的文档与预分词语料构建索引（内部方法）。"""
        index = BM25Okapi(tokenized_corpus) if tokenized_corpus else None
        with self._lock:
            self._documents = documents
            self._tokenized_corpus = tokenized_corpus
            self._bm25_index = index

    # ------------------------------------------------------------------
    # 检索
    # ------------------------------------------------------------------
    def search(self, query: str, top_k: int = 10) -> List[Dict]:
        """
        BM25 关键词检索

        Args:
            query: 查询文本
            top_k: 返回数量

        Returns:
            [{"content": "...", "article_number": "...", "score": 5.2, "source": "bm25"}, ...]
        """
        with self._lock:
            index = self._bm25_index
            documents = self._documents

        if index is None or not documents:
            logger.warning("BM25 索引未构建")
            return []

        query_tokens = _tokenize(query)
        if not query_tokens:
            return []

        scores = index.get_scores(query_tokens)

        # 使用 argpartition 以 O(N) 复杂度取出 top_k 候选，
        # 再仅对这 k 个候选排序（O(k log k)），避免对整个数组排序。
        n = len(scores)
        k = min(top_k, n)
        if k <= 0:
            return []

        if k < n:
            # argpartition 保证前 k 个是分数最高的（无序），取其后再排序
            candidate_idx = np.argpartition(scores, n - k)[-k:]
        else:
            candidate_idx = np.arange(n)

        # 对候选按分数降序排序
        top_indices = candidate_idx[np.argsort(scores[candidate_idx])[::-1]]

        results = []
        for idx in top_indices:
            score = float(scores[idx])
            if score <= 0:
                break  # BM25 分数为 0 说明完全不匹配

            doc = documents[idx]
            results.append({
                "content": doc["content"],
                "article_number": doc["article_number"],
                "law_name": doc["law_name"],
                "source_file": doc.get("source_file", ""),
                "chunk_index": doc.get("chunk_index", 0),
                "score": round(score, 4),
                "source": "bm25",
            })

        return results

    # ------------------------------------------------------------------
    # Redis 持久化
    # ------------------------------------------------------------------
    def save_to_redis(self, redis_client) -> bool:
        """
        将文档列表与预分词语料一起保存到 Redis（持久化，避免重启后重建）。

        存储为组合字典：{"documents": [...], "tokenized_corpus": [[...], ...]}，
        加载时可直接复用分词结果，跳过 CPU 密集的重新分词阶段。

        Args:
            redis_client: Redis 客户端
        """
        with self._lock:
            documents = self._documents
            tokenized_corpus = self._tokenized_corpus

        if not documents:
            return False

        try:
            package = {
                "documents": documents,
                "tokenized_corpus": tokenized_corpus,
            }
            data = json.dumps(package, ensure_ascii=False)
            redis_client.set(_REDIS_KEY, data)
            logger.info("BM25 文档已保存到 Redis", count=len(documents))
            return True
        except Exception as e:
            logger.error("保存到 Redis 失败", error=str(e))
            return False

    def load_from_redis(self, redis_client) -> bool:
        """
        从 Redis 加载文档并重建索引。

        新格式包含预分词语料，可直接重建索引跳过分词；
        若命中旧格式（仅文档列表），则回退到重新分词。

        Args:
            redis_client: Redis 客户端

        Returns:
            是否成功加载
        """
        try:
            data = redis_client.get(_REDIS_KEY)
            if not data:
                logger.info("Redis 中无 BM25 数据")
                return False

            payload = json.loads(data)

            if isinstance(payload, dict) and "documents" in payload:
                # 新格式：直接复用缓存的分词结果
                documents = payload["documents"]
                tokenized_corpus = payload.get("tokenized_corpus")
                if tokenized_corpus and len(tokenized_corpus) == len(documents):
                    self._build_from_tokens(documents, tokenized_corpus)
                    logger.info(
                        "从 Redis 加载 BM25 索引成功（使用缓存分词）",
                        count=len(documents),
                    )
                    return True
                # 缓存分词缺失或不一致，回退到重新构建
                self.build_index(documents)
            else:
                # 旧格式：payload 为文档列表，需重新分词
                documents = payload
                self.build_index(documents)

            logger.info("从 Redis 加载 BM25 索引成功", count=len(documents))
            return True
        except Exception as e:
            logger.error("从 Redis 加载失败", error=str(e))
            return False

    # ------------------------------------------------------------------
    # 状态
    # ------------------------------------------------------------------
    def is_ready(self) -> bool:
        """检查 BM25 索引是否就绪"""
        with self._lock:
            return self._bm25_index is not None and len(self._documents) > 0


# ---------------------------------------------------------------------------
# 全局单例 + 向后兼容的模块级包装函数
# ---------------------------------------------------------------------------
_store = BM25Store()


def build_index(documents: List[Dict]):
    _store.build_index(documents)


def search(query: str, top_k: int = 10) -> List[Dict]:
    return _store.search(query, top_k)


def save_to_redis(redis_client) -> bool:
    return _store.save_to_redis(redis_client)


def load_from_redis(redis_client) -> bool:
    return _store.load_from_redis(redis_client)


def is_ready() -> bool:
    return _store.is_ready()


async def ensure_loaded(redis_client) -> bool:
    """若索引未构建，尝试从 Redis 加载（启动时调用）。

    直接检测返回值是否为 coroutine，不依赖 inspect.iscoroutinefunction，
    避免某些 Redis 客户端包装导致检测失效。
    """
    if _store.is_ready():
        return True
    if redis_client is None:
        return False
    try:
        data = redis_client.get(_REDIS_KEY)
        if asyncio.iscoroutine(data):
            data = await data
        if not data:
            logger.info("Redis 中无 BM25 数据")
            return False
        payload = json.loads(data)
        if isinstance(payload, dict) and "documents" in payload:
            documents = payload["documents"]
            tokenized_corpus = payload.get("tokenized_corpus")
            if tokenized_corpus and len(tokenized_corpus) == len(documents):
                _store._build_from_tokens(documents, tokenized_corpus)
                logger.info("从 Redis 加载 BM25 索引成功（使用缓存分词）", count=len(documents))
            else:
                _store.build_index(documents)
        else:
            _store.build_index(payload)
        logger.info("从 Redis 加载 BM25 索引成功", count=len(_store._documents))
        return True
    except Exception as e:
        logger.error("BM25 自动加载失败", error=e)
        return False



















