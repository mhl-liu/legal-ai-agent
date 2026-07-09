"""文书生成 Agent 节点 (Phase 4 完整实现)"""
from app.agents.state import AgentState, AgentPhase


# async def document_generation_node(state: AgentState) -> dict:
#     """聚合上游 → Jinja2模板 + LLM 生成文书"""
#     return {
#         "current_phase": AgentPhase.DOCUMENT_GEN,
#         "generated_document": "[Phase 4 实现]",
#         "document_retry_count": state.get("document_retry_count", 0),
#     }
#
#
# async def document_scoring_node(state: AgentState) -> dict:
#     """评分: 格式20% + 法条引用25% + 论证逻辑25% + 语言15% + 完整性15%"""
#     return {
#         "document_score": 0.0,
#         "document_retry_count": state.get("document_retry_count", 0) + 1,
#     }

"""
文书生成 Agent 节点

职责：
1. 综合案情 + 法条 + 案例，生成法律意见书
2. 支持多种文书类型（法律意见书、起诉状、答辩状等）
3. 结构化输出，方便前端渲染和导出
4. 集成 Trace 追踪

输入：structured_case, retrieved_statutes, retrieved_cases
输出：legal_document, legal_opinion
"""
import json
from typing import Dict, List, Optional

from app.llm.factory1 import get_llm
from app.llm.base1 import Message
from app.core.logger import get_logger, log_performance
from app.core.tracing2 import track_node, track_llm_call, track_retrieval, token_counter

logger = get_logger("agents.document_gen")


# ===== 文书模板 =====

LEGAL_OPINION_TEMPLATE = """你是一位资深律师。请基于以下信息，生成一份完整的法律意见书。

## 案情描述
{case_description}

## 相关法条
{statutes_text}

## 类似案例参考
{cases_text}

## 输出要求

请按以下结构生成法律意见书，每个部分都要详细论述：

【法律意见书】

一、案情概述
（简要概述案情事实，明确当事人、法律关系、争议焦点）

二、法律关系分析
（分析涉及的法律关系类型，如合同关系、侵权关系等）

三、适用法律条文
（逐条引用相关法条，说明适用理由）

四、法律分析与论证
（结合法条和案例进行详细论证，引用具体条文编号）

五、类案参考
（引用相似案例的裁判要旨，说明对本案的参考价值）

六、风险评估
（分析胜诉/败诉风险及原因，给出概率评估）

七、建议方案
（给出具体可操作的建议，包括诉讼策略和替代方案）

八、注意事项
（时效提醒、证据保全建议、程序性事项提醒）

---
请确保：
1. 引用法条时标注具体条款号
2. 分析要有逻辑层次
3. 建议要具体可操作
4. 风险评估要客观"""


COMPLAINT_TEMPLATE = """你是一位资深律师。请基于以下信息，起草一份民事起诉状。

## 案情描述
{case_description}

## 相关法条
{statutes_text}

## 输出格式

民事起诉状

原告：[根据案情填写]
被告：[根据案情填写]

诉讼请求：
1. [具体请求]
2. [具体请求]
3. 本案诉讼费用由被告承担。

事实与理由：
[详细论述]

证据清单：
1. [证据名称] - 证明目的
2. [证据名称] - 证明目的

此致
[管辖法院]

具状人：[原告姓名]
日期：年 月 日"""


DOCUMENT_TEMPLATES = {
    "legal_opinion": LEGAL_OPINION_TEMPLATE,
    "complaint": COMPLAINT_TEMPLATE,
}


