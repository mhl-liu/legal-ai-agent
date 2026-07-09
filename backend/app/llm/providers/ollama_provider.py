"""
Ollama Provider（本地模型）

Ollama 兼容 OpenAI 格式，但有些细微差异：
- 不需要 API Key
- base_url 默认 http://localhost:11434/v1
- 部分模型不支持 json_mode
"""
from typing import List, Dict, Optional
from openai import AsyncOpenAI
from app.llm.base import BaseLLM, LLMResponse


class OllamaProvider(BaseLLM):
    """Ollama 本地模型 Provider"""

    def __init__(
        self,
        model: str,
        base_url: str = "http://localhost:11434",
        **kwargs,
    ):
        super().__init__(model=model)
        self.provider_name = "Ollama"

        # Ollama 兼容 OpenAI 格式，加 /v1 后缀
        api_base = base_url.rstrip("/")
        if not api_base.endswith("/v1"):
            api_base += "/v1"

        self.client = AsyncOpenAI(
            api_key="ollama",  # Ollama 不需要 key，但 SDK 要求非空
            base_url=api_base,
            timeout=300,  # 本地模型可能较慢
        )

    async def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        """调用 Ollama"""
        kwargs = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }

        if max_tokens:
            kwargs["max_tokens"] = max_tokens

        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        response = await self.client.chat.completions.create(**kwargs)

        choice = response.choices[0]
        usage = {}
        if response.usage:
            usage = {
                "prompt_tokens": response.usage.prompt_tokens or 0,
                "completion_tokens": response.usage.completion_tokens or 0,
                "total_tokens": response.usage.total_tokens or 0,
            }

        return LLMResponse(
            content=choice.message.content or "",
            model=self.model,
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
        kwargs = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "stream": True,
        }

        if max_tokens:
            kwargs["max_tokens"] = max_tokens

        stream = await self.client.chat.completions.create(**kwargs)

        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content
