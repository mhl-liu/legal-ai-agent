"""
文书生成相关 Prompt
"""

# 文书类型判断
DOCUMENT_TYPE_PROMPT = """你是法律文书专家。请根据以下案情信息，判断应该生成什么类型的法律文书。

## 案情信息：
{case_summary}

## 案件类型：
{case_type}

## 用户诉求：
{user_request}

## 可选文书类型：
1. legal_opinion - 法律意见书（分析案情、给出法律建议）
2. complaint - 起诉状（向法院提起诉讼）
3. defense - 答辩状（被告回应原告诉讼）
4. demand_letter - 律师函/催告函（正式书面通知对方）
5. mediation - 调解申请书（申请调解）
6. summary - 案情分析报告（综合分析，不涉及诉讼）

## 请以 JSON 格式输出：
{{
    "document_type": "类型代码",
    "reason": "选择理由（30字以内）",
    "suggested_types": ["建议的其他可选类型"]
}}
"""

# 法律意见书生成
LEGAL_OPINION_PROMPT = """你是资深法律顾问。请根据以下信息，生成一份专业的法律意见书。

## 案情摘要：
{case_summary}

## 关键事实：
{key_facts}

## 当事人：
{parties}

## 相关法条：
{statutes}

## 参考案例：
{cases}

## 要求：
1. 结构完整：标题、案情概述、法律分析、结论与建议
2. 每个法律论点必须引用具体法条（格式：【《法律名》第X条】）
3. 如有参考案例，说明其参考价值
4. 给出明确的法律建议和风险提示
5. 语言专业但通俗易懂
6. 字数 800-1500 字

## 请以 JSON 格式输出：
{{
    "title": "法律意见书标题",
    "content": "完整的法律意见书正文（Markdown 格式）",
    "key_conclusions": ["核心结论1", "核心结论2"],
    "risk_warnings": ["风险提示1", "风险提示2"],
    "suggested_actions": ["建议行动1", "建议行动2"]
}}
"""

# 起诉状生成
COMPLAINT_PROMPT = """你是资深诉讼律师。请根据以下信息，生成一份民事起诉状。

## 案情摘要：
{case_summary}

## 关键事实：
{key_facts}

## 当事人：
{parties}

## 相关法条：
{statutes}

## 参考案例：
{cases}

## 起诉状格式要求：
1. 标题：民事起诉状
2. 当事人信息（原告、被告基本信息）
3. 诉讼请求（明确、具体、可执行）
4. 事实与理由（按时间线叙述事实，引用法条论证）
5. 证据清单
6. 此致 + 具管辖权的法院
7. 原告签名 + 日期

## 请以 JSON 格式输出：
{{
    "title": "民事起诉状",
    "content": "完整的起诉状正文（Markdown 格式）",
    "claims": ["诉讼请求1", "诉讼请求2"],
    "evidence_list": ["证据1", "证据2"],
    "jurisdiction": "建议管辖法院"
}}
"""

# 律师函生成
DEMAND_LETTER_PROMPT = """你是资深律师。请根据以下信息，生成一份律师函。

## 案情摘要：
{case_summary}

## 关键事实：
{key_facts}

## 当事人：
{parties}

## 相关法条：
{statutes}

## 律师函格式要求：
1. 标题：律师函
2. 致函对象
3. 事实陈述（简明扼要）
4. 法律依据（引用法条）
5. 明确要求（限期履行的具体事项）
6. 法律后果警告
7. 落款

## 请以 JSON 格式输出：
{{
    "title": "律师函",
    "content": "完整的律师函正文（Markdown 格式）",
    "demands": ["要求1", "要求2"],
    "deadline": "建议的履行期限"
}}
"""

# 案情分析报告
SUMMARY_REPORT_PROMPT = """你是法律分析专家。请根据以下信息，生成一份案情分析报告。

## 案情摘要：
{case_summary}

## 关键事实：
{key_facts}

## 当事人：
{parties}

## 相关法条：
{statutes}

## 参考案例：
{cases}

## 报告格式要求：
1. 案情概述
2. 法律关系分析
3. 各方权利义务
4. 争议焦点
5. 法律适用分析（引用法条）
6. 类案参考
7. 风险评估
8. 建议方案

## 请以 JSON 格式输出：
{{
    "title": "案情分析报告标题",
    "content": "完整的分析报告正文（Markdown 格式）",
    "dispute_focus": ["争议焦点1", "争议焦点2"],
    "risk_level": "high/medium/low",
    "recommended_approach": "建议的解决路径"
}}
"""

# 文书评分
DOCUMENT_SCORING_PROMPT = """你是法律文书质量审核专家。请从以下维度评估这份法律文书的质量。

## 文书内容：
{document_content}

## 案情背景：
{case_summary}

## 引用的法条：
{statutes}

## 评估维度：

### 1. 法律准确性 (legal_accuracy)
- 法条引用是否正确
- 法律概念使用是否准确
- 法律推理是否合理

### 2. 结构完整性 (structure)
- 文书格式是否规范
- 逻辑结构是否清晰
- 是否有遗漏的必要部分

### 3. 实用性 (practicality)
- 建议是否具体可操作
- 是否考虑了执行层面
- 是否有时效提醒

### 4. 语言质量 (language)
- 表达是否专业
- 是否通俗易懂
- 有无语病或歧义

### 5. 风险覆盖 (risk_coverage)
- 是否提示了主要风险
- 是否考虑了对方可能的抗辩
- 是否有免责声明

## 请以 JSON 格式输出：
{{
    "legal_accuracy": {{"score": 0-10, "feedback": "具体反馈"}},
    "structure": {{"score": 0-10, "feedback": "具体反馈"}},
    "practicality": {{"score": 0-10, "feedback": "具体反馈"}},
    "language": {{"score": 0-10, "feedback": "具体反馈"}},
    "risk_coverage": {{"score": 0-10, "feedback": "具体反馈"}},
    "overall_score": 0-10,
    "pass": true/false,
    "improvement_suggestions": ["改进建议1", "改进建议2"]
}}

评分标准：
- 9-10: 优秀，可直接使用
- 7-8: 良好，小修后可用
- 5-6: 一般，需要较多修改
- 0-4: 不合格，需要重写
- overall_score >= 7 为 pass
"""
