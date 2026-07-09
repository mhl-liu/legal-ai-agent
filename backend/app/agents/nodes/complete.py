"""
完成节点（修复版）

修复：json_mode 兼容 Groq 问题
"""
import json
import re
from typing import Dict, Optional
from datetime import datetime

from app.core.logging import get_logger
from app.core.tracing import trace_agent_node
from app.llm import get_llm
from app.agents.state import GraphState

logger = get_logger("complete_node")


def _safe_json_parse(text: str) -> Optional[Dict]:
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


@trace_agent_node("complete")
async def complete_node(state: GraphState) -> Dict:
    """完成节点"""
    session_id = state.get("session_id", "")
    user_id = state.get("user_id", "")
    structured_case = state.get("structured_case") or {}
    legal_document = state.get("legal_document") or {}
    retrieved_statutes = state.get("retrieved_statutes", [])
    retrieved_cases = state.get("retrieved_cases", [])
    messages = state.get("messages", [])
    token_usage = state.get("token_usage", {})

    # 类型安全
    if not isinstance(structured_case, dict):
        structured_case = {}
    if not isinstance(legal_document, dict):
        legal_document = {"content": str(legal_document), "type": "unknown"}

    logger.info(
        "会话完成",
        session_id=str(session_id),
        user_id=str(user_id),
        case_type=str(structured_case.get("case_type", "")),
        doc_type=str(legal_document.get("type", "")),
    )

    # Step 1: 生成会话摘要
    summary = await _generate_session_summary(state)

    # Step 2: Memory 归档
    await _archive_to_memory(state, summary)

    # Step 3: 生成最终消息
    final_msg = _format_final_message(state, summary)

    # Step 4: 计算 token 消耗
    total_cost = _calculate_cost(token_usage)

    return {
        "messages": messages + [{"role": "assistant", "content": final_msg, "timestamp": None}],
        "session_summary": summary,
        "current_phase": "completed",
        "next_action": "end",
        "total_cost": total_cost,
    }


async def _generate_session_summary(state: GraphState) -> Dict:
    """生成会话摘要"""
    llm = get_llm("scoring")

    structured_case = state.get("structured_case") or {}
    legal_document = state.get("legal_document") or {}
    retrieved_statutes = state.get("retrieved_statutes", [])
    retrieved_cases = state.get("retrieved_cases", [])

    if not isinstance(structured_case, dict):
        structured_case = {}
    if not isinstance(legal_document, dict):
        legal_document = {}

    prompt = f"""请为这次法律咨询生成一份简洁的会话摘要。

案情类型：{structured_case.get('case_type', '未分类')}
案情摘要：{str(structured_case.get('summary', ''))[:300]}
检索法条数：{len(retrieved_statutes)}
参考案例数：{len(retrieved_cases)}
生成文书类型：{legal_document.get('type', '无')}

请直接输出 JSON 格式（不要添加其他文字）：
{{"one_line_summary": "一句话总结（30字以内）", "case_type": "案件类型", "key_issues": ["核心问题1", "核心问题2"], "resolution": "解决方案摘要（50字以内）", "statutes_used": ["引用的主要法条"], "tags": ["标签1", "标签2"]}}
"""

    try:
        response = await llm.chat([
            {"role": "system", "content": "你是法律助手。请直接输出 JSON，不要添加任何其他文字。"},
            {"role": "user", "content": prompt},
        ], temperature=0.3, max_tokens=300)

        summary = _safe_json_parse(response.content)
        if summary:
            summary["timestamp"] = datetime.now().isoformat()
            summary["session_id"] = str(state.get("session_id", ""))
            return summary

    except Exception as e:
        logger.warning("会话摘要生成失败", error=str(e))

    # 降级：手动构建摘要
    return {
        "one_line_summary": f"{structured_case.get('case_type', '法律')}咨询",
        "case_type": str(structured_case.get("case_type", "")),
        "key_issues": [],
        "resolution": "",
        "timestamp": datetime.now().isoformat(),
        "session_id": str(state.get("session_id", "")),
    }


async def _archive_to_memory(state: GraphState, summary: Dict):
    """
    Memory 归档（完整版）

    触发：
    1. 短期 → 中期（摘要存储）
    2. 中期 → 长期（画像更新 + 模式学习）
    """
    try:
        from app.memory import get_memory_manager

        manager = await get_memory_manager()
        session_id = state.get("session_id", "")
        user_id = state.get("user_id", "")
        messages = state.get("messages", [])
        retrieved_statutes = state.get("retrieved_statutes", [])
        doc_score = state.get("document_score", 0)

        # 提取法条名称列表
        statute_names = []
        for s in retrieved_statutes:
            if isinstance(s, dict):
                statute_names.append(s.get("article_number", ""))
            elif isinstance(s, str):
                statute_names.append(s)

        # 提取用户对文书的修改意见
        doc_modifications = []
        doc_feedback = state.get("document_feedback", "")
        if doc_feedback and "用户修改意见" in doc_feedback:
            doc_modifications.append(doc_feedback)

        # 调用 Memory Manager 归档
        consultation_summary = await manager.archive_session(
            session_id=session_id,
            user_id=user_id,
            messages=messages,
            summary=summary,
            case_description=state.get("professional_description", ""),
            statutes=statute_names,
            document_score=int(doc_score) if doc_score else 0,
            user_feedback=None,  # 后续可以加用户反馈收集
            user_satisfaction=None,
            document_modifications=doc_modifications,
        )

        if consultation_summary:
            logger.info(
                "Memory 归档完成",
                session_id=str(session_id),
                summary_id=str(consultation_summary.id),
                case_type=str(consultation_summary.case_type.value),
            )

    except ImportError:
        logger.debug("Memory 模块未就绪，跳过归档")
    except Exception as e:
        logger.warning(f"Memory 归档失败（不影响主流程）: {e}")



