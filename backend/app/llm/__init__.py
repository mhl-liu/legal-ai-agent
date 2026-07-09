"""
LLM 模块

Usage:
    from app.llm import get_llm

    # 默认模型
    llm = get_llm()
    response = await llm.chat([{"role": "user", "content": "你好"}])
    print(response.content)

    # 指定 Agent
    llm = get_llm("document")  # 文书生成用的模型
    response = await llm.chat(messages)
"""
from app.llm.base import BaseLLM, LLMResponse
from app.llm.factory import get_llm, clear_cache

__all__ = ["BaseLLM", "LLMResponse", "get_llm", "clear_cache"]
