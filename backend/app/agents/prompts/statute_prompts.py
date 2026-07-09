"""
法条检索 Prompt 模板
"""

# 根据案情生成检索 query 的 Prompt
QUERY_GENERATION_PROMPT = """你是一位法律检索专家。请根据以下案情摘要，生成 3-5 个用于检索相关法律条文的查询语句。

## 案情摘要：
{summary}

## 案件类型：
{case_type}

## 关键事实：
{key_facts}

## 要求：
1. 每个查询语句应该聚焦一个法律问题点
2. 使用法律术语，便于精确匹配法条
3. 覆盖案件涉及的主要法律关系
4. 查询语句要简洁（10-30字）

## 请以 JSON 格式输出：
{{
    "queries": [
        "查询语句1",
        "查询语句2",
        "查询语句3"
    ],
    "reasoning": "为什么选择这些查询方向（50字以内）"
}}
"""

# 法条相关性筛选 Prompt
STATUTE_RELEVANCE_PROMPT = """你是一位法律专家。请判断以下法条与案情的相关性。

## 案情摘要：
{summary}

## 法条：
{statute_content}

## 请以 JSON 格式输出：
{{
    "relevant": true/false,
    "relevance_score": 0-100,
    "reason": "相关/不相关的理由（30字以内）",
    "application": "该法条如何适用于本案（如果相关，50字以内）"
}}
"""

# 法条结果展示模板
STATUTE_DISPLAY_TEMPLATE = """📖 **相关法律条文**

根据您的案情，我为您检索到以下相关法条：

{statute_list}

---
请确认以上法条是否合适？您可以：
• 回复"确认"继续下一步
• 告诉我需要补充检索的方向（如"再查一下关于违约金的规定"）
• 告诉我需要排除的法条编号（如"第3条不相关，去掉"）
"""


# ============================================================
# 期望的 JSON Schema（用于日志记录与排查）
# 这些仅作为文档/日志用途，不改变现有 prompt 行为。
# ============================================================

QUERY_GENERATION_EXPECTED_SCHEMA = {
    "queries": ["<检索语句字符串>", "..."],
    "reasoning": "<选择这些查询方向的简短理由>",
}

STATUTE_RELEVANCE_EXPECTED_SCHEMA = {
    "relevant": "true/false",
    "relevance_score": "0-100",
    "reason": "<相关/不相关理由>",
    "application": "<如相关，该法条如何适用于本案>",
}
