
"""
长期记忆 - 用户画像 + 高频模式

职责：
1. 用户画像深度建模（从多次咨询中提炼）
2. 高频问题模式识别（跨用户统计）
3. 法律知识图谱增强（从案例中学习）
4. 全局经验沉淀（成功案例模式）

存储：
- 用户画像: PostgreSQL（结构化）+ Milvus（向量化兴趣标签）
- 高频模式: PostgreSQL（统计）+ Redis（热点缓存）
- 知识图谱: Milvus（实体关系向量）

与短期/中期的区别：
- 短期：当前会话，2h 过期
- 中期：单次咨询摘要，用户维度
- 长期：跨多次咨询的深度洞察，全局维度
"""
import os
import uuid
import json
from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime, timedelta
from collections import Counter

from app.memory.models import (
    ConsultationSummary, ConsultationType, ImportanceLevel, UserPreference,
)
from app.core.logger import get_logger

logger = get_logger("memory.long_term")


# ============================================================
# 长期记忆数据模型
# ============================================================

class UserProfile:
    """
    用户深度画像

    从多次咨询中提炼的用户特征，用于个性化服务。
    """

    def __init__(self, user_id: str):
        self.user_id = user_id

        # === 基础统计 ===
        self.total_consultations: int = 0
        self.first_consultation_at: Optional[datetime] = None
        self.last_consultation_at: Optional[datetime] = None
        self.avg_session_duration_seconds: float = 0
        self.avg_satisfaction: float = 0

        # === 案件偏好 ===
        self.case_type_distribution: Dict[str, int] = {}  # {type: count}
        self.primary_case_type: Optional[str] = None  # 最常咨询的类型
        self.legal_domains: List[str] = []  # 涉及的法律领域

        # === 交互风格 ===
        self.avg_messages_per_session: float = 0
        self.avg_intake_score: float = 0  # 平均案情描述完整度
        self.prefers_detailed_response: bool = True  # 偏好详细回复
        self.modification_rate: float = 0  # 文书修改率
        self.common_modification_types: List[str] = []  # 常见修改类型

        # === 知识水平 ===
        self.legal_literacy_level: str = "basic"  # basic / intermediate / advanced
        self.known_legal_concepts: List[str] = []  # 用户已了解的法律概念
        self.frequently_asked_topics: List[str] = []  # 高频提问主题

        # === 行为模式 ===
        self.active_hours: List[int] = []  # 活跃时段（小时）
        self.avg_response_time_seconds: float = 0  # 平均回复时间
        self.abandonment_rate: float = 0  # 中途放弃率

        # === 向量表示 ===
        self.profile_embedding: Optional[List[float]] = None  # 画像向量

        # === 元数据 ===
        self.created_at: datetime = datetime.now()
        self.updated_at: datetime = datetime.now()
        self.version: int = 0  # 画像版本（每次更新+1）

    def to_dict(self) -> dict:
        return {
            "user_id": self.user_id,
            "total_consultations": self.total_consultations,
            "primary_case_type": self.primary_case_type,
            "legal_literacy_level": self.legal_literacy_level,
            "prefers_detailed_response": self.prefers_detailed_response,
            "modification_rate": self.modification_rate,
            "common_modification_types": self.common_modification_types,
            "frequently_asked_topics": self.frequently_asked_topics,
            "avg_satisfaction": self.avg_satisfaction,
            "version": self.version,
            "updated_at": self.updated_at.isoformat(),
        }

    def to_prompt_string(self) -> str:
        """转换为可插入 Prompt 的描述"""
        parts = []

        if self.total_consultations > 0:
            parts.append(f"该用户已咨询 {self.total_consultations} 次")

        if self.primary_case_type:
            parts.append(f"主要关注: {self.primary_case_type}")

        if self.legal_literacy_level != "basic":
            parts.append(f"法律素养: {self.legal_literacy_level}")

        if not self.prefers_detailed_response:
            parts.append("偏好简洁回复")

        if self.common_modification_types:
            parts.append(f"历史修改偏好: {', '.join(self.common_modification_types[:3])}")

        if self.frequently_asked_topics:
            parts.append(f"常问主题: {', '.join(self.frequently_asked_topics[:3])}")

        return "; ".join(parts) if parts else ""


