"""
OpenAI 兼容 Provider

支持所有 OpenAI 格式的 API：
- Groq
- ChatGPT (OpenAI)
- DeepSeek
- vLLM
- 任何 OpenAI 兼容的本地/远程服务
"""
from typing import List, Dict, Optional
from openai import AsyncOpenAI, BadRequestError
from app.llm.base import BaseLLM, LLMResponse
from app.core.logging import get_logger

logger = get_logger("llm.openai_provider")


class OpenAIProvider(BaseLLM):
    """OpenAI 兼容 Provider"""

    def __init__(
        self,
        model: str,
        api_key: str,
        base_url: str,
        timeout: int = 120,
        max_retries: int = 3,
        **kwargs,
    ):
        super().__init__(model=model)
        self.provider_name = f"OpenAI({base_url})"
        self.base_url = base_url or ""

        self.client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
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
        """
        调用 OpenAI 兼容 API

        json_mode=True 时启用服务端 JSON 强约束（response_format=json_object）。
        对于类 Groq 的服务端 JSON 校验（可能返回 400 json_validate_failed，
        尤其是推理模型返回空 completion 时），做一次降级重试：
        去掉 response_format 后重新请求，由上层调用方自行 json.loads 解析。
        这样既保持向后兼容（返回值仍是 LLMResponse），又避免整条链路崩溃。
        """
        kwargs = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }

        if max_tokens:
            kwargs["max_tokens"] = max_tokens

        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        try:
            response = await self.client.chat.completions.create(**kwargs)
        except BadRequestError as e:
            # Groq 等服务端 JSON 校验失败（如推理模型返回空 completion）会抛 400。
            # 仅在 json_mode 下降级重试，不改变其它调用行为（向后兼容）。
            if json_mode:
                logger.warning(
                    "JSON 模式请求被服务端拒绝，降级为普通模式重试",
                    model=self.model,
                    provider=self.provider_name,
                    error=str(e)[:300],
                )
                fallback_kwargs = dict(kwargs)
                fallback_kwargs.pop("response_format", None)
                response = await self.client.chat.completions.create(**fallback_kwargs)
            else:
                raise

        # 解析响应
        choice = response.choices[0]
        usage = {}
        if response.usage:
            usage = {
                "prompt_tokens": response.usage.prompt_tokens,
                "completion_tokens": response.usage.completion_tokens,
                "total_tokens": response.usage.total_tokens,
            }

        content = choice.message.content or ""

        # 推理模型（如 StepFun reasoning、o1/o3、deepseek-reasoner）可能将
        # 最终答案放在 reasoning_content 中，content 留空。此时尝试回退。
        if not content.strip():
            reasoning = getattr(choice.message, "reasoning_content", None)
            if reasoning and reasoning.strip():
                content = reasoning.strip()
                logger.info(
                    "LLM 使用 reasoning_content 作为输出（content 为空）",
                    model=self.model,
                    provider=self.provider_name,
                    reasoning_length=len(reasoning),
                )

        if not content.strip():
            # 空 completion（推理模型 token 预算耗尽等）——记录以便排查
            logger.warning(
                "LLM 返回空内容",
                model=self.model,
                provider=self.provider_name,
                json_mode=json_mode,
                finish_reason=getattr(choice, "finish_reason", None),
                completion_tokens=usage.get("completion_tokens", 0),
            )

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
