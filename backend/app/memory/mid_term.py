"""
中期记忆 - PostgreSQL 存储

职责：
1. 存储用户历史咨询摘要（LLM 生成）
2. 存储用户偏好
3. 支持语义检索（通过 embedding 向量）
4. 支持按用户/类型/时间筛选

表设计：
    consultation_summaries:
        id, user_id, session_id, summary, case_type,
        legal_issues, key_facts, applicable_laws, outcome,
        tags, importance, embedding, created_at, ...

    user_preferences:
        user_id, preferred_document_style, preferred_language_level,
        prefers_quick_mode, typical_case_types, total_consultations,
        avg_satisfaction, last_consultation_at, updated_at
"""
import os
import json
import uuid
from typing import Optional, List
from datetime import datetime

from app.memory.models import (
    ConsultationSummary, UserPreference, ConsultationType, ImportanceLevel,
)
from app.core.logger import get_logger

logger = get_logger("memory.mid_term")


# ============================================================
# 内存存储（开发用，生产替换为 PostgreSQL）
# ============================================================

_summaries_store: dict[str, ConsultationSummary] = {}  # id -> summary
_user_summaries_index: dict[str, List[str]] = {}  # user_id -> [summary_ids]
_preferences_store: dict[str, UserPreference] = {}  # user_id -> preference


