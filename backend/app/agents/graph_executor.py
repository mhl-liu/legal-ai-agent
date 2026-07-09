# # ============================================================
# # Graph 执行器（封装调用逻辑）
# # ============================================================
# from typing import Optional, List
#
# from app.agents.graph2 import create_legal_agent_graph
# from app.core.logger import get_logger
#
# logger = get_logger("agents.graph_executor")
#
#
# class GraphExecutor:
#     """
#     Graph 执行器
#
#     封装 Graph 的调用逻辑，集成：
#     - OTel 全链路追踪
#     - WebSocket 实时推送
#     - 错误处理
#     - Token 统计汇总
#
#     Usage:
#         executor = GraphExecutor()
#
#         # 新会话
#         result = await executor.start_session(session_id, user_id, message)
#
#         # 补充信息
#         result = await executor.continue_session(session_id, message)
#
#         # 确认案情
#         result = await executor.confirm_case(session_id, confirmed=True)
#
#         # 确认法条
#         result = await executor.confirm_statutes(session_id, action="confirm")
#
#         # 确认文书
#         result = await executor.confirm_document(session_id, confirmed=True)
#     """
#
#     def __init__(self):
#         self.graph = create_legal_agent_graph()
#         logger.info("✓ GraphExecutor initialized")
#
#     async def start_session(
#         self,
#         session_id: str,
#         user_id: str,
#         user_message: str,
#     ) -> dict:
#         """开始新会话"""
#         import uuid
#         from app.core.tracing2 import tracer as otel_tracer
#
#         trace_id = str(uuid.uuid4())
#
#         initial_state = {
#             "session_id": session_id,
#             "user_id": user_id,
#             "trace_id": trace_id,
#             "messages": [{"role": "user", "content": user_message}],
#             "raw_case_description": user_message,
#             "structured_case": {},
#             "professional_description": "",
#             "intake_score": 0,
#             "intake_retry_count": 0,
#             "intake_feedback": "",
#             "case_confirmed": False,
#             "user_modifications": None,
#             "retrieved_statutes": [],
#             "statute_query": "",
#             "statutes_confirmed": False,
#             "statutes_user_added": [],
#             "statutes_user_removed": [],
#             "statutes_auto_confirm": False,
#             "retrieved_cases": [],
#             "legal_document": "",
#             "legal_opinion": "",
#             "document_summary": "",
#             "document_type": "legal_opinion",
#             "document_score": 0,
#             "document_feedback": "",
#             "document_retry_count": 0,
#             "document_confirmed": False,
#             "document_user_feedback": None,
#             "current_phase": "intake",
#             "error": None,
#             "auto_mode": False,
#             "token_usage": {},
#             "total_cost": 0,
#         }
#
#         config = {"configurable": {"thread_id": session_id}}
#
#         with otel_tracer.start_as_current_span(
#             "graph_start_session",
#             attributes={"session.id": session_id, "input.length": len(user_message)},
#         ) as span:
#             try:
#                 result = await self.graph.ainvoke(initial_state, config=config)
#                 return await self._interpret_result(config, result)
#             except Exception as e:
#                 span.record_exception(e)
#                 logger.error(f"Graph 执行失败: {e}", exc_info=True)
#                 return self._error_result(str(e))
#
#     async def continue_session(
#         self,
#         session_id: str,
#         user_message: str,
#     ) -> dict:
#         """继续会话（用户补充信息）"""
#         config = {"configurable": {"thread_id": session_id}}
#
#         current_state = await self.graph.aget_state(config)
#         if not current_state.values:
#             return self._error_result("会话不存在，请重新开始")
#
#         update = {
#             "messages": [{"role": "user", "content": user_message}],
#             "raw_case_description": (
#                 current_state.values.get("raw_case_description", "") +
#                 "补充信息：" + user_message
#             ),
#             "intake_retry_count": current_state.values.get("intake_retry_count", 0) + 1,
#         }
#
#         try:
#             result = await self.graph.ainvoke(update, config=config)
#             return await self._interpret_result(config, result)
#         except Exception as e:
#             logger.error(f"继续会话失败: {e}", exc_info=True)
#             return self._error_result(str(e))
#
#     async def confirm_case(
#         self,
#         session_id: str,
#         confirmed: bool = True,
#         modifications: Optional[str] = None,
#     ) -> dict:
#         """确认案情"""
#         config = {"configurable": {"thread_id": session_id}}
#
#         if not confirmed:
#             update = {"case_confirmed": False, "intake_retry_count": 0}
#             result = await self.graph.ainvoke(update, config=config)
#             return {
#                 "phase": "asking_more",
#                 "messages": [{"role": "assistant", "content": "好的，请重新描述您的案情。"}],
#                 "data": {},
#             }
#
#         update = {
#             "case_confirmed": True,
#             "user_modifications": modifications,
#         }
#
#         try:
#             result = await self.graph.ainvoke(update, config=config)
#             return await self._interpret_result(config, result)
#         except Exception as e:
#             return self._error_result(str(e))
#
#     async def confirm_statutes(
#         self,
#         session_id: str,
#         action: str = "confirm",
#         added: List[str] = None,
#         removed: List[int] = None,
#     ) -> dict:
#         """
#         确认法条
#
#         Args:
#             action: "confirm" | "auto" (跳过) | "modify"
#             added: 用户手动添加的法条查询
#             removed: 用户排除的法条索引
#         """
#         config = {"configurable": {"thread_id": session_id}}
#
#         if action == "auto":
#             update = {"statutes_auto_confirm": True, "statutes_confirmed": True}
#         else:
#             update = {
#                 "statutes_confirmed": True,
#                 "statutes_user_added": added or [],
#                 "statutes_user_removed": removed or [],
#             }
#
#         try:
#             result = await self.graph.ainvoke(update, config=config)
#             return await self._interpret_result(config, result)
#         except Exception as e:
#             return self._error_result(str(e))
#
#     async def confirm_document(
#         self,
#         session_id: str,
#         confirmed: bool = True,
#         feedback: Optional[str] = None,
#     ) -> dict:
#         """
#         确认文书
#
#         Args:
#             confirmed: 是否确认
#             feedback: 用户修改意见（不确认时提供）
#         """
#         config = {"configurable": {"thread_id": session_id}}
#
#         if not confirmed and feedback:
#             update = {
#                 "document_confirmed": False,
#                 "document_user_feedback": feedback,
#             }
#         else:
#             update = {
#                 "document_confirmed": True,
#                 "document_user_feedback": None,
#             }
#
#         try:
#             result = await self.graph.ainvoke(update, config=config)
#             return await self._interpret_result(config, result)
#         except Exception as e:
#             return self._error_result(str(e))
#
#     async def get_session_status(self, session_id: str) -> dict:
#         """获取会话当前状态"""
#         config = {"configurable": {"thread_id": session_id}}
#         state = await self.graph.aget_state(config)
#
#         if not state.values:
#             return {"exists": False}
#
#         return {
#             "exists": True,
#             "current_phase": state.values.get("current_phase", "unknown"),
#             "intake_score": state.values.get("intake_score", 0),
#             "case_confirmed": state.values.get("case_confirmed", False),
#             "statutes_confirmed": state.values.get("statutes_confirmed", False),
#             "document_score": state.values.get("document_score", 0),
#             "document_confirmed": state.values.get("document_confirmed", False),
#             "paused_at": list(state.next) if state.next else [],
#             "token_usage": state.values.get("token_usage", {}),
#         }
#
#     async def _interpret_result(self, config: dict, result: dict) -> dict:
#         """解析 Graph 执行结果，返回统一格式"""
#         graph_state = await self.graph.aget_state(config)
#         next_nodes = list(graph_state.next) if graph_state.next else []
#         messages = result.get("messages", [])
#
#         # 根据暂停位置判断阶段
#         if "human_confirm_case" in next_nodes:
#             return {
#                 "phase": "awaiting_confirm_case",
#                 "messages": messages,
#                 "data": {
#                     "professional_description": result.get("professional_description", ""),
#                     "structured_case": result.get("structured_case", {}),
#                     "intake_score": result.get("intake_score", 0),
#                     "intake_feedback": result.get("intake_feedback", ""),
#                 },
#             }
#
#         elif "human_confirm_statutes" in next_nodes:
#             return {
#                 "phase": "awaiting_confirm_statutes",
#                 "messages": messages,
#                 "data": {
#                     "retrieved_statutes": result.get("retrieved_statutes", []),
#                     "statutes_count": len(result.get("retrieved_statutes", [])),
#                 },
#             }
#
#         elif "human_confirm_document" in next_nodes:
#             return {
#                 "phase": "awaiting_confirm_document",
#                 "messages": messages,
#                 "data": {
#                     "legal_document": result.get("legal_document", ""),
#                     "document_summary": result.get("document_summary", ""),
#                     "document_score": result.get("document_score", 0),
#                     "document_feedback": result.get("document_feedback", ""),
#                     "retrieved_statutes": result.get("retrieved_statutes", []),
#                     "retrieved_cases": result.get("retrieved_cases", []),
#                 },
#             }
#
#         elif result.get("intake_score", 100) < 80 and not result.get("case_confirmed"):
#             return {
#                 "phase": "asking_more",
#                 "messages": messages,
#                 "data": {
#                     "intake_score": result.get("intake_score", 0),
#                     "intake_feedback": result.get("intake_feedback", ""),
#                 },
#             }
#
#         else:
#             # 流程完成
#             return {
#                 "phase": "completed",
#                 "messages": messages,
#                 "data": {
#                     "legal_document": result.get("legal_document", ""),
#                     "document_summary": result.get("document_summary", ""),
#                     "document_score": result.get("document_score", 0),
#                     "retrieved_statutes": result.get("retrieved_statutes", []),
#                     "retrieved_cases": result.get("retrieved_cases", []),
#                     "token_usage": result.get("token_usage", {}),
#                 },
#             }
#
#     def _error_result(self, error_msg: str) -> dict:
#         return {
#             "phase": "error",
#             "messages": [{"role": "assistant", "content": f"⚠️ 系统处理出错：{error_msg}"}],
#             "data": {"error": error_msg},
#         }
#
#
# # ============================================================
# # 全局 Executor 实例
# # ============================================================
#
# _executor: Optional[GraphExecutor] = None
#
#
# def get_graph_executor() -> GraphExecutor:
#     """获取全局 Graph 执行器（单例）"""
#     global _executor
#     if _executor is None:
#         _executor = GraphExecutor()
#     return _executor
