"""
案例索引构建脚本

Usage:
    docker-compose -f docker-compose.dev.yml exec backend python scripts/index_cases.py
    docker-compose -f docker-compose.dev.yml exec backend python scripts/index_cases.py --rebuild

参数:
    --rebuild   删除旧索引并重建
    --dir       案例文件目录（默认 data/cases）

前置条件：
- Milvus 服务已启动
- data/cases/ 目录下有案例文件（.pdf 或 .txt）

修改记录：
- 删除 input() 交互（Docker 非交互模式会卡住）
- 改用 --rebuild 命令行参数控制
- print → 保留（脚本类文件用 print 更直观）
"""
import sys
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.rag.case_loader import CaseDocumentLoader
from app.rag.case_vector_store import CaseVectorStore


def main():
    parser = argparse.ArgumentParser(description="案例索引构建工具")
    parser.add_argument("--rebuild", action="store_true", help="删除旧索引并重建")
    parser.add_argument("--dir", type=str, default="data/cases", help="案例文件目录")
    args = parser.parse_args()

    print("=" * 60)
    print("📚 案例索引构建工具")
    print("=" * 60)

    cases_dir = Path(args.dir)
    if not cases_dir.is_absolute():
        cases_dir = Path(__file__).parent.parent / args.dir

    # 检查目录
    if not cases_dir.exists():
        print(f"\n⚠️ 案例目录不存在，创建: {cases_dir}")
        cases_dir.mkdir(parents=True, exist_ok=True)
        print(f"   请将案例文件（.pdf/.txt）放入此目录后重新运行")
        sys.exit(0)

    files = list(cases_dir.glob("*.pdf")) + list(cases_dir.glob("*.txt"))
    if not files:
        print(f"\n❌ 目录下没有案例文件: {cases_dir}")
        print(f"   支持格式: .pdf, .txt")
        sys.exit(1)

    print(f"\n📂 案例目录: {cases_dir}")
    print(f"📄 发现 {len(files)} 个文件:")
    for f in files:
        print(f"   - {f.name}")

    # Step 1: 加载并解析
    print(f"\n{'='*60}")
    print("Step 1: 加载并解析案例文档")
    print("=" * 60)

    loader = CaseDocumentLoader(cases_dir=str(cases_dir))
    cases = loader.load_all()

    if not cases:
        print("❌ 未解析到任何案例")
        sys.exit(1)

    # 打印解析结果
    print(f"\n📊 解析统计:")
    for case in cases:
        print(f"   [{case.case_type}] {case.case_number}: {case.title}")
        print(f"       关键词: {'、'.join(case.keywords[:5])}")
        print(f"       裁判要点: {len(case.ruling_points)} 条")
        print(f"       相关法条: {len(case.related_laws)} 条")

    # Step 2: 索引到 Milvus
    print(f"\n{'='*60}")
    print("Step 2: 生成 Embedding 并写入 Milvus")
    print("=" * 60)

    store = CaseVectorStore()

    if store.count > 0:
        if args.rebuild:
            print(f"\n🗑️  删除旧索引（已有 {store.count} 条记录）...")
            store.delete_collection()
            store = CaseVectorStore()  # 重新创建
        else:
            print(f"\n⚠️  Milvus 中已有 {store.count} 条案例数据")
            print(f"   如需重建，请加 --rebuild 参数:")
            print(f"   python scripts/index_cases.py --rebuild")
            print(f"\n   跳过索引构建，直接进入验证...")
            _verify(store)
            return

    store.index_cases(cases)

    # Step 3: 验证
    _verify(store)

    print(f"\n{'='*60}")
    print(f"✅ 案例索引构建完成！")
    print(f"   总记录数: {store.count}")
    print("=" * 60)


def _verify(store: CaseVectorStore):
    """验证检索"""
    print(f"\n{'='*60}")
    print("Step 3: 验证检索")
    print("=" * 60)

    test_queries = [
        "未经许可复制使用他人软件",
        "妨害法院证据保全的法律后果",
        "知识产权侵权损害赔偿计算",
    ]

    for query in test_queries:
        results = store.search(query=query, top_k=2)
        print(f"\n🔍 Query: {query}")
        if not results:
            print(f"     ⚠️ 无结果")
            continue
        for i, r in enumerate(results):
            print(f"     [{i+1}] {r['case_number']} - {r['title']}")
            print(f"         类型: {r['chunk_type']} | score: {r['score']:.4f}")
            print(f"         内容: {r['content'][:80]}...")


