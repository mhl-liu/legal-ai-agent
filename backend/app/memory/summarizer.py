"""
对话摘要生成器（适配修复版）

修复：
1. 导入路径适配当前项目结构
2. json_mode 兼容 Groq
3. _safe_json_parse 统一解析
"""
import json
import re
from typing import List, Optional
from datetime import datetime

from app.memory.models import (
    MemoryMessage, ConsultationSummary, ConsultationType,
    ImportanceLevel, MessageRole,
)
from app.llm import get_llm
from app.core.logging import get_logger

logger = get_logger("memory.summarizer")

# ============================================================
# Prompt 模板
# ============================================================

SUMMARIZE_PROMPT = """你是一个法律咨询记录分析专家。请根据以下对话记录，生成结构化的咨询摘要。

## 对话记录
{conversation}

## 附加信息
- 案情描述: {case_description}
- 检索到的法条: {statutes}
- 最终文书评分: {document_score}

## 输出要求
请直接输出 JSON（不要添加 ```json 标记或其他文字）：

{{
    "summary": "用一段话概括本次咨询的核心内容（100-200字）",
    "case_type": "案件类型，从以下选择: labor/contract/tort/marriage/property/inheritance/intellectual_property/criminal/other",
    "legal_issues": ["涉及的法律问题1", "法律问题2"],
    "key_facts": ["关键事实1", "关键事实2"],
    "applicable_laws": ["适用法条1", "适用法条2"],
    "outcome": "咨询结果/给出的建议摘要",
    "importance": "重要度: high/medium/low",
    "tags": ["标签1", "标签2"]
}}

注意：
- summary 要简洁但信息完整
- legal_issues 提取核心法律争议点
- key_facts 只保留对法律判断有影响的事实
- tags 用于后续检索，包含关键词
- importance 判断标准：涉及重大权益(high)、一般咨询(medium)、简单问题(low)
"""


def _safe_json_parse(text: str) -> Optional[dict]:
    """安全解析 JSON"""
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    json_match = re.search(r'```(?:json)?\s*(\{[\s\S]*?\})\s*```', text)
    if json_match:
        try:
            return json.loads(json_match.group(1))
        except json.JSONDecodeError:
            pass
    start = text.find('{')
    end = text.rfind('}')
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            pass
    return None