class FrequentPattern:
    """
    高频问题模式

    跨用户统计的常见问题模式，用于：
    1. 快速响应（命中模式直接给出参考答案）
    2. 优化检索（预加载相关法条）
    3. 质量提升（参考成功案例的处理方式）
    """

    def __init__(self):
        self.id: str = str(uuid.uuid4())
        self.pattern_name: str = ""  # 模式名称
        self.description: str = ""  # 模式描述
        self.case_type: ConsultationType = ConsultationType.OTHER

        # === 模式特征 ===
        self.trigger_keywords: List[str] = []  # 触发关键词
        self.typical_facts: List[str] = []  # 典型事实要素
        self.typical_legal_issues: List[str] = []  # 典型法律问题
        self.recommended_statutes: List[str] = []  # 推荐法条
        self.recommended_cases: List[str] = []  # 推荐案例

        # === 统计 ===
        self.occurrence_count: int = 0  # 出现次数
        self.success_rate: float = 0  # 成功率（用户满意度>=4）
        self.avg_resolution_time_seconds: float = 0  # 平均解决时间

        # === 最佳实践 ===
        self.best_intake_questions: List[str] = []  # 最佳追问问题
        self.best_document_template: Optional[str] = None  # 最佳文书模板
        self.common_pitfalls: List[str] = []  # 常见陷阱

        # === 向量 ===
        self.pattern_embedding: Optional[List[float]] = None

        # === 元数据 ===
        self.created_at: datetime = datetime.now()
        self.updated_at: datetime = datetime.now()
        self.last_triggered_at: Optional[datetime] = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "pattern_name": self.pattern_name,
            "case_type": self.case_type.value,
            "trigger_keywords": self.trigger_keywords,
            "occurrence_count": self.occurrence_count,
            "success_rate": self.success_rate,
            "recommended_statutes": self.recommended_statutes,
            "best_intake_questions": self.best_intake_questions,
        }


# ============================================================
# 长期记忆存储（内存版，生产替换为 PostgreSQL + Milvus）
# ============================================================

_profiles_store: Dict[str, UserProfile] = {}
_patterns_store: Dict[str, FrequentPattern] = {}
_pattern_index: Dict[str, List[str]] = {}  # case_type -> [pattern_ids]


# ============================================================
# 长期记忆管理器
# ============================================================

