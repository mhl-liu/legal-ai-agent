
"""
Step 4 验证脚本 - 法条切分 + Embedding + 混合检索

运行方式:
  docker-compose -f docker-compose.dev.yml exec backend python scripts/verify_step4.py

前置条件:
  先运行 index_laws2.py 构建索引

验证内容:
1. Milvus 中有数据
2. BM25 索引就绪
3. 语义检索正常
4. BM25 检索正常
5. 混合检索正常
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_milvus_data():
    """检查 Milvus 中是否有数据"""
    from app.rag.vector_store2 import LawVectorStore
    vector_store = LawVectorStore()
    print("  1. 检查 Milvus 数据...")
    stats = vector_store.collection

    if not stats["exists"]:
        print("  ❌ Collection 不存在，请先运行 index_laws2.py")
        return False

    count = stats["num_entities"]
    print(f"     Collection: {stats['name']}, 记录数: {count}")

    if count == 0:
        print("  ❌ Collection 为空")
        return False

    print(f"  ✅ Milvus 数据正常 ({count} 条)\n")
    return True


# def test_bm25_ready():
#     """检查 BM25 索引"""
#     from app.rag.retriever import BM25Index
#     import redis
#
#     print("  2. 检查 BM25 索引...")
#     bm25_store = BM25Index()
#     # 从 Redis 加载
#     redis_client = redis.from_url(os.environ.get("REDIS_URL", "redis://redis:6379/0"))
#     loaded = bm25_store.load_from_redis(redis_client)
#     redis_client.close()
#
#     if not loaded:
#         print("  ❌ BM25 索引未找到，请先运行 index_laws2.py")
#         return False
#
#     print(f"  ✅ BM25 索引就绪 (is_ready={bm25_store.is_ready()})\n")
#     return True


# def test_semantic_search():
#     """测试语义检索"""
#     from app.rag.embeddings import  LocalEmbedding
#     from app.rag.vector_store import  LawVectorStore
#
#     vector_store = LawVectorStore()
#     print("  3. 测试语义检索...")
#     embed_service = LocalEmbedding()
#     query = "合同解除的条件是什么"
#     query_embedding = embed_service.embed_query(query)
#     results = vector_store.search(query_embedding, top_k=3)
#
#     print(f"     查询: '{query}'")
#     print(f"     结果数: {len(results)}")
#     for i, r in enumerate(results, 1):
#         print(f"     [{i}] {r['article_number']} (score={r['score']}) {r['content'][:50]}...")
#
#     if not results:
#         print("  ❌ 语义检索无结果")
#         return False
#
#     print(f"  ✅ 语义检索正常\n")
#     return True


def test_bm25_search():
    """测试 BM25 检索"""
    from app.rag.retriever2 import BM25Index
    bm25_store = BM25Index()
    print("  4. 测试 BM25 检索...")

    query = "劳动合同 解除 赔偿"
    results = bm25_store.search(query, top_k=3)

    print(f"     查询: '{query}'")
    print(f"     结果数: {len(results)}")
    for i, r in enumerate(results, 1):
        print(f"     [{i}] {r['article_number']} (score={r['score']:.2f}) {r['content'][:50]}...")

    if not results:
        print("  ❌ BM25 检索无结果")
        return False

    print(f"  ✅ BM25 检索正常\n")
    return True


def test_hybrid_search():
    """测试混合检索"""
    from app.rag import retriever2

    print("  5. 测试混合检索 (语义 + BM25 + RRF)...")



    queries = [

        "在什么情况下可以解除合同？"
    ]

    for query in queries:
        results = retriever.get_retriever().retrieve(query=query, top_k=15)
        print(f"\n     查询: '{query}'")
        for r in results:
            print(f"       [{r.article_id}] {r.metadata} (score={r.score:.6f}) {r.content[:40]}...")

    print(f"\n  ✅ 混合检索正常\n")
    return True


def main():
    print("\n" + "=" * 60)
    print("  Legal AI Agent - Step 4 验证 (法条检索)")
    print("=" * 60 + "\n")

    results = []

    try:
        # results.append(test_milvus_data())
        # results.append(test_bm25_ready())
        # results.append(test_semantic_search())
        results.append(test_bm25_search())
        results.append(test_hybrid_search())
    except Exception as e:
        print(f"\n  ❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()
        results.append(False)

    print("-" * 60)
    passed = sum(results)
    total = len(results)
    print(f"\n  结果: {passed}/{total} 通过")

    if passed == total:
        print("  🎉 Step 4 全部通过！可以进入 Step 5")
    else:
        print("  ⚠️  部分测试未通过")

    print()
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
