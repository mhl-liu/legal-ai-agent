
"""
向量存储模块 - Milvus 实现

使用 Milvus 作为向量数据库：
- 高性能，支持百万级向量检索
- 支持标量过滤（按法律名称、编章节过滤）
- 支持多种索引类型（IVF_FLAT, HNSW 等）
- 已在 docker-compose 中部署
"""
from pymilvus import (
    connections,
    Collection,
    CollectionSchema,
    FieldSchema,
    DataType,
    utility,
)
from typing import List, Dict, Optional
from pathlib import Path

from app.rag.embeddings2 import LocalEmbedding
from app.rag.document_loader import LawArticle
from app.core.config import settings


class LawVectorStore:
    """法条向量存储 - Milvus 实现"""

    COLLECTION_NAME = "law_articles"

    def __init__(
        self,
        host: str = None,
        port: int = None,
        embedding_model: str = "BAAI/bge-base-zh-v1.5",
    ):
        self.host = host or getattr(settings, "milvus_host", "localhost")
        self.port = port or getattr(settings, "milvus_port", 19530)
        self.embedding = LocalEmbedding(model_name=embedding_model)
        self._collection: Optional[Collection] = None

        # 连接 Milvus
        connections.connect(
            alias="default",
            host=self.host,
            port=self.port,
        )
        print(f"✓ Connected to Milvus at {self.host}:{self.port}")

    @property
    def collection(self) -> Collection:
        """获取或创建 Collection"""
        if self._collection is None:
            if utility.has_collection(self.COLLECTION_NAME):
                self._collection = Collection(self.COLLECTION_NAME)
                self._collection.load()
            else:
                self._collection = self._create_collection()
        return self._collection

    def _create_collection(self) -> Collection:
        """创建 Collection Schema"""
        fields = [
            FieldSchema(
                name="id",
                dtype=DataType.VARCHAR,
                is_primary=True,
                max_length=128,
            ),
            FieldSchema(
                name="law_name",
                dtype=DataType.VARCHAR,
                max_length=256,
            ),
            FieldSchema(
                name="article_number",
                dtype=DataType.VARCHAR,
                max_length=64,
            ),
            FieldSchema(
                name="article_number_int",
                dtype=DataType.INT64,
            ),
            FieldSchema(
                name="book",
                dtype=DataType.VARCHAR,
                max_length=128,
            ),
            FieldSchema(
                name="chapter",
                dtype=DataType.VARCHAR,
                max_length=128,
            ),
            FieldSchema(
                name="section",
                dtype=DataType.VARCHAR,
                max_length=128,
            ),
            FieldSchema(
                name="full_path",
                dtype=DataType.VARCHAR,
                max_length=512,
            ),
            FieldSchema(
                name="content",
                dtype=DataType.VARCHAR,
                max_length=65535,
            ),
            FieldSchema(
                name="embedding",
                dtype=DataType.FLOAT_VECTOR,
                dim=self.embedding.dimension,  # 1024 for bge-large-zh
            ),
        ]

        schema = CollectionSchema(
            fields=fields,
            description="Chinese law articles vector store",
        )

        collection = Collection(
            name=self.COLLECTION_NAME,
            schema=schema,
        )

        # 创建索引（HNSW 适合中小规模高精度场景）
        index_params = {
            "metric_type": "COSINE",
            "index_type": "HNSW",
            "params": {"M": 16, "efConstruction": 256},
        }
        collection.create_index(
            field_name="embedding",
            index_params=index_params,
        )

        # 为标量字段创建索引（加速过滤）
        collection.create_index(
            field_name="law_name",
            index_name="idx_law_name",
        )

        collection.load()
        print(f"✓ Created collection '{self.COLLECTION_NAME}' with HNSW index")
        return collection

    def index_articles(self, articles: List[LawArticle], batch_size: int = 100):
        """索引法条到 Milvus"""
        print(f"开始索引 {len(articles)} 条法条到 Milvus...")

        for i in range(0, len(articles), batch_size):
            batch = articles[i:i + batch_size]

            # 准备数据
            ids = [f"{a.law_name}_{a.article_number_int}" for a in batch]

            # 构建用于 embedding 的文本（包含层级上下文）
            texts_for_embedding = []
            for a in batch:
                doc_text = f"{a.full_path}{a.article_number} {a.content}"
                texts_for_embedding.append(doc_text)

            # 生成 embeddings
            embeddings = self.embedding.embed_documents(texts_for_embedding)

            # 构建插入数据
            data = [
                ids,                                                    # id
                [a.law_name for a in batch],                           # law_name
                [a.article_number for a in batch],                     # article_number
                [a.article_number_int for a in batch],                 # article_number_int
                [a.book for a in batch],                               # book
                [a.chapter for a in batch],                            # chapter
                [a.section for a in batch],                            # section
                [a.full_path for a in batch],                          # full_path
                [f"{a.article_number} {a.content}" for a in batch],   # content
                embeddings,                                            # embedding
            ]

            # 插入 Milvus（upsert 语义）
            self.collection.upsert(data)
            print(f"  已索引 {min(i + batch_size, len(articles))}/{len(articles)}")

        # 刷新确保数据持久化
        self.collection.flush()
        print(f"✓ 索引完成，共 {self.collection.num_entities} 条法条")

    def search(
        self,
        query: str,
        top_k: int = 15,
        filter_law: Optional[str] = None,
        filter_book: Optional[str] = None,
    ) -> List[Dict]:
        """向量检索法条"""
        # 生成查询向量
        query_embedding = self.embedding.embed_query(query)

        # 构建过滤表达式
        expr_parts = []
        if filter_law:
            expr_parts.append(f'law_name == "{filter_law}"')
        if filter_book:
            expr_parts.append(f'book like "%{filter_book}%"')
        expr = " and ".join(expr_parts) if expr_parts else None

        # 搜索参数
        search_params = {
            "metric_type": "COSINE",
            "params": {"ef": 128},  # HNSW 搜索时的 ef 参数
        }

        # 执行搜索
        results = self.collection.search(
            data=[query_embedding],
            anns_field="embedding",
            param=search_params,
            limit=top_k,
            expr=expr,
            output_fields=[
                "law_name", "article_number", "article_number_int",
                "book", "chapter", "section", "full_path", "content",
            ],
        )

        # 格式化结果
        formatted = []
        for hits in results:
            for hit in hits:
                formatted.append({
                    "id": hit.id,
                    "content": hit.entity.get("content", ""),
                    "metadata": {
                        "law_name": hit.entity.get("law_name", ""),
                        "article_number": hit.entity.get("article_number", ""),
                        "article_number_int": hit.entity.get("article_number_int", 0),
                        "book": hit.entity.get("book", ""),
                        "chapter": hit.entity.get("chapter", ""),
                        "section": hit.entity.get("section", ""),
                        "full_path": hit.entity.get("full_path", ""),
                    },
                    "score": hit.score,  # cosine similarity
                })

        return formatted

    def delete_collection(self):
        """删除 Collection（重建索引时使用）"""
        if utility.has_collection(self.COLLECTION_NAME):
            utility.drop_collection(self.COLLECTION_NAME)
            self._collection = None
            print(f"✓ Dropped collection '{self.COLLECTION_NAME}'")

    @property
    def count(self) -> int:
        """已索引的法条数量"""
        return self.collection.num_entities

