"""
Milvus 向量数据库服务封装
"""
from typing import Optional, List, Dict
from pymilvus import connections, Collection, utility
from app.core.config import settings


class MilvusService:
    def __init__(self):
        self.connected = False

    async def connect(self):
        try:
            connections.connect(
                alias="default",
                host=settings.milvus_host,
                port=settings.milvus_port,
            )
            self.connected = True
            print("  ✅ Milvus connected")
        except Exception as e:
            print(f"  ⚠️ Milvus connection failed: {e}")
            self.connected = False

    async def disconnect(self):
        if self.connected:
            connections.disconnect("default")

    def list_collections(self) -> List[str]:
        if not self.connected:
            return []
        return utility.list_collections()

    async def search(
        self,
        collection_name: str,
        query_vector: List[float],
        top_k: int = 10,
        output_fields: List[str] = None,
        filter_expr: str = None,
    ) -> List[Dict]:
        if not self.connected:
            return []

        collection = Collection(collection_name)
        collection.load()

        results = collection.search(
            data=[query_vector],
            anns_field="embedding",
            param={"metric_type": "COSINE", "params": {"nprobe": 16}},
            limit=top_k,
            output_fields=output_fields or [],
            expr=filter_expr,
        )

        formatted = []
        for hits in results:
            for hit in hits:
                item = {"id": hit.id, "score": hit.score}
                for field in (output_fields or []):
                    item[field] = hit.entity.get(field)
                formatted.append(item)
        return formatted


milvus_service = MilvusService()
