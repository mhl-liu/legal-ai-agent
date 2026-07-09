"""
Milvus 向量存储

负责：
1. 创建/管理 Collection
2. 插入向量
3. 语义检索
"""
from typing import List, Dict, Optional
import numpy as np
from pymilvus import (
    connections,
    Collection,
    CollectionSchema,
    FieldSchema,
    DataType,
    utility,
)

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger("vector_store")

# Collection 名称
COLLECTION_NAME = "law_articles"


def connect():
    """连接 Milvus"""
    connections.connect(
        alias="default",
        host=settings.milvus_host,
        port=str(settings.milvus_port),
    )
    logger.info("Milvus 连接成功", host=settings.milvus_host, port=settings.milvus_port)


def disconnect():
    """断开 Milvus 连接"""
    connections.disconnect("default")


def create_collection(dimension: int, drop_existing: bool = False):
    """
    创建法条 Collection

    Args:
        dimension: 向量维度
        drop_existing: 是否删除已有 Collection
    """
    connect()

    if utility.has_collection(COLLECTION_NAME):
        if drop_existing:
            utility.drop_collection(COLLECTION_NAME)
            logger.info("已删除旧 Collection", name=COLLECTION_NAME)
        else:
            logger.info("Collection 已存在，跳过创建", name=COLLECTION_NAME)
            return Collection(COLLECTION_NAME)

    # 定义 Schema
    fields = [
        FieldSchema(name="id", dtype=DataType.INT64, is_primary=True, auto_id=True),
        FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=dimension),
        FieldSchema(name="content", dtype=DataType.VARCHAR, max_length=65535),
        FieldSchema(name="article_number", dtype=DataType.VARCHAR, max_length=64),
        FieldSchema(name="law_name", dtype=DataType.VARCHAR, max_length=256),
        FieldSchema(name="source_file", dtype=DataType.VARCHAR, max_length=256),
        FieldSchema(name="chunk_index", dtype=DataType.INT64),
    ]

    schema = CollectionSchema(fields=fields, description="法条向量库")
    collection = Collection(name=COLLECTION_NAME, schema=schema)

    # 创建索引（IVF_FLAT，适合中小规模数据）
    index_params = {
        "metric_type": "IP",  # 内积（因为 embedding 已归一化，IP = cosine）
        "index_type": "IVF_FLAT",
        "params": {"nlist": 128},
    }
    collection.create_index(field_name="embedding", index_params=index_params)

    logger.info("Collection 创建成功", name=COLLECTION_NAME, dimension=dimension)
    return collection


def insert_chunks(
    embeddings: np.ndarray,
    contents: List[str],
    article_numbers: List[str],
    law_names: List[str],
    source_files: List[str],
    chunk_indices: List[int],
    batch_size: int = 500,
):
    """
    批量插入法条向量

    Args:
        embeddings: 向量数组 (N, dim)
        contents: 法条内容列表
        article_numbers: 条号列表
        law_names: 法律名称列表
        source_files: 来源文件列表
        chunk_indices: 序号列表
        batch_size: 每批插入数量
    """
    connect()
    collection = Collection(COLLECTION_NAME)

    total = len(contents)
    inserted = 0

    for i in range(0, total, batch_size):
        end = min(i + batch_size, total)

        data = [
            embeddings[i:end].tolist(),
            contents[i:end],
            article_numbers[i:end],
            law_names[i:end],
            source_files[i:end],
            chunk_indices[i:end],
        ]

        collection.insert(data)
        inserted += (end - i)
        logger.debug("插入进度", inserted=inserted, total=total)

    # 刷新确保数据持久化
    collection.flush()
    logger.info("向量插入完成", total=inserted)


def search(
    query_embedding: np.ndarray,
    top_k: int = 10,
    score_threshold: float = 0.0,
) -> List[Dict]:
    """
    语义检索

    Args:
        query_embedding: 查询向量 (dim,)
        top_k: 返回数量
        score_threshold: 最低分数阈值

    Returns:
        [{"content": "...", "article_number": "...", "law_name": "...", "score": 0.85}, ...]
    """
    connect()
    collection = Collection(COLLECTION_NAME)
    collection.load()

    search_params = {
        "metric_type": "IP",
        "params": {"nprobe": 16},
    }

    results = collection.search(
        data=[query_embedding.tolist()],
        anns_field="embedding",
        param=search_params,
        limit=top_k,
        output_fields=["content", "article_number", "law_name", "source_file", "chunk_index"],
    )

    # 解析结果
    hits = []
    for hit in results[0]:
        score = hit.score
        if score < score_threshold:
            continue

        hits.append({
            "content": hit.entity.get("content"),
            "article_number": hit.entity.get("article_number"),
            "law_name": hit.entity.get("law_name"),
            "source_file": hit.entity.get("source_file"),
            "chunk_index": hit.entity.get("chunk_index"),
            "score": round(score, 4),
            "source": "semantic",
        })

    return hits


def get_collection_stats() -> Dict:
    """获取 Collection 统计信息"""
    connect()
    if not utility.has_collection(COLLECTION_NAME):
        return {"exists": False}

    collection = Collection(COLLECTION_NAME)
    return {
        "exists": True,
        "name": COLLECTION_NAME,
        "num_entities": collection.num_entities,
    }
