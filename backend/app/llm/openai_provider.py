
"""
OpenAI Provider 实现（兼容 Groq / DeepSeek / 任何 OpenAI 兼容 API）
"""
from typing import AsyncGenerator, Optional, List
from openai import AsyncOpenAI
from app.llm.base1 import BaseLLMProvider, LLMResponse, TokenUsage, Message
from app.config import settings


class OpenAIProvider(BaseLLMProvider):

    def __init__(self, model: str, api_key: str, base_url: str = None, **kwargs):
        super().__init__(model, **kwargs)
        self.client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        self.base_url = base_url or ""

    @property
    def is_groq(self) -> bool:
        return "groq.com" in self.base_url

    async def chat(self, messages: List[Message], temperature: float = 0.7,
                   max_tokens: Optional[int] = None, **kwargs) -> LLMResponse:
        formatted = [{"role": m.role, "content": m.content} for m in messages]

        # Groq 某些模型 temperature 范围是 0-2，但建议不超过 1.5
        if self.is_groq:
            temperature = min(temperature, 1.5)

        # 构建请求参数
        request_params = {
            "model": self.model,
            "messages": formatted,
            "temperature": temperature,
        }
        if max_tokens:
            request_params["max_tokens"] = max_tokens

        response = await self.client.chat.completions.create(**request_params)

        usage = response.usage
        return LLMResponse(
            content=response.choices[0].message.content or "",
            token_usage=TokenUsage(
                prompt_tokens=usage.prompt_tokens if usage else 0,
                completion_tokens=usage.completion_tokens if usage else 0,
                total_tokens=usage.total_tokens if usage else 0,
                model=self.model,
            ),
            model=self.model,
        )

    async def stream_chat(self, messages: List[Message], temperature: float = 0.7,
                          max_tokens: Optional[int] = None, **kwargs) -> AsyncGenerator[str, None]:
        formatted = [{"role": m.role, "content": m.content} for m in messages]

        if self.is_groq:
            temperature = min(temperature, 1.5)

        request_params = {
            "model": self.model,
            "messages": formatted,
            "temperature": temperature,
            "stream": True,
        }
        if max_tokens:
            request_params["max_tokens"] = max_tokens

        stream = await self.client.chat.completions.create(**request_params)
        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content

    async def get_embedding(self, text: str) -> List[float]:
        """
        Embedding 接口
        注意：Groq 目前不支持 embedding API
        如果用 Groq，后续 Phase 2 需要单独配置 embedding 模型（如本地 bge-large-zh）
        """
        if self.is_groq:
            raise NotImplementedError(
                "Groq 不支持 Embedding API，请使用本地模型（如 bge-large-zh）或 OpenAI Embedding"
            )
        response = await self.client.embeddings.create(
            model="text-embedding-3-large", input=text,
        )
        return response.data[0].embedding

    @property
    def provider_name(self) -> str:
        return "groq" if self.is_groq else "openai"
