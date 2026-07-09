"""
案例检索相关 Prompt
"""

# 案例检索 query 生成
CASE_QUERY_PROMPT = """你是法律案例检索专家。请根据以下案情信息，生成用于检索相似案例的查询语句。

## 案情信息：
{case_summary}

## 案件类型：
{case_type}

## 已检索到的相关法条：
{statutes}

## 要求：
生成 2-3 个不同角度的检索 query，用于在案例库中找到相似判例：
1. 从案情事实角度（描述类似的事实情况）
2. 从法律关系角度（涉及的法律关系类型）
3. 从争议焦点角度（核心争议是什么）

## 请以 JSON 格式输出：
{{
    "queries": [
        "query1: 从案情事实角度",
        "query2: 从法律关系角度",
        "query3: 从争议焦点角度"
    ]
}}
"""

# 案例相关性评估
CASE_RELEVANCE_PROMPT = """你是法律案例分析专家。请评估以下检索到的案例与当前案情的相关性。

## 当前案情：
{case_summary}

## 检索到的案例：
{case_info}

## 请以 JSON 格式输出：
{{
    "relevance_score": 0.0-1.0,
    "relevance_reason": "相关性理由（50字以内）",
    "reference_value": "参考价值说明（100字以内）",
    "key_similarities": ["相似点1", "相似点2"],
    "key_differences": ["不同点1"]
}}
"""

# 案例摘要生成（展示给用户）
CASE_SUMMARY_PROMPT = """请将以下案例信息整理为简洁的参考摘要，供用户参考。

## 案例信息：
标题：{title}
案号：{case_number}
关键词：{keywords}
裁判要点：{ruling_points}
基本案情：{basic_facts}
裁判理由：{ruling_reason}

## 与当前案情的关联：
{relevance_reason}

## 要求：
1. 突出与当前案情相关的部分
2. 说明该案例的参考价值
3. 控制在 200 字以内

## 请以 JSON 格式输出：
{{
    "summary": "案例摘要",
    "reference_points": ["参考要点1", "参考要点2"],
    "applicable_ruling": "可参考的裁判观点"
}}
"""
