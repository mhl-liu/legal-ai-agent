"""
LLM 工厂

根据配置创建对应的 LLM 实例。
支持按 Agent 名称获取不同的模型配置。
"""
from typing import Optional, Dict
from app.core.config import settings
from app.llm.base import BaseLLM
from app.core.logging import get_logger
from app.llm.providers.openai_provider import OpenAIProvider
from app.llm.providers.anthropic_provider import AnthropicProvider
from app.llm.providers.ollama_provider import OllamaProvider


logger = get_logger("llm_factory")

# 缓存已创建的 LLM 实例（避免重复创建 client）
_llm_cache: Dict[str, BaseLLM] = {}


def get_llm(agent_name: Optional[str] = None) -> BaseLLM:
    """
    获取 LLM 实例

    Args:
        agent_name: Agent 名称，用于获取该 Agent 的专属模型配置
                    可选值: "intake", "statute", "case", "document", "scoring", "summary"
                    如果为 None，使用默认配置

    Returns:
        BaseLLM 实例

    Usage:
        # 使用默认模型
        llm = get_llm()

        # 案情采集 Agent 专属模型
        llm = get_llm("intake")

        # 文书生成 Agent（可能配置了 Claude）
        llm = get_llm("document")
    """
    # 获取配置
    if agent_name:
        config = settings.get_agent_config(agent_name)
    else:
        config = settings.get_agent_config("default")

    # 生成缓存 key
    cache_key = f"{config['provider']}:{config['model']}"

    # 检查缓存
    # if cache_key in _llm_cache:
    #     return _llm_cache[cache_key]

    # 创建实例
    llm = _create_llm(config)
    _llm_cache[cache_key] = llm

    return llm


def _create_llm(config: dict) -> BaseLLM:
    """根据配置创建 LLM 实例"""
    provider = config["provider"]

    if provider in ("groq", "openai", "deepseek", "custom", "stepfun"):
        # 所有 OpenAI 兼容的 Provider（含 StepFun）都用 OpenAIProvider
        return OpenAIProvider(
            model=config["model"],
            api_key=config["api_key"],
            base_url=config["base_url"],
        )

    elif provider == "anthropic":
        return AnthropicProvider(
            model=config["model"],
            api_key=config["api_key"],
        )

    elif provider == "ollama":
        return OllamaProvider(
            model=config["model"],
            base_url=config["base_url"],
        )

    else:
        raise ValueError(
            f"未知的 LLM Provider: {provider}\n"
            f"支持的 Provider: groq, openai, anthropic, ollama, deepseek, stepfun, custom"
        )


def clear_cache():
    """清除 LLM 缓存（测试用）"""
    _llm_cache.clear()