if __name__ == "__main__":
    main()














# """
# 案例索引构建脚本
#
# Usage:
#     docker-compose -f docker-compose.dev.yml exec backend python -m scripts.index_cases
#
# 前置条件：
# - Milvus 服务已启动
# - data/cases/ 目录下有案例文件（.pdf 或 .txt）
# """
# import sys
# from pathlib import Path
#
# sys.path.insert(0, str(Path(__file__).parent.parent))
#
# from app.rag.case_loader import CaseDocumentLoader
# from app.rag.case_vector_store import CaseVectorStore
#
#
# def main():
#     print("=" * 60)
#     print("📚 案例索引构建工具")
#     print("=" * 60)
#
#     cases_dir = Path(__file__).parent.parent / "data" / "cases"
#
#     # 检查目录
#     if not cases_dir.exists():
#         print(f"⚠️ 案例目录不存在，创建: {cases_dir}")
#         cases_dir.mkdir(parents=True, exist_ok=True)
#         print(f"   请将案例文件（.pdf/.txt）放入此目录后重新运行")
#         sys.exit(0)
#
#     files = list(cases_dir.glob("*.pdf")) + list(cases_dir.glob("*.txt"))
#     if not files:
#         print(f"❌ 目录下没有案例文件: {cases_dir}")
#         print(f"   支持格式: .pdf, .txt")
#         sys.exit(1)
#
#     print(f"📂 案例目录: {cases_dir}")
#     print(f"📄 发现 {len(files)} 个文件:")
#     for f in files:
#         print(f"   - {f.name}")
#
#     # Step 1: 加载并解析
#     print(f"{'='*60}")
#     print("Step 1: 加载并解析案例文档")
#     print("=" * 60)
#
#     loader = CaseDocumentLoader(cases_dir=str(cases_dir))
#     cases = loader.load_all()
#
#     if not cases:
#         print("❌ 未解析到任何案例")
#         sys.exit(1)
#
#     # 打印解析结果
#     print(f"📊 解析统计:")
#     for case in cases:
#         print(f"   [{case.case_type}] {case.case_number}: {case.title}")
#         print(f"       关键词: {'、'.join(case.keywords[:5])}")
#         print(f"       裁判要点: {len(case.ruling_points)} 条")
#         print(f"       相关法条: {len(case.related_laws)} 条")
#
#     # Step 2: 索引到 Milvus
#     print(f"{'='*60}")
#     print("Step 2: 生成 Embedding 并写入 Milvus")
#     print("=" * 60)
#
#     store = CaseVectorStore()
#
#     if store.count > 0:
#         print(f"⚠️  Milvus 中已有 {store.count} 条案例数据")
#         choice = input("   是否删除重建？(y/N): ").strip().lower()
#         if choice == 'y':
#             store.delete_collection()
#             store = CaseVectorStore()
#
#     store.index_cases(cases)
#
#     # Step 3: 验证
#     print(f"{'='*60}")
#     print("Step 3: 验证检索")
#     print("=" * 60)
#
#     test_queries = [
#         "未经许可复制使用他人软件",
#         "妨害法院证据保全的法律后果",
#         "知识产权侵权损害赔偿计算",
#     ]
#
#     for query in test_queries:
#         results = store.search(query=query, top_k=2)
#         print(f"🔍 Query: {query}")
#         for i, r in enumerate(results):
#             print(f"     [{i+1}] {r['case_number']} - {r['title']}")
#             print(f"         类型: {r['chunk_type']} | score: {r['score']:.4f}")
#             print(f"         内容: {r['content'][:80]}...")
#
#     print(f"{'='*60}")
#     print(f"✅ 案例索引构建完成！")
#     print(f"   总记录数: {store.count}")
#     print("=" * 60)
#
#
# if __name__ == "__main__":
#     main()