class SessionSummarizer:
    """
    会话摘要生成器

    将完整对话压缩为结构化摘要，用于中期记忆存储。
    """

    async def generate_summary(
        self,
        session_id: str,
        user_id: str,
        messages: List[MemoryMessage],
        case_description: str = "",
        statutes: List[str] = None,
        document_score: int = 0,
        user_feedback: str = None,
        document_modifications: List[str] = None,
    ) -> ConsultationSummary:
        """
        生成咨询摘要

        Args:
            session_id: 会话 ID
            user_id: 用户 ID
            messages: 对话消息列表
            case_description: 专业案情描述
            statutes: 检索到的法条
            document_score: 文书评分
            user_feedback: 用户反馈
            document_modifications: 用户对文书的修改意见

        Returns:
            结构化的咨询摘要
        """
        # 构建对话文本
        conversation = self._format_conversation(messages)

        # 构建 Prompt
        prompt = SUMMARIZE_PROMPT.format(
            conversation=conversation[:3000],  # 限制长度
            case_description=case_description or "未提供",
            statutes=", ".join(statutes[:10]) if statutes else "未检索",
            document_score=document_score or "未生成",
        )

        # 调用 LLM
        try:
            llm = get_llm("scoring")  # 用轻量模型
            response = await llm.chat(
                messages=[
                    {"role": "system", "content": "你是法律咨询记录分析专家。请直接输出 JSON，不要添加任何其他文字。"},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                max_tokens=500,
            )

            # 解析 JSON
            result = _safe_json_parse(response.content)
            if not result:
                logger.warning("摘要 JSON 解析失败，使用降级方案")
                result = self._fallback_summary(messages, case_description)

        except Exception as e:
            logger.error(f"摘要生成失败: {e}")
            result = self._fallback_summary(messages, case_description)

        # 构建 ConsultationSummary
        summary = ConsultationSummary(
            user_id=user_id,
            session_id=session_id,
            summary=result.get("summary", "咨询记录"),
            case_type=self._parse_case_type(result.get("case_type", "other")),
            legal_issues=result.get("legal_issues", []),
            key_facts=result.get("key_facts", []),
            applicable_laws=result.get("applicable_laws", statutes or []),
            outcome=result.get("outcome", ""),
            importance=self._parse_importance(result.get("importance", "medium")),
            tags=result.get("tags", []),
            user_feedback=user_feedback,
            document_modifications=document_modifications or [],
            consultation_duration_seconds=self._calc_duration(messages),
        )

        logger.info(
            f"摘要已生成: session={session_id}, "
            f"type={summary.case_type.value}, "
            f"importance={summary.importance.value}"
        )

        return summary

    # ============================================================
    # 辅助方法
    # ============================================================

    def _format_conversation(self, messages: List[MemoryMessage]) -> str:
        """格式化对话为文本"""
        lines = []
        for msg in messages:
            role_label = {
                MessageRole.USER: "用户",
                MessageRole.ASSISTANT: "助手",
                MessageRole.SYSTEM: "系统",
            }.get(msg.role, "未知")

            content = msg.content[:500] if len(msg.content) > 500 else msg.content
            lines.append(f"[{role_label}] {content}")

        return "\n".join(lines)

    def _fallback_summary(self, messages: List[MemoryMessage], case_description: str) -> dict:
        """降级摘要生成（不依赖 LLM）"""
        user_messages = [m for m in messages if m.role == MessageRole.USER]
        all_text = " ".join(m.content for m in user_messages)

        return {
            "summary": case_description or all_text[:200],
            "case_type": "other",
            "legal_issues": [],
            "key_facts": [],
            "applicable_laws": [],
            "outcome": "",
            "importance": "medium",
            "tags": [],
        }

    def _parse_case_type(self, value: str) -> ConsultationType:
        """解析案件类型"""
        try:
            return ConsultationType(value)
        except ValueError:
            return ConsultationType.OTHER

    def _parse_importance(self, value: str) -> ImportanceLevel:
        """解析重要度"""
        try:
            return ImportanceLevel(value)
        except ValueError:
            return ImportanceLevel.MEDIUM

    def _calc_duration(self, messages: List[MemoryMessage]) -> int:
        """计算对话时长（秒）"""
        if len(messages) < 2:
            return 0
        first = messages[0].timestamp
        last = messages[-1].timestamp
        return int((last - first).total_seconds())


# 全局单例
summarizer = SessionSummarizer()




















# """
# 对话摘要生成器
#
# 会话结束后，使用 LLM 将完整对话压缩为结构化摘要。
# 摘要用于中期记忆存储，下次咨询时通过语义检索召回。
#
# 生成内容：
# 1. 自然语言摘要（一段话概括）
# 2. 案件类型分类
# 3. 涉及的法律问题
# 4. 关键事实提取
# 5. 适用法条
# 6. 咨询结果/建议
# 7. 重要度评分
# 8. 标签
# """
# import json
# from typing import List, Optional
#
# from app.memory.models import (
#     MemoryMessage, ConsultationSummary, ConsultationType,
#     ImportanceLevel, MessageRole,
# )
# from app.llm.factory1 import get_llm
# from app.llm.base1 import Message as LLMMessage
# from app.core.logger import get_logger
#
# logger = get_logger("memory.summarizer")
#
# # ============================================================
# # Prompt 模板
# # ============================================================
#
# SUMMARIZE_PROMPT = """你是一个法律咨询记录分析专家。请根据以下对话记录，生成结构化的咨询摘要。
#
# ## 对话记录
# {conversation}
#
# ## 附加信息
# - 案情描述: {case_description}
# - 检索到的法条: {statutes}
# - 最终文书评分: {document_score}
#
# ## 输出要求
# 请以 JSON 格式输出以下字段：
#
# ```json
# {{
#     "summary": "用一段话概括本次咨询的核心内容（100-200字）",
#     "case_type": "案件类型，从以下选择: labor/contract/tort/marriage/property/inheritance/intellectual_property/criminal/other",
#     "legal_issues": ["涉及的法律问题1", "法律问题2", ...],
#     "key_facts": ["关键事实1", "关键事实2", ...],
#     "applicable_laws": ["适用法条1", "适用法条2", ...],
#     "outcome": "咨询结果/给出的建议摘要",
#     "importance": "重要度: high/medium/low",
#     "tags": ["标签1", "标签2", ...]
# }}注意：
#
#     summary 要简洁但信息完整
#     legal_issues 提取核心法律争议点
#     key_facts 只保留对法律判断有影响的事实
#     tags 用于后续检索，包含关键词
#     importance 判断标准：涉及重大权益(high)、一般咨询(medium)、简单问题(low)
#
# 请直接输出 JSON，不要添加其他内容。"""
#
# class SessionSummarizer: """ 会话摘要生成器
#
# 将完整对话压缩为结构化摘要，用于中期记忆存储。
# """
#
# async def generate_summary(
#     self,
#     session_id: str,
#     user_id: str,
#     messages: List[MemoryMessage],
#     case_description: str = "",
#     statutes: List[str] = None,
#     document_score: int = 0,
#     user_feedback: str = None,
#     document_modifications: List[str] = None,
# ) -> ConsultationSummary:
#     """
#     生成咨询摘要
#
#     Args:
#         session_id: 会话 ID
#         user_id: 用户 ID
#         messages: 对话消息列表
#         case_description: 专业案情描述
#         statutes: 检索到的法条
#         document_score: 文书评分
#         user_feedback: 用户反馈
#         document_modifications: 用户对文书的修改意见
#
#     Returns:
#         结构化的咨询摘要
#     """
#     # 构建对话文本
#     conversation = self._format_conversation(messages)
#
#     # 构建 Prompt
#     prompt = SUMMARIZE_PROMPT.format(
#         conversation=conversation,
#         case_description=case_description or "未提供",
#         statutes=", ".join(statutes[:10]) if statutes else "未检索",
#         document_score=document_score or "未生成",
#     )
#
#     # 调用 LLM
#     try:
#         llm = get_llm()
#         response = await llm.chat(
#             messages=[LLMMessage(role="user", content=prompt)],
#             temperature=0.3,
#         )
#
#         # 解析 JSON
#         result = self._parse_response(response.content)
#
#     except Exception as e:
#         logger.error(f"摘要生成失败: {e}")
#         # 降级：使用简单规则生成
#         result = self._fallback_summary(messages, case_description)
#
#     # 构建 ConsultationSummary
#     summary = ConsultationSummary(
#         user_id=user_id,
#         session_id=session_id,
#         summary=result.get("summary", "咨询记录"),
#         case_type=self._parse_case_type(result.get("case_type", "other")),
#         legal_issues=result.get("legal_issues", []),
#         key_facts=result.get("key_facts", []),
#         applicable_laws=result.get("applicable_laws", statutes or []),
#         outcome=result.get("outcome", ""),
#         importance=self._parse_importance(result.get("importance", "medium")),
#         tags=result.get("tags", []),
#         user_feedback=user_feedback,
#         document_modifications=document_modifications or [],
#         consultation_duration_seconds=self._calc_duration(messages),
#     )
#
#     logger.info(
#         f"摘要已生成: session={session_id}, "
#         f"type={summary.case_type.value}, "
#         f"importance={summary.importance.value}"
#     )
#
#     return summary
#
# # ============================================================
# # 辅助方法
# # ============================================================
#
# def _format_conversation(self, messages: List[MemoryMessage]) -> str:
#     """格式化对话为文本"""
#     lines = []
#     for msg in messages:
#         role_label = {
#             MessageRole.USER: "用户",
#             MessageRole.ASSISTANT: "助手",
#             MessageRole.SYSTEM: "系统",
#         }.get(msg.role, "未知")
#
#         # 截断过长的消息
#         content = msg.content[:500] if len(msg.content) > 500 else msg.content
#         lines.append(f"[{role_label}] {content}")
#
#     return "".join(lines)
#
# def _parse_response(self, response: str) -> dict:
#     """解析 LLM 响应的 JSON"""
#     # 尝试提取 JSON
#     response = response.strip()
#
#     # 去掉 markdown 代码块
#     if response.startswith("```"):
#         lines = response.split("")
#         response = " ".join(lines[1:-1])
#
#     try:
#         return json.loads(response)
#     except json.JSONDecodeError:
#         # 尝试找到 JSON 部分
#         start = response.find("{")
#         end = response.rfind("}") + 1
#         if start >= 0 and end > start:
#             try:
#                 return json.loads(response[start:end])
#             except json.JSONDecodeError:
#                 pass
#
#     logger.warning("LLM 响应 JSON 解析失败，使用降级方案")
#     return {}
#
# def _fallback_summary(self, messages: List[MemoryMessage], case_description: str) -> dict:
#     """降级摘要生成（不依赖 LLM）"""
#     user_messages = [m for m in messages if m.role == MessageRole.USER]
#     all_text = " ".join(m.content for m in user_messages)
#
#     return {
#         "summary": case_description or all_text[:200],
#         "case_type": "other",
#         "legal_issues": [],
#         "key_facts": [],
#         "applicable_laws": [],
#         "outcome": "",
#         "importance": "medium",
#         "tags": [],
#     }
#
# def _parse_case_type(self, value: str) -> ConsultationType:
#     """解析案件类型"""
#     try:
#         return ConsultationType(value)
#     except ValueError:
#         return ConsultationType.OTHER
#
# def _parse_importance(self, value: str) -> ImportanceLevel:
#     """解析重要度"""
#     try:
#         return ImportanceLevel(value)
#     except ValueError:
#         return ImportanceLevel.MEDIUM
#
# def _calc_duration(self, messages: List[MemoryMessage]) -> int:
#     """计算对话时长（秒）"""
#     if len(messages) < 2:
#         return 0
#     first = messages[0].timestamp
#     last = messages[-1].timestamp
#     return int((last - first).total_seconds())
#
#
# summarizer = SessionSummarizer()