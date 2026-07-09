"""
Memory 数据模型（补充版）

在原有 models.py 基础上，补充 MemoryContext 的长期记忆字段。
将以下字段添加到 MemoryContext 类中。
"""
from typing import Optional, List, Dict
from datetime import datetime
from enum import Enum
from pydantic import BaseModel, Field
import uuid


# ============================================================
# 枚举类型
# ============================================================

class MessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class ConsultationType(str, Enum):
    LABOR = "labor"                         # 劳动纠纷
    CONTRACT = "contract"                   # 合同纠纷
    TORT = "tort"                           # 侵权责任
    MARRIAGE = "marriage"                   # 婚姻家庭
    PROPERTY = "property"                   # 物权纠纷
    INHERITANCE = "inheritance"             # 继承纠纷
    INTELLECTUAL_PROPERTY = "intellectual_property"  # 知识产权
    CRIMINAL = "criminal"                   # 刑事相关
    OTHER = "other"                         # 其他


class ImportanceLevel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


# ============================================================
# 消息模型
# ============================================================

class MemoryMessage(BaseModel):
    """单条对话消息"""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    role: MessageRole
    content: str
    timestamp: datetime = Field(default_factory=datetime.now)
    metadata: Optional[Dict] = None


# ============================================================
# 短期记忆模型
# ============================================================

class SessionMemory(BaseModel):
    """当前会话的完整上下文"""
    session_id: str
    user_id: str
    messages: List[MemoryMessage] = Field(default_factory=list)
    current_phase: str = "intake"
    structured_case: Optional[Dict] = None
    retrieved_statutes: List[Dict] = Field(default_factory=list)
    retrieved_cases: List[Dict] = Field(default_factory=list)
    legal_document: Optional[Dict] = None
    created_at: datetime = Field(default_factory=datetime.now)
    last_active: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    message_count: Optional[int] = None


# ============================================================
# 中期记忆模型
# ============================================================

class ConsultationSummary(BaseModel):
    """单次咨询摘要（中期记忆核心）"""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    session_id: str
    summary: str                            # 自然语言摘要
    case_type: ConsultationType = ConsultationType.OTHER
    legal_issues: List[str] = Field(default_factory=list)
    key_facts: List[str] = Field(default_factory=list)
    applicable_laws: List[str] = Field(default_factory=list)
    outcome: str = ""                       # 咨询结果/建议
    importance: ImportanceLevel = ImportanceLevel.MEDIUM
    tags: List[str] = Field(default_factory=list)
    embedding: Optional[List[float]] = None  # 向量嵌入
    user_satisfaction: Optional[int] = None  # 1-5 满意度
    user_feedback: Optional[str] = None
    document_modifications: List[str] = Field(default_factory=list)
    consultation_duration_seconds: int = 0
    created_at: datetime = Field(default_factory=datetime.now)


class UserPreference(BaseModel):
    """用户偏好（从历史交互提取）"""
    user_id: str
    document_style: str = "professional"    # professional/simple/detailed
    language_level: str = "intermediate"    # basic/intermediate/advanced
    preferred_case_types: List[str] = Field(default_factory=list)
    interaction_style: str = "balanced"     # concise/balanced/detailed
    total_consultations: int = 0
    avg_satisfaction: float = 0.0
    last_consultation_at: Optional[datetime] = None
    updated_at: datetime = Field(default_factory=datetime.now)
    typical_case_types: List[ConsultationType] = []



# ============================================================
# 记忆上下文（Memory Manager 最终输出）
# ============================================================

