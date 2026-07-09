"""
结构化日志模块

特点：
1. JSON 格式输出（生产环境，方便 ELK 采集）
2. 彩色可读输出（开发环境）
3. 自动附带 trace_id, span_id（和 OTel 关联）
4. 支持上下文字段（session_id, user_id, agent_name 等）

Usage:
    from app.core.logging import get_logger

    logger = get_logger("intake_agent")
    logger.info("案情采集完成", score=85, session_id="xxx")
    logger.error("LLM 调用失败", error=str(e), model="llama-3.3-70b")
"""
import logging
import json
import sys
from datetime import datetime, timezone
from typing import Any, Optional
from contextvars import ContextVar

from app.core.config import settings


# ============================================================
# 上下文变量（跨异步任务传递）
# ============================================================
_trace_id_var: ContextVar[Optional[str]] = ContextVar("trace_id", default=None)
_session_id_var: ContextVar[Optional[str]] = ContextVar("session_id", default=None)
_user_id_var: ContextVar[Optional[str]] = ContextVar("user_id", default=None)


def set_context(
    trace_id: Optional[str] = None,
    session_id: Optional[str] = None,
    user_id: Optional[str] = None,
):
    """设置日志上下文（在请求入口处调用）"""
    if trace_id:
        _trace_id_var.set(trace_id)
    if session_id:
        _session_id_var.set(session_id)
    if user_id:
        _user_id_var.set(user_id)


def clear_context():
    """清除日志上下文"""
    _trace_id_var.set(None)
    _session_id_var.set(None)
    _user_id_var.set(None)


# ============================================================
# JSON Formatter（生产环境）
# ============================================================
class JSONFormatter(logging.Formatter):
    """JSON 格式日志，方便 ELK/CloudWatch 采集"""

    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            # 上下文
            "trace_id": _trace_id_var.get(),
            "session_id": _session_id_var.get(),
            "user_id": _user_id_var.get(),
            # 代码位置
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }

        # 附加自定义字段（通过 extra 传入）
        if hasattr(record, "extra_fields"):
            log_data.update(record.extra_fields)

        # 异常信息
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)

        # 移除 None 值
        log_data = {k: v for k, v in log_data.items() if v is not None}

        return json.dumps(log_data, ensure_ascii=False)


# ============================================================
# Console Formatter（开发环境，彩色可读）
# ============================================================
class ConsoleFormatter(logging.Formatter):
    """开发环境彩色输出"""

    COLORS = {
        "DEBUG": "\033[36m",     # 青色
        "INFO": "\033[32m",      # 绿色
        "WARNING": "\033[33m",   # 黄色
        "ERROR": "\033[31m",     # 红色
        "CRITICAL": "\033[35m",  # 紫色
    }
    RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        color = self.COLORS.get(record.levelname, self.RESET)
        time_str = datetime.now().strftime("%H:%M:%S")

        # 基本信息
        msg = f"{color}{time_str} [{record.levelname:5s}]{self.RESET} {record.name}: {record.getMessage()}"

        # 附加字段
        if hasattr(record, "extra_fields") and record.extra_fields:
            fields_str = " ".join(f"{k}={v}" for k, v in record.extra_fields.items())
            msg += f" {color}| {fields_str}{self.RESET}"

        # 上下文
        trace_id = _trace_id_var.get()
        session_id = _session_id_var.get()
        if trace_id or session_id:
            ctx_parts = []
            if trace_id:
                ctx_parts.append(f"trace={trace_id[:8]}")
            if session_id:
                ctx_parts.append(f"session={session_id[:8]}")
            msg += f" \033[90m[{', '.join(ctx_parts)}]\033[0m"

        # 异常
        if record.exc_info:
            msg += "\n" + self.formatException(record.exc_info)

        return msg


# ============================================================
# 自定义 Logger 类（支持 kwargs 作为额外字段）
# ============================================================
class StructuredLogger:
    """
    结构化 Logger 包装器

    支持直接传 kwargs 作为日志字段：
        logger.info("评分完成", score=85, session_id="xxx")
    """

    def __init__(self, logger: logging.Logger):
        self._logger = logger

    def _log(self, level: int, msg: str, **kwargs):
        """内部日志方法"""
        # 把 kwargs 作为 extra_fields 传入
        extra = {"extra_fields": kwargs} if kwargs else {"extra_fields": {}}
        self._logger.log(level, msg, extra=extra)

    def debug(self, msg: str, **kwargs):
        self._log(logging.DEBUG, msg, **kwargs)

    def info(self, msg: str, **kwargs):
        self._log(logging.INFO, msg, **kwargs)

    def warning(self, msg: str, **kwargs):
        self._log(logging.WARNING, msg, **kwargs)

    def error(self, msg: str, exc_info=None, **kwargs):
        extra = {"extra_fields": kwargs} if kwargs else {"extra_fields": {}}
        self._logger.log(logging.ERROR, msg, extra=extra, exc_info=exc_info)

    def critical(self, msg: str, exc_info=None, **kwargs):
        extra = {"extra_fields": kwargs} if kwargs else {"extra_fields": {}}
        self._logger.log(logging.CRITICAL, msg, extra=extra, exc_info=exc_info)


# ============================================================
# Logger 工厂
# ============================================================
_loggers: dict = {}


def get_logger(name: str) -> StructuredLogger:
    """
    获取 Logger 实例

    Args:
        name: Logger 名称（通常是模块名，如 "intake_agent", "retriever", "llm"）

    Returns:
        StructuredLogger 实例

    Usage:
        logger = get_logger("intake_agent")
        logger.info("开始采集案情", session_id="abc123")
        logger.error("LLM 调用失败", error="timeout", model="llama-3.3-70b")
    """
    if name in _loggers:
        return _loggers[name]

    # 创建底层 logger
    logger = logging.getLogger(f"legal_ai.{name}")
    logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))

    # 避免重复添加 handler
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)

        # 根据环境选择 Formatter
        if settings.environment == "production":
            handler.setFormatter(JSONFormatter())
        else:
            handler.setFormatter(ConsoleFormatter())

        logger.addHandler(handler)
        logger.propagate = False  # 不传播到 root logger

    structured = StructuredLogger(logger)
    _loggers[name] = structured
    return structured
