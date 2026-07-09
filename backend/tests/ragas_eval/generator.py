
"""
RAGAS 测试集自动生成器

从法条 .txt 文件自动生成 QA 测试对，无需手动标注。

使用方式：
    # 生成测试集
    docker-compose -f docker-compose.dev.yml exec backend \
        python -m tests.ragas_eval.generator --output tests/ragas_eval/testset.json --size 30

    # 指定法条目录
    python -m tests.ragas_eval.generator --docs-dir data/laws --size 20

生成的测试集格式：
    [
        {
            "question": "用户问题",
            "ground_truth": "标准答案",
            "contexts": ["相关法条1", "相关法条2"],
            "evolution_type": "simple|reasoning|multi_context",
            "metadata": {"source": "民法典", "category": "合同纠纷"}
        }
    ]
"""
import os
import json
import asyncio
import argparse
from typing import List, Dict, Any
from pathlib import Path
from datetime import datetime

from app.core.logger import get_logger

logger = get_logger("ragas_eval.generator")


# ============================================================
# 文档加载
# ============================================================

def load_law_documents(docs_dir: str = "data/laws") -> List[Dict[str, str]]:
    """
    加载法条文档，按条切分

    Returns:
        [{"content": "第XX条 ...", "metadata": {"source": "民法典", "article": "第XX条"}}]
    """
    import re

    documents = []
    docs_path = Path(docs_dir)

    if not docs_path.exists():
        logger.error(f"法条目录不存在: {docs_dir}")
        return []

    for txt_file in docs_path.glob("*.txt"):
        source_name = txt_file.stem  # 如 "中华人民共和国民法典"
        content = txt_file.read_text(encoding="utf-8")

        # 按"第X条"切分
        articles = re.split(r'(?=第[一二三四五六七八九十百千零\d]+条)', content)

        for article in articles:
            article = article.strip()
            if not article or len(article) < 10:
                continue

            # 提取条号
            match = re.match(r'(第[一二三四五六七八九十百千零\d]+条)', article)
            article_number = match.group(1) if match else "未知"

            documents.append({
                "content": article,
                "metadata": {
                    "source": source_name,
                    "article_number": article_number,
                },
            })

    logger.info(f"加载完成: {len(documents)} 条法条，来自 {len(list(docs_path.glob('*.txt')))} 个文件")
    return documents


# ============================================================
# 方式一：使用 RAGAS TestsetGenerator
# ============================================================

async def generate_with_ragas_lib(
    documents: List[Dict],
    test_size: int = 20,
    output_path: str = "tests/ragas_eval/testset.json",
) -> List[Dict]:
    """
    使用 RAGAS 库自动生成测试集

    需要：pip install ragas datasets langchain-openai
    """
    try:
        from ragas.testset.generator import TestsetGenerator
        from ragas.testset.evolutions import simple, reasoning, multi_context
        from langchain_openai import ChatOpenAI, OpenAIEmbeddings
        from langchain.schema import Document as LCDocument
    except ImportError:
        logger.error("请安装 ragas: pip install ragas datasets langchain-openai")
        raise

    # 转换为 LangChain Document 格式
    lc_docs = [
        LCDocument(
            page_content=doc["content"],
            metadata=doc["metadata"],
        )
        for doc in documents
    ]

    # 配置 LLM（使用 Groq API）
    base_url = os.getenv("OPENAI_BASE_URL", "https://api.groq.com/openai/v1")
    api_key = os.getenv("OPENAI_API_KEY", "")
    model = os.getenv("OPENAI_MODEL", "openai/gpt-oss-120b").replace("openai/", "")

    generator_llm = ChatOpenAI(
        model=model,
        openai_api_base=base_url,
        openai_api_key=api_key,
        temperature=0.3,
    )
    critic_llm = ChatOpenAI(
        model=model,
        openai_api_base=base_url,
        openai_api_key=api_key,
        temperature=0.1,
    )

    # 创建生成器
    generator = TestsetGenerator.from_langchain(
        generator_llm=generator_llm,
        critic_llm=critic_llm,
    )

    logger.info(f"开始生成测试集: size={test_size}")

    # 生成测试集
    testset = generator.generate_with_langchain_docs(
        documents=lc_docs[:100],  # 限制文档数量避免太慢
        test_size=test_size,
        distributions={
            simple: 0.5,          # 50% 简单问题（单法条即可回答）
            reasoning: 0.25,      # 25% 推理问题（需要结合多条法条）
            multi_context: 0.25,  # 25% 多上下文问题
        },
    )

    # 转换为我们的格式
    results = []
    df = testset.to_pandas()

    for _, row in df.iterrows():
        results.append({
            "question": row.get("question", ""),
            "ground_truth": row.get("ground_truth", ""),
            "contexts": row.get("contexts", []),
            "evolution_type": row.get("evolution_type", "simple"),
            "metadata": {
                "source": "ragas_auto_generated",
                "generated_at": datetime.now().isoformat(),
            },
        })

    # 保存
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    logger.info(f"✓ RAGAS 测试集已生成: {len(results)} 条 → {output_path}")
    return results


