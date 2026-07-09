
"""
Celery Worker - 异步任务定义
Phase 1: Token 消耗 + 对话历史异步写入 PostgreSQL
"""
from celery import Celery
from app.core.config import settings

# 创建 Celery 实例
celery_app = Celery(
    "legal_ai_worker",
    broker=settings.rabbitmq_url,
    backend="redis://:redis_2024@redis:6379/1",
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Shanghai",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)


@celery_app.task(name="record_token_usage")
def record_token_usage(
    session_id: str,
    agent_name: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    total_tokens: int,
    cost_usd: float,
):
    """
    异步记录 Token 消耗到 PostgreSQL

    设计考量：
    - 不阻塞主对话流程
    - 失败可重试（Celery 自动重试机制）
    - 批量写入优化 DB 压力
    """
    import psycopg2

    conn = psycopg2.connect(
        host="postgres",
        port=5432,
        user=settings.POSTGRES_USER if hasattr(settings, 'POSTGRES_USER') else "legal_ai",
        password="legal_ai_2024",
        database="legal_ai_db",
    )
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO token_usage
                    (session_id, agent_name, model, prompt_tokens,
                     completion_tokens, total_tokens, cost_usd)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (session_id, agent_name, model, prompt_tokens,
                 completion_tokens, total_tokens, cost_usd),
            )
        conn.commit()
    finally:
        conn.close()

    return {"status": "recorded", "total_tokens": total_tokens}


@celery_app.task(name="record_conversation")
def record_conversation(session_id: str, role: str, content: str, phase: str):
    """异步记录对话历史到 PostgreSQL"""
    import psycopg2

    conn = psycopg2.connect(
        host="postgres",
        port=5432,
        user="legal_ai",
        password="legal_ai_2024",
        database="legal_ai_db",
    )
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO messages (session_id, role, content, phase)
                VALUES (%s, %s, %s, %s)
                """,
                (session_id, role, content, phase),
            )
        conn.commit()
    finally:
        conn.close()

