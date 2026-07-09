
"""
RAG 模块 - 法条检索

Usage:
    from app.rag import Retriever

    retriever = await Retriever.create()
    results = await retriever.search("劳动合同解除的条件", top_k=5)
"""
from app.rag.retriever2 import HybridRetriever

__all__ = ["HybridRetriever"]