# ============================================================
# 方式二：自定义生成（用 LLM 生成，不依赖 ragas 库）
# ============================================================

async def generate_with_llm(
    documents: List[Dict],
    test_size: int = 20,
    output_path: str = "tests/ragas_eval/testset.json",
) -> List[Dict]:
    """
    使用 LLM 自定义生成测试集

    不依赖 ragas 库，直接用 Groq API 生成
    """
    from app.llm.factory1 import get_llm
    from app.llm.base1 import Message
    import random
    import re

    llm = get_llm()
    results = []

    # 随机采样文档组合
    random.shuffle(documents)

    # 三种题型
    distributions = {
        "simple": int(test_size * 0.5),
        "reasoning": int(test_size * 0.25),
        "multi_context": test_size - int(test_size * 0.5) - int(test_size * 0.25),
    }

    logger.info(f"开始自定义生成测试集: {distributions}")

    # ----- Simple 题型：单法条问答 -----
    for i in range(distributions["simple"]):
        if i >= len(documents):
            break

        doc = documents[i]
        prompt = f"""基于以下法条，生成一个普通用户可能会问的法律咨询问题，以及标准答案。

                    法条内容：
                    {doc['content'][:500]}
                    
                    要求：
                    1. 问题要用口语化表达（像普通人咨询律师那样）
                    2. 标准答案要引用具体法条
                    3. 问题不要直接提到条款号
                    
                    请输出 JSON：
                    ```json
                    {{
                        "question": "用户问题",
                        "ground_truth": "标准答案（引用法条）"
                    }}
                    ```"""

        try:
            resp = await llm.chat(
                messages=[Message(role="user", content=prompt)],
                temperature=0.7,
            )
            match = re.search(r'\{.*?\}', resp.content, re.DOTALL)
            if match:
                parsed = json.loads(match.group())
                results.append({
                    "question": parsed["question"],
                    "ground_truth": parsed["ground_truth"],
                    "contexts": [doc["content"]],
                    "evolution_type": "simple",
                    "metadata": {
                        "source": doc["metadata"].get("source", ""),
                        "article_number": doc["metadata"].get("article_number", ""),
                        "generated_at": datetime.now().isoformat(),
                    },
                })
        except Exception as e:
            logger.warning(f"生成 simple 题目失败: {e}")
            continue

    # ----- Reasoning 题型：需要结合多条法条推理 -----
    for i in range(distributions["reasoning"]):
        idx = distributions["simple"] + i * 2
        if idx + 1 >= len(documents):
            break

        doc1 = documents[idx]
        doc2 = documents[idx + 1]

        prompt = f"""基于以下两条法条，生成一个需要结合两者才能回答的法律咨询问题。

                    法条1：
                    {doc1['content'][:300]}
                    
                    法条2：
                    {doc2['content'][:300]}
                    
                    要求：
                    1. 问题要用口语化表达
                    2. 标准答案需要同时引用两条法条
                    3. 问题要有一定复杂度（涉及多个法律关系）
                    
                    请输出 JSON：
                    ```json
                    {{
                        "question": "用户问题",
                        "ground_truth": "标准答案（引用两条法条）"
                    }}
                    ```"""

        try:
            resp = await llm.chat(
                messages=[Message(role="user", content=prompt)],
                temperature=0.7,
            )
            match = re.search(r'\{.*?\}', resp.content, re.DOTALL)
            if match:
                parsed = json.loads(match.group())
                results.append({
                    "question": parsed["question"],
                    "ground_truth": parsed["ground_truth"],
                    "contexts": [doc1["content"], doc2["content"]],
                    "evolution_type": "reasoning",
                    "metadata": {
                        "source": f"{doc1['metadata'].get('source', '')}+{doc2['metadata'].get('source', '')}",
                        "generated_at": datetime.now().isoformat(),
                    },
                })
        except Exception as e:
            logger.warning(f"生成 reasoning 题目失败: {e}")
            continue

    # ----- Multi-context 题型：需要多个上下文 -----
    for i in range(distributions["multi_context"]):
        idx = distributions["simple"] + distributions["reasoning"] * 2 + i * 3
        if idx + 2 >= len(documents):
            break

        docs = documents[idx:idx+3]
        contexts_text = " ".join([f"法条{j+1}：{d['content'][:200]}" for j, d in enumerate(docs)])

        prompt = f"""基于以下三条法条，生成一个复杂的法律咨询场景问题。
                
                {contexts_text}

                    要求：
                    1. 问题描述一个具体的生活场景（如纠纷、事故等）
                    2. 回答需要综合三条法条
                    3. 问题要有故事性
                    
                    请输出 JSON：
                    ```json
                    {{
                        "question": "用户问题（描述具体场景）",
                        "ground_truth": "标准答案（综合分析，引用法条）"
                    }}
                    ```"""

        try:
            resp = await llm.chat(
                messages=[Message(role="user", content=prompt)],
                temperature=0.7,
            )
            match = re.search(r'\{.*?\}', resp.content, re.DOTALL)
            if match:
                parsed = json.loads(match.group())
                results.append({
                    "question": parsed["question"],
                    "ground_truth": parsed["ground_truth"],
                    "contexts": [d["content"] for d in docs],
                    "evolution_type": "multi_context",
                    "metadata": {
                        "source": "multi",
                        "generated_at": datetime.now().isoformat(),
                    },
                })
        except Exception as e:
            logger.warning(f"生成 multi_context 题目失败: {e}")
            continue

    # 保存
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    logger.info(f"✓ 自定义测试集已生成: {len(results)} 条 → {output_path}")
    return results