class LongTermMemory:
    """
    长期记忆管理器

    职责：
    1. 用户画像的构建和更新
    2. 高频模式的识别和匹配
    3. 全局经验的沉淀和检索
    """

    def __init__(self):
        self._embedding_model = None

    async def initialize(self):
        """初始化"""
        try:
            from sentence_transformers import SentenceTransformer
            model_name = os.getenv("EMBEDDING_MODEL", "BAAI/bge-base-zh-v1.5")
            self._embedding_model = SentenceTransformer(model_name)
            logger.info("✓ 长期记忆 Embedding 模型加载成功")
        except Exception as e:
            logger.warning(f"⚠ Embedding 模型加载失败: {e}")
            self._embedding_model = None

        # 初始化预置模式
        await self._init_default_patterns()

    # ============================================================
    # 用户画像
    # ============================================================

    async def get_profile(self, user_id: str) -> Optional[UserProfile]:
        """获取用户画像"""
        return _profiles_store.get(user_id)

    async def update_profile(
        self,
        user_id: str,
        summary: ConsultationSummary,
        session_messages_count: int = 0,
        session_duration_seconds: int = 0,
    ) -> UserProfile:
        """
        根据新的咨询摘要更新用户画像

        每次会话归档后调用，增量更新画像。

        Args:
            user_id: 用户 ID
            summary: 本次咨询摘要
            session_messages_count: 本次会话消息数
            session_duration_seconds: 本次会话时长
        """
        profile = _profiles_store.get(user_id)
        if not profile:
            profile = UserProfile(user_id=user_id)
            profile.first_consultation_at = datetime.now()

        # === 更新基础统计 ===
        profile.total_consultations += 1
        profile.last_consultation_at = datetime.now()

        # 移动平均：会话时长
        if session_duration_seconds > 0:
            if profile.avg_session_duration_seconds == 0:
                profile.avg_session_duration_seconds = session_duration_seconds
            else:
                profile.avg_session_duration_seconds = (
                    profile.avg_session_duration_seconds * 0.8
                    + session_duration_seconds * 0.2
                )

        # 移动平均：满意度
        if summary.user_satisfaction:
            if profile.avg_satisfaction == 0:
                profile.avg_satisfaction = summary.user_satisfaction
            else:
                profile.avg_satisfaction = (
                    profile.avg_satisfaction * 0.7
                    + summary.user_satisfaction * 0.3
                )

        # === 更新案件偏好 ===
        case_type = summary.case_type.value
        profile.case_type_distribution[case_type] = (
            profile.case_type_distribution.get(case_type, 0) + 1
        )
        # 找出最常咨询的类型
        if profile.case_type_distribution:
            profile.primary_case_type = max(
                profile.case_type_distribution,
                key=profile.case_type_distribution.get,
            )

        # 更新法律领域
        for issue in summary.legal_issues:
            if issue not in profile.legal_domains:
                profile.legal_domains.append(issue)
        profile.legal_domains = profile.legal_domains[-20:]  # 保留最近20个

        # === 更新交互风格 ===
        if session_messages_count > 0:
            if profile.avg_messages_per_session == 0:
                profile.avg_messages_per_session = session_messages_count
            else:
                profile.avg_messages_per_session = (
                    profile.avg_messages_per_session * 0.8
                    + session_messages_count * 0.2
                )

        # 文书修改率
        has_modification = len(summary.document_modifications) > 0
        profile.modification_rate = (
            profile.modification_rate * 0.8
            + (1.0 if has_modification else 0.0) * 0.2
        )

        # 常见修改类型
        if summary.document_modifications:
            for mod in summary.document_modifications:
                mod_type = self._classify_modification(mod)
                if mod_type and mod_type not in profile.common_modification_types:
                    profile.common_modification_types.append(mod_type)
            profile.common_modification_types = profile.common_modification_types[-10:]

        # === 更新知识水平 ===
        profile.legal_literacy_level = self._assess_literacy(profile)

        # 高频提问主题
        for issue in summary.legal_issues:
            if issue not in profile.frequently_asked_topics:
                profile.frequently_asked_topics.append(issue)
        profile.frequently_asked_topics = profile.frequently_asked_topics[-15:]

        # === 更新行为模式 ===
        current_hour = datetime.now().hour
        profile.active_hours.append(current_hour)
        profile.active_hours = profile.active_hours[-50:]  # 保留最近50次

        # === 判断回复偏好 ===
        # 如果用户经常要求简化，标记为偏好简洁
        if profile.modification_rate > 0.5:
            simplify_mods = [m for m in profile.common_modification_types if "简" in m or "短" in m]
            if simplify_mods:
                profile.prefers_detailed_response = False

        # === 更新向量表示 ===
        if self._embedding_model:
            profile_text = self._build_profile_text(profile)
            profile.profile_embedding = self._embedding_model.encode(profile_text).tolist()

        # === 元数据 ===
        profile.updated_at = datetime.now()
        profile.version += 1

        # 存储
        _profiles_store[user_id] = profile

        logger.info(
            f"用户画像已更新: user={user_id}, "
            f"v{profile.version}, "
            f"consultations={profile.total_consultations}, "
            f"primary_type={profile.primary_case_type}"
        )

        return profile

    async def find_similar_users(
        self,
        user_id: str,
        top_k: int = 5,
    ) -> List[Tuple[str, float]]:
        """
        查找相似用户（协同过滤基础）

        用于：推荐相似案例、参考相似用户的成功经验

        Returns:
            [(user_id, similarity_score), ...]
        """
        target_profile = _profiles_store.get(user_id)
        if not target_profile or not target_profile.profile_embedding:
            return []

        import numpy as np
        results = []

        for uid, profile in _profiles_store.items():
            if uid == user_id or not profile.profile_embedding:
                continue

            sim = np.dot(
                target_profile.profile_embedding,
                profile.profile_embedding,
            ) / (
                np.linalg.norm(target_profile.profile_embedding)
                * np.linalg.norm(profile.profile_embedding)
            )
            results.append((uid, float(sim)))

        results.sort(key=lambda x: x[1], reverse=True)
        return results[:top_k]

    # ============================================================
    # 高频模式
    # ============================================================

    async def match_pattern(
        self,
        query: str,
        case_type: Optional[ConsultationType] = None,
        top_k: int = 3,
    ) -> List[Tuple[FrequentPattern, float]]:
        """
        匹配高频问题模式

        根据用户输入，匹配已知的高频模式。
        命中后可以：
        1. 预加载推荐法条
        2. 使用最佳追问问题
        3. 参考最佳文书模板

        Args:
            query: 用户输入
            case_type: 案件类型（可选，用于缩小范围）
            top_k: 返回数量

        Returns:
            [(pattern, score), ...]
        """
        candidates = []

        # 筛选候选模式
        if case_type:
            pattern_ids = _pattern_index.get(case_type.value, [])
            patterns = [_patterns_store[pid] for pid in pattern_ids if pid in _patterns_store]
        else:
            patterns = list(_patterns_store.values())

        if not patterns:
            return []

        # 向量匹配
        if self._embedding_model:
            query_embedding = self._embedding_model.encode(query)
            import numpy as np

            for pattern in patterns:
                if not pattern.pattern_embedding:
                    continue

                sim = np.dot(query_embedding, pattern.pattern_embedding) / (
                    np.linalg.norm(query_embedding)
                    * np.linalg.norm(pattern.pattern_embedding)
                )

                # 加权：出现次数越多、成功率越高，权重越大
                frequency_boost = min(pattern.occurrence_count / 100, 1.0) * 0.1
                success_boost = pattern.success_rate * 0.1
                final_score = sim + frequency_boost + success_boost

                if final_score > 0.5:  # 阈值
                    candidates.append((pattern, float(final_score)))
        else:
            # 关键词匹配回退
            for pattern in patterns:
                score = sum(1 for kw in pattern.trigger_keywords if kw in query)
                if score > 0:
                    normalized_score = score / max(len(pattern.trigger_keywords), 1)
                    candidates.append((pattern, normalized_score))

        candidates.sort(key=lambda x: x[1], reverse=True)
        return candidates[:top_k]

    async def learn_pattern(
        self,
        summary: ConsultationSummary,
        was_successful: bool = True,
    ):
        """
        从咨询摘要中学习模式

        每次成功的咨询都会更新相关模式的统计。
        当某类问题出现频率超过阈值时，自动创建新模式。

        Args:
            summary: 咨询摘要
            was_successful: 是否成功（满意度>=4）
        """
        # 1. 尝试匹配已有模式
        query_text = f"{summary.summary} {' '.join(summary.legal_issues)}"
        matches = await self.match_pattern(query_text, summary.case_type, top_k=1)

        if matches and matches[0][1] > 0.7:
            # 更新已有模式
            pattern, score = matches[0]
            pattern.occurrence_count += 1
            pattern.last_triggered_at = datetime.now()

            if was_successful:
                # 更新成功率（移动平均）
                pattern.success_rate = pattern.success_rate * 0.9 + 1.0 * 0.1
            else:
                pattern.success_rate = pattern.success_rate * 0.9 + 0.0 * 0.1

            # 补充推荐法条
            for law in summary.applicable_laws:
                if law not in pattern.recommended_statutes:
                    pattern.recommended_statutes.append(law)
            pattern.recommended_statutes = pattern.recommended_statutes[:20]

            pattern.updated_at = datetime.now()
            logger.debug(f"模式已更新: {pattern.pattern_name} (count={pattern.occurrence_count})")

        else:
            # 检查是否需要创建新模式
            await self._maybe_create_pattern(summary)

    async def get_pattern_recommendations(
        self,
        query: str,
        case_type: Optional[ConsultationType] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        获取模式推荐

        如果命中高频模式，返回推荐信息。

        Returns:
            {
                "pattern_name": "...",
                "recommended_statutes": [...],
                "best_intake_questions": [...],
                "common_pitfalls": [...],
                "confidence": 0.85,
            }
        """
        matches = await self.match_pattern(query, case_type, top_k=1)
        if not matches:
            return None

        pattern, score = matches[0]
        if score < 0.6:
            return None

        return {
            "pattern_name": pattern.pattern_name,
            "recommended_statutes": pattern.recommended_statutes[:10],
            "best_intake_questions": pattern.best_intake_questions[:5],
            "common_pitfalls": pattern.common_pitfalls[:5],
            "best_document_template": pattern.best_document_template,
            "confidence": round(score, 3),
            "based_on_cases": pattern.occurrence_count,
            "success_rate": round(pattern.success_rate, 2),
        }

    # ============================================================
    # 全局统计
    # ============================================================

    async def get_global_stats(self) -> Dict[str, Any]:
        """获取全局统计信息"""
        total_users = len(_profiles_store)
        total_patterns = len(_patterns_store)

        # 案件类型分布
        type_counter = Counter()
        for profile in _profiles_store.values():
            for case_type, count in profile.case_type_distribution.items():
                type_counter[case_type] += count

        # 热门模式
        hot_patterns = sorted(
            _patterns_store.values(),
            key=lambda p: p.occurrence_count,
            reverse=True,
        )[:10]

        return {
            "total_users": total_users,
            "total_patterns": total_patterns,
            "case_type_distribution": dict(type_counter.most_common(10)),
            "hot_patterns": [
                {
                    "name": p.pattern_name,
                    "count": p.occurrence_count,
                    "success_rate": round(p.success_rate, 2),
                }
                for p in hot_patterns
            ],
        }

    # ============================================================
    # 隐私合规
    # ============================================================

    async def delete_user_profile(self, user_id: str) -> bool:
        """删除用户画像"""
        if user_id in _profiles_store:
            del _profiles_store[user_id]
            logger.info(f"用户画像已删除: {user_id}")
            return True
        return False

    # ============================================================
    # 内部方法
    # ============================================================

    def _classify_modification(self, modification: str) -> Optional[str]:
        """分类修改意见"""
        keywords_map = {
            "简化": ["简", "短", "精简", "简洁"],
            "补充法条": ["法条", "法律依据", "条款"],
            "加强论证": ["论证", "分析", "理由", "论述"],
            "修改格式": ["格式", "排版", "结构"],
            "补充金额": ["金额", "赔偿", "计算", "数额"],
            "修改事实": ["事实", "情况", "描述"],
        }

        for mod_type, keywords in keywords_map.items():
            if any(kw in modification for kw in keywords):
                return mod_type
        return None

    def _assess_literacy(self, profile: UserProfile) -> str:
        """评估用户法律素养"""
        # 简单规则：
        # - 咨询次数多 + 案情描述完整度高 → advanced
        # - 咨询次数中等 → intermediate
        # - 其他 → basic
        if profile.total_consultations >= 10 and profile.avg_intake_score >= 75:
            return "advanced"
        elif profile.total_consultations >= 3:
            return "intermediate"
        return "basic"

    def _build_profile_text(self, profile: UserProfile) -> str:
        """构建画像文本（用于 embedding）"""
        parts = [
            f"案件类型: {profile.primary_case_type or '未知'}",
            f"法律领域: {', '.join(profile.legal_domains[:10])}",
            f"高频主题: {', '.join(profile.frequently_asked_topics[:10])}",
            f"法律素养: {profile.legal_literacy_level}",
        ]
        return " ".join(parts)

    async def _maybe_create_pattern(self, summary: ConsultationSummary):
        """
        检查是否需要创建新模式

        简单策略：如果该案件类型下还没有匹配的模式，
        且关键词足够明确，则创建新模式。
        """
        # 简化版：每种案件类型最多 10 个模式
        type_patterns = _pattern_index.get(summary.case_type.value, [])
        if len(type_patterns) >= 10:
            return

        # 创建新模式
        pattern = FrequentPattern()
        pattern.pattern_name = f"{summary.case_type.value}_{summary.legal_issues[0] if summary.legal_issues else 'general'}"
        pattern.description = summary.summary[:200]
        pattern.case_type = summary.case_type
        pattern.trigger_keywords = summary.tags + summary.legal_issues[:5]
        pattern.typical_legal_issues = summary.legal_issues
        pattern.recommended_statutes = summary.applicable_laws
        pattern.occurrence_count = 1
        pattern.success_rate = 1.0 if (summary.user_satisfaction or 0) >= 4 else 0.5

        # 生成 embedding
        if self._embedding_model:
            embed_text = f"{pattern.description} {' '.join(pattern.trigger_keywords)}"
            pattern.pattern_embedding = self._embedding_model.encode(embed_text).tolist()

        # 存储
        _patterns_store[pattern.id] = pattern
        if summary.case_type.value not in _pattern_index:
            _pattern_index[summary.case_type.value] = []
        _pattern_index[summary.case_type.value].append(pattern.id)

        logger.info(f"新模式已创建: {pattern.pattern_name}")

    async def _init_default_patterns(self):
        """初始化预置的高频模式"""
        default_patterns = [
            {
                "name": "劳动合同解除赔偿",
                "case_type": ConsultationType.LABOR,
                "keywords": ["辞退", "解除", "赔偿", "N+1", "经济补偿", "劳动合同"],
                "legal_issues": ["违法解除劳动合同", "经济补偿金计算", "赔偿金"],
                "statutes": ["劳动合同法第四十六条", "劳动合同法第四十七条", "劳动合同法第八十七条"],
                "intake_questions": [
                    "您在公司工作了多长时间？",
                    "公司给出的辞退理由是什么？",
                    "您的月薪是多少（含奖金）？",
                    "是否签订了书面劳动合同？",
                    "公司是否提前30天通知？",
                ],
                "pitfalls": [
                    "注意区分经济补偿金和赔偿金（2倍关系）",
                    "工作年限不满半年按半个月计算",
                    "月薪上限为当地社平工资3倍",
                ],
            },
            {
                "name": "民间借贷纠纷",
                "case_type": ConsultationType.CONTRACT,
                "keywords": ["借钱", "借款", "欠钱", "不还", "借条", "欠条", "利息"],
                "legal_issues": ["民间借贷", "借款合同", "利息约定", "诉讼时效"],
                "statutes": ["民法典第六百六十七条", "民法典第六百八十条", "民法典第一百八十八条"],
                "intake_questions": [
                    "借款金额是多少？",
                    "是否有借条或转账记录？",
                    "借款时间是什么时候？",
                    "是否约定了还款日期和利息？",
                    "对方是否有还款能力（房产、车辆等）？",
                ],
                "pitfalls": [
                    "注意诉讼时效（3年）",
                    "利息超过LPR 4倍部分不受保护",
                    "仅有转账记录无借条时举证困难",
                ],
            },
            {
                "name": "离婚财产分割",
                "case_type": ConsultationType.MARRIAGE,
                "keywords": ["离婚", "财产", "分割", "房产", "抚养权", "共同财产"],
                "legal_issues": ["夫妻共同财产", "财产分割", "子女抚养", "离婚损害赔偿"],
                "statutes": ["民法典第一千零六十二条", "民法典第一千零八十七条", "民法典第一千零八十四条"],
                "intake_questions": [
                    "结婚多长时间了？",
                    "是否有子女？几岁？",
                    "主要财产有哪些（房产、存款、车辆）？",
                    "房产是婚前还是婚后购买？",
                    "对方是否有过错（出轨、家暴等）？",
                ],
                "pitfalls": [
                    "婚前个人财产不参与分割",
                    "婚后父母出资购房需区分赠与对象",
                    "2岁以下子女原则上归母亲",
                ],
            },
            {
                "name": "交通事故赔偿",
                "case_type": ConsultationType.TORT,
                "keywords": ["交通事故", "车祸", "撞", "赔偿", "保险", "伤残"],
                "legal_issues": ["交通事故责任", "人身损害赔偿", "保险理赔"],
                "statutes": ["民法典第一千一百七十九条", "民法典第一千二百零八条", "道路交通安全法第七十六条"],
                "intake_questions": [
                    "事故发生时间和地点？",
                    "交警是否出具了责任认定书？责任如何划分？",
                    "是否有人员受伤？伤情如何？",
                    "对方车辆是否有保险？",
                    "目前产生了哪些费用（医疗费、误工费等）？",
                ],
                "pitfalls": [
                    "注意保留所有医疗费用票据",
                    "误工费需要提供收入证明",
                    "伤残鉴定需在治疗终结后进行",
                ],
            },
        ]

        for p_data in default_patterns:
            pattern = FrequentPattern()
            pattern.pattern_name = p_data["name"]
            pattern.case_type = p_data["case_type"]
            pattern.trigger_keywords = p_data["keywords"]
            pattern.typical_legal_issues = p_data["legal_issues"]
            pattern.recommended_statutes = p_data["statutes"]
            pattern.best_intake_questions = p_data["intake_questions"]
            pattern.common_pitfalls = p_data["pitfalls"]
            pattern.occurrence_count = 50  # 预置模式初始计数
            pattern.success_rate = 0.85

            # 生成 embedding
            if self._embedding_model:
                embed_text = f"{pattern.pattern_name} {' '.join(pattern.trigger_keywords)} {' '.join(pattern.typical_legal_issues)}"
                pattern.pattern_embedding = self._embedding_model.encode(embed_text).tolist()

            _patterns_store[pattern.id] = pattern
            case_type_key = pattern.case_type.value
            if case_type_key not in _pattern_index:
                _pattern_index[case_type_key] = []
            _pattern_index[case_type_key].append(pattern.id)

        logger.info(f"✓ 预置高频模式已加载: {len(default_patterns)} 个")
