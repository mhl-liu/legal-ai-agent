
"""
Memory 模块 - Agent 记忆系统

分层设计：
1. 短期记忆 (ShortTermMemory): 当前会话上下文，Redis 存储，TTL 2h
2. 中期记忆 (MidTermMemory): 用户历史咨询摘要，PostgreSQL 存储，永久
3. 长期记忆 (LongTermMemory): 用户画像 + 高频模式 [Phase 后续实现]

模块结构：
    app/memory/
    ├── __init__.py              # 本文件
    ├── models.py                # 记忆数据模型
    ├── short_term.py            # 短期记忆（Redis）
    ├── mid_term.py              # 中期记忆（PostgreSQL）
    ├── manager.py               # 统一管理器（对外接口）
    ├── summarizer.py            # 对话摘要生成器（LLM）
    └── retriever2.py             # 记忆检索器（语义召回）

使用方式：
    from app.memory import MemoryManager

    memory = MemoryManager()
    await memory.initialize()

    # 写入当前对话
    await memory.add_message(session_id, user_id, role, content)

    # 获取上下文（自动融合短期+中期）
    context = await memory.get_context(session_id, user_id, current_query)

    # 会话结束时归档
    await memory.archive_session(session_id, user_id)
"""
# from app.memory.manager import MemoryManager
# from app.memory.models import (
#     MemoryMessage,
#     SessionMemory,
#     ConsultationSummary,
#     MemoryContext,
# )
#
# __all__ = [
#     "MemoryManager",
#     "MemoryMessage",
#     "SessionMemory",
#     "ConsultationSummary",
#     "MemoryContext",
# ]


"""
Memory 模块

三层记忆架构：
- 短期（Redis）：当前会话
- 中期（PostgreSQL）：历史摘要
- 长期（PostgreSQL + Milvus）：用户画像 + 高频模式
"""
from app.memory.manager import MemoryManager, get_memory_manager
from app.memory.models import (
    MemoryMessage, SessionMemory, MemoryContext,
    ConsultationSummary, UserPreference,
    MessageRole, ConsultationType, ImportanceLevel,
)

__all__ = [
    "MemoryManager",
    "get_memory_manager",
    "MemoryMessage",
    "SessionMemory",
    "MemoryContext",
    "ConsultationSummary",
    "UserPreference",
    "MessageRole",
    "ConsultationType",
    "ImportanceLevel",
]
