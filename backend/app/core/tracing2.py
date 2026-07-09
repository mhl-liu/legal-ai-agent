
"""
链路追踪系统 - 基于 OpenTelemetry

架构：
    App → OTel SDK → OTel Collector → Jaeger (Traces)
                                    → Prometheus (Metrics)
                                    → LangFuse (LLM Traces)

功能：
1. 自动追踪：FastAPI 请求、HTTP 调用、DB 查询
2. 手动追踪：Agent 节点、LLM 调用、检索操作
3. Metrics：Token 消耗、延迟、错误率
4. 与 LangFuse 双写（LLM 专用追踪）

使用方式：
    from app.core.tracing import tracer, track_llm_call, track_retrieval

    # 追踪 Agent 节点
    with tracer.start_as_current_span("intake_node", attributes={"node.type": "agent"}):
        ...

    # 追踪 LLM 调用
    with track_llm_call("case_analysis", model="gpt-oss-120b"):
        response = await llm.chat(...)

    # 追踪检索
    with track_retrieval("statute_search", query="借款纠纷"):
        results = retriever.retrieve(...)
"""
import time
import functools
from typing import Optional, Dict, Any
from contextlib import contextmanager, asynccontextmanager

from opentelemetry import trace, metrics
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader, ConsoleMetricExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.semconv.resource import ResourceAttributes
from opentelemetry.trace import StatusCode, Status
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor


from app.core.logger import get_logger

logger = get_logger("tracing")


# ===== 初始化 =====

def setup_tracing(
    service_name: str = "legal-ai-agent",
    otlp_endpoint: str = "http://otel-collector:4317",
    enable_console: bool = False,
    environment: str = "development",
):
    """
    初始化 OpenTelemetry

    Args:
        service_name: 服务名称
        otlp_endpoint: OTel Collector gRPC 地址
        enable_console: 是否同时输出到控制台（调试用）
        environment: 环境标识
    """
    # 资源标识
    resource = Resource.create({
        ResourceAttributes.SERVICE_NAME: service_name,
        ResourceAttributes.SERVICE_VERSION: "0.2.0",
        ResourceAttributes.DEPLOYMENT_ENVIRONMENT: environment,
        "service.component": "multi-agent",
    })

    # ===== Traces =====
    tracer_provider = TracerProvider(resource=resource)

    # OTLP 导出到 Collector
    try:
        otlp_exporter = OTLPSpanExporter(endpoint=otlp_endpoint, insecure=True)
        tracer_provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
        logger.info(f"OTel Traces → {otlp_endpoint}")
    except Exception as e:
        logger.warning(f"OTel Collector 连接失败，仅使用控制台输出: {e}")
        enable_console = True

    # 控制台输出（调试）
    if enable_console:
        tracer_provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))

    trace.set_tracer_provider(tracer_provider)

    # ===== Metrics =====
    try:
        metric_reader = PeriodicExportingMetricReader(
            OTLPMetricExporter(endpoint=otlp_endpoint, insecure=True),
            export_interval_millis=30000,  # 30s 上报一次
        )
        meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
        metrics.set_meter_provider(meter_provider)
        logger.info(f"OTel Metrics → {otlp_endpoint}")
    except Exception as e:
        logger.warning(f"OTel Metrics 初始化失败: {e}")
        # 降级：使用控制台
        metric_reader = PeriodicExportingMetricReader(ConsoleMetricExporter())
        meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
        metrics.set_meter_provider(meter_provider)

    logger.info(f"✓ OpenTelemetry initialized: service={service_name}, env={environment}")


def instrument_fastapi(app):
    """自动追踪 FastAPI 请求"""
    FastAPIInstrumentor.instrument_app(app)
    logger.info("✓ FastAPI auto-instrumented")


# ===== 获取 Tracer / Meter =====

def get_tracer(name: str = "legal-ai-agent") -> trace.Tracer:
    """获取 Tracer 实例"""
    return trace.get_tracer(name)


def get_meter(name: str = "legal-ai-agent") -> metrics.Meter:
    """获取 Meter 实例"""
    return metrics.get_meter(name)


# 全局 Tracer
tracer = get_tracer()


# ===== 自定义 Metrics =====

_meter = get_meter()

# Token 消耗计数器
token_counter = _meter.create_counter(
    name="llm.tokens.total",
    description="Total LLM tokens consumed",
    unit="tokens",
)