class MemoryContext(BaseModel):
    """
    融合后的记忆上下文

    Memory Manager 的最终输出，整合三层记忆，
    提供 to_prompt_string() 方法直接插入 Prompt。
    """
    # 短期
    current_messages: List[MemoryMessage] = Field(default_factory=list)
    current_phase: str = ""
    current_case: Optional[Dict] = None

    # 中期
    relevant_history: List[ConsultationSummary] = Field(default_factory=list)
    user_preference: Optional[UserPreference] = None

    # 长期
    user_profile_summary: str = ""          # 用户画像摘要文本
    pattern_recommendation: Optional[Dict] = None  # 高频模式推荐
    # 格式: {
    #   "pattern_name": "劳动合同纠纷",
    #   "recommended_questions": ["是否签订书面合同？", ...],
    #   "recommended_statutes": ["劳动合同法第X条", ...],
    #   "success_rate": 0.85,
    # }

    # 元信息
    memory_sources: List[str] = Field(default_factory=list)

    def to_prompt_string(self, max_tokens: int = 2000) -> str:
        """
        将记忆上下文转换为可插入 Prompt 的字符串

        智能裁剪：优先保留短期 > 长期画像 > 中期历史
        """
        parts = []
        current_length = 0

        # 1. 用户画像（长期）—— 最重要的个性化信息
        if self.user_profile_summary:
            section = f"## 用户画像\n{self.user_profile_summary}\n"
            if current_length + len(section) < max_tokens * 2:
                parts.append(section)
                current_length += len(section)

        # 2. 高频模式推荐（长期）
        if self.pattern_recommendation:
            rec = self.pattern_recommendation
            section = f"## 推荐策略（基于历史高频模式：{rec.get('pattern_name', '')}）\n"
            if rec.get("recommended_questions"):
                section += "建议追问：" + "；".join(rec["recommended_questions"][:3]) + "\n"
            if rec.get("recommended_statutes"):
                section += "常用法条：" + "；".join(rec["recommended_statutes"][:3]) + "\n"
            if current_length + len(section) < max_tokens * 2:
                parts.append(section)
                current_length += len(section)

        # 3. 用户偏好（中期）
        if self.user_preference and self.user_preference.total_consultations > 0:
            pref = self.user_preference
            section = f"## 用户偏好\n"
            section += f"- 文书风格: {pref.document_style}\n"
            section += f"- 法律素养: {pref.language_level}\n"
            section += f"- 历史咨询: {pref.total_consultations} 次\n"
            if pref.preferred_case_types:
                section += f"- 常见类型: {'、'.join(pref.preferred_case_types[:3])}\n"
            if current_length + len(section) < max_tokens * 2:
                parts.append(section)
                current_length += len(section)

        # 4. 相关历史（中期）
        if self.relevant_history:
            section = "## 相关历史咨询\n"
            for h in self.relevant_history[:3]:
                entry = f"- [{h.case_type.value}] {h.summary[:100]}\n"
                if current_length + len(section) + len(entry) < max_tokens * 2:
                    section += entry
                    current_length += len(entry)
                else:
                    break
            parts.append(section)

        if not parts:
            return ""

        return "---\n以下是该用户的记忆上下文（请参考但不要直接暴露给用户）：\n" + "\n".join(parts)

























