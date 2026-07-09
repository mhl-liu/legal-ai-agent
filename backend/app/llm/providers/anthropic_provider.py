"""
Anthropic (Claude) Provider

Claude 的 API 格式和 OpenAI 不同：
- system 消息单独传，不在 messages 里
- 没有 json_mode，用 prompt 引导
"""
from typing import List, Dict, Optional

try:
    from anthropic import AsyncAnthropic
    HAS_ANTHROPIC = True
except ImportError:
    HAS_ANTHROPIC = False

from app.llm.base import BaseLLM, LLMResponse


class AnthropicProvider(BaseLLM):
    """Anthropic Claude Provider"""

    def __init__(
        self,
        model: str,
        api_key: str,
        timeout: int = 120,
        max_retries: int = 3,
        **kwargs,
    ):
        super().__init__(model=model)
        self.provider_name = "Anthropic"

        if not HAS_ANTHROPIC:
            raise ImportError(
                "anthropic 包未安装。请运行: pip install anthropic"
            )

        self.client = AsyncAnthropic(
            api_key=api_key,
            timeout=timeout,
            max_retries=max_retries,
        )

    async def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        """调用 Claude API"""
        # Claude 的 system 消息要单独提取
        system_msg = ""
        chat_messages = []

        for msg in messages:
            if msg["role"] == "system":
                system_msg = msg["content"]
            else:
                chat_messages.append(msg)

        # json_mode：Claude 没有原生支持，通过 system prompt 引导
        if json_mode and system_msg:
            system_msg += "\n\n请严格以 JSON 格式输出，不要包含其他文字。"
        elif json_mode:
            system_msg = "请严格以 JSON 格式输出，不要包含其他文字。"

        kwargs = {
            "model": self.model,
            "messages": chat_messages,
            "temperature": temperature,
            "max_tokens": max_tokens or 4096,
        }

        if system_msg:
            kwargs["system"] = system_msg

        response = await self.client.messages.create(**kwargs)

        # 解析响应
        content = ""
        for block in response.content:
            if block.type == "text":
                content += block.text

        usage = {
            "prompt_tokens": response.usage.input_tokens,
            "completion_tokens": response.usage.output_tokens,
            "total_tokens": response.usage.input_tokens + response.usage.output_tokens,
        }

        return LLMResponse(
            content=content,
            model=response.model,
            provider=self.provider_name,
            usage=usage,
            raw=response,
        )

    async def chat_stream(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
    ):
        """流式输出"""
        system_msg = ""
        chat_messages = []

        for msg in messages:
            if msg["role"] == "system":
                system_msg = msg["content"]
            else:
                chat_messages.append(msg)

        kwargs = {
            "model": self.model,
            "messages": chat_messages,
            "temperature": temperature,
            "max_tokens": max_tokens or 4096,
            "stream": True,
        }

        if system_msg:
            kwargs["system"] = system_msg

        async with self.client.messages.stream(**kwargs) as stream:
            async for text in stream.text_stream:
                yield text