def _format_final_message(state: GraphState, summary: Dict) -> str:
    """格式化最终消息"""
    legal_document = state.get("legal_document") or {}
    doc_score = state.get("document_score", 0)
    retrieved_statutes = state.get("retrieved_statutes", [])
    retrieved_cases = state.get("retrieved_cases", [])

    if not isinstance(legal_document, dict):
        legal_document = {}
    if not isinstance(doc_score, (int, float)):
        doc_score = 0.0

    msg = "✅ **本次法律咨询已完成**\n\n"

    msg += "## 📋 咨询摘要\n\n"
    msg += f"- **案件类型：** {summary.get('case_type', '未分类')}\n"
    key_issues = summary.get("key_issues", [])
    if key_issues:
        msg += f"- **核心问题：** {'；'.join(str(i) for i in key_issues)}\n"
    if summary.get("resolution"):
        msg += f"- **解决方案：** {summary['resolution']}\n"
    msg += "\n"

    msg += "## 📊 服务统计\n\n"
    msg += f"- 检索法条：{len(retrieved_statutes)} 条\n"
    msg += f"- 参考案例：{len(retrieved_cases)} 个\n"
    if legal_document.get("type"):
        doc_type_names = {
            "legal_opinion": "法律意见书",
            "complaint": "民事起诉状",
            "demand_letter": "律师函",
            "summary": "案情分析报告",
        }
        type_name = doc_type_names.get(str(legal_document["type"]), "法律文书")
        msg += f"- 生成文书：{type_name}（评分 {float(doc_score):.1f}/10）\n"
    msg += "\n"

    msg += "---\n"
    msg += "⚠️ **免责声明：** 以上内容由 AI 生成，仅供参考，不构成正式法律意见。"
    msg += "如涉及重大权益，建议咨询专业律师。\n\n"
    msg += "如有新的法律问题，随时可以开始新的咨询。感谢使用！"

    return msg


def _calculate_cost(token_usage: Dict) -> float:
    """计算 token 消耗成本"""
    if not isinstance(token_usage, dict):
        return 0.0
    total_tokens = sum(v for v in token_usage.values() if isinstance(v, (int, float)))
    estimated_cost = total_tokens * 0.00006 / 1000
    return round(estimated_cost, 4)