# """
# 记忆数据模型
#
# 定义各层记忆的数据结构
# """
# from typing import List, Optional, Dict, Any
# from pydantic import BaseModel, Field
# from datetime import datetime
# from enum import Enum
#
#
# # ============================================================
# # 枚举
# # ============================================================
#
# class MessageRole(str, Enum):
#     USER = "user"
#     ASSISTANT = "assistant"
#     SYSTEM = "system"
#
#
# class ConsultationType(str, Enum):
#     """咨询类型"""
#     LABOR = "labor"                 # 劳动纠纷
#     CONTRACT = "contract"           # 合同纠纷
#     TORT = "tort"                   # 侵权责任
#     MARRIAGE = "marriage"           # 婚姻家庭
#     PROPERTY = "property"           # 物权纠纷
#     INHERITANCE = "inheritance"     # 继承纠纷
#     IP = "intellectual_property"    # 知识产权
#     CRIMINAL = "criminal"           # 刑事
#     OTHER = "other"                 # 其他
#
#
# class ImportanceLevel(str, Enum):
#     """重要度"""
#     HIGH = "high"       # 高：涉及关键法律判断
#     MEDIUM = "medium"   # 中：一般咨询
#     LOW = "low"         # 低：闲聊/无关
#
#
# # ============================================================
# # 短期记忆模型
# # ============================================================
#
# class MemoryMessage(BaseModel):
#     """单条对话消息"""
#     role: MessageRole
#     content: str
#     timestamp: datetime = Field(default_factory=datetime.now)
#     metadata: Dict[str, Any] = Field(default_factory=dict)
#     # metadata 可包含: phase, score, node_name 等
#
#
# class SessionMemory(BaseModel):
#     """
#     会话记忆（短期）
#
#     存储当前会话的完整上下文
#     """
#     session_id: str
#     user_id: str
#     messages: List[MemoryMessage] = []
#     # 结构化状态
#     current_phase: str = "idle"
#     structured_case: Optional[Dict[str, Any]] = None
#     professional_description: Optional[str] = None
#     intake_score: int = 0
#     retrieved_statutes: List[Dict[str, Any]] = []
#     retrieved_cases: List[Dict[str, Any]] = []
#     document_draft: Optional[str] = None
#     document_score: int = 0
#     # 元数据
#     created_at: datetime = Field(default_factory=datetime.now)
#     updated_at: datetime = Field(default_factory=datetime.now)
#     message_count: int = 0
#     total_tokens: int = 0
#
#
# # ============================================================
# # 中期记忆模型
# # ============================================================
#
# class ConsultationSummary(BaseModel):
#     """
#     咨询摘要（中期）
#
#     每次会话结束后，由 LLM 生成摘要并存储。
#     下次同一用户咨询时，通过语义检索召回相关历史。
#     """
#     id: str = Field(default_factory=lambda: "")
#     user_id: str
#     session_id: str
#     # 摘要内容
#     summary: str                            # LLM 生成的摘要
#     case_type: ConsultationType = ConsultationType.OTHER
#     legal_issues: List[str] = []            # 涉及的法律问题
#     key_facts: List[str] = []               # 关键事实
#     applicable_laws: List[str] = []         # 适用法条
#     outcome: Optional[str] = None           # 咨询结果/建议
#     # 用户反馈
#     user_satisfaction: Optional[int] = None  # 1-5 满意度
#     user_feedback: Optional[str] = None     # 用户反馈文本
#     document_modifications: List[str] = []  # 用户对文书的修改意见
#     # 标签和评分
#     tags: List[str] = []
#     importance: ImportanceLevel = ImportanceLevel.MEDIUM
#     # 向量（用于语义检索）
#     embedding: Optional[List[float]] = None
#     # 时间
#     created_at: datetime = Field(default_factory=datetime.now)
#     consultation_duration_seconds: int = 0
#
#
# class UserPreference(BaseModel):
#     """
#     用户偏好（中期）
#
#     从历史交互中提取的用户偏好
#     """
#     user_id: str
#     # 文书偏好
#     preferred_document_style: str = "detailed"  # detailed / concise / formal
#     preferred_language_level: str = "professional"  # professional / plain
#     # 交互偏好
#     prefers_quick_mode: bool = False  # 是否偏好跳过确认
#     typical_case_types: List[ConsultationType] = []
#     # 统计
#     total_consultations: int = 0
#     avg_satisfaction: float = 0.0
#     last_consultation_at: Optional[datetime] = None
#     # 更新时间
#     updated_at: datetime = Field(default_factory=datetime.now)
#
#
# # ============================================================
# # 记忆上下文（传给 LLM 的最终结果）
# # ============================================================
#
# class MemoryContext(BaseModel):
#     """
#     记忆上下文
#
#     Memory Manager 的最终输出，传给 Graph 节点使用。
#     包含经过裁剪和排序的相关记忆。
#     """
#     # 短期：当前会话
#     current_messages: List[MemoryMessage] = []
#     current_phase: str = "idle"
#     current_case: Optional[Dict[str, Any]] = None
#
#     # 中期：相关历史
#     relevant_history: List[ConsultationSummary] = []
#     user_preference: Optional[UserPreference] = None
#
#     # 元信息
#     total_context_tokens: int = 0  # 估算 Token 数
#     memory_sources: List[str] = []  # 记忆来源标记
#
#     def to_prompt_string(self, max_tokens: int = 2000) -> str:
#         """
#         转换为可插入 Prompt 的字符串
#
#         智能裁剪，确保不超过 max_tokens
#         """
#         parts = []
#
#         # 用户偏好
#         if self.user_preference and self.user_preference.total_consultations > 0:
#             parts.append(
#                 f"[用户画像] 历史咨询 {self.user_preference.total_consultations} 次，"
#                 f"偏好风格: {self.user_preference.preferred_document_style}，"
#                 f"常见案件类型: {', '.join(t.value for t in self.user_preference.typical_case_types[:3])}"
#             )
#
#         # 相关历史摘要
#         if self.relevant_history:
#             parts.append("[相关历史咨询]")
#             for i, hist in enumerate(self.relevant_history[:3]):  # 最多3条
#                 parts.append(
#                     f"  {i+1}. [{hist.case_type.value}] {hist.summary[:150]}"
#                     f"法律问题: {', '.join(hist.legal_issues[:3])}"
#                     f"结果: {hist.outcome[:100] if hist.outcome else '无'}"
#                 )
#                 if hist.document_modifications:
#                     parts.append(
#                         f" 用户修改意见: {'; '.join(hist.document_modifications[:2])}"
#                     )
#
#         # 当前会话摘要（最近几条消息）
#         if self.current_messages:
#             recent = self.current_messages[-6:]  # 最近6条
#             parts.append("[当前对话]")
#             for msg in recent:
#                 role_label = "用户" if msg.role == MessageRole.USER else "助手"
#                 content_preview = msg.content[:200]
#                 parts.append(f"  {role_label}: {content_preview}")
#
#         result = "".join(parts)
#
#         # 简单的 Token 估算裁剪（中文约 1.5 字/token）
#         estimated_tokens = len(result) // 2
#         if estimated_tokens > max_tokens:
#             # 按比例裁剪
#             ratio = max_tokens / estimated_tokens
#             result = result[:int(len(result) * ratio)]
#
#         self.total_context_tokens = len(result) // 2
#         return result