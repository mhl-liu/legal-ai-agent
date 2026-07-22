"""
配置管理 - 从环境变量加载所有配置
"""
from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    """应用配置，优先读取环境变量，其次读取 .env.local 文件"""

    # --- 应用 ---
    environment: str = "development"
    log_level: str = "debug"
    app_debug: bool = True
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:8080"


    # ============================================================
    # LLM 配置
    # ============================================================

    # 默认 Provider
    llm_default_provider: str = "custom"

    # --- Provider: Groq ---
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "llama-3.3-70b-versatile"

    # --- Provider: OpenAI (ChatGPT) ---
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o"

    # --- Provider: Anthropic (Claude) ---
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-20250514"

    # --- Provider: Ollama (本地) ---
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:14b"

    # --- Provider: stepfun (自训练模型) ---
    stepfun_llm_url: str = "https://api.stepfun.com/v1"
    stepfun_llm_api_key: str = ""
    stepfun_llm_model: str = "step-3.5-flash"


    # --- Provider: Custom (本地微调模型) ---
    custom_llm_url: str = "http://localhost:8000/v1"
    custom_llm_api_key: str = "EMPTY"
    custom_llm_model: str = "/workspace/legal_finetune/models/Qwen2.5-7B-Legal-Expert"

    # ============================================================
    # Agent 级别模型分配
    # ============================================================
    agent_intake_provider: Optional[str] = None
    agent_intake_model: Optional[str] = None

    agent_statute_provider: Optional[str] = None
    agent_statute_model: Optional[str] = None

    agent_case_provider: Optional[str] = None
    agent_case_model: Optional[str] = None

    agent_document_provider: Optional[str] = None
    agent_document_model: Optional[str] = None

    agent_scoring_provider: Optional[str] = None
    agent_scoring_model: Optional[str] = None

    agent_summary_provider: Optional[str] = None
    agent_summary_model: Optional[str] = None

    # ============================================================
    # 网络代理
    # ============================================================
    http_proxy: Optional[str] = None
    https_proxy: Optional[str] = None
    no_proxy: str = "hf-mirror.com,localhost,127.0.0.1,postgres,redis,milvus,rabbitmq"

    # ============================================================
    # 镜像源
    # ============================================================
    # hf_endpoint: str = "https://hf-mirror.com"
    pip_index_url: str = "https://pypi.tuna.tsinghua.edu.cn/simple"

    # --- Embedding ---
    embedding_model: str = "models/bge-base-zh-v1.5"
    rerank_model_path: str = "/app/models/bge-reranker-v2-m3"
    # --- PostgreSQL ---
    database_url: str = "postgresql://legal_ai:legal_ai_dev@localhost:5433/legal_ai_db"

    # --- Redis ---
    redis_url: str = "redis://localhost:6379/0"

    # --- Milvus ---
    milvus_host: str = "legal-ai-milvus"
    milvus_port: int = 19530

    # --- RabbitMQ ---
    rabbitmq_url: str = "amqp://legal_ai:legal_ai_dev@localhost:5672/"

    # --- 认证 ---
    auth_disabled: bool = True
    jwt_secret: str = "dev-secret-key-change-in-production"

    @property
    def cors_origins_list(self) -> list[str]:
        # 按逗号分割，去除空值、空格
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]



    def get_agent_config(self, agent_name: str) -> dict:
        """
        获取指定 Agent 的 LLM 配置

        Args:
            agent_name: "intake" | "statute" | "case" | "document" | "scoring" | "summary" | "default"

        Returns:
            {"provider": "groq", "model": "...", "api_key": "...", "base_url": "..."}
        """
        if agent_name == "default":
            provider = self.llm_default_provider
            model = self._get_provider_default_model(provider)
        else:
            # 尝试获取 Agent 专属配置
            provider_attr = f"agent_{agent_name}_provider"
            model_attr = f"agent_{agent_name}_model"

            provider = getattr(self, provider_attr, None) or self.llm_default_provider
            model = getattr(self, model_attr, None) or self._get_provider_default_model(provider)

        connection = self._get_provider_connection(provider)

        return {
            "provider": provider,
            "model": model,
            **connection,
        }

    def _get_provider_default_model(self, provider: str) -> str:
        """获取 Provider 的默认模型"""
        mapping = {
            "groq": self.groq_model,
            "openai": self.openai_model,
            "anthropic": self.anthropic_model,
            "ollama": self.ollama_model,
            "stepfun": self.stepfun_llm_model,
            "custom": self.custom_llm_model,
        }
        return mapping.get(provider, self.groq_model)

    def _get_provider_connection(self, provider: str) -> dict:
        """获取 Provider 的连接信息"""
        if provider == "groq":
            return {"api_key": self.groq_api_key, "base_url": self.groq_base_url}
        elif provider == "openai":
            return {"api_key": self.openai_api_key, "base_url": self.openai_base_url}
        elif provider == "anthropic":
            return {"api_key": self.anthropic_api_key, "base_url": None}
        elif provider == "ollama":
            return {"api_key": "ollama", "base_url": self.ollama_base_url}
        elif provider == "stepfun":
            return {"api_key": self.stepfun_llm_api_key, "base_url": self.stepfun_llm_url}
        elif provider == "custom":
            return {"api_key": self.custom_llm_api_key, "base_url": self.custom_llm_url}
        else:
            raise ValueError(f"Unknown provider: {provider}")

    class Config:
        env_file = ".env.docker"
        env_file_encoding = "utf-8"
        case_sensitive = False


# 全局单例
settings = Settings()
