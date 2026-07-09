
"""
A2A Task Executor - 任务执行器

将 A2A 协议的 Task 请求转换为内部 Graph 调用。

职责：
1. 解析 Task 中的用户消息
2. 根据 skill_id 路由到对应的处理逻辑
3. 调用内部 Agent Graph 或单独的 Tool
4. 将结果封装为 A2A 格式返回

支持的 skill_id：
- case_intake: 案情采集
- statute_retrieval: 法条检索
- case_search: 案例检索
- document_generation: 文书生成
- full_pipeline: 全链路（完整 Graph）
"""
import json
from typing import Dict, Any, List

from app.a2a.models import Task, Message, MessageRole
from app.core.logger import get_logger

logger = get_logger("a2a.executor")


class TaskExecutor:
    """
    A2A 任务执行器

    将外部 A2A 请求映射到内部 Agent 能力
    """

    async def execute(self, task: Task, skill_id: str) -> Dict[str, Any]:
        """
        执行任务

        Args:
            task: A2A Task 对象
            skill_id: 技能 ID

        Returns:
            {
                "message": "Agent 回复文本",
                "artifacts": [{"name": "...", "content": "...", "mime_type": "..."}],
                "needs_input": False,
                "input_prompt": "",
                "data": {...}  # 结构化数据
            }
        """
        # 提取用户输入
        user_input = self._extract_user_input(task)

        logger.info(f"执行任务: skill={skill_id}, input={user_input[:100]}...")

        # 路由到对应处理器
        handlers = {
            "case_intake": self._handle_case_intake,
            "statute_retrieval": self._handle_statute_retrieval,
            "case_search": self._handle_case_search,
            "document_generation": self._handle_document_generation,
            "full_pipeline": self._handle_full_pipeline,
        }

        handler = handlers.get(skill_id)
        if not handler:
            return {
                "message": f"未知的技能: {skill_id}",
                "artifacts": [],
                "needs_input": False,
            }

        return await handler(task, user_input)

    # ============================================================
    # 技能处理器
    # ============================================================

    async def _handle_case_intake(self, task: Task, user_input: str) -> Dict[str, Any]:
        """
        案情采集

        调用 intake + scoring 节点，返回结构化案情
        """
        from app.llm.factory1 import get_llm
        from app.llm.base1 import Message as LLMMessage

        llm = get_llm()

        # 构建 Prompt
        prompt = f"""你是一位专业的法律顾问助手。请分析以下案情描述，提取关键信息并结构化。

用户描述：
{user_input}

请输出 JSON：
```json
{{
    "structured_case": {{
        "parties": {{"plaintiff": "", "defendant": ""}},
        "legal_relationship": "",
        "facts": "",
        "claims": [],
        "evidence": [],
        "dispute_focus": ""
    }},
    "professional_description": "专业化的案情描述",
    "completeness_score": 0-100,
    "missing_info": ["缺失的信息"],
    "follow_up_questions": ["追问问题"]
}}
```"""

        response = await llm.chat(
            messages=[LLMMessage(role="user", content=prompt)],
            temperature=0.3,
        )

        # 解析结果
        import re
        match = re.search(r'\{.*\}', response.content, re.DOTALL)
        if match:
            try:
                result = json.loads(match.group())
                score = result.get("completeness_score", 0)

                # 判断是否需要追问
                if score < 80 and result.get("follow_up_questions"):
                    return {
                        "message": f"案情完整度评分: {score}/100"
                                   f"为了更准确地分析，请补充以下信息："
                                   + "".join(f"- {q}" for q in result["follow_up_questions"]),
                        "artifacts": [{
                            "name": "structured_case.json",
                            "content": json.dumps(result["structured_case"], ensure_ascii=False, indent=2),
                            "mime_type": "application/json",
                        }],
                        "needs_input": True,
                        "input_prompt": "请补充上述信息",
                        "data": result,
                    }
                else:
                    return {
                        "message": f"案情分析完成（完整度: {score}/100）"
                                   f"{result.get('professional_description', '')}",
                        "artifacts": [{
                            "name": "structured_case.json",
                            "content": json.dumps(result["structured_case"], ensure_ascii=False, indent=2),
                            "mime_type": "application/json",
                        }],
                        "needs_input": False,
                        "data": result,
                    }
            except json.JSONDecodeError:
                pass

        return {
            "message": response.content,
            "artifacts": [],
            "needs_input": False,
        }

    async def _handle_statute_retrieval(self, task: Task, user_input: str) -> Dict[str, Any]:
        """
        法条检索

        调用混合检索（向量 + BM25 + Rerank）
        """
        from app.rag.retriever2 import get_retriever

        retriever = get_retriever()

        # 检索
        results = retriever.retrieve(query=user_input, top_k=10)

        if not results:
            return {
                "message": "未找到相关法条，请尝试更详细地描述案情。",
                "artifacts": [],
                "needs_input": True,
                "input_prompt": "请提供更详细的案情描述",
            }

        # 格式化结果
        statutes_text = []
        statutes_data = []

        for i, doc in enumerate(results):
            statute_info = {
                "index": i,
                "article_number": doc.metadata.get("article_number", ""),
                "source": doc.metadata.get("source", ""),
                "content": doc.content,
                "score": round(doc.score, 4) if hasattr(doc, "score") else 0,
            }
            statutes_data.append(statute_info)
            statutes_text.append(
                f"[{i+1}] {statute_info['source']} {statute_info['article_number']}"
                f"    {doc.content[:150]}..."
            )

        message = f"检索到 {len(results)} 条相关法条：" + "".join(statutes_text)

        return {
            "message": message,
            "artifacts": [{
                "name": "retrieved_statutes.json",
                "content": json.dumps(statutes_data, ensure_ascii=False, indent=2),
                "mime_type": "application/json",
            }],
            "needs_input": False,
            "data": {"statutes": statutes_data, "count": len(results)},
        }

    async def _handle_case_search(self, task: Task, user_input: str) -> Dict[str, Any]:
        """
        案例检索

        检索相关指导性案例
        """
        from app.rag.case_vector_store import CaseVectorStore

        case_store = CaseVectorStore()

        # 检索
        results = case_store.search(query=user_input, top_k=5)

        if not results:
            return {
                "message": "未找到高度相关的案例。",
                "artifacts": [],
                "needs_input": False,
            }

        # 格式化
        cases_text = []
        cases_data = []

        for i, case in enumerate(results):
            case_info = {
                "index": i,
                "title": case.get("title", ""),
                "case_number": case.get("case_number", ""),
                "court": case.get("court", ""),
                "summary": case.get("content", "")[:300],
                "relevance_score": case.get("score", 0),
            }
            cases_data.append(case_info)
            cases_text.append(
                f"[{i+1}] {case_info['title']}"
                f"    案号: {case_info['case_number']}"
                f"    摘要: {case_info['summary'][:100]}..."
            )

        message = f"检索到 {len(results)} 个相关案例：" + "".join(cases_text)

        return {
            "message": message,
            "artifacts": [{
                "name": "retrieved_cases.json",
                "content": json.dumps(cases_data, ensure_ascii=False, indent=2),
                "mime_type": "application/json",
            }],
            "needs_input": False,
            "data": {"cases": cases_data, "count": len(results)},
        }

    async def _handle_document_generation(self, task: Task, user_input: str) -> Dict[str, Any]:
        """
        文书生成

        基于案情 + 法条 + 案例生成法律文书
        """
        from app.llm.factory1 import get_llm
        from app.llm.base1 import Message as LLMMessage

        llm = get_llm()

        # 从 task metadata 中获取上下文（如果有）
        metadata = task.metadata or {}
        statutes = metadata.get("statutes", "")
        cases = metadata.get("cases", "")

        prompt = f"""你是一位资深法律顾问。请基于以下信息生成一份法律意见书。

## 案情描述
{user_input}

## 相关法条
{statutes if statutes else '（未提供，请基于案情自行分析适用法条）'}

## 参考案例
{cases if cases else '（未提供）'}

## 输出要求
请生成一份完整的法律意见书，包含：
1. 案情概述
2. 法律关系分析
3. 适用法条及分析
4. 法律意见与建议
5. 风险提示（诉讼时效、举证责任、败诉风险）
6. 结论

格式要求：使用 Markdown 格式，层次清晰。"""

        response = await llm.chat(
            messages=[LLMMessage(role="user", content=prompt)],
            temperature=0.4,
        )

        document = response.content

        return {
            "message": "法律意见书已生成。",
            "artifacts": [{
                "name": "legal_opinion.md",
                "content": document,
                "mime_type": "text/markdown",
            }],
            "needs_input": False,
            "data": {"document_type": "legal_opinion", "word_count": len(document)},
        }

    async def _handle_full_pipeline(self, task: Task, user_input: str) -> Dict[str, Any]:
        """
        全链路法律咨询

        调用完整的 LangGraph 流程：
        intake → scoring → statute_retrieval → case_search → document_generation

        注意：全链路模式下，如果需要 Human-in-the-Loop，
        会返回 needs_input=True，等待调用方再次发送消息。
        """
        from app.agents.graph import build_graph

        # 构建 Graph
        graph = build_graph()

        # 初始状态
        initial_state = {
            "session_id": task.id,
            "user_id": task.metadata.get("user_id", "a2a_caller"),
            "messages": [{"role": "user", "content": user_input}],
            "raw_case_description": user_input,
            "current_phase": "intake",
            "auto_mode": task.metadata.get("auto_mode", True),  # A2A 默认自动模式
            "intake_retry_count": 0,
            "document_retry_count": 0,
        }

        # 检查是否是续接任务（已有历史消息）
        if len(task.messages) > 1:
            # 从历史消息中恢复上下文
            history = []
            for msg in task.messages[:-1]:  # 排除最新一条
                role = "user" if msg.role == MessageRole.USER else "assistant"
                text = self._extract_text_from_parts(msg.parts)
                history.append({"role": role, "content": text})
            initial_state["messages"] = history + [{"role": "user", "content": user_input}]

        try:
            # 执行 Graph（自动模式，跳过 human confirm）
            result = await graph.ainvoke(initial_state)

            # 提取结果
            artifacts = []

            # 法条
            if result.get("retrieved_statutes"):
                statutes_content = json.dumps(
                    [{"article": s.get("metadata", {}).get("article_number", ""),
                      "content": s.get("content", "")[:200]}
                     for s in result["retrieved_statutes"]],
                    ensure_ascii=False, indent=2,
                )
                artifacts.append({
                    "name": "statutes.json",
                    "content": statutes_content,
                    "mime_type": "application/json",
                })

            # 案例
            if result.get("retrieved_cases"):
                cases_content = json.dumps(
                    [{"title": c.get("title", ""), "summary": c.get("content", "")[:200]}
                     for c in result["retrieved_cases"]],
                    ensure_ascii=False, indent=2,
                )
                artifacts.append({
                    "name": "cases.json",
                    "content": cases_content,
                    "mime_type": "application/json",
                })

            # 文书
            if result.get("legal_document"):
                artifacts.append({
                    "name": "legal_opinion.md",
                    "content": result["legal_document"],
                    "mime_type": "text/markdown",
                })

            # 构建回复消息
            message_parts = []
            if result.get("professional_description"):
                message_parts.append(f"**案情分析：**{result['professional_description']}")
            if result.get("document_summary"):
                message_parts.append(f"**结论摘要：**{result['document_summary']}")
            if result.get("document_score"):
                message_parts.append(f"**文书质量评分：** {result['document_score']}/100")

            message = "".join(message_parts) if message_parts else "法律咨询已完成，请查看附件。"

            return {
                "message": message,
                "artifacts": artifacts,
                "needs_input": False,
                "data": {
                    "intake_score": result.get("intake_score", 0),
                    "document_score": result.get("document_score", 0),
                    "statutes_count": len(result.get("retrieved_statutes", [])),
                    "cases_count": len(result.get("retrieved_cases", [])),
                    "token_usage": result.get("token_usage", {}),
                },
            }

        except Exception as e:
            logger.error(f"Full pipeline 执行失败: {e}")
            return {
                "message": f"处理过程中出现错误: {str(e)}",
                "artifacts": [],
                "needs_input": False,
            }

    # ============================================================
    # 辅助方法
    # ============================================================

    def _extract_user_input(self, task: Task) -> str:
        """从 Task 中提取最新的用户输入文本"""
        for msg in reversed(task.messages):
            if msg.role == MessageRole.USER:
                return self._extract_text_from_parts(msg.parts)
        return ""

    def _extract_text_from_parts(self, parts: List[Dict]) -> str:
        """从 parts 中提取文本"""
        texts = []
        for part in parts:
            if part.get("type") == "text":
                texts.append(part.get("text", ""))
            elif part.get("type") == "data":
                texts.append(json.dumps(part.get("data", {}), ensure_ascii=False))
        return "".join(texts)
