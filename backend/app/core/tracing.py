"""
OpenTelemetry 追踪模块

特点：
1. 每个请求自动生成 Trace ID
2. 每个 Agent 节点、LLM 调用都是一个 Span
3. 开发环境输出到控制台
4. 生产环境可导出到 Jaeger/OTLP

Usage:
    from app.core.tracing import tracer, trace_llm_call, trace_agent_node

    # 手动创建 Span
    with tracer.start_as_current_span("my_operation") as span:
        span.set_attribute("key", "value")
        ...

    # 装饰器：追踪 Agent 节点
    @trace_agent_node("intake")
    async def intake_node(state):
        ...

    # 装饰器：追踪 LLM 调用
    @trace_llm_call("scoring")
    async def call_llm(messages):
        ...
"""
import functools
import time
from typing import Optional, Callable, Any

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    SimpleSpanProcessor,
    ConsoleSpanExporter,
    BatchSpanProcessor,
)
from opentelemetry.sdk.resources import Resource
from opentelemetry.trace import StatusCode

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger("tracing")


# ============================================================
# 初始化 OTel
# ============================================================
def _init_tracer() -> trace.Tracer:
    """初始化 OpenTelemetry Tracer"""
    resource = Resource.create({
        "service.name": "legal-ai-agent",
        "service.version": "1.0.0",
        "deployment.environment": settings.environment,
    })

    provider = TracerProvider(resource=resource)

    if settings.environment == "production":
        # 生产环境：导出到 OTLP（Jaeger/Tempo）
        try:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
            otlp_exporter = OTLPSpanExporter(
                endpoint="http://jaeger:4317",  # Docker 内部地址
                insecure=True,
            )
            provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
            logger.info("OTel 导出到 OTLP (Jaeger)")
        except ImportError:
            # 没装 OTLP exporter，降级到控制台
            provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
            logger.warning("OTLP exporter 未安装，降级到控制台输出")
    else:
        # 开发环境：输出到控制台（精简格式）
        provider.add_span_processor(SimpleSpanProcessor(_DevSpanExporter()))

    trace.set_tracer_provider(provider)
    return trace.get_tracer("legal-ai-agent")


class _DevSpanExporter:
    """开发环境的精简 Span 输出"""

    def export(self, spans):
        for span in spans:
            duration_ms = (span.end_time - span.start_time) / 1_000_000
            status = "✅" if span.status.status_code != StatusCode.ERROR else "❌"

            # 只输出关键信息
            attrs = dict(span.attributes) if span.attributes else {}
            attrs_str = ""
            if attrs:
                # 只显示重要属性
                important_keys = [
                    "agent.name", "llm.model", "llm.tokens",
                    "input.length", "output.length", "error.message",
                ]
                filtered = {k: v for k, v in attrs.items() if k in important_keys}
                if filtered:
                    attrs_str = " | " + " ".join(f"{k}={v}" for k, v in filtered.items())

            print(
                f"  \033[90m🔍 [{duration_ms:.0f}ms] {status} {span.name}{attrs_str}\033[0m"
            )

    def shutdown(self):
        pass

    def force_flush(self, timeout_millis=None):
        pass


# 全局 Tracer 实例
tracer = _init_tracer()


# ============================================================
# 装饰器：追踪 Agent 节点
# ============================================================
def trace_agent_node(agent_name: str):
    """
    装饰器：为 Agent 节点添加追踪

    Usage:
        @trace_agent_node("intake")
        async def intake_node(state: dict) -> dict:
            ...
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(state: dict, *args, **kwargs) -> Any:
            span_name = f"agent.{agent_name}"

            with tracer.start_as_current_span(span_name) as span:
                span.set_attribute("agent.name", agent_name)
                span.set_attribute("session.id", state.get("session_id", ""))
                span.set_attribute("input.length", len(str(state.get("messages", []))))

                start_time = time.time()

                try:
                    result = await func(state, *args, **kwargs)

                    # 记录输出信息
                    duration = time.time() - start_time
                    span.set_attribute("duration.seconds", round(duration, 3))

                    if isinstance(result, dict):
                        # 记录关键输出字段
                        if "intake_score" in result:
                            span.set_attribute("output.score", result["intake_score"])
                        if "document_score" in result:
                            span.set_attribute("output.score", result["document_score"])

                    return result

                except Exception as e:
                    span.set_status(StatusCode.ERROR, str(e))
                    span.set_attribute("error.message", str(e))
                    span.record_exception(e)
                    raise

        return wrapper
    return decorator


# ============================================================
# 装饰器：追踪 LLM 调用
# ============================================================
def trace_llm_call(purpose: str):
    """
    装饰器：为 LLM 调用添加追踪

    Usage:
        @trace_llm_call("intake_questioning")
        async def generate_questions(llm, messages):
            return await llm.chat(messages)
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs) -> Any:
            span_name = f"llm.{purpose}"

            with tracer.start_as_current_span(span_name) as span:
                span.set_attribute("llm.purpose", purpose)

                start_time = time.time()

                try:
                    result = await func(*args, **kwargs)

                    duration = time.time() - start_time
                    span.set_attribute("duration.seconds", round(duration, 3))

                    # 如果返回的是 LLMResponse，记录 token 信息
                    if hasattr(result, "usage"):
                        span.set_attribute("llm.model", result.model)
                        span.set_attribute("llm.tokens", result.total_tokens)
                        span.set_attribute("llm.prompt_tokens", result.prompt_tokens)
                        span.set_attribute("llm.completion_tokens", result.completion_tokens)

                    return result

                except Exception as e:
                    span.set_status(StatusCode.ERROR, str(e))
                    span.set_attribute("error.message", str(e))
                    span.record_exception(e)
                    raise

        return wrapper
    return decorator


# ============================================================
# 工具函数
# ============================================================
def get_current_trace_id() -> Optional[str]:
    """获取当前 Trace ID（用于日志关联）"""
    span = trace.get_current_span()
    if span and span.get_span_context().trace_id:
        return format(span.get_span_context().trace_id, "032x")
    return None


def get_current_span_id() -> Optional[str]:
    """获取当前 Span ID"""
    span = trace.get_current_span()
    if span and span.get_span_context().span_id:
        return format(span.get_span_context().span_id, "016x")
    return None
