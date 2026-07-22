# 法律智能客服 AI Agent — 项目报告
demo视频地址： https://www.bilibili.com/video/BV1uogy6uEQJ/?spm_id_from=333.1387.list.card_archive.click&vd_source=d20022f10cfb46ac4bcb50184c00b387
## 一、项目概述

Legal AI Agent 是一个面向法律咨询场景的多阶段智能对话系统。系统以 **LangGraph 状态机** 为核心，将法律咨询流程拆分为 11 个可控节点，覆盖从案情采集、法条检索、案例匹配、文书生成到质量评分的完整链路。前端采用 Vue 3 + TypeScript 构建单页应用，通过 WebSocket 与后端实时交互，支持流式输出、人机确认（HITL）和动态流程定制。

项目采用 **微服务友好** 的容器化部署架构（Docker Compose），后端基于 FastAPI，数据库使用 PostgreSQL，向量检索依赖 Milvus，缓存与 BM25 索引持久化使用 Redis，异步任务通过 Celery + RabbitMQ 处理。

---

## 二、核心功能

### 1. 智能案情采集（Intake）
- 多轮对话追问，基于 LLM 自动识别缺失信息并生成追问问题
- 内置评分机制（阈值 70 分），评分达标或达到最大追问轮次后自动进入确认环节
- 自动生成结构化案情摘要（案件类型、关键事实、当事人、缺失信息）
- 幂等守卫：graph resume 时自动跳过已完成的采集

### 2. 法条检索（Statute Retrieval）
- 混合检索管线：语义检索（Milvus IVF_FLAT）+ BM25 关键词检索 + RRF 融合
- LLM 生成多角度检索 query，自动去重
- 相关度过滤（阈值 0.7） + 用户可手动增删法条
- 检索结果持久化到 Redis（BM25 索引自动恢复）

### 3. 案例检索（Case Search）
- 基于向量的相似案例匹配（CaseVectorStore）
- LLM 评估案例相关性，输出相似点、差异点、参考价值
- 支持用户排除案例、补充检索、跳过阶段

### 4. 法律文书生成（Document Generation）
- 统一生成法律意见书，内置 4 种文书模板（法律意见书、起诉状、答辩状、律师函）
- 融合案情摘要 + 法条 + 参考案例生成高质量文书
- LLM-as-Judge 质量评分（5 维度：法律准确性、结构、实用性、语言、风险覆盖）
- 评分不达标自动重试并附带改进反馈（最多 2 轮）

### 5. 人机确认（Human-in-the-Loop）
- 4 个显式确认点：案情摘要确认、法条确认、案例确认、文书确认
- 支持 approve / reject / remove / add / skip / change_type 等操作
- 基于游标（cursor）的意图解析，避免 graph 重跑时重复消费消息

### 6. 动态流程定制（Dynamic Workflow）
- 前端节点组选择器：用户可在创建会话时勾选要执行的阶段
- 运行时支持 `toggle_plan` 在允许的阶段窗口修改执行计划
- 软依赖警告：如选择文书生成但未选法条检索，系统给出提示但不阻止

### 7. 记忆系统（Memory）
- 三层记忆架构：短期（Redis 会话状态）、中期（Embedding 语义检索历史）、长期（用户画像 + 模式学习）
- 会话摘要归档，支持跨会话上下文感知

### 8. 多模态接入（A2A Protocol）
- 实现 Agent-to-Agent JSON-RPC + SSE 协议
- 支持外部系统通过标准接口调用法律咨询能力

---

## 三、技术创新点

### 1. Plan-Aware 条件路由
摒弃传统 DAG 固定拓扑，引入 `session_plan`（用户选择的执行计划）作为路由依据。每个条件边（conditional edge）根据 plan 动态决定是否跳转，实现"用户选什么就跑什么"的灵活流程控制，同时保证未选阶段的幂等透传。

### 2. 无 Interrupt 的 HITL 实现
LangGraph 原生 `interrupt` 在分布式部署下存在状态同步问题。项目创新性地采用 **游标 + END 路由** 方案：确认节点达到后路由到 END，graph resume 时从顶部重跑但通过 `*_confirmed` 标志实现幂等透传。用户意图解析通过 `*_confirm_cursor`（记录首次展示确认框时的用户消息数）精确区分"首次到达"和"用户新回复"。

### 3. 防御性 JSON 解析
针对 Groq / StepFun 等推理模型在 `json_mode` 下返回空内容或非标准 JSON 的问题，实现了三层解析策略：
- 直接 `json.loads`
- 提取 Markdown code block 中的 JSON
- 提取首尾 `{` `}` 之间的内容

配合 LLM 降级重试（去掉 `json_mode` 后重试）和上下文截断重试，确保结构化输出不中断流程。

### 4. Reasoning Content 回退
推理模型（如 StepFun reasoning、o1、deepseek-reasoner）可能将答案放在 `reasoning_content` 字段而 `content` 为空。`OpenAIProvider` 自动检测并回退，保证非空输出。

### 5. 线程安全的本地模型推理
`SentenceTransformer.encode()` 和 `CrossEncoder.predict()` 使用 `asyncio.Lock` + `asyncio.to_thread` 包装，避免多并发请求导致 C++ 层 segfault。