class MidTermMemory:
    """
    中期记忆

    存储用户历史咨询摘要和偏好。
    支持语义检索召回相关历史。
    """

    def __init__(self):
        self._embedding_model = None

    async def initialize(self):
        """初始化（加载 embedding 模型用于语义检索）"""
        try:
            from sentence_transformers import SentenceTransformer
            model_name = os.getenv("EMBEDDING_MODEL", "BAAI/bge-base-zh-v1.5")
            self._embedding_model = SentenceTransformer(model_name)
            logger.info(f"✓ 中期记忆 Embedding 模型加载成功: {model_name}")
        except Exception as e:
            logger.warning(f"⚠ Embedding 模型加载失败，语义检索不可用: {e}")
            self._embedding_model = None

    # ============================================================
    # 咨询摘要 CRUD
    # ============================================================

    async def save_summary(self, summary: ConsultationSummary) -> str:
        """
        保存咨询摘要

        自动生成 embedding 用于后续语义检索
        """
        # 生成 ID
        if not summary.id:
            summary.id = str(uuid.uuid4())

        # 生成 embedding
        if self._embedding_model and not summary.embedding:
            embed_text = self._build_embed_text(summary)
            summary.embedding = self._embedding_model.encode(embed_text).tolist()

        # 存储
        _summaries_store[summary.id] = summary

        # 更新索引
        if summary.user_id not in _user_summaries_index:
            _user_summaries_index[summary.user_id] = []
        _user_summaries_index[summary.user_id].append(summary.id)

        # 更新用户偏好统计
        await self._update_user_stats(summary.user_id, summary)

        logger.info(
            f"咨询摘要已保存: user={summary.user_id}, "
            f"type={summary.case_type.value}, id={summary.id}"
        )
        return summary.id

    async def get_user_summaries(
        self,
        user_id: str,
        limit: int = 10,
        case_type: Optional[ConsultationType] = None,
    ) -> List[ConsultationSummary]:
        """
        获取用户的历史咨询摘要

        Args:
            user_id: 用户 ID
            limit: 返回数量
            case_type: 按类型筛选
        """
        summary_ids = _user_summaries_index.get(user_id, [])
        summaries = []

        for sid in reversed(summary_ids):  # 最新的在前
            summary = _summaries_store.get(sid)
            if summary:
                if case_type and summary.case_type != case_type:
                    continue
                summaries.append(summary)
                if len(summaries) >= limit:
                    break

        return summaries

    async def search_relevant(
        self,
        user_id: str,
        query: str,
        top_k: int = 3,
    ) -> List[ConsultationSummary]:
        """
        语义检索相关历史摘要

        基于当前案情描述，从用户历史中召回最相关的咨询记录。

        Args:
            user_id: 用户 ID
            query: 当前案情描述
            top_k: 返回数量

        Returns:
            按相关度排序的摘要列表
        """
        summary_ids = _user_summaries_index.get(user_id, [])
        if not summary_ids:
            return []

        # 如果没有 embedding 模型，退化为关键词匹配
        if not self._embedding_model:
            return await self._keyword_search(user_id, query, top_k)

        # 计算 query embedding
        query_embedding = self._embedding_model.encode(query)

        # 计算相似度
        import numpy as np
        scored_summaries = []

        for sid in summary_ids:
            summary = _summaries_store.get(sid)
            if not summary or not summary.embedding:
                continue

            # 余弦相似度
            sim = np.dot(query_embedding, summary.embedding) / (
                np.linalg.norm(query_embedding) * np.linalg.norm(summary.embedding)
            )

            # 时间衰减（越近的记忆权重越高）
            days_ago = (datetime.now() - summary.created_at).days
            time_decay = 1.0 / (1.0 + days_ago * 0.01)  # 100天后衰减到 0.5

            # 重要度加权
            importance_weight = {
                ImportanceLevel.HIGH: 1.2,
                ImportanceLevel.MEDIUM: 1.0,
                ImportanceLevel.LOW: 0.8,
            }.get(summary.importance, 1.0)

            final_score = sim * time_decay * importance_weight
            scored_summaries.append((final_score, summary))

        # 排序取 Top-K
        scored_summaries.sort(key=lambda x: x[0], reverse=True)
        return [s for _, s in scored_summaries[:top_k]]

    async def _keyword_search(
        self,
        user_id: str,
        query: str,
        top_k: int,
    ) -> List[ConsultationSummary]:
        """关键词匹配回退方案"""
        summary_ids = _user_summaries_index.get(user_id, [])
        scored = []

        for sid in summary_ids:
            summary = _summaries_store.get(sid)
            if not summary:
                continue

            # 简单关键词匹配评分
            score = 0
            search_text = f"{summary.summary} {' '.join(summary.legal_issues)} {' '.join(summary.tags)}"
            for char in query:
                if char in search_text:
                    score += 1

            if score > 0:
                scored.append((score, summary))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [s for _, s in scored[:top_k]]

    # ============================================================
    # 用户偏好
    # ============================================================

    async def get_preference(self, user_id: str) -> Optional[UserPreference]:
        """获取用户偏好"""
        return _preferences_store.get(user_id)

    async def update_preference(self, user_id: str, **kwargs):
        """更新用户偏好"""
        pref = _preferences_store.get(user_id)
        if not pref:
            pref = UserPreference(user_id=user_id)

        for key, value in kwargs.items():
            if hasattr(pref, key):
                setattr(pref, key, value)

        pref.updated_at = datetime.now()
        _preferences_store[user_id] = pref

    async def _update_user_stats(self, user_id: str, summary: ConsultationSummary):
        """根据新摘要更新用户统计"""
        pref = _preferences_store.get(user_id)
        if not pref:
            pref = UserPreference(user_id=user_id)

        pref.total_consultations += 1
        pref.last_consultation_at = datetime.now()

        # 更新常见案件类型
        if summary.case_type not in pref.typical_case_types:
            pref.typical_case_types.append(summary.case_type)
            # 只保留最近5种
            pref.typical_case_types = pref.typical_case_types[-5:]

        # 更新满意度
        if summary.user_satisfaction:
            if pref.avg_satisfaction == 0:
                pref.avg_satisfaction = summary.user_satisfaction
            else:
                # 移动平均
                pref.avg_satisfaction = (
                    pref.avg_satisfaction * 0.7 + summary.user_satisfaction * 0.3
                )

        pref.updated_at = datetime.now()
        _preferences_store[user_id] = pref

    # ============================================================
    # 用户数据管理（隐私合规）
    # ============================================================

    async def delete_user_data(self, user_id: str) -> int:
        """
        删除用户所有记忆数据（GDPR 合规）

        Returns:
            删除的记录数
        """
        summary_ids = _user_summaries_index.pop(user_id, [])
        count = 0

        for sid in summary_ids:
            if sid in _summaries_store:
                del _summaries_store[sid]
                count += 1

        _preferences_store.pop(user_id, None)

        logger.info(f"用户数据已删除: user={user_id}, 记录数={count}")
        return count

    # ============================================================
    # 辅助方法
    # ============================================================

    def _build_embed_text(self, summary: ConsultationSummary) -> str:
        """构建用于 embedding 的文本"""
        parts = [
            summary.summary,
            f"案件类型: {summary.case_type.value}",
            f"法律问题: {', '.join(summary.legal_issues)}",
            f"关键事实: {', '.join(summary.key_facts[:5])}",
        ]
        if summary.applicable_laws:
            parts.append(f"适用法条: {', '.join(summary.applicable_laws[:5])}")
        return " ".join(parts)