# LLM 调用延迟直方图
llm_duration_histogram = _meter.create_histogram(
    name="llm.call.duration",
    description="LLM call duration in milliseconds",
    unit="ms",
)

# 检索延迟直方图
retrieval_duration_histogram = _meter.create_histogram(
    name="retrieval.duration",
    description="Retrieval operation duration in milliseconds",
    unit="ms",
)

# 节点执行计数器
node_execution_counter = _meter.create_counter(
    name="agent.node.executions",
    description="Agent node execution count",
)

# 错误计数器
error_counter = _meter.create_counter(
    name="agent.errors.total",
    description="Total errors",
)

# 活跃会话数
active_sessions_gauge = _meter.create_up_down_counter(
    name="agent.sessions.active",
    description="Number of active sessions",
)


# ===== 便捷追踪上下文管理器 =====

@contextmanager
def track_llm_call(
    name: str,
    model: str = "unknown",
    temperature: float = 0,
):
    """
    追踪 LLM 调用

    Usage:
        with track_llm_call("intake_analysis", model="gpt-oss-120b") as span:
            response = await llm.chat(messages)
            span.set_attribute("llm.tokens.prompt", response.token_usage.prompt_tokens)
            span.set_attribute("llm.tokens.completion", response.token_usage.completion_tokens)
    """
    with tracer.start_as_current_span(
        name,
        attributes={
            "span.kind": "llm",
            "llm.model": model,
            "llm.temperature": temperature,
        },
    ) as span:
        start = time.time()
        try:
            yield span
            span.set_status(Status(StatusCode.OK))
        except Exception as e:
            span.set_status(Status(StatusCode.ERROR, str(e)))
            span.record_exception(e)
            error_counter.add(1, {"error.type": type(e).__name__, "node": name})
            raise
        finally:
            duration_ms = (time.time() - start) * 1000
            span.set_attribute("llm.duration_ms", duration_ms)
            llm_duration_histogram.record(duration_ms, {"model": model, "operation": name})


@contextmanager
def track_retrieval(
    name: str,
    query: str = "",
    retrieval_type: str = "hybrid",
):
    """
    追踪检索操作

    Usage:
        with track_retrieval("statute_search", query="借款纠纷") as span:
            results = retriever.retrieve(query)
            span.set_attribute("retrieval.results_count", len(results))
    """
    with tracer.start_as_current_span(
        name,
        attributes={
            "span.kind": "retrieval",
            "retrieval.type": retrieval_type,
            "retrieval.query": query[:200],
        },
    ) as span:
        start = time.time()
        try:
            yield span
            span.set_status(Status(StatusCode.OK))
        except Exception as e:
            span.set_status(Status(StatusCode.ERROR, str(e)))
            span.record_exception(e)
            error_counter.add(1, {"error.type": "retrieval_error", "node": name})
            raise
        finally:
            duration_ms = (time.time() - start) * 1000
            span.set_attribute("retrieval.duration_ms", duration_ms)
            retrieval_duration_histogram.record(duration_ms, {"type": retrieval_type})


@contextmanager
def track_node(name: str, node_type: str = "agent"):
    """
    追踪 Agent 节点执行

    Usage:
        with track_node("intake_node") as span:
            result = await intake_node(state)
            span.set_attribute("intake.score", result["intake_score"])
    """
    with tracer.start_as_current_span(
        name,
        attributes={
            "span.kind": "agent_node",
            "node.name": name,
            "node.type": node_type,
        },
    ) as span:
        start = time.time()
        node_execution_counter.add(1, {"node": name})
        try:
            yield span
            span.set_status(Status(StatusCode.OK))
        except Exception as e:
            span.set_status(Status(StatusCode.ERROR, str(e)))
            span.record_exception(e)
            error_counter.add(1, {"error.type": type(e).__name__, "node": name})
            raise
        finally:
            duration_ms = (time.time() - start) * 1000
            span.set_attribute("node.duration_ms", duration_ms)


# ===== 装饰器版本 =====

def traced_node(name: str):
    """
    节点追踪装饰器

    Usage:
        @traced_node("intake_node")
        async def intake_node(state):
            ...
    """
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            with track_node(name):
                return await func(*args, **kwargs)
        return wrapper
    return decorator


