"""
法条索引构建脚本

运行方式:
  docker-compose -f docker-compose.dev.yml exec backend python scripts/index_laws.py

功能:
1. 读取 data/laws/ 目录下所有 .txt 法条文件
2. 按"第X条"切分
3. 生成 Embedding
4. 存入 Milvus
5. 构建 BM25 索引并保存到 Redis
"""
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.logging import get_logger
from app.rag.splitter import split_all_laws
from app.rag import embedding as embed_service
from app.rag import vector_store
from app.rag import bm25_store

logger = get_logger("index_laws")

# 法条文件目录
DATA_DIR = os.environ.get("LAW_DATA_DIR", "/app/data/laws")


def main():
    print("\n" + "=" * 60)
    print("  Legal AI Agent - 法条索引构建")
    print("=" * 60 + "\n")

    start_time = time.time()

    # ============================================================
    # Step 1: 切分法条
    # ============================================================
    print("📄 Step 1: 切分法条文件...")
    chunks = split_all_laws(DATA_DIR)

    if not chunks:
        print("  ❌ 没有找到法条，请检查目录:", DATA_DIR)
        sys.exit(1)

    print(f"  ✅ 切分完成: {len(chunks)} 条法条\n")

    # 打印前 3 条预览
    for chunk in chunks[:3]:
        print(f"  [{chunk.article_number}] {chunk.content[:60]}...")
    print()

    # ============================================================
    # Step 2: 生成 Embedding
    # ============================================================
    print("🧠 Step 2: 生成 Embedding 向量...")
    texts = [chunk.full_text for chunk in chunks]
    embeddings = embed_service.embed_texts(texts)
    dimension = embeddings.shape[1]
    print(f"  ✅ Embedding 完成: shape={embeddings.shape}, dim={dimension}\n")

    # ============================================================
    # Step 3: 存入 Milvus
    # ============================================================
    print("💾 Step 3: 存入 Milvus...")
    vector_store.create_collection(dimension=dimension, drop_existing=True)
    vector_store.insert_chunks(
        embeddings=embeddings,
        contents=[chunk.content for chunk in chunks],
        article_numbers=[chunk.article_number for chunk in chunks],
        law_names=[chunk.law_name for chunk in chunks],
        source_files=[chunk.source_file for chunk in chunks],
        chunk_indices=[chunk.chunk_index for chunk in chunks],
    )

    stats = vector_store.get_collection_stats()
    print(f"  ✅ Milvus 存储完成: {stats['num_entities']} 条记录\n")

    # ============================================================
    # Step 4: 构建 BM25 索引
    # ============================================================
    print("🔍 Step 4: 构建 BM25 索引...")
    bm25_docs = [
        {
            "content": chunk.content,
            "article_number": chunk.article_number,
            "law_name": chunk.law_name,
            "source_file": chunk.source_file,
            "chunk_index": chunk.chunk_index,
        }
        for chunk in chunks
    ]
    bm25_store.build_index(bm25_docs)

    # 保存到 Redis
    import redis
    redis_client = redis.from_url(os.environ.get("REDIS_URL", "redis://redis:6379/0"))
    bm25_store.save_to_redis(redis_client)
    redis_client.close()
    print(f"  ✅ BM25 索引构建完成并保存到 Redis\n")

    # ============================================================
    # 完成
    # ============================================================
    elapsed = time.time() - start_time
    print("=" * 60)
    print(f"  🎉 索引构建全部完成！")
    print(f"     法条数量: {len(chunks)}")
    print(f"     向量维度: {dimension}")
    print(f"     耗时: {elapsed:.1f} 秒")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
