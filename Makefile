# ============================================================
# Legal AI Agent - 快捷命令
# ============================================================

.PHONY: help up down logs restart verify clean

.DEFAULT_GOAL := help

help: ## 显示所有命令
	@echo ""
	@echo "  Legal AI Agent"
	@echo "  =============="
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'
	@echo ""

up: ## 一键启动所有服务
	docker-compose -f docker-compose.dev.yml up -d
	@echo ""
	@echo "⏳ 等待服务就绪..."
	@echo "   (首次启动需要构建镜像 + 下载模型，约 5-10 分钟)"
	@echo ""
	@echo "   查看进度: make logs"
	@echo "   验证状态: make verify"

up-build: ## 重新构建并启动（代码/依赖变更后用）
	docker-compose -f docker-compose.dev.yml up -d --build
	@echo "✅ 重新构建完成"

down: ## 停止所有服务
	docker-compose -f docker-compose.dev.yml down
	@echo "✅ 所有服务已停止"

reset: ## 停止并清除所有数据
	docker-compose -f docker-compose.dev.yml down -v
	@echo "✅ 所有服务已停止，数据已清除"

logs: ## 查看后端日志
	docker-compose -f docker-compose.dev.yml logs -f backend

logs-all: ## 查看所有服务日志
	docker-compose -f docker-compose.dev.yml logs -f

ps: ## 查看服务状态
	docker-compose -f docker-compose.dev.yml ps

restart: ## 重启后端（代码改动后不需要，会自动热更新）
	docker-compose -f docker-compose.dev.yml restart backend
	@echo "✅ 后端已重启"

verify: ## 验证所有服务连通性
	@echo "⏳ 等待后端就绪..."
	@sleep 5
	docker-compose -f docker-compose.dev.yml exec backend python scripts/verify_step1.py

shell: ## 进入后端容器 shell
	docker-compose -f docker-compose.dev.yml exec backend bash

index: ## 构建法条索引（Step 3 之后用）
	docker-compose -f docker-compose.dev.yml exec backend python -m scripts.index_laws

clean: ## 清理 Docker 构建缓存
	docker system prune -f
	@echo "✅ 已清理"