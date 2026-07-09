"""
测试集自动生成器

两种模式：
1. 基于法条文件自动生成（LLM 生成问题 + 答案）
2. 手动编写的 golden set（人工标注）

生成的测试集格式：
{
    "query": "用户问题",
    "ground_truth": "标准答案",
    "ground_truth_articles": ["第X条", "第Y条"],  # 应该命中的法条
    "case_type": "案件类型",
    "difficulty": "easy/medium/hard"
}
"""
import json
import asyncio
from typing import List, Dict
from pathlib import Path

from app.core.logging import get_logger
from app.llm import get_llm
from app.rag.splitter import split_law_file, LawChunk

logger = get_logger("testset_generator")

# 测试集生成 Prompt
GENERATE_QA_PROMPT = """你是一位法律考试出题专家。请根据以下法条，生成一个用户可能会问的法律咨询问题和标准答案。

## 法条内容：
{article_content}

## 法律名称：
{law_name}

## 要求：
1. 问题要模拟真实用户的口语化表达（不要直接引用法条原文）
2. 问题要具体，有场景感（比如"我租的房子漏水了..."而不是"租赁物维修责任是什么"）
3. 答案要引用该法条，并用通俗语言解释
4. 难度分为 easy（直接对应单条法条）、medium（需要理解法条含义）、hard（需要结合多条法条）

## 请以 JSON 格式输出：
{{
    "query": "用户问题",
    "ground_truth": "标准答案（100-200字，引用法条）",
    "difficulty": "easy/medium/hard",
    "case_type": "案件类型"
}}
"""

# 多法条组合题 Prompt
GENERATE_MULTI_ARTICLE_PROMPT = """你是一位法律考试出题专家。请根据以下多条相关法条，生成一个需要综合多条法条才能回答的法律咨询问题。

## 法条内容：
{articles_content}

## 法律名称：
{law_name}

## 要求：
1. 问题要涉及多个法律关系点，需要引用上述多条法条才能完整回答
2. 模拟真实用户的口语化表达
3. 答案要综合引用多条法条

## 请以 JSON 格式输出：
{{
    "query": "用户问题",
    "ground_truth": "标准答案（200-300字，引用多条法条）",
    "difficulty": "hard",
    "case_type": "案件类型"
}}
"""


class TestsetGenerator:
    """测试集生成器"""

    def __init__(self):
        self.llm = get_llm("scoring")  # 用轻量模型生成

    async def generate_from_law_file(
        self,
        file_path: str,
        num_easy: int = 10,
        num_medium: int = 10,
        num_hard: int = 5,
    ) -> List[Dict]:
        """
        从法条文件自动生成测试集

        Args:
            file_path: 法条文件路径
            num_easy: 简单题数量
            num_medium: 中等题数量
            num_hard: 困难题数量

        Returns:
            测试集列表
        """
        # 切分法条
        chunks = split_law_file(file_path)
        if not chunks:
            logger.warning("文件切分为空", file=file_path)
            return []

        logger.info(
            "开始生成测试集",
            file=file_path,
            total_articles=len(chunks),
            target=num_easy + num_medium + num_hard,
        )

        testset = []

        # 生成 easy + medium 题（单法条）
        import random
        selected_chunks = random.sample(chunks, min(num_easy + num_medium, len(chunks)))

        for i, chunk in enumerate(selected_chunks):
            difficulty = "easy" if i < num_easy else "medium"
            qa = await self._generate_single_qa(chunk, difficulty)
            if qa:
                qa["ground_truth_articles"] = [chunk.article_number]
                testset.append(qa)

            # 避免 API 限流
            await asyncio.sleep(1)

        # 生成 hard 题（多法条组合）
        for _ in range(num_hard):
            # 随机选 2-3 条相邻法条
            start_idx = random.randint(0, len(chunks) - 3)
            multi_chunks = chunks[start_idx:start_idx + 3]
            qa = await self._generate_multi_qa(multi_chunks)
            if qa:
                qa["ground_truth_articles"] = [c.article_number for c in multi_chunks]
                testset.append(qa)

            await asyncio.sleep(1)

        logger.info("测试集生成完成", total=len(testset))
        return testset

    async def _generate_single_qa(self, chunk: LawChunk, difficulty: str) -> Dict:
        """生成单法条 QA"""
        prompt = GENERATE_QA_PROMPT.format(
            article_content=chunk.content,
            law_name=chunk.law_name,
        )

        try:
            response = await self.llm.chat([
                {"role": "system", "content": "你是法律出题专家，请严格以 JSON 格式输出。"},
                {"role": "user", "content": prompt},
            ], temperature=0.7, max_tokens=500, json_mode=True)

            result = json.loads(response.content)
            result["difficulty"] = difficulty  # 覆盖为指定难度
            return result
        except Exception as e:
            logger.warning("生成 QA 失败", article=chunk.article_number, error=str(e))
            return None

    async def _generate_multi_qa(self, chunks: List[LawChunk]) -> Dict:
        """生成多法条组合 QA"""
        articles_content = "\n\n".join(
            f"【{c.article_number}】{c.content}" for c in chunks
        )

        prompt = GENERATE_MULTI_ARTICLE_PROMPT.format(
            articles_content=articles_content,
            law_name=chunks[0].law_name,
        )

        try:
            response = await self.llm.chat([
                {"role": "system", "content": "你是法律出题专家，请严格以 JSON 格式输出。"},
                {"role": "user", "content": prompt},
            ], temperature=0.7, max_tokens=600, json_mode=True)

            return json.loads(response.content)
        except Exception as e:
            logger.warning("生成多法条 QA 失败", error=str(e))
            return None

    @staticmethod
    def save_testset(testset: List[Dict], output_path: str):
        """保存测试集到 JSON 文件"""
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        with open(path, "w", encoding="utf-8") as f:
            json.dump(testset, f, ensure_ascii=False, indent=2)

        logger.info("测试集已保存", path=output_path, count=len(testset))

    @staticmethod
    def load_testset(input_path: str) -> List[Dict]:
        """加载测试集"""
        with open(input_path, "r", encoding="utf-8") as f:
            return json.load(f)