### 6. RRF 混合检索
语义检索（Milvus）与 BM25 关键词检索结果通过 Reciprocal Rank Fusion 合并，权重可配置（默认 0.6 语义 / 0.4 BM25），兼顾语义理解和关键词匹配。

---

## 四、DGX Spark 部署与模型微调

### 1. 硬件环境
- **服务器**: DGX Spark（NVIDIA GPU 集群）
- **模型**: Qwen2.5-7B-Legal-Expert
- **服务框架**: vLLM（OpenAI 兼容 API 服务）
- **启动方式**:
  ```bash
  vllm serve /workspace/legal_finetune/models/Qwen2.5-7B-Legal-Expert \
    --port 8000 \
    --host 0.0.0.0 \
    --api-key EMPTY
  ```

### 2. 微调方案
- **基座模型**: Qwen2.5-7B-Instruct
- **训练数据**: 法律咨询对话数据集（案情采集 + 法条检索 + 文书生成 triplet）
- **微调方法**: LoRA / QLoRA（低秩适配，7B 模型全量微调显存可控）
- **输出**: `/workspace/legal_finetune/models/Qwen2.5-7B-Legal-Expert`

### 3. 项目接入方式
项目通过 **custom provider** 接入本地微调模型，无需修改任何业务代码：

```python
# .env.docker
LLM_DEFAULT_PROVIDER=custom
CUSTOM_LLM_URL=http://host.docker.internal:8000/v1
CUSTOM_LLM_MODEL=/workspace/legal_finetune/models/Qwen2.5-7B-Legal-Expert
```

`OpenAIProvider` 直接复用，因为 vLLM 提供标准 OpenAI 兼容的 `/v1/chat/completions` 接口。

---

## 五、成本效益分析

### 1. Token 预算对比

| 方案 | 模型 | 单次咨询 Token 消耗 | 单次成本 | 月成本（1万次咨询） |
|------|------|---------------------|---------|-------------------|
| Groq Cloud | llama-3.3-70b | ~12,000 | $0.0006 | $60 |
| StepFun Cloud | step-3.5-flash | ~10,000 | $0.0003 | $30 |
| **DGX Spark 本地** | **Qwen2.5-7B** | **~8,000** | **$0** | **$0** |

### 2. 接入本地模型后的收益
- **零 API 调用成本**: 完全消除 Groq / StepFun 的 per-token 费用
- **低延迟**: 本地 GPU 推理延迟 < 500ms（vs 云端 2-5s）
- **数据隐私**: 案情数据不出内网，满足法律行业合规要求
- **无速率限制**: 不再受 Groq 免费层 RPM/TPM 限制，支持高并发
- **可定制**: 模型已针对法律场景微调，JSON 输出服从性和法律专业度更高

### 3. 成本构成变化
接入本地模型后，主要成本转为基础设施（DGX Spark 已采购）和运维人力，边际成本趋近于零。

---

## 六、未来展望

### 短期优化（1-2 个月）
1. **多模型分层路由**: 按任务难度动态分配模型——简单任务（intake、query 生成）用 7B 小模型，复杂任务（文书生成、评分）用 70B 大模型，进一步降低推理成本
2. **知识库扩展**: 接入更多法律领域 corpus（司法解释、判例库、地方性法规），提升检索覆盖率
3. **流式输出优化**: 替换当前模拟流式为真正的 SSE 流式传输，减少首字延迟
4. **移动端适配**: 前端响应式改造，支持手机/平板访问

### 中期规划（3-6 个月）
1. **多轮记忆增强**: 实现跨会话用户画像，自动识别重复咨询用户并引用历史案情
2. **文书模板引擎**: 支持用户选择文书模板（民间借贷、交通事故、劳动合同等），提升文书生成的专业度
3. **多语言支持**: 扩展至英文法律咨询（合同审查、跨境纠纷）
4. **批量处理**: 支持用户上传文本案情（替代打字），后台异步生成文书

### 长期愿景（6-12 个月）
1. **Agent 协作网络**: 通过 A2A 协议连接专业律师 Agent、法院查询 Agent、公证 Agent，构建法律服务生态
2. **RAG 自动更新**: 新法条/新判例自动入库，结合 embedding drift detection 定期评估检索质量
3. **可解释性增强**: 文书生成附带法条引用溯源和判例参考链接，支持审计追溯
4. **多模态交互**: 支持语音输入（ASR）、图片证据识别（OCR），降低用户使用门槛
5. **私有化部署**: 提供 Docker 一键部署方案，支持律师事务所本地化部署，满足数据不出域要求

---

## 七、总结

本项目实现了一个 **完整可用的法律智能咨询系统**，核心创新在于 Plan-Aware 条件路由和无 Interrupt 的 HITL 实现，解决了 LangGraph 在 WebSocket 长连接场景下的状态同步难题。通过在 DGX Spark 上部署并微调 Qwen2.5-7B-Legal-Expert，项目在保持高质量法律服务能力的同时，彻底消除了 API token 预算约束，为后续规模化部署奠定了技术基础。
