
"""
A2A Agent Card - 服务发现

Agent Card 是 A2A 协议的核心，描述了 Agent 的能力、端点和认证方式。
其他 Agent 通过获取 Agent Card 来了解如何与本 Agent 交互。

规范参考：Google A2A Protocol (Agent-to-Agent)
    https://github.com/google/A2A

暴露端点：
    GET /.well-known/agent.json → 返回 Agent Card
"""
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
from datetime import datetime


# ============================================================
# Agent Card 数据模型（遵循 A2A 规范）
# ============================================================

class AgentSkill(BaseModel):
    """Agent 技能描述"""
    id: str
    name: str
    description: str
    input_modes: List[str] = ["text"]       # text, file, audio
    output_modes: List[str] = ["text"]      # text, file, audio
    tags: List[str] = []


class AgentCapabilities(BaseModel):
    """Agent 能力声明"""
    streaming: bool = True
    push_notifications: bool = False
    state_transition_history: bool = True


class AgentAuthentication(BaseModel):
    """认证方式"""
    schemes: List[str] = ["bearer"]         # bearer, api_key, oauth2
    credentials: Optional[str] = None       # 认证说明


class AgentProvider(BaseModel):
    """Agent 提供者信息"""
    organization: str
    url: Optional[str] = None
    contact_email: Optional[str] = None


class AgentCard(BaseModel):
    """
    A2A Agent Card

    完整描述一个 Agent 的身份、能力和交互方式。
    其他 Agent 通过 GET /.well-known/agent.json 获取此信息。
    """
    # 基本信息
    name: str = "Legal AI Agent"
    description: str = "企业级法律智能客服 Agent，提供案情分析、法条检索、案例检索、法律文书生成等服务"
    version: str = "1.0.0"
    protocol_version: str = "0.1.0"     # A2A 协议版本

    # 提供者
    provider: AgentProvider = AgentProvider(
        organization="Legal AI Team",
        url="http://localhost:8000",
    )

    # 端点
    url: str = "http://localhost:8000/a2a"
    documentation_url: Optional[str] = "http://localhost:8000/docs"

    # 能力
    capabilities: AgentCapabilities = AgentCapabilities(
        streaming=True,
        push_notifications=False,
        state_transition_history=True,
    )

    # 认证
    authentication: AgentAuthentication = AgentAuthentication(
        schemes=["bearer"],
        credentials="通过 Authorization: Bearer <token> 认证",
    )

    # 技能列表
    skills: List[AgentSkill] = [
        AgentSkill(
            id="case_intake",
            name="案情采集与分析",
            description="通过多轮对话采集用户案情，结构化分析并生成专业法律描述",
            input_modes=["text"],
            output_modes=["text"],
            tags=["intake", "analysis", "structured"],
        ),
        AgentSkill(
            id="statute_retrieval",
            name="法条检索",
            description="基于案情描述，通过混合检索（向量+BM25+Rerank）找到最相关的法律条文",
            input_modes=["text"],
            output_modes=["text"],
            tags=["retrieval", "rag", "statute", "law"],
        ),
        AgentSkill(
            id="case_search",
            name="案例检索",
            description="检索与当前案情相关的指导性案例和裁判文书，提供参考判例",
            input_modes=["text"],
            output_modes=["text"],
            tags=["retrieval", "case", "precedent"],
        ),
        AgentSkill(
            id="document_generation",
            name="法律文书生成",
            description="基于案情、法条和案例，生成法律意见书、起诉状等法律文书",
            input_modes=["text"],
            output_modes=["text", "file"],
            tags=["generation", "document", "legal_opinion"],
        ),
        AgentSkill(
            id="full_pipeline",
            name="全链路法律咨询",
            description="完整的法律咨询流程：案情采集→法条检索→案例检索→文书生成，支持 Human-in-the-Loop",
            input_modes=["text"],
            output_modes=["text", "file"],
            tags=["pipeline", "full", "consultation"],
        ),
    ]

    # 支持的输入/输出 MIME 类型
    default_input_modes: List[str] = ["text"]
    default_output_modes: List[str] = ["text"]

    # 元数据
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())


# ============================================================
# 获取 Agent Card 实例
# ============================================================

def get_agent_card(base_url: str = "http://localhost:8000") -> AgentCard:
    """
    获取 Agent Card

    Args:
        base_url: 服务基础 URL（根据部署环境动态设置）
    """
    card = AgentCard(
        url=f"{base_url}/a2a",
        documentation_url=f"{base_url}/docs",
    )
    card.provider.url = base_url
    return card














"""
A2A (Agent-to-Agent) 协议实现

遵循 Google A2A 协议规范：
- Agent Card: 描述 Agent 能力
- Task: 异步任务处理
- JSON-RPC 2.0 通信
"""
# from dataclasses import dataclass, field, asdict
# from typing import List, Optional, Dict
#
#
# @dataclass
# class AgentSkill:
#     """Agent 技能描述"""
#     id: str
#     name: str
#     description: str
#     tags: List[str] = field(default_factory=list)
#     examples: List[str] = field(default_factory=list)
#
#
# @dataclass
# class AgentCard:
#     """A2A Agent Card - 描述 Agent 的能力和接口"""
#     name: str = "Legal AI Agent"
#     description: str = "中国法律智能分析 Agent，提供案情分析、法条检索、法律意见生成等服务"
#     version: str = "1.0.0"
#     url: str = "http://localhost:8000/a2a"
#
#     # Agent 能力
#     skills: List[AgentSkill] = field(default_factory=lambda: [
#         AgentSkill(
#             id="case_analysis",
#             name="案情分析",
#             description="分析案情描述，提取法律要素，识别法律关系和争议焦点",
#             tags=["法律", "案情分析", "NLP"],
#             examples=[
#                 "张三借给李四10万元，约定一年后归还，现已逾期两年未还",
#                 "我在商场购买的手机使用一周后屏幕碎裂，商家拒绝退换"
#             ]
#         ),
#         AgentSkill(
#             id="law_search",
#             name="法条检索",
#             description="根据案情或法律问题，检索相关法律条文",
#             tags=["法律", "检索", "RAG"],
#             examples=[
#                 "借款合同违约的法律规定",
#                 "产品质量问题的消费者权益"
#             ]
#         ),
#         AgentSkill(
#             id="legal_opinion",
#             name="法律意见",
#             description="基于案情和法条，生成专业法律分析意见",
#             tags=["法律", "分析", "建议"],
#             examples=[
#                 "分析此借贷纠纷中各方的权利义务",
#             ]
#         ),
#     ])
#
#     # 支持的输入/输出格式
#     input_modes: List[str] = field(default_factory=lambda: ["text/plain", "application/json"])
#     output_modes: List[str] = field(default_factory=lambda: ["text/plain", "application/json"])
#
#     # 认证方式（可选）
#     authentication: Optional[Dict] = None
#
#     def to_dict(self) -> dict:
#         """转为字典（用于 JSON 响应）"""
#         return {
#             "name": self.name,
#             "description": self.description,
#             "version": self.version,
#             "url": self.url,
#             "skills": [asdict(s) for s in self.skills],
#             "inputModes": self.input_modes,
#             "outputModes": self.output_modes,
#             "authentication": self.authentication,
#         }
#
