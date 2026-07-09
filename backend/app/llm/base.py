
"""
LLM 抽象基类

所有 Provider 都实现这个接口，上层代码只依赖这个抽象。
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Any


@dataclass
class LLMResponse:
    """LLM 统一响应格式"""
    content: str                          # 回复内容
    model: str = ""                       # 实际使用的模型
    provider: str = ""                    # Provider 名称
    usage: Dict[str, int] = field(default_factory=dict)  # token 用量
    raw: Any = None                       # 原始响应（调试用）

    @property
    def prompt_tokens(self) -> int:
        return self.usage.get("prompt_tokens", 0)

    @property
    def completion_tokens(self) -> int:
        return self.usage.get("completion_tokens", 0)

    @property
    def total_tokens(self) -> int:
        return self.usage.get("total_tokens", 0)


class BaseLLM(ABC):
    """
    LLM 抽象基类

    所有 Provider 必须实现:
    - chat(): 同步/异步聊天
    - chat_stream(): 流式输出（可选）
    """

    def __init__(self, model: str, **kwargs):
        self.model = model
        self.provider_name = self.__class__.__name__

    @abstractmethod
    async def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        """
        发送聊天请求

        Args:
            messages: [{"role": "system/user/assistant", "content": "..."}]
            temperature: 创造性（0=确定性，1=随机）
            max_tokens: 最大输出 token 数
            json_mode: 是否强制 JSON 输出

        Returns:
            LLMResponse
        """
        ...

    async def chat_stream(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
    ):
        """
        流式输出（默认实现：降级为非流式）

        Yields:
            str: 每次返回一个 token/chunk
        """
        response = await self.chat(messages, temperature, max_tokens)
        yield response.content

    def __repr__(self):
        return f"{self.provider_name}(model={self.model})"
