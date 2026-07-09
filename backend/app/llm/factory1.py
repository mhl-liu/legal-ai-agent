"""
LLM 工厂模式

Usage:
    llm = get_llm()                          # 默认配置
    llm_light = get_llm(model="gpt-4o-mini") # 轻量模型(评分用)
    llm_claude = get_llm(provider="anthropic")

    response = await llm.chat([Message(role="user", content="你好")])
    print(f"Cost: ${response.token_usage.estimated_cost:.4f}")
"""
from typing import Optional
from app.config import settings
from app.llm.base1 import BaseLLMProvider
from app.llm.openai_provider import OpenAIProvider
from app.llm.anthropic_provider import AnthropicProvider


class LLMFactory:
    _providers = {"openai": OpenAIProvider, "anthropic": AnthropicProvider}

    @classmethod
    def create(cls, provider: Optional[str] = None,
               model: Optional[str] = None, **kwargs) -> BaseLLMProvider:
        provider = provider or settings.llm_provider

        if provider not in cls._providers:
            raise ValueError(f"Unknown provider: {provider}. Available: {list(cls._providers.keys())}")

        if provider == "openai":
            return OpenAIProvider(
                model=model or settings.openai_model,
                api_key=settings.openai_api_key,
                base_url=settings.openai_base_url,
                **kwargs,
            )
        elif provider == "anthropic":
            return AnthropicProvider(
                model=model or settings.anthropic_model,
                api_key=settings.anthropic_api_key,
                **kwargs,
            )

    @classmethod
    def register_provider(cls, name: str, provider_class: type):
        cls._providers[name] = provider_class


def get_llm(provider: Optional[str] = None,
            model: Optional[str] = None, **kwargs) -> BaseLLMProvider:
    """
    获取 LLM 实例

    Args:
        provider: 覆盖默认 provider（openai/anthropic）
        model: 覆盖默认模型名
               Groq 可用模型：
               - openai/gpt-oss-120b（你的主模型）
               - llama-3.1-70b-versatile
               - llama-3.1-8b-instant（轻量/评分用）
               - mixtral-8x7b-32768
    """
    return LLMFactory.create(provider=provider, model=model, **kwargs)