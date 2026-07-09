"""
Anthropic (Claude) Provider 实现
"""
from typing import AsyncGenerator, Optional, List
from anthropic import AsyncAnthropic
from app.llm.base1 import BaseLLMProvider, LLMResponse, TokenUsage, Message


class AnthropicProvider(BaseLLMProvider):

    def __init__(self, model: str, api_key: str, **kwargs):
        super().__init__(model, **kwargs)
        self.client = AsyncAnthropic(api_key=api_key)

    async def chat(self, messages: List[Message], temperature: float = 0.7,
                   max_tokens: Optional[int] = None, **kwargs) -> LLMResponse:
        system_msg = ""
        chat_messages = []
        for msg in messages:
            if msg.role == "system":
                system_msg = msg.content
            else:
                chat_messages.append({"role": msg.role, "content": msg.content})

        response = await self.client.messages.create(
            model=self.model, max_tokens=max_tokens or 4096,
            system=system_msg, messages=chat_messages, temperature=temperature,
        )
        return LLMResponse(
            content=response.content[0].text,
            token_usage=TokenUsage(
                prompt_tokens=response.usage.input_tokens,
                completion_tokens=response.usage.output_tokens,
                total_tokens=response.usage.input_tokens + response.usage.output_tokens,
                model=self.model,
            ),
            model=self.model,
        )

    async def stream_chat(self, messages: List[Message], temperature: float = 0.7,
                          max_tokens: Optional[int] = None, **kwargs) -> AsyncGenerator[str, None]:
        system_msg = ""
        chat_messages = []
        for msg in messages:
            if msg.role == "system":
                system_msg = msg.content
            else:
                chat_messages.append({"role": msg.role, "content": msg.content})

        async with self.client.messages.stream(
            model=self.model, max_tokens=max_tokens or 4096,
            system=system_msg, messages=chat_messages, temperature=temperature,
        ) as stream:
            async for text in stream.text_stream:
                yield text

    async def get_embedding(self, text: str) -> List[float]:
        raise NotImplementedError("Use OpenAI or bge-large-zh for embedding")

    @property
    def provider_name(self) -> str:
        return "anthropic"