@log_performance("document_generation")
async def document_generation_node(state: dict) -> dict:
    """
    文书生成节点

    流程：
    1. 整理输入材料（案情 + 法条 + 案例）
    2. 选择文书模板
    3. 调用 LLM 生成文书
    4. 结构化解析输出
    5. 记录 Trace
    """


    case_desc = state.get("professional_description", "")
    structured = state.get("structured_case", {})
    statutes = state.get("retrieved_statutes", [])
    cases = state.get("retrieved_cases", [])

    # 确定文书类型（默认法律意见书）
    doc_type = state.get("document_type", "legal_opinion")

    logger.info(f"开始生成文书: type={doc_type}, statutes={len(statutes)}, cases={len(cases)}")

    # Step 1: 格式化法条
    statutes_text = _format_statutes(statutes)

    # Step 2: 格式化案例
    cases_text = _format_cases(cases)

    # Step 3: 选择模板并填充
    template = DOCUMENT_TEMPLATES.get(doc_type, LEGAL_OPINION_TEMPLATE)
    prompt = template.format(
        case_description=case_desc,
        statutes_text=statutes_text,
        cases_text=cases_text,
    )

    # Step 4: 调用 LLM 生成
    llm = get_llm()
    with track_node("document_generation_node"):
        response = await llm.chat(
            messages=[
                Message(role="system", content="你是一位资深律师，请生成专业严谨的法律文书。用词准确，逻辑清晰，格式规范。"),
                Message(role="user", content=prompt),
            ],
            temperature=0.5,
        )

        token_usage = state.get("token_usage", {}) or {}
        if hasattr(response, 'token_usage') and response.token_usage:
            token_usage["document_generation_node"] = (
                    token_usage.get("document_generation_node", 0) + response.token_usage.total_tokens
            )



        document_content = response.content
        """生成文书摘要"""
        with track_llm_call("merge_case_modifications", model="gpt-oss-120b"):

            summary_prompt = f"""请用 3-5 句话概括以下法律意见书的核心结论：

                                       {document_content[:2000]}

                                       要求：
                                       1. 明确法律关系定性
                                       2. 核心法律依据
                                       3. 风险评估结论
                                       4. 建议方向"""

            summary = await llm.chat(
                messages=[Message(role="user", content=summary_prompt)],
                temperature=0.3,
            )
            # Token 统计
            token_usage = state.get("token_usage", {}) or {}
            if hasattr(response, 'token_usage') and response.token_usage:
                token_usage["generate_summary"] = (
                        token_usage.get("generate_summary", 0) + response.token_usage.total_tokens
                )

    # Step 5: 生成文书摘要（用于快速预览）


    logger.info(f"文书生成完成: {len(document_content)} 字")

    return {
        "legal_document": document_content,
        "legal_opinion": document_content,
        "document_summary": summary,
        "document_type": doc_type,
        "current_phase": "document_generation",
        "token_usage": token_usage,
        "messages": [{
            "role": "assistant",
            "content": document_content,
        }],
    }


async def _generate_summary(llm, document: str, state:AgentState) -> str:
    """生成文书摘要"""
    with track_llm_call("merge_case_modifications", model="gpt-oss-120b"):

        summary_prompt = f"""请用 3-5 句话概括以下法律意见书的核心结论：

                                {document[:2000]}
                                
                                要求：
                                1. 明确法律关系定性
                                2. 核心法律依据
                                3. 风险评估结论
                                4. 建议方向"""

        response = await llm.chat(
            messages=[Message(role="user", content=summary_prompt)],
            temperature=0.3,
        )
        # Token 统计
        token_usage = state.get("token_usage", {}) or {}
        if hasattr(response, 'token_usage') and response.token_usage:
            token_usage["generate_summary"] = (
                    token_usage.get("generate_summary", 0) + response.token_usage.total_tokens
            )


        return response.content


def _format_statutes(statutes: List[Dict]) -> str:
    """格式化法条列表"""
    if not statutes:
        return "暂无匹配法条"

    lines = []
    for i, s in enumerate(statutes[:8], 1):
        meta = s.get("metadata", {})
        article_num = meta.get("article_number", "")
        full_path = meta.get("full_path", "")
        content = s.get("content", "")[:300]

        lines.append(f"{i}. 【{full_path}】{article_num}")
        lines.append(f"   {content}")
        lines.append("")

    return "".join(lines)


def _format_cases(cases: List[Dict]) -> str:
    """格式化案例列表"""
    if not cases:
        return "暂无匹配案例"

    lines = []
    for i, c in enumerate(cases[:3], 1):
        if isinstance(c, dict):
            case_num = c.get("case_number", c.get("title", "未知案例"))
            ruling = c.get("key_ruling_points", c.get("applicable_to_current", ""))
            relevance = c.get("relevance_reason", c.get("reference_value", ""))

            lines.append(f"案例 {i}: {case_num}")
            if ruling:
                if isinstance(ruling, list):
                    lines.append(f"  裁判要旨: {'；'.join(ruling[:3])}")
                else:
                    lines.append(f"  裁判要旨: {str(ruling)[:200]}")
            if relevance:
                lines.append(f"  参考价值: {str(relevance)[:200]}")
            lines.append("")

    return "".join(lines)