# ============================================================
# 主入口
# ============================================================

async def main():
    parser = argparse.ArgumentParser(description="RAGAS 测试集生成器")
    parser.add_argument("--docs-dir", default="data/laws", help="法条文档目录")
    parser.add_argument("--output", default="tests/ragas_eval/testset.json", help="输出路径")
    parser.add_argument("--size", type=int, default=20, help="生成数量")
    parser.add_argument(
        "--mode", choices=["ragas", "llm", "both"], default="llm",
        help="生成模式: ragas(使用ragas库), llm(自定义LLM生成), both(两者都生成)",
    )
    args = parser.parse_args()

    # 加载文档
    documents = load_law_documents(args.docs_dir)
    if not documents:
        print("❌ 未找到法条文档，请检查目录")
        return

    print(f"📄 已加载 {len(documents)} 条法条")

    if args.mode in ["ragas", "both"]:
        try:
            ragas_output = args.output.replace(".json", "_ragas.json")
            await generate_with_ragas_lib(documents, args.size, ragas_output)
        except ImportError:
            print("⚠️ ragas 库未安装，跳过。运行: pip install ragas datasets")

    if args.mode in ["llm", "both"]:
        llm_output = args.output if args.mode == "llm" else args.output.replace(".json", "_llm.json")
        await generate_with_llm(documents, args.size, llm_output)

    print("✅ 测试集生成完成！")


if __name__ == "__main__":
    asyncio.run(main())
