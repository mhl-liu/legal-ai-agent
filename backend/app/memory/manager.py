"""
Memory Manager - 统一记忆管理器（适配修复版）

修复：
1. 导入路径适配
2. 集成长期记忆
3. archive_session 同时触发长期记忆更新
"""
from typing import Optional, List

from app.memory.short_term import ShortTermMemory
from app.memory.mid_term import MidTermMemory
from app.memory.long_term import LongTermMemory
from app.memory.summarizer import summarizer
from app.memory.models import (
    MemoryMessage, SessionMemory, MemoryContext,
    ConsultationSummary, UserPreference, MessageRole,
)
from app.core.logging import get_logger

logger = get_logger("memory.manager")


class MemoryManager:
    """
    统一记忆管理器

    对外暴露简洁 API，内部协调三层记忆。
    """

    def __init__(self):
        self.short_term = ShortTermMemory()
        self.mid_term = MidTermMemory()
        self.long_term = LongTermMemory()
        self._initialized = False

    async def initialize(self):
        """初始化所有记忆层"""
        if self._initialized:
            return

        await self.short_term.initialize()
        await self.mid_term.initialize()
        await self.long_term.initialize()
        self._initialized = True
        logger.info("✓ Memory Manager 初始化完成（三层记忆）")

    async def close(self):
        """关闭连接"""
        await self.short_term.close()

    # ============================================================
    # 消息操作（短期）
    # ============================================================

    async def add_message(
        self,
        session_id: str,
        user_id: str,
        role: str,
        content: str,
        metadata: dict = None,
    ) -> MemoryMessage:
        """添加一条对话消息"""
        msg_role = MessageRole(role)
        message = await self.short_term.add_message(
            session_id=session_id,
            user_id=user_id,
            role=msg_role,
            content=content,
            metadata=metadata,
        )
        return message

    async def get_messages(
        self,
        session_id: str,
        limit: int = None,
    ) -> List[MemoryMessage]:
        """获取当前会话消息"""
        return await self.short_term.get_messages(session_id, limit)

    # ============================================================
    # 状态操作（短期）
    # ============================================================

    async def save_state(self, session_id: str, state: SessionMemory):
        """保存会话状态"""
        await self.short_term.save_state(session_id, state)

    async def get_state(self, session_id: str) -> Optional[SessionMemory]:
        """获取会话状态"""
        return await self.short_term.get_state(session_id)

    async def update_state(self, session_id: str, **kwargs):
        """更新会话状态的多个字段"""
        state = await self.short_term.get_state(session_id)
        if not state:
            state = SessionMemory(session_id=session_id, user_id="")

        for key, value in kwargs.items():
            if hasattr(state, key):
                setattr(state, key, value)

        await self.short_term.save_state(session_id, state)

    # ============================================================
    # 上下文组装（核心！三层融合）
    # ============================================================

    async def get_context(
        self,
        session_id: str,
        user_id: str,
        current_query: str = "",
        max_history: int = 3,
        message_window: int = 10,
    ) -> MemoryContext:
        """
        获取融合记忆上下文

        自动融合：
        1. 短期：当前会话最近 N 条消息 + 状态
        2. 中期：语义检索相关历史摘要 + 用户偏好
        3. 长期：用户画像 + 高频模式推荐

        Returns:
            MemoryContext 对象，可直接调用 .to_prompt_string() 插入 Prompt
        """
        context = MemoryContext()
        context.memory_sources = []

        # 1. 短期记忆：当前会话消息
        messages = await self.short_term.get_messages(session_id, limit=message_window)
        context.current_messages = messages
        if messages:
            context.memory_sources.append("short_term:messages")

        # 2. 短期记忆：当前会话状态
        state = await self.short_term.get_state(session_id)
        if state:
            context.current_phase = state.current_phase
            context.current_case = state.structured_case
            context.memory_sources.append("short_term:state")

        # 3. 中期记忆：语义检索相关历史
        if current_query and user_id:
            relevant = await self.mid_term.search_relevant(
                user_id=user_id,
                query=current_query,
                top_k=max_history,
            )
            context.relevant_history = relevant
            if relevant:
                context.memory_sources.append(f"mid_term:history({len(relevant)})")

        # 4. 中期记忆：用户偏好
        preference = await self.mid_term.get_preference(user_id)
        context.user_preference = preference
        if preference and preference.total_consultations > 0:
            context.memory_sources.append("mid_term:preference")

        # 5. 长期记忆：用户画像
        profile = await self.long_term.get_profile(user_id)
        if profile:
            context.user_profile_summary = profile.to_prompt_string()
            context.memory_sources.append("long_term:profile")

        # 6. 长期记忆：高频模式推荐
        if current_query:
            pattern_rec = await self.long_term.get_pattern_recommendations(current_query)
            if pattern_rec:
                context.pattern_recommendation = pattern_rec
                context.memory_sources.append(f"long_term:pattern({pattern_rec['pattern_name']})")

        logger.debug(
            f"上下文组装完成: session={session_id}, "
            f"messages={len(messages)}, "
            f"history={len(context.relevant_history)}, "
            f"sources={context.memory_sources}"
        )

        return context

    # ============================================================
    # 会话归档（短期 → 中期 → 长期）
    # ============================================================

    async def archive_session(
        self,
        session_id: str,
        user_id: str,
        messages: List = None,
        summary: dict = None,
        case_description: str = "",
        statutes: List[str] = None,
        document_score: int = 0,
        user_feedback: str = None,
        user_satisfaction: int = None,
        document_modifications: List[str] = None,
    ) -> Optional[ConsultationSummary]:
        """
        归档会话（短期 → 中期 → 长期）

        会话结束后调用：
        1. 获取完整对话
        2. LLM 生成摘要
        3. 存入中期记忆
        4. 更新长期记忆（用户画像 + 模式学习）
        5. 清理短期记忆
        """
        # 1. 获取完整对话
        if messages is None:
            memory_messages = await self.short_term.get_messages(session_id, limit=50)
        else:
            # 从 Graph state 的 messages 转换
            memory_messages = []
            for m in messages:
                if isinstance(m, MemoryMessage):
                    memory_messages.append(m)
                elif isinstance(m, dict):
                    memory_messages.append(MemoryMessage(
                        role=MessageRole(m.get("role", "user")),
                        content=m.get("content", ""),
                    ))

        if not memory_messages:
            logger.warning(f"归档失败: 会话无消息 session={session_id}")
            return None

        # 2. 生成摘要（如果外部没传入 summary）
        if summary and isinstance(summary, dict):
            # 外部已经生成了摘要（complete_node 传入）
            consultation_summary = ConsultationSummary(
                user_id=user_id,
                session_id=session_id,
                summary=summary.get("one_line_summary", ""),
                case_type=self._parse_case_type(summary.get("case_type", "other")),
                legal_issues=summary.get("key_issues", []),
                key_facts=[],
                applicable_laws=statutes or [],
                outcome=summary.get("resolution", ""),
                tags=summary.get("tags", []),
                user_feedback=user_feedback,
                document_modifications=document_modifications or [],
            )
        else:
            # 用 LLM 生成摘要
            consultation_summary = await summarizer.generate_summary(
                session_id=session_id,
                user_id=user_id,
                messages=memory_messages,
                case_description=case_description,
                statutes=statutes,
                document_score=document_score,
                user_feedback=user_feedback,
                document_modifications=document_modifications,
            )

        # 设置满意度
        if user_satisfaction:
            consultation_summary.user_satisfaction = user_satisfaction

        # 3. 存入中期记忆
        await self.mid_term.save_summary(consultation_summary)

        # 4. 更新长期记忆
        try:
            # 更新用户画像
            msg_count = len(memory_messages)
            duration = consultation_summary.consultation_duration_seconds
            await self.long_term.update_profile(
                user_id=user_id,
                summary=consultation_summary,
                session_messages_count=msg_count,
                session_duration_seconds=duration,
            )

            # 模式学习
            was_successful = (user_satisfaction or 0) >= 4
            await self.long_term.learn_pattern(
                summary=consultation_summary,
                was_successful=was_successful,
            )
        except Exception as e:
            logger.warning(f"长期记忆更新失败（不影响主流程）: {e}")

        # 5. 清理短期记忆
        await self.short_term.delete_session(session_id)

        logger.info(
            f"会话已归档: session={session_id}, "
            f"user={user_id}, summary_id={consultation_summary.id}"
        )

        return consultation_summary

    # ============================================================
    # 用户数据管理
    # ============================================================

    async def get_user_history(
        self,
        user_id: str,
        limit: int = 10,
    ) -> List[ConsultationSummary]:
        """获取用户历史咨询列表"""
        return await self.mid_term.get_user_summaries(user_id, limit)

    async def get_user_preference(self, user_id: str) -> Optional[UserPreference]:
        """获取用户偏好"""
        return await self.mid_term.get_preference(user_id)

    async def get_user_profile(self, user_id: str):
        """获取用户画像"""
        return await self.long_term.get_profile(user_id)

    async def delete_user_memory(self, user_id: str) -> dict:
        """
        删除用户所有记忆（隐私合规/用户请求）
        """
        mid_count = await self.mid_term.delete_user_data(user_id)
        long_deleted = await self.long_term.delete_user_profile(user_id)
        logger.info(f"用户记忆已清除: user={user_id}")
        return {
            "deleted_summaries": mid_count,
            "deleted_profile": long_deleted,
        }

    # ============================================================
    # 辅助方法
    # ============================================================

    def _parse_case_type(self, value: str):
        """安全解析案件类型"""
        from app.memory.models import ConsultationType
        try:
            return ConsultationType(value)
        except ValueError:
            return ConsultationType.OTHER

    async def get_stats(self) -> dict:
        """获取记忆系统统计"""
        global_stats = await self.long_term.get_global_stats()
        return {
            "status": "healthy",
            "initialized": self._initialized,
            "short_term": "redis" if self.short_term._redis else "memory_fallback",
            "mid_term": "embedding_enabled" if self.mid_term._embedding_model else "keyword_only",
            "long_term": {
                "total_users": global_stats.get("total_users", 0),
                "total_patterns": global_stats.get("total_patterns", 0),
            },
        }