# """
# 完成节点
#
# 职责：
# 1. 生成会话总结
# 2. Memory 归档（短期 → 中期）
# 3. 输出最终消息
# 4. 标记会话结束
#
# 输入：所有 state 数据
# 输出：final message, phase=COMPLETED
# """
# import json
# from typing import Dict
# from datetime import datetime
#
# from app.core.logging import get_logger
# from app.core.tracing import trace_agent_node
# from app.llm import get_llm
# from app.agents.state import GraphState
#
# logger = get_logger("complete_node")
#
#
# @trace_agent_node("complete")
# async def complete_node(state: GraphState) -> Dict:
#     """完成节点"""
#     session_id = state.get("session_id", "")
#     user_id = state.get("user_id", "")
#     structured_case = state.get("structured_case", {})
#     legal_document = state.get("legal_document", {})
#     retrieved_statutes = state.get("retrieved_statutes", [])
#     retrieved_cases = state.get("retrieved_cases", [])
#     messages = state.get("messages", [])
#     token_usage = state.get("token_usage", {})
#
#     logger.info(
#         "会话完成",
#         session_id=session_id,
#         user_id=user_id,
#         case_type=structured_case.get("case_type", ""),
#         doc_type=legal_document.get("type", "") if isinstance(legal_document, dict) else "",
#     )
#
#     # Step 1: 生成会话摘要
#     summary = await _generate_session_summary(state)
#
#     # Step 2: Memory 归档
#     await _archive_to_memory(state, summary)
#
#     # Step 3: 生成最终消息
#     final_msg = _format_final_message(state, summary)
#
#     # Step 4: 计算 token 消耗
#     total_cost = _calculate_cost(token_usage)
#
#     return {
#         "messages": messages + [{"role": "assistant", "content": final_msg, "timestamp": None}],
#         "session_summary": summary,
#         "current_phase": "completed",
#         "next_action": "end",
#         "total_cost": total_cost,
#     }
#
#
# async def _generate_session_summary(state: GraphState) -> Dict:
#     """生成会话摘要"""
#     llm = get_llm("scoring")  # 用轻量模型
#
#     structured_case = state.get("structured_case", {})
#     legal_document = state.get("legal_document", {})
#     retrieved_statutes = state.get("retrieved_statutes", [])
#     retrieved_cases = state.get("retrieved_cases", [])
#
#     prompt = f"""请为这次法律咨询生成一份简洁的会话摘要。
#
# 案情类型：{structured_case.get('case_type', '未分类')}
# 案情摘要：{structured_case.get('summary', '')[:300]}
# 检索法条数：{len(retrieved_statutes)}
# 参考案例数：{len(retrieved_cases)}
# 生成文书类型：{legal_document.get('type', '') if isinstance(legal_document, dict) else '无'}
#
# 请以 JSON 格式输出：
# {{
#     "one_line_summary": "一句话总结（30字以内）",
#     "case_type": "案件类型",
#     "key_issues": ["核心问题1", "核心问题2"],
#     "resolution": "解决方案摘要（50字以内）",
#     "statutes_used": ["引用的主要法条"],
#     "tags": ["标签1", "标签2"]
# }}
# """
#
#     try:
#         response = await llm.chat([
#             {"role": "system", "content": "你是法律助手，严格 JSON 输出。"},
#             {"role": "user", "content": prompt},
#         ], temperature=0.3, max_tokens=300, json_mode=True)
#
#         summary = json.loads(response.content)
#         summary["timestamp"] = datetime.now().isoformat()
#         summary["session_id"] = state.get("session_id", "")
#         return summary
#
#     except Exception as e:
#         logger.warning("会话摘要生成失败", error=str(e))
#         return {
#             "one_line_summary": f"{structured_case.get('case_type', '法律')}咨询",
#             "case_type": structured_case.get("case_type", ""),
#             "key_issues": [],
#             "resolution": "",
#             "timestamp": datetime.now().isoformat(),
#             "session_id": state.get("session_id", ""),
#         }
#
#
# async def _archive_to_memory(state: GraphState, summary: Dict):
#     """Memory 归档"""
#     try:
#         from app.memory.manager import MemoryManager
#
#         manager = MemoryManager()
#         session_id = state.get("session_id", "")
#         user_id = state.get("user_id", "")
#         messages = state.get("messages", [])
#
#         # 短期 → 中期归档
#         await manager.archive_session(
#             session_id=session_id,
#             user_id=user_id,
#             messages=messages,
#             summary=summary,
#         )
#
#         logger.info("Memory 归档完成", session_id=session_id)
#
#     except ImportError:
#         logger.debug("Memory 模块未就绪，跳过归档")
#     except Exception as e:
#         logger.warning("Memory 归档失败（不影响主流程）", error=str(e))
#
#
# def _format_final_message(state: GraphState, summary: Dict) -> str:
#     """格式化最终消息"""
#     legal_document = state.get("legal_document", {})
#     doc_score = state.get("document_score", 0)
#     retrieved_statutes = state.get("retrieved_statutes", [])
#     retrieved_cases = state.get("retrieved_cases", [])
#
#     msg = "✅ **本次法律咨询已完成**\n\n"
#
#     # 咨询摘要
#     msg += "## 📋 咨询摘要\n\n"
#     msg += f"- **案件类型：** {summary.get('case_type', '未分类')}\n"
#     msg += f"- **核心问题：** {'；'.join(summary.get('key_issues', ['无']))}\n"
#     if summary.get("resolution"):
#         msg += f"- **解决方案：** {summary['resolution']}\n"
#     msg += "\n"
#
#     # 服务统计
#     msg += "## 📊 服务统计\n\n"
#     msg += f"- 检索法条：{len(retrieved_statutes)} 条\n"
#     msg += f"- 参考案例：{len(retrieved_cases)} 个\n"
#     if isinstance(legal_document, dict) and legal_document.get("type"):
#         doc_type_names = {
#             "legal_opinion": "法律意见书",
#             "complaint": "民事起诉状",
#             "demand_letter": "律师函",
#             "summary": "案情分析报告",
#         }
#         type_name = doc_type_names.get(legal_document["type"], "法律文书")
#         msg += f"- 生成文书：{type_name}（评分 {doc_score:.1f}/10）\n"
#     msg += "\n"
#
#     # 免责声明
#     msg += "---\n"
#     msg += "⚠️ **免责声明：** 以上内容由 AI 生成，仅供参考，不构成正式法律意见。"
#     msg += "如涉及重大权益，建议咨询专业律师。\n\n"
#     msg += "如有新的法律问题，随时可以开始新的咨询。感谢使用！"
#
#     return msg
#
#
# def _calculate_cost(token_usage: Dict) -> float:
#     """计算 token 消耗成本（Groq 免费版暂时为 0）"""
#     # Groq 免费版不收费，但记录 token 用量
#     total_tokens = sum(token_usage.values()) if token_usage else 0
#     # 按 Groq 付费版估算：$0.05/1M input, $0.08/1M output
#     estimated_cost = total_tokens * 0.00006 / 1000  # 粗略估算
#     return round(estimated_cost, 4)
