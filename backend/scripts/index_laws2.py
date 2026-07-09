
"""
法条索引构建脚本

Usage:
    cd backend
    python -m scripts.index_laws

功能：
1. 加载 data/laws/ 目录下所有 .txt 法条文件
2. 按"第X条"智能切分
3. 生成 BGE embedding
4. 写入 Milvus 向量数据库
5. 同时构建 BM25 索引（运行时内存加载）

前置条件：
- Milvus 服务已启动（docker-compose.dev.yml）
- data/laws/ 目录下有法条 .txt 文件
"""
import sys
from pathlib import Path

# 确保可以导入 app 模块
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.rag.document_loader import LawDocumentLoader
from app.rag.vector_store2 import LawVectorStore


def main():
    print("=" * 60)
    print("📚 法条索引构建工具")
    print("=" * 60)

    laws_dir = Path(__file__).parent.parent / "data" / "laws"

    # 检查目录
    if not laws_dir.exists():
        print(f"❌ 法条目录不存在: {laws_dir}")
        print(f"   请创建目录并放入 .txt 格式的法条文件")
        sys.exit(1)

    txt_files = list(laws_dir.glob("*.txt"))
    if not txt_files:
        print(f"❌ 目录下没有 .txt 文件: {laws_dir}")
        sys.exit(1)

    print(f"📂 法条目录: {laws_dir}")
    print(f"📄 发现 {len(txt_files)} 个文件:")
    for f in txt_files:
        print(f"   - {f.name}")

    # Step 1: 加载并切分
    print(f"{'='*60}")
    print("Step 1: 加载并切分法条文档")
    print("=" * 60)

    loader = LawDocumentLoader(laws_dir=str(laws_dir))
    articles = loader.load_all()

    if not articles:
        print("❌ 未解析到任何法条，请检查文件格式")
        sys.exit(1)

    # 打印统计
    print(f"📊 切分统计:")
    law_stats = {}
    for a in articles:
        law_stats[a.law_name] = law_stats.get(a.law_name, 0) + 1
    for law, count in law_stats.items():
        print(f"   {law}: {count} 条")

    # Step 2: 索引到 Milvus
    print(f"{'='*60}")
    print("Step 2: 生成 Embedding 并写入 Milvus")
    print("=" * 60)

    vector_store = LawVectorStore()

    # 询问是否重建索引
    if vector_store.count > 0:
        print(f"⚠️  Milvus 中已有 {vector_store.count} 条数据")
        choice = input("   是否删除重建？(y/N): ").strip().lower()
        print(f"DEBUG: choice的内容是 '{choice}', 长度是 {len(choice)}, 类型是 {type(choice)}")
        if choice == 'y':
            vector_store.delete_collection()
            # 重新创建
            vector_store = LawVectorStore()
            print("   ✓ 已清空，重新构建")
        else:
            print("   追加模式（已有数据会被 upsert 覆盖）")

    vector_store.index_articles(articles, batch_size=50)

    # Step 3: 验证
    print(f"{'='*60}")
    print("Step 3: 验证索引")
    print("=" * 60)

    test_queries = [
        "借款合同到期不还钱怎么办",
        "离婚时财产如何分割",
        "高空抛物造成伤害谁负责",
        "解除合同"
    ]

    for query in test_queries:
        results = vector_store.search(query=query, top_k=3)
        print(f"🔍 Query: {query}")
        for i, r in enumerate(results):
            print(f"     [{i+1}] {r['metadata']['article_number']} "
                  f"(score: {r['score']:.4f}) "
                  f"- {r['content'][:60]}...")

    print(f"{'='*60}")
    print(f"✅ 索引构建完成！")
    print(f"   总法条数: {vector_store.count}")
    print(f"   向量维度: {vector_store.embedding.dimension}")
    print(f"   索引类型: HNSW (M=16, efConstruction=256)")
    print("=" * 60)


if __name__ == "__main__":
    main()