# ============================================================
# 全局单例
# ============================================================

_memory_manager: Optional[MemoryManager] = None


async def get_memory_manager() -> MemoryManager:
    """获取全局 MemoryManager 实例"""
    global _memory_manager
    if _memory_manager is None:
        _memory_manager = MemoryManager()
        await _memory_manager.initialize()
    return _memory_manager



























# """
# Memory Manager - 统一记忆管理器
#
# 对外提供统一接口，内部协调短期/中期记忆。
# Graph 节点通过 MemoryManager 读写记忆，无需关心底层存储细节。
#
# 核心职责：
# 1. 消息读写（短期）
# 2. 状态管理（短期）
# 3. 上下文组装（短期 + 中期融合）
# 4. 会话归档（短期 → 中期）
# 5. 用户数据管理（隐私合规）
#
# 使用方式：
#     memory = MemoryManager()
#     await memory.initialize()
#
#     # 写入消息
#     await memory.add_message(session_id, user_id, "user", "我被公司辞退了")
#
#     # 获取融合上下文（传给 LLM）
#     context = await memory.get_context(session_id, user_id, "劳动合同解除")
#     prompt_addition = context.to_prompt_string(max_tokens=2000)
#
#     # 会话结束归档
#     await memory.archive_session(session_id, user_id, case_description="...", ...)
# """
# from typing import Optional, List
#
# from app.memory.short_term import ShortTermMemory
# from app.memory.mid_term import MidTermMemory
# from app.memory.summarizer import summarizer
# from app.memory.models import (
#     MemoryMessage, SessionMemory, MemoryContext,
#     ConsultationSummary, UserPreference, MessageRole,
# )
# from app.core.logger import get_logger
#
# logger = get_logger("memory.manager")
#
#
# class MemoryManager:
#     """
#     统一记忆管理器
#
#     对外暴露简洁 API，内部协调多层记忆。
#     """
#
#     def __init__(self):
#         self.short_term = ShortTermMemory()
#         self.mid_term = MidTermMemory()
#         self._initialized = False
#
#     async def initialize(self):
#         """初始化所有记忆层"""
#         if self._initialized:
#             return
#
#         await self.short_term.initialize()
#         await self.mid_term.initialize()
#         self._initialized = True
#         logger.info("✓ Memory Manager 初始化完成")
#
#     async def close(self):
#         """关闭连接"""
#         await self.short_term.close()
#
#     # ============================================================
#     # 消息操作（短期）
#     # ============================================================
#
#     async def add_message(
#         self,
#         session_id: str,
#         user_id: str,
#         role: str,
#         content: str,
#         metadata: dict = None,
#     ) -> MemoryMessage:
#         """
#         添加一条对话消息
#
#         Args:
#             session_id: 会话 ID
#             user_id: 用户 ID
#             role: "user" | "assistant" | "system"
#             content: 消息内容
#             metadata: 附加信息（phase, score 等）
#         """
#         msg_role = MessageRole(role)
#         message = await self.short_term.add_message(
#             session_id=session_id,
#             user_id=user_id,
#             role=msg_role,
#             content=content,
#             metadata=metadata,
#         )
#         return message
#
#     async def get_messages(
#         self,
#         session_id: str,
#         limit: int = None,
#     ) -> List[MemoryMessage]:
#         """获取当前会话消息"""
#         return await self.short_term.get_messages(session_id, limit)
#
#     # ============================================================
#     # 状态操作（短期）
#     # ============================================================
#
#     async def save_state(self, session_id: str, state: SessionMemory):
#         """保存会话状态"""
#         await self.short_term.save_state(session_id, state)
#
#     async def get_state(self, session_id: str) -> Optional[SessionMemory]:
#         """获取会话状态"""
#         return await self.short_term.get_state(session_id)
#
#     async def update_state(self, session_id: str, **kwargs):
#         """更新会话状态的多个字段"""
#         state = await self.short_term.get_state(session_id)
#         if not state:
#             state = SessionMemory(session_id=session_id, user_id="")
#
#         for key, value in kwargs.items():
#             if hasattr(state, key):
#                 setattr(state, key, value)
#
#         await self.short_term.save_state(session_id, state)
#
#     # ============================================================
#     # 上下文组装（核心！短期 + 中期融合）
#     # ============================================================
#
#     async def get_context(
#         self,
#         session_id: str,
#         user_id: str,
#         current_query: str = "",
#         max_history: int = 3,
#         message_window: int = 10,
#     ) -> MemoryContext:
#         """
#         获取融合记忆上下文
#
#         这是传给 LLM 的核心方法。自动融合：
#         1. 短期：当前会话最近 N 条消息 + 状态
#         2. 中期：语义检索相关历史摘要 + 用户偏好
#
#         Args:
#             session_id: 当前会话 ID
#             user_id: 用户 ID
#             current_query: 当前用户输入（用于语义检索）
#             max_history: 最多召回几条历史摘要
#             message_window: 当前会话消息窗口大小
#
#         Returns:
#             MemoryContext 对象，可直接调用 .to_prompt_string() 插入 Prompt
#         """
#         context = MemoryContext()
#         context.memory_sources = []
#
#         # 1. 短期记忆：当前会话消息
#         messages = await self.short_term.get_messages(session_id, limit=message_window)
#         context.current_messages = messages
#         if messages:
#             context.memory_sources.append("short_term:messages")
#
#         # 2. 短期记忆：当前会话状态
#         state = await self.short_term.get_state(session_id)
#         if state:
#             context.current_phase = state.current_phase
#             context.current_case = state.structured_case
#             context.memory_sources.append("short_term:state")
#
#         # 3. 中期记忆：语义检索相关历史
#         if current_query and user_id:
#             relevant = await self.mid_term.search_relevant(
#                 user_id=user_id,
#                 query=current_query,
#                 top_k=max_history,
#             )
#             context.relevant_history = relevant
#             if relevant:
#                 context.memory_sources.append(f"mid_term:history({len(relevant)})")
#
#         # 4. 中期记忆：用户偏好
#         preference = await self.mid_term.get_preference(user_id)
#         context.user_preference = preference
#         if preference and preference.total_consultations > 0:
#             context.memory_sources.append("mid_term:preference")
#
#         logger.debug(
#             f"上下文组装完成: session={session_id}, "
#             f"messages={len(messages)}, "
#             f"history={len(context.relevant_history)}, "
#             f"sources={context.memory_sources}"
#         )
#
#         return context
#
#     # ============================================================
#     # 会话归档（短期 → 中期）
#     # ============================================================
#
#     async def archive_session(
#         self,
#         session_id: str,
#         user_id: str,
#         case_description: str = "",
#         statutes: List[str] = None,
#         document_score: int = 0,
#         user_feedback: str = None,
#         user_satisfaction: int = None,
#         document_modifications: List[str] = None,
#     ) -> Optional[ConsultationSummary]:
#         """
#         归档会话（短期 → 中期）
#
#         会话结束后调用：
#         1. 获取完整对话
#         2. LLM 生成摘要
#         3. 存入中期记忆
#         4. 清理短期记忆
#
#         Args:
#             session_id: 会话 ID
#             user_id: 用户 ID
#             case_description: 专业案情描述
#             statutes: 检索到的法条
#             document_score: 文书评分
#             user_feedback: 用户反馈
#             user_satisfaction: 满意度 1-5
#             document_modifications: 文书修改意见
#
#         Returns:
#             生成的咨询摘要
#         """
#         # 1. 获取完整对话
#         messages = await self.short_term.get_messages(session_id, limit=50)
#         if not messages:
#             logger.warning(f"归档失败: 会话无消息 session={session_id}")
#             return None
#
#         # 2. 生成摘要
#         summary = await summarizer.generate_summary(
#             session_id=session_id,
#             user_id=user_id,
#             messages=messages,
#             case_description=case_description,
#             statutes=statutes,
#             document_score=document_score,
#             user_feedback=user_feedback,
#             document_modifications=document_modifications,
#         )
#
#         # 设置满意度
#         if user_satisfaction:
#             summary.user_satisfaction = user_satisfaction
#
#         # 3. 存入中期记忆
#         await self.mid_term.save_summary(summary)
#
#         # 4. 清理短期记忆
#         await self.short_term.delete_session(session_id)
#
#         logger.info(
#             f"会话已归档: session={session_id}, "
#             f"user={user_id}, summary_id={summary.id}"
#         )
#
#         return summary
#
#     # ============================================================
#     # 用户数据管理
#     # ============================================================
#
#     async def get_user_history(
#         self,
#         user_id: str,
#         limit: int = 10,
#     ) -> List[ConsultationSummary]:
#         """获取用户历史咨询列表"""
#         return await self.mid_term.get_user_summaries(user_id, limit)
#
#     async def get_user_preference(self, user_id: str) -> Optional[UserPreference]:
#         """获取用户偏好"""
#         return await self.mid_term.get_preference(user_id)
#
#     async def delete_user_memory(self, user_id: str) -> dict:
#         """
#         删除用户所有记忆（隐私合规/用户请求）
#
#         Returns:
#             {"deleted_summaries": N}
#         """
#         count = await self.mid_term.delete_user_data(user_id)
#         logger.info(f"用户记忆已清除: user={user_id}")
#         return {"deleted_summaries": count}
#
#     # ============================================================
#     # 辅助方法
#     # ============================================================
#
#     async def get_stats(self) -> dict:
#         """获取记忆系统统计"""
#         return {
#             "status": "healthy",
#             "initialized": self._initialized,
#             "short_term": "redis" if self.short_term._redis else "memory_fallback",
#             "mid_term": "embedding_enabled" if self.mid_term._embedding_model else "keyword_only",
#         }
#
#
# # ============================================================
# # 全局单例
# # ============================================================
#
# _memory_manager: Optional[MemoryManager] = None
#
#
# async def get_memory_manager() -> MemoryManager:
#     """获取全局 MemoryManager 实例"""
#     global _memory_manager
#     if _memory_manager is None:
#         _memory_manager = MemoryManager()
#         await _memory_manager.initialize()
#     return _memory_manager