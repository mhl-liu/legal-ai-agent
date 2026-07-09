"""
Step 1 验证脚本

运行方式: cd backend && python scripts/verify_step1.py

验证内容:
1. FastAPI /health 端点
2. PostgreSQL 连接
3. Redis 连接
4. Milvus 连接
5. RabbitMQ 连接
"""
import asyncio
import httpx
import sys


async def check_fastapi():
    """检查 FastAPI 是否启动"""
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get("http://localhost:8000/health", timeout=5)
            if resp.status_code == 200:
                data = resp.json()
                print(f"  ✅ FastAPI: {data['status']} (v{data['version']})")
                return True
            else:
                print(f"  ❌ FastAPI: HTTP {resp.status_code}")
                return False
    except Exception as e:
        print(f"  ❌ FastAPI: {e}")
        return False


async def check_postgres():
    """检查 PostgreSQL 连接"""
    try:
        import asyncpg
        conn = await asyncpg.connect(
            "postgresql://legal_ai:legal_ai_dev@legal-ai-postgres:5433/legal_ai_db"
        )
        version = await conn.fetchval("SELECT version()")
        await conn.close()
        print(f"  ✅ PostgreSQL: {version[:30]}...")
        return True
    except Exception as e:
        print(f"  ❌ PostgreSQL: {e}")
        return False


async def check_redis():
    """检查 Redis 连接"""
    try:
        import redis.asyncio as aioredis
        r = aioredis.from_url("redis://legal-ai-redis:6379/0")
        pong = await r.ping()
        await r.close()
        print(f"  ✅ Redis: ping={pong}")
        return True
    except Exception as e:
        print(f"  ❌ Redis: {e}")
        return False


async def check_milvus():
    """检查 Milvus 连接"""
    try:
        from pymilvus import connections
        connections.connect(alias="default", host="localhost", port="19530")
        from pymilvus import utility
        # 简单调用验证连接
        utility.list_collections()
        connections.disconnect("default")
        print(f"  ✅ Milvus: connected (port 19530)")
        return True
    except Exception as e:
        print(f"  ❌ Milvus: {e}")
        return False


async def check_rabbitmq():
    """检查 RabbitMQ 连接"""
    try:
        async with httpx.AsyncClient() as client:
            # 通过管理 API 检查
            resp = await client.get(
                "http://localhost:15672/api/overview",
                auth=("legal_ai", "legal_ai_dev"),
                timeout=5,
            )
            if resp.status_code == 200:
                data = resp.json()
                print(f"  ✅ RabbitMQ: {data['rabbitmq_version']} ({data['cluster_name']})")
                return True
            else:
                print(f"  ❌ RabbitMQ: HTTP {resp.status_code}")
                return False
    except Exception as e:
        print(f"  ❌ RabbitMQ: {e}")
        return False


async def main():
    print("\n" + "=" * 50)
    print("  Legal AI Agent - Step 1 验证")
    print("=" * 50 + "\n")

    results = []

    print("📡 检查服务连通性:\n")
    results.append(await check_fastapi())
    results.append(await check_postgres())
    results.append(await check_redis())
    results.append(await check_milvus())
    results.append(await check_rabbitmq())

    print("\n" + "-" * 50)
    passed = sum(results)
    total = len(results)
    print(f"\n  结果: {passed}/{total} 通过")

    if passed == total:
        print("  🎉 Step 1 全部通过！可以进入 Step 2\n")
    else:
        print("  ⚠️  部分服务未通过，请检查 Docker 容器状态\n")
        print("  提示: docker-compose -f docker-compose.dev.yml ps\n")

    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    asyncio.run(main())