def traced_llm(name: str, model: str = "unknown"):
    """LLM 调用追踪装饰器"""
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            with track_llm_call(name, model=model):
                return await func(*args, **kwargs)
        return wrapper
    return decorator


# ===== LangFuse 双写（可选）=====

class LangFuseExporter:
    """
    将 OTel Span 同步到 LangFuse

    LangFuse 对 LLM 追踪有更好的可视化（prompt/response 对比、cost 统计等）
    OTel 负责通用追踪，LangFuse 负责 LLM 专项追踪
    """

    def __init__(self):
        self._client = None

    @property
    def client(self):
        if self._client is None:
            try:
                from langfuse import Langfuse
                self._client = Langfuse()
                logger.info("✓ LangFuse connected")
            except Exception as e:
                logger.debug(f"LangFuse not available: {e}")
        return self._client

    def trace_llm_call(
        self,
        trace_id: str,
        name: str,
        model: str,
        input_messages: list,
        output: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        duration_ms: float = 0,
        metadata: dict = None,
    ):
        """记录一次 LLM 调用到 LangFuse"""
        if not self.client:
            return

        try:
            trace = self.client.trace(id=trace_id)
            trace.generation(
                name=name,
                model=model,
                input=input_messages,
                output=output,
                usage={
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                },
                metadata=metadata or {},
            )
        except Exception as e:
            logger.debug(f"LangFuse export failed: {e}")

    def flush(self):
        if self.client:
            self.client.flush()


# 全局 LangFuse 导出器
langfuse_exporter = LangFuseExporter()


"""
Prometheus Metrics 端点

暴露 /metrics 供 Prometheus 抓取。
OTel Metrics 通过 Collector 推送，这里额外暴露一些应用级指标。

注册到 FastAPI：
    from app.api.metrics_routes import router as metrics_router
    app.include_router(metrics_router)
"""
from fastapi import APIRouter
from prometheus_client import (
    Counter, Histogram, Gauge, Info,
    generate_latest, CONTENT_TYPE_LATEST,
)
from fastapi.responses import Response

router = APIRouter(tags=["metrics"])


# ===== 应用级 Metrics（Prometheus 原生格式）=====

# 请求计数
REQUEST_COUNT = Counter(
    "legal_ai_requests_total",
    "Total requests",
    ["method", "endpoint", "status"],
)

# 会话计数
SESSION_COUNT = Counter(
    "legal_ai_sessions_total",
    "Total sessions created",
    ["source"],  # websocket / api / mcp
)

# LLM Token 消耗
LLM_TOKENS = Counter(
    "legal_ai_llm_tokens_total",
    "Total LLM tokens consumed",
    ["model", "node"],
)

# LLM 调用延迟
LLM_LATENCY = Histogram(
    "legal_ai_llm_latency_seconds",
    "LLM call latency",
    ["model", "node"],
    buckets=[0.5, 1, 2, 5, 10, 30, 60],
)

# 检索延迟
RETRIEVAL_LATENCY = Histogram(
    "legal_ai_retrieval_latency_seconds",
    "Retrieval latency",
    ["type"],  # vector / bm25 / hybrid
    buckets=[0.1, 0.5, 1, 2, 5],
)

# 活跃 WebSocket 连接
ACTIVE_CONNECTIONS = Gauge(
    "legal_ai_active_connections",
    "Active WebSocket connections",
)

# 案情评分分布
INTAKE_SCORE = Histogram(
    "legal_ai_intake_score",
    "Intake scoring distribution",
    buckets=[20, 40, 60, 70, 80, 85, 90, 95, 100],
)

# 检索结果数量
RETRIEVAL_RESULTS = Histogram(
    "legal_ai_retrieval_results_count",
    "Number of retrieval results",
    ["type"],  # statutes / cases
    buckets=[0, 1, 3, 5, 10, 20],
)

# 服务信息
SERVICE_INFO = Info(
    "legal_ai_service",
    "Service information",
)
SERVICE_INFO.info({
    "version": "0.2.0",
    "phase": "4",
    "llm_provider": "groq",
})


@router.get("/metrics")
async def prometheus_metrics():
    """Prometheus 抓取端点"""
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )


@router.get("/metrics/summary")
async def metrics_summary():
    """人类可读的指标摘要（调试用）"""
    return {
        "service": "legal-ai-agent",
        "version": "0.2.0",
        "active_connections": ACTIVE_CONNECTIONS._value.get(),
    }


