"""
Embedding 模块

使用本地 bge-large-zh 模型（Groq 不支持 embedding API）
也支持通过 HuggingFace sentence-transformers 加载
"""
from typing import List
import numpy as np


class LocalEmbedding:
    """本地 Embedding 模型封装"""

    def __init__(self, model_name: str = "bge-base-zh-v1.5"):
        """
        初始化本地 embedding 模型

        推荐模型（按性能排序）：
        - BAAI/bge-large-zh-v1.5  (1024维, 最佳中文效果)
        - BAAI/bge-base-zh-v1.5   (768维, 平衡)
        - BAAI/bge-small-zh-v1.5  (512维, 最快)
        """
        self.model_name = model_name
        self._model = None

    @property
    def model(self):
        """懒加载模型"""
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            model_path = "/app/models/bge-base-zh-v1.5"

            self._model = SentenceTransformer(model_path)
            print(f"✓ Embedding model loaded: {self.model_name}")
        return self._model

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        """批量编码文档"""
        # bge 模型推荐对 query 加前缀，document 不加
        embeddings = self.model.encode(
            texts,
            normalize_embeddings=True,
            show_progress_bar=True,
            batch_size=32,
        )
        return embeddings.tolist()

    def embed_query(self, text: str) -> List[float]:
        """编码查询（加前缀提升检索效果）"""
        # BGE 模型推荐对 query 加 "为这个句子生成表示以用于检索相关文章："
        query_with_prefix = f"为这个句子生成表示以用于检索相关文章：{text}"
        embedding = self.model.encode(
            [query_with_prefix],
            normalize_embeddings=True,
        )
        return embedding[0].tolist()

    @property
    def dimension(self) -> int:
        """向量维度"""
        dims = {
            "BAAI/bge-large-zh-v1.5": 1024,
            "BAAI/bge-base-zh-v1.5": 768,
            "BAAI/bge-small-zh-v1.5": 512,
        }
        return dims.get(self.model_name, 1024)

