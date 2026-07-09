"""
LLM 统一接口 - 抽象基类
所有 Provider 必须实现此接口，方便后续切换模型
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import AsyncGenerator, Optional, List, Dict, Any


@dataclass
class TokenUsage:
    """Token 消耗统计"""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    model: str = ""

    @property
    def estimated_cost(self) -> float:
        """估算成本 (USD)"""
        pricing = {
            "gpt-4o": {"input": 0.005, "output": 0.015},
            "gpt-4o-mini": {"input": 0.00015, "output": 0.0006},
            "claude-3-5-sonnet-20241022": {"input": 0.003, "output": 0.015},
            "claude-3-haiku-20240307": {"input": 0.00025, "output": 0.00125},
        }
        price = pricing.get(self.model, {"input": 0.01, "output": 0.03})
        return (
            self.prompt_tokens / 1000 * price["input"]
            + self.completion_tokens / 1000 * price["output"]
        )


@dataclass
class LLMResponse:
    """LLM 响应统一格式"""
    content: str
    token_usage: TokenUsage
    model: str
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Message:
    """消息格式"""
    role: str  # system | user | assistant
    content: str


class BaseLLMProvider(ABC):
    """LLM Provider 抽象基类"""

    def __init__(self, model: str, **kwargs):
        self.model = model
        self.kwargs = kwargs

    @abstractmethod
    async def chat(self, messages: List[Message], temperature: float = 0.7,
                   max_tokens: Optional[int] = None, **kwargs) -> LLMResponse:
        ...

    @abstractmethod
    async def stream_chat(self, messages: List[Message], temperature: float = 0.7,
                          max_tokens: Optional[int] = None, **kwargs) -> AsyncGenerator[str, None]:
        ...

    @abstractmethod
    async def get_embedding(self, text: str) -> List[float]:
        ...

    @property
    @abstractmethod
    def provider_name(self) -> str:
        ...
