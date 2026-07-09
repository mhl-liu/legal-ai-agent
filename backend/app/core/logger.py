
"""
结构化日志系统

功能：
1. 结构化 JSON 日志（方便 ELK 采集）
2. 按模块分级别输出
3. 请求级别 trace_id 贯穿
4. 敏感信息脱敏
5. 性能日志（耗时统计）

使用方式：
    from app.core.logger import get_logger, log_performance

    logger = get_logger("agents.intake")
    logger.info("案情分析开始", extra={"session_id": "xxx", "user_id": "yyy"})

    @log_performance("intake_node")
    async def intake_node(state):
        ...
"""
import logging
import json
import time
import sys
import functools
from typing import Optional, Any
from contextvars import ContextVar
from datetime import datetime

# 请求级别的上下文变量
trace_id_var: ContextVar[str] = ContextVar("trace_id", default="")
session_id_var: ContextVar[str] = ContextVar("session_id", default="")
user_id_var: ContextVar[str] = ContextVar("user_id", default="")


# ===== 结构化 JSON Formatter =====

class JSONFormatter(logging.Formatter):
    """JSON 格式日志（适配 ELK Stack）"""

    # 敏感字段脱敏
    SENSITIVE_FIELDS = {"api_key", "password", "token", "secret", "openai_api_key"}

    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
            # 上下文信息
            "trace_id": trace_id_var.get(""),
            "session_id": session_id_var.get(""),
            "user_id": user_id_var.get(""),
        }

        # 附加 extra 字段
        if hasattr(record, "extra_data"):
            extra = record.extra_data
            # 脱敏处理
            for key in list(extra.keys()):
                if key.lower() in self.SENSITIVE_FIELDS:
                    extra[key] = "***REDACTED***"
            log_data["extra"] = extra

        # 异常信息
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_data, ensure_ascii=False)


class ReadableFormatter(logging.Formatter):
    """可读格式（本地开发用）"""

    COLORS = {
        "DEBUG": "\033[36m",     # 青色
        "INFO": "\033[32m",      # 绿色
        "WARNING": "\033[33m",   # 黄色
        "ERROR": "\033[31m",     # 红色
        "CRITICAL": "\033[35m",  # 紫色
    }
    RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        color = self.COLORS.get(record.levelname, "")
        trace = trace_id_var.get("")
        trace_str = f"[{trace[:8]}]" if trace else ""

        msg = (
            f"{color}{record.levelname:<8}{self.RESET} "
            f"{trace_str} "
            f"{record.name} | {record.getMessage()}"
        )

        if hasattr(record, "extra_data") and record.extra_data:
            msg += f" | {record.extra_data}"

        if record.exc_info:
            msg += f"{self.formatException(record.exc_info)}"

        return msg


# ===== Logger 工厂 =====

class StructuredLogger(logging.Logger):
    """增强的 Logger，支持 extra_data"""

    def _log(self, level, msg, args, exc_info=None, extra=None, stack_info=False, **kwargs):
        if extra is None:
            extra = {}
        # 把 extra 数据存到 record 的自定义属性
        extra_data = kwargs.pop("extra_data", None) or extra
        if extra_data:
            extra["extra_data"] = extra_data
        super()._log(level, msg, args, exc_info=exc_info, extra=extra, stack_info=stack_info)

    def info(self, msg, *args, **kwargs):
        if self.isEnabledFor(logging.INFO):
            self._log(logging.INFO, msg, args, **kwargs)

    def debug(self, msg, *args, **kwargs):
        if self.isEnabledFor(logging.DEBUG):
            self._log(logging.DEBUG, msg, args, **kwargs)

    def warning(self, msg, *args, **kwargs):
        if self.isEnabledFor(logging.WARNING):
            self._log(logging.WARNING, msg, args, **kwargs)

    def error(self, msg, *args, **kwargs):
        if self.isEnabledFor(logging.ERROR):
            self._log(logging.ERROR, msg, args, **kwargs)


# 注册自定义 Logger 类
logging.setLoggerClass(StructuredLogger)


def setup_logging(
    level: str = "INFO",
    json_output: bool = False,
    log_file: Optional[str] = None,
):
    """
    初始化日志系统

    Args:
        level: 日志级别
        json_output: 是否输出 JSON 格式（生产环境 True）
        log_file: 日志文件路径（可选）
    """
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, level.upper()))

    # 清除已有 handler
    root_logger.handlers.clear()

    # 控制台输出
    console_handler = logging.StreamHandler(sys.stdout)
    if json_output:
        console_handler.setFormatter(JSONFormatter())
    else:
        console_handler.setFormatter(ReadableFormatter())
    root_logger.addHandler(console_handler)

    # 文件输出（可选）
    if log_file:
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(JSONFormatter())  # 文件始终用 JSON
        root_logger.addHandler(file_handler)

    # 降低第三方库日志级别
    logging.getLogger("uvicorn").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("pymilvus").setLevel(logging.WARNING)
    logging.getLogger("sentence_transformers").setLevel(logging.WARNING)


def get_logger(name: str) -> StructuredLogger:
    """获取模块 Logger"""
    return logging.getLogger(name)


# ===== 性能日志装饰器 =====

def log_performance(node_name: str):
    """
    节点性能日志装饰器

    记录：执行时间、输入/输出摘要、token 消耗

    Usage:
        @log_performance("intake_node")
        async def intake_node(state):
            ...
    """
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            logger = get_logger(f"performance.{node_name}")
            start_time = time.time()

            logger.info(
                f"节点开始执行",
                extra_data={"node": node_name, "phase": "start"},
            )

            try:
                result = await func(*args, **kwargs)
                elapsed = time.time() - start_time

                # 提取 token 信息
                token_usage = {}
                if isinstance(result, dict):
                    token_usage = result.get("token_usage", {})

                logger.info(
                    f"节点执行完成",
                    extra_data={
                        "node": node_name,
                        "phase": "end",
                        "elapsed_ms": round(elapsed * 1000, 2),
                        "token_usage": token_usage,
                    },
                )

                return result

            except Exception as e:
                elapsed = time.time() - start_time
                logger.error(
                    f"节点执行失败: {str(e)}",
                    extra_data={
                        "node": node_name,
                        "phase": "error",
                        "elapsed_ms": round(elapsed * 1000, 2),
                        "error_type": type(e).__name__,
                    },
                    exc_info=True,
                )
                raise

        return wrapper
    return decorator


# ===== 上下文管理 =====

def set_trace_context(trace_id: str, session_id: str = "", user_id: str = ""):
    """设置请求级别的追踪上下文"""
    trace_id_var.set(trace_id)
    if session_id:
        session_id_var.set(session_id)
    if user_id:
        user_id_var.set(user_id)
