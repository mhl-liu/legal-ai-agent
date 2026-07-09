#!/bin/bash
# ============================================================
# Legal AI Agent - 国内环境安装脚本
# ============================================================
# 使用方式: cd backend && bash install.sh
# ============================================================

set -e

echo "🚀 Legal AI Agent - 安装依赖"
echo "   使用国内镜像加速下载"
echo ""

# 1. 设置镜像
export HF_ENDPOINT=https://hf-mirror.com
       PIP_MIRROR="-i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn"

# 2. 创建虚拟环境（如果不存在）
if [ ! -d "venv" ]; then
    echo "📦 创建虚拟环境..."
    python3 -m venv venv
fi

source venv/bin/activate

# 3. 升级 pip
echo "📦 升级 pip..."
pip install --upgrade pip $PIP_MIRROR

# 4. 先装 PyTorch CPU 版本（避免下载 CUDA 版本）
echo "📦 安装 PyTorch (CPU only, ~200MB)..."
pip install torch --index-url https://download.pytorch.org/whl/cpu

# 5. 安装其他依赖
echo "📦 安装项目依赖..."
pip install -r requirements.txt $PIP_MIRROR

# 6. 下载 Embedding 模型（约 400MB）
echo "📦 下载 Embedding 模型 (bge-base-zh-v1.5)..."
python -c "
from sentence_transformers import SentenceTransformer
import os
os.environ['HF_ENDPOINT'] = 'https://hf-mirror.com'
print('  下载中，请稍候...')
model = SentenceTransformer('BAAI/bge-base-zh-v1.5')
print('  ✅ 模型下载完成')
"

echo ""
echo "✅ 全部安装完成！"
echo ""
echo "下一步："
echo "  1. 启动中间件: cd .. && make infra-up"
echo "  2. 启动后端:   make dev"
echo "  3. 验证:       make verify"
