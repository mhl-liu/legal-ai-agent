"""
生成测试集脚本

运行方式:
  docker-compose -f docker-compose.dev.yml exec backend python scripts/generate_testset.py

参数:
  --num-easy    简单题数量 (默认 5)
  --num-medium  中等题数量 (默认 5)
  --num-hard    困难题数量 (默认 3)
  --output      输出路径 (默认 data/evaluation/testset.json)
"""
import asyncio
import argparse
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def main():
    parser = argparse.ArgumentParser(description="生成 RAGAS 测试集")
    parser.add_argument("--num-easy", type=int, default=5, help="简单题数量")
    parser.add_argument("--num-medium", type=int, default=5, help="中等题数量")
    parser.add_argument("--num-hard", type=int, default=3, help="困难题数量")
    parser.add_argument("--output", type=str, default="data/evaluation/testset.json", help="输出路径")
    parser.add_argument("--law-dir", type=str, default="data/laws", help="法条文件目录")
    args = parser.parse_args()

    print("\n" + "=" * 60)
    print("  Legal AI Agent - 测试集生成")
    print("=" * 60 + "\n")

    from app.evaluation.testset_generator import TestsetGenerator
    from pathlib import Path

    generator = TestsetGenerator()

    # 找到法条文件
    law_dir = Path(args.law_dir)
    txt_files = list(law_dir.glob("*.txt"))

    if not txt_files:
        print(f"  ❌ 目录 {args.law_dir} 下没有 .txt 文件")
        sys.exit(1)

    print(f"  📂 法条文件目录: {args.law_dir}")
    print(f"  📄 找到 {len(txt_files)} 个文件")
    print(f"  🎯 目标: easy={args.num_easy}, medium={args.num_medium}, hard={args.num_hard}")
    print()

    all_testset = []

    for file_path in txt_files:
        print(f"  处理: {file_path.name}...")
        testset = await generator.generate_from_law_file(
            str(file_path),
            num_easy=args.num_easy,
            num_medium=args.num_medium,
            num_hard=args.num_hard,
        )
        all_testset.extend(testset)
        print(f"    生成 {len(testset)} 条测试用例")

    # 保存
    TestsetGenerator.save_testset(all_testset, args.output)

    print(f"\n" + "=" * 60)
    print(f"  🎉 测试集生成完成！")
    print(f"     总数: {len(all_testset)} 条")
    print(f"     保存: {args.output}")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
