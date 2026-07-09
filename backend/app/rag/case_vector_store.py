"""
案例向量存储 - Milvus 实现

与法条向量库（law_articles）独立，使用单独的 Collection：case_documents

存储策略：
- 每个案例生成多个 chunk 用于检索：
  1. 案情摘要 chunk（用于案情相似度匹配）
  2. 裁判要点 chunk（用于法律观点匹配）
  3. 裁判理由 chunk（用于论证逻辑匹配）
  4. 完整摘要 chunk（综合匹配用）
- 检索时根据 query 类型选择不同 chunk 类型

修改记录：
- embeddings2 → app.rag.embedding（统一 embedding 模块）
- 加入 logger + OTel tracer
- print → logger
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

from app.rag import embedding
from app.rag.case_loader import CaseDocument
from app.core.config import settings
from app.core.logging import get_logger
from app.core.tracing import tracer

logger = get_logger("case_store")



class CaseVectorStore:
    """案例向量存储"""

    COLLECTION_NAME = "case_documents"

    def __init__(
        self,
        host: str = None,
        port: int = None,
    ):
        self.host = host or getattr(settings, "milvus_host", "localhost")
        self.port = port or getattr(settings, "milvus_port", 19530)
        self.embedding = embedding
        self._collection: Optional[Collection] = None

        # 连接 Milvus（如果已连接则复用）
        if not connections.has_connection("default"):
            connections.connect(alias="default", host=self.host, port=self.port)
        logger.info("CaseVectorStore 连接 Milvus", host=self.host, port=self.port)

    @property
    def collection(self) -> Collection:
        if self._collection is None:
            if utility.has_collection(self.COLLECTION_NAME):
                self._collection = Collection(self.COLLECTION_NAME)
                self._collection.load()
            else:
                self._collection = self._create_collection()
        return self._collection

    def _create_collection(self) -> Collection:
        """创建案例 Collection"""
        fields = [
            FieldSchema(name="id", dtype=DataType.VARCHAR, is_primary=True, max_length=256),
            FieldSchema(name="case_id", dtype=DataType.VARCHAR, max_length=128),
            FieldSchema(name="case_number", dtype=DataType.VARCHAR, max_length=128),
            FieldSchema(name="title", dtype=DataType.VARCHAR, max_length=512),
            FieldSchema(name="chunk_type", dtype=DataType.VARCHAR, max_length=32),
            # chunk_type: "facts" | "ruling_points" | "ruling_reason" | "full_summary"
            FieldSchema(name="keywords", dtype=DataType.VARCHAR, max_length=512),
            FieldSchema(name="related_laws", dtype=DataType.VARCHAR, max_length=1024),
            FieldSchema(name="content", dtype=DataType.VARCHAR, max_length=8192),
            FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=self.embedding.get_dimension()),
        ]

        schema = CollectionSchema(fields=fields, description="Legal case documents")
        collection = Collection(name=self.COLLECTION_NAME, schema=schema)

        # HNSW 索引
        collection.create_index(
            field_name="embedding",
            index_params={
                "metric_type": "COSINE",
                "index_type": "HNSW",
                "params": {"M": 16, "efConstruction": 256},
            },
        )

        # 标量索引
        collection.create_index(field_name="case_id", index_name="idx_case_id")
        collection.create_index(field_name="chunk_type", index_name="idx_chunk_type")

        collection.load()
        logger.info("案例 Collection 创建完成", name=self.COLLECTION_NAME)
        return collection

    def index_cases(self, cases: List[CaseDocument], batch_size: int = 20):
        """
        索引案例文档

        每个案例生成多个 chunk：
        - facts: 基本案情（用于案情相似度匹配）
        - ruling_points: 裁判要点（用于法律观点匹配）
        - ruling_reason: 裁判理由（用于论证逻辑匹配）
        - full_summary: 完整摘要（综合匹配）
        """
        with tracer.start_as_current_span("case_store.index_cases") as span:
            span.set_attribute("case_store.total_cases", len(cases))

            logger.info("开始索引案例", total=len(cases))

            all_chunks = []
            for case in cases:
                chunks = self._case_to_chunks(case)
                all_chunks.extend(chunks)

            logger.info("Chunk 生成完成", total_chunks=len(all_chunks))
            span.set_attribute("case_store.total_chunks", len(all_chunks))

            # 批量写入
            for i in range(0, len(all_chunks), batch_size):
                batch = all_chunks[i:i + batch_size]

                ids = [c["id"] for c in batch]
                texts_for_embedding = [c["embedding_text"] for c in batch]
                embeddings = self.embedding.embed_texts(texts_for_embedding)

                data = [
                    ids,
                    [c["case_id"] for c in batch],
                    [c["case_number"] for c in batch],
                    [c["title"] for c in batch],
                    [c["chunk_type"] for c in batch],
                    [c["keywords"] for c in batch],
                    [c["related_laws"] for c in batch],
                    [c["content"][:8000] for c in batch],
                    embeddings,
                ]

                self.collection.upsert(data)
                logger.debug(
                    "批次写入完成",
                    progress=f"{min(i + batch_size, len(all_chunks))}/{len(all_chunks)}",
                )

            self.collection.flush()
            logger.info("案例索引完成", total_records=self.collection.num_entities)

    def _case_to_chunks(self, case: CaseDocument) -> List[Dict]:
        """将一个案例拆分为多个 chunk"""
        chunks = []
        keywords_str = "、".join(case.keywords)
        laws_str = "；".join(case.related_laws)

        # Chunk 1: 基本案情
        if case.basic_facts:
            chunks.append({
                "id": f"{case.case_id}_facts",
                "case_id": case.case_id,
                "case_number": case.case_number,
                "title": case.title,
                "chunk_type": "facts",
                "keywords": keywords_str,
                "related_laws": laws_str,
                "content": case.basic_facts,
                "embedding_text": f"案情：{case.title}{case.basic_facts[:1000]}",
            })

        # Chunk 2: 裁判要点
        if case.ruling_points:
            points_text = "".join(case.ruling_points)
            chunks.append({
                "id": f"{case.case_id}_ruling_points",
                "case_id": case.case_id,
                "case_number": case.case_number,
                "title": case.title,
                "chunk_type": "ruling_points",
                "keywords": keywords_str,
                "related_laws": laws_str,
                "content": points_text,
                "embedding_text": f"裁判要点：{case.title}{points_text}",
            })

        # Chunk 3: 裁判理由
        if case.ruling_reason:
            chunks.append({
                "id": f"{case.case_id}_ruling_reason",
                "case_id": case.case_id,
                "case_number": case.case_number,
                "title": case.title,
                "chunk_type": "ruling_reason",
                "keywords": keywords_str,
                "related_laws": laws_str,
                "content": case.ruling_reason,
                "embedding_text": f"裁判理由：{case.title}{case.ruling_reason[:1000]}",
            })

        # Chunk 4: 完整摘要（综合匹配用）
        chunks.append({
            "id": f"{case.case_id}_summary",
            "case_id": case.case_id,
            "case_number": case.case_number,
            "title": case.title,
            "chunk_type": "full_summary",
            "keywords": keywords_str,
            "related_laws": laws_str,
            "content": case.full_text[:8000],
            "embedding_text": case.summary_for_embedding,
        })

        return chunks

    def search(
        self,
        query: str,
        top_k: int = 5,
        chunk_type: Optional[str] = None,
    ) -> List[Dict]:
        """
        检索相关案例

        Args:
            query: 查询文本（案情描述）
            top_k: 返回数量
            chunk_type: 限定 chunk 类型（facts/ruling_points/ruling_reason/full_summary）
        """
        with tracer.start_as_current_span("case_store.search") as span:
            span.set_attribute("case_store.query", query[:100])
            span.set_attribute("case_store.top_k", top_k)
            span.set_attribute("case_store.chunk_type", chunk_type or "all")

            query_embedding = self.embedding.embed_query(query)

            # 过滤条件
            expr = f'chunk_type == "{chunk_type}"' if chunk_type else None

            results = self.collection.search(
                data=[query_embedding],
                anns_field="embedding",
                param={"metric_type": "COSINE", "params": {"ef": 128}},
                limit=top_k,
                expr=expr,
                output_fields=[
                    "case_id", "case_number", "title", "chunk_type",
                    "keywords", "related_laws", "content",
                ],
            )

            formatted = []
            for hits in results:
                for hit in hits:
                    formatted.append({
                        "id": hit.id,
                        "case_id": hit.entity.get("case_id", ""),
                        "case_number": hit.entity.get("case_number", ""),
                        "title": hit.entity.get("title", ""),
                        "chunk_type": hit.entity.get("chunk_type", ""),
                        "keywords": hit.entity.get("keywords", ""),
                        "related_laws": hit.entity.get("related_laws", ""),
                        "content": hit.entity.get("content", ""),
                        "score": hit.score,
                    })

            span.set_attribute("case_store.results_count", len(formatted))
            logger.info("案例检索完成", query=query[:30], results=len(formatted))
            return formatted

    def search_similar_cases(self, case_description: str, top_k: int = 3) -> List[Dict]:
        """
        搜索相似案例（综合搜索）

        策略：
        1. 用案情描述搜索 facts 类型的 chunk
        2. 用案情描述搜索 ruling_points 类型的 chunk
        3. 去重（同一案例可能多个 chunk 命中）
        4. 按分数排序返回
        """
        with tracer.start_as_current_span("case_store.search_similar") as span:
            span.set_attribute("case_store.description", case_description[:100])

            # 搜索案情相似的
            facts_results = self.search(
                query=case_description, top_k=top_k * 2, chunk_type="facts"
            )

            # 搜索裁判要点相似的
            points_results = self.search(
                query=case_description, top_k=top_k, chunk_type="ruling_points"
            )

            # 合并去重
            seen_cases = set()
            merged = []

            for r in facts_results + points_results:
                case_id = r["case_id"]
                if case_id not in seen_cases:
                    seen_cases.add(case_id)
                    merged.append(r)

            # 按分数排序
            merged.sort(key=lambda x: x["score"], reverse=True)

            span.set_attribute("case_store.merged_count", len(merged[:top_k]))
            logger.info(
                "相似案例搜索完成",
                description=case_description[:30],
                merged=len(merged[:top_k]),
            )
            return merged[:top_k]

    def delete_collection(self):
        """删除 Collection"""
        if utility.has_collection(self.COLLECTION_NAME):
            utility.drop_collection(self.COLLECTION_NAME)
            self._collection = None
            logger.info("案例 Collection 已删除", name=self.COLLECTION_NAME)

    @property
    def count(self) -> int:
        return self.collection.num_entities












# """
# 案例向量存储 - Milvus 实现
#
# 与法条向量库（law_articles）独立，使用单独的 Collection：case_documents
#
# 存储策略：
# - 每个案例生成多个 chunk 用于检索：
#   1. 案情摘要 chunk（用于案情相似度匹配）
#   2. 裁判要点 chunk（用于法律观点匹配）
#   3. 裁判理由 chunk（用于论证逻辑匹配）
# - 检索时根据 query 类型选择不同 chunk 类型
# """
# from pymilvus import (
#     connections,
#     Collection,
#     CollectionSchema,
#     FieldSchema,
#     DataType,
#     utility,
# )
# from typing import List, Dict, Optional
# from app.rag.embeddings2 import LocalEmbedding
# from app.rag.case_loader import CaseDocument
# from app.core.config import settings
#
#
# class CaseVectorStore:
#     """案例向量存储"""
#
#     COLLECTION_NAME = "case_documents"
#
#     def __init__(
#         self,
#         host: str = None,
#         port: int = None,
#         embedding_model: str = "bge-base-zh-v1.5",
#     ):
#         self.host = host or getattr(settings, "milvus_host", "localhost")
#         self.port = port or getattr(settings, "milvus_port", 19530)
#         self.embedding = LocalEmbedding(model_name=embedding_model)
#         self._collection: Optional[Collection] = None
#
#         # 连接 Milvus（如果已连接则复用）
#         if not connections.has_connection("default"):
#             connections.connect(alias="default", host=self.host, port=self.port)
#         print(f"✓ CaseVectorStore connected to Milvus")
#
#     @property
#     def collection(self) -> Collection:
#         if self._collection is None:
#             if utility.has_collection(self.COLLECTION_NAME):
#                 self._collection = Collection(self.COLLECTION_NAME)
#                 self._collection.load()
#             else:
#                 self._collection = self._create_collection()
#         return self._collection
#
#     def _create_collection(self) -> Collection:
#         """创建案例 Collection"""
#         fields = [
#             FieldSchema(name="id", dtype=DataType.VARCHAR, is_primary=True, max_length=256),
#             FieldSchema(name="case_id", dtype=DataType.VARCHAR, max_length=128),
#             FieldSchema(name="case_number", dtype=DataType.VARCHAR, max_length=128),
#             FieldSchema(name="title", dtype=DataType.VARCHAR, max_length=512),
#             FieldSchema(name="chunk_type", dtype=DataType.VARCHAR, max_length=32),
#             # chunk_type: "facts" | "ruling_points" | "ruling_reason" | "full_summary"
#             FieldSchema(name="keywords", dtype=DataType.VARCHAR, max_length=512),
#             FieldSchema(name="related_laws", dtype=DataType.VARCHAR, max_length=1024),
#             FieldSchema(name="content", dtype=DataType.VARCHAR, max_length=8192),
#             FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=self.embedding.dimension),
#         ]
#
#         schema = CollectionSchema(fields=fields, description="Legal case documents")
#         collection = Collection(name=self.COLLECTION_NAME, schema=schema)
#
#         # HNSW 索引
#         collection.create_index(
#             field_name="embedding",
#             index_params={
#                 "metric_type": "COSINE",
#                 "index_type": "HNSW",
#                 "params": {"M": 16, "efConstruction": 256},
#             },
#         )
#
#         # 标量索引
#         collection.create_index(field_name="case_id", index_name="idx_case_id")
#         collection.create_index(field_name="chunk_type", index_name="idx_chunk_type")
#
#         collection.load()
#         print(f"✓ Created collection '{self.COLLECTION_NAME}'")
#         return collection
#
#     def index_cases(self, cases: List[CaseDocument], batch_size: int = 20):
#         """
#         索引案例文档
#
#         每个案例生成多个 chunk：
#         - facts: 基本案情（用于案情相似度匹配）
#         - ruling_points: 裁判要点（用于法律观点匹配）
#         - ruling_reason: 裁判理由（用于论证逻辑匹配）
#         - full_summary: 完整摘要（综合匹配）
#         """
#         print(f"开始索引 {len(cases)} 个案例...")
#
#         all_chunks = []
#         for case in cases:
#             chunks = self._case_to_chunks(case)
#             all_chunks.extend(chunks)
#
#         print(f"  生成 {len(all_chunks)} 个 chunks")
#
#         # 批量写入
#         for i in range(0, len(all_chunks), batch_size):
#             batch = all_chunks[i:i + batch_size]
#
#             ids = [c["id"] for c in batch]
#             texts_for_embedding = [c["embedding_text"] for c in batch]
#             embeddings = self.embedding.embed_documents(texts_for_embedding)
#
#             data = [
#                 ids,
#                 [c["case_id"] for c in batch],
#                 [c["case_number"] for c in batch],
#                 [c["title"] for c in batch],
#                 [c["chunk_type"] for c in batch],
#                 [c["keywords"] for c in batch],
#                 [c["related_laws"] for c in batch],
#                 [c["content"][:8000] for c in batch],
#                 embeddings,
#             ]
#
#             self.collection.upsert(data)
#             print(f"  已索引 {min(i + batch_size, len(all_chunks))}/{len(all_chunks)}")
#
#         self.collection.flush()
#         print(f"✓ 案例索引完成，共 {self.collection.num_entities} 条记录")
#
#     def _case_to_chunks(self, case: CaseDocument) -> List[Dict]:
#         """将一个案例拆分为多个 chunk"""
#         chunks = []
#         keywords_str = "、".join(case.keywords)
#         laws_str = "；".join(case.related_laws)
#
#         # Chunk 1: 基本案情
#         if case.basic_facts:
#             chunks.append({
#                 "id": f"{case.case_id}_facts",
#                 "case_id": case.case_id,
#                 "case_number": case.case_number,
#                 "title": case.title,
#                 "chunk_type": "facts",
#                 "keywords": keywords_str,
#                 "related_laws": laws_str,
#                 "content": case.basic_facts,
#                 "embedding_text": f"案情：{case.title}{case.basic_facts[:1000]}",
#             })
#
#         # Chunk 2: 裁判要点
#         if case.ruling_points:
#             points_text = "".join(case.ruling_points)
#             chunks.append({
#                 "id": f"{case.case_id}_ruling_points",
#                 "case_id": case.case_id,
#                 "case_number": case.case_number,
#                 "title": case.title,
#                 "chunk_type": "ruling_points",
#                 "keywords": keywords_str,
#                 "related_laws": laws_str,
#                 "content": points_text,
#                 "embedding_text": f"裁判要点：{case.title}{points_text}",
#             })
#
#         # Chunk 3: 裁判理由
#         if case.ruling_reason:
#             chunks.append({
#                 "id": f"{case.case_id}_ruling_reason",
#                 "case_id": case.case_id,
#                 "case_number": case.case_number,
#                 "title": case.title,
#                 "chunk_type": "ruling_reason",
#                 "keywords": keywords_str,
#                 "related_laws": laws_str,
#                 "content": case.ruling_reason,
#                 "embedding_text": f"裁判理由：{case.title}{case.ruling_reason[:1000]}",
#             })
#
#         # Chunk 4: 完整摘要（综合匹配用）
#         chunks.append({
#             "id": f"{case.case_id}_summary",
#             "case_id": case.case_id,
#             "case_number": case.case_number,
#             "title": case.title,
#             "chunk_type": "full_summary",
#             "keywords": keywords_str,
#             "related_laws": laws_str,
#             "content": case.full_text[:8000],
#             "embedding_text": case.summary_for_embedding,
#         })
#
#         return chunks
#
#     def search(
#         self,
#         query: str,
#         top_k: int = 5,
#         chunk_type: Optional[str] = None,
#     ) -> List[Dict]:
#         """
#         检索相关案例
#
#         Args:
#             query: 查询文本（案情描述）
#             top_k: 返回数量
#             chunk_type: 限定 chunk 类型（facts/ruling_points/ruling_reason/full_summary）
#         """
#         query_embedding = self.embedding.embed_query(query)
#
#         # 过滤条件
#         expr = f'chunk_type == "{chunk_type}"' if chunk_type else None
#
#         results = self.collection.search(
#             data=[query_embedding],
#             anns_field="embedding",
#             param={"metric_type": "COSINE", "params": {"ef": 128}},
#             limit=top_k,
#             expr=expr,
#             output_fields=[
#                 "case_id", "case_number", "title", "chunk_type",
#                 "keywords", "related_laws", "content",
#             ],
#         )
#
#         formatted = []
#         for hits in results:
#             for hit in hits:
#                 formatted.append({
#                     "id": hit.id,
#                     "case_id": hit.entity.get("case_id", ""),
#                     "case_number": hit.entity.get("case_number", ""),
#                     "title": hit.entity.get("title", ""),
#                     "chunk_type": hit.entity.get("chunk_type", ""),
#                     "keywords": hit.entity.get("keywords", ""),
#                     "related_laws": hit.entity.get("related_laws", ""),
#                     "content": hit.entity.get("content", ""),
#                     "score": hit.score,
#                 })
#
#         return formatted
#
#     def search_similar_cases(self, case_description: str, top_k: int = 3) -> List[Dict]:
#         """
#         搜索相似案例（综合搜索）
#
#         策略：
#         1. 用案情描述搜索 facts 类型的 chunk
#         2. 去重（同一案例可能多个 chunk 命中）
#         3. 返回完整案例信息
#         """
#         # 搜索案情相似的
#         facts_results = self.search(query=case_description, top_k=top_k * 2, chunk_type="facts")
#
#         # 搜索裁判要点相似的
#         points_results = self.search(query=case_description, top_k=top_k, chunk_type="ruling_points")
#
#         # 合并去重
#         seen_cases = set()
#         merged = []
#
#         for r in facts_results + points_results:
#             case_id = r["case_id"]
#             if case_id not in seen_cases:
#                 seen_cases.add(case_id)
#                 merged.append(r)
#
#         # 按分数排序
#         merged.sort(key=lambda x: x["score"], reverse=True)
#         return merged[:top_k]
#
#     def delete_collection(self):
#         """删除 Collection"""
#         if utility.has_collection(self.COLLECTION_NAME):
#             utility.drop_collection(self.COLLECTION_NAME)
#             self._collection = None
#             print(f"✓ Dropped collection '{self.COLLECTION_NAME}'")
#
#     @property
#     def count(self) -> int:
#         return self.collection.num_entities