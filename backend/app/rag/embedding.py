"""
Embedding 服务

加载本地 sentence-transformers 模型，提供文本向量化能力。
支持批量处理和缓存。
"""
from typing import List
import asyncio
import numpy as np

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger("embedding")

# 全局模型实例（懒加载）
_model = None
_model_dimension = None

# 模型推理锁：SentenceTransformer 单实例并非线程安全，
# 高并发下多个线程同时调用 model.encode 可能导致内存段错误（segfault）。
# 用 asyncio.Lock 将推理串行化，保证 100% 线程安全。
_inference_lock = asyncio.Lock()


def _load_model():
    """懒加载 Embedding 模型"""
    global _model, _model_dimension

    if _model is not None:
        return _model

    from sentence_transformers import SentenceTransformer
    import os

    # 设置 HuggingFace 镜像
    #os.environ.setdefault("HF_ENDPOINT", settings.hf_endpoint)

    model_path = settings.embedding_model
    logger.info("加载 Embedding 模型", model=model_path)

    _model = SentenceTransformer(model_path)
    _model_dimension = _model.get_embedding_dimension()

    logger.info(
        "Embedding 模型加载完成",
        model=model_path,
        dimension=_model_dimension,
    )

    return _model


def get_dimension() -> int:
    """获取向量维度"""
    global _model_dimension
    if _model_dimension is None:
        _load_model()
    return _model_dimension


def embed_texts(texts: List[str], batch_size: int = 64) -> np.ndarray:
    """
    批量文本向量化

    Args:
        texts: 文本列表
        batch_size: 批处理大小

    Returns:
        numpy array, shape (len(texts), dimension)
    """
    model = _load_model()

    logger.debug("开始 Embedding", count=len(texts), batch_size=batch_size)

    # bge 模型推荐加 "为这个句子生成表示以用于检索中文文档：" 前缀
    # 但对于法条入库，直接用原文即可；查询时加前缀
    embeddings = model.encode(
        texts,
        batch_size=batch_size,
        show_progress_bar=len(texts) > 100,
        normalize_embeddings=True,  # L2 归一化，方便用内积计算相似度
    )

    logger.debug("Embedding 完成", count=len(texts), shape=embeddings.shape)

    return embeddings


def embed_query(query: str) -> np.ndarray:
    """
    查询文本向量化（加检索前缀）

    Args:
        query: 查询文本

    Returns:
        numpy array, shape (dimension,)
    """
    model = _load_model()

    # bge 模型查询时推荐加前缀
    prefixed_query = f"为这个句子生成表示以用于检索中文文档：{query}"

    embedding = model.encode(
        [prefixed_query],
        normalize_embeddings=True,
    )

    return embedding[0]


# ============================================================
# 异步、锁保护的推理封装（供事件循环中调用）
# ============================================================

async def embed_query_async(query: str) -> np.ndarray:
    """
    查询向量化（异步 + 锁保护）

    在 asyncio 事件循环中调用时应使用本函数：
    - 通过 _inference_lock 串行化模型推理，避免并发 encode 导致 segfault
    - 通过 asyncio.to_thread 将 CPU 密集推理放到线程池，避免阻塞事件循环
    """
    async with _inference_lock:
        return await asyncio.to_thread(embed_query, query)


async def embed_texts_async(texts: List[str], batch_size: int = 64) -> np.ndarray:
    """
    批量向量化（异步 + 锁保护）

    同 embed_query_async，串行化推理并放入线程池执行。
    """
    async with _inference_lock:
        return await asyncio.to_thread(embed_texts, texts, batch_size)
