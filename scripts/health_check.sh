
# ================================================================
# 📄 文件: scripts/health_check.sh
# 📍 路径: ./scripts/health_check.sh
# 说明: 一键健康检查脚本
# ================================================================

#!/bin/bash
set -e

echo "🔍 法律智能客服 - 服务健康检查"
echo "================================"

# 颜色定义
GREEN='\033[0;32m'
RED='\033[0;31m'
NC='\033[0m'

check_service() {
    local name=$1
    local cmd=$2
    if eval "$cmd" > /dev/null 2>&1; then
        echo -e "  ${GREEN}✅${NC} $name"
    else
        echo -e "  ${RED}❌${NC} $name"
    fi
}

echo ""
echo "📦 基础设施服务:"
check_service "PostgreSQL" "docker exec legal-ai-agent-postgres-1 pg_isready -U legal_ai"
check_service "Redis" "docker exec legal-ai-agent-redis-1 redis-cli -a redis_2024 ping"
check_service "RabbitMQ" "curl -sf http://localhost:15672 > /dev/null"
check_service "Milvus" "curl -sf http://localhost:9091/healthz > /dev/null"
check_service "MinIO" "curl -sf http://localhost:9001 > /dev/null"

echo ""
echo "🚀 应用服务:"
check_service "Backend API" "curl -sf http://localhost:8000/health"
check_service "Frontend" "curl -sf http://localhost:3000"

echo ""
echo "📊 API 响应:"
HEALTH=$(curl -sf http://localhost:8000/health 2>/dev/null)
if [ ! -z "$HEALTH" ]; then
    echo "  $HEALTH"
fi

echo ""
echo "================================"
echo "🌐 访问地址:"
echo "  前端:     http://localhost:3000"
echo "  后端API:  http://localhost:8000/docs"
echo "  RabbitMQ: http://localhost:15672 (legal_ai/rabbitmq_2024)"
echo "  MinIO:    http://localhost:9001 (minioadmin/minioadmin)"
echo "================================"

