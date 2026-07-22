/**
 * 会话状态管理（Pinia Store）
 *
 * 这是前端最核心的文件，管理：
 * - 当前对话的所有消息
 * - 当前处于哪个阶段
 * - 是否正在加载/流式输出
 * - 确认请求数据
 * - 检索结果（法条、案例、文书）
 *
 * 它监听 WebSocket 消息，自动更新状态，
 * 组件只需要读取状态就能自动刷新 UI。
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type {
    ChatMessage,
    AgentPhase,
    ConfirmRequestData,
    CompleteSummary,
    StatuteItem,
    CaseItem,
    LegalDocument,
} from '@/types'
import { PHASE_META } from '@/types'
import type { ServerMessage } from '@/types/websocket'
import { wsManager, ConnectionState } from '@/services/websocket'
import { sessionApi } from '@/services/api'
import { useAppStore } from '@/stores/app'

export const useSessionStore = defineStore('session', () => {

    // ============================================================
    // 状态定义
    // 这些是响应式变量，值变化时 UI 自动更新
    // ============================================================

    // --- 连接信息 ---
    const sessionId = ref<string>('')           // 当前会话 ID
    const userId = ref<string>('')              // 当前用户 ID
    const connectionState = ref<ConnectionState>(ConnectionState.DISCONNECTED)

    // --- 对话消息 ---
    const messages = ref<ChatMessage[]>([])     // 所有消息列表
    const isProcessing = ref(false)             // 后端正在处理中（显示 loading）
    const processingMessage = ref('')           // 处理中的提示文字

    // --- 流式输出 ---
    const isStreaming = ref(false)              // 是否正在流式输出
    const streamingContent = ref('')            // 当前流式输出的累积内容
    const streamingPhase = ref<AgentPhase | ''>('')  // 流式输出属于哪个阶段

    // --- 阶段管理 ---
    const currentPhase = ref<AgentPhase>('intake' as AgentPhase)  // 当前阶段
    const phaseHistory = ref<Array<{            // 阶段切换历史
        from: string
        to: string
        timestamp: string
    }>>([])

    // --- 确认请求（4 个确认点） ---
    const pendingConfirm = ref<ConfirmRequestData | null>(null)  // 当前待确认的数据

    // --- 检索结果（持久化展示在侧边面板） ---
    const statutes = ref<StatuteItem[]>([])     // 检索到的法条
    const cases = ref<CaseItem[]>([])           // 检索到的案例
    const document = ref<LegalDocument | null>(null)  // 生成的文书
    const docScore = ref(0)                     // 文书评分

    // --- 完成状态 ---
    const isCompleted = ref(false)              // 会话是否已完成
    const completeSummary = ref<CompleteSummary | null>(null)  // 完成摘要

    // --- 执行计划与质量提示 ---
    const qualityWarning = ref('')              // 质量提示（软警告）
    const nodeStatus = ref<Record<string, string>>({})  // 各 stage 执行状态（pending/running/completed/skipped）

    // ============================================================
    // 计算属性
    // 基于状态自动计算的值，组件直接使用
    // ============================================================

    /** 是否已连接 */
    const isConnected = computed(() =>
        connectionState.value === ConnectionState.CONNECTED
    )

    /** 当前阶段的中文名称和图标 */
    const currentPhaseMeta = computed(() =>
        PHASE_META[currentPhase.value] || { label: '未知', icon: '❓', order: 0 }
    )

    /** 是否可以发送消息（连接中 + 不在处理中 + 不在流式中 + 未完成） */
    const canSendMessage = computed(() =>
        isConnected.value &&
        !isProcessing.value &&
        !isStreaming.value &&
        !isCompleted.value
    )

    /** 是否有待处理的确认请求 */
    const hasConfirmPending = computed(() => pendingConfirm.value !== null)

    /** 已完成的阶段数（用于进度条） */
    const completedPhaseCount = computed(() => {
        const order = PHASE_META[currentPhase.value]?.order || 0
        return order - 1  // 当前阶段还没完成，所以 -1
    })

    /** 最近 50 条消息（Requirement 12.9） */
    const recentMessages = computed(() => messages.value.slice(-50))

    // ============================================================
    // Actions（操作方法）
    // 组件调用这些方法来触发状态变化
    // ============================================================

    /**
     * 创建新会话并连接 WebSocket
     *
     * @param uid - 用户 ID（可选，游客模式不传）
     * @param nodeGroups - 用户勾选的节点组列表（可选）
     */
    async function createSession(uid?: string, nodeGroups?: string[]) {
        try {
            _reset()

            const session = await sessionApi.create(uid, nodeGroups)
            sessionId.value = session.session_id
            userId.value = session.user_id

            _setupWebSocket()
            wsManager.connect(session.session_id)
        } catch (e) {
            console.error('创建会话失败:', e)
            throw e
        }
    }

    /**
     * 恢复已有会话（断线重连 / 从历史列表点击）
     *
     * 调用流程：
     * 1. GET /api/sessions/{id} → 获取历史消息和当前阶段
     * 2. 恢复本地状态
     * 3. wsManager.connect(id) → 重新建立 WebSocket
     */
    async function resumeSession(sid: string) {
        try {
            _reset()

            // 获取会话详情
            const detail = await sessionApi.get(sid)
            sessionId.value = sid
            userId.value = detail.user_id
            currentPhase.value = detail.current_phase as AgentPhase

            // 恢复历史消息
            // 后端 SessionStatusResponse.recent_messages 每项为
            // { role, content, phase, created_at } —— 把 created_at 映射到 timestamp
            messages.value = detail.recent_messages.map((m, i) => ({
                id: `restored_${i}`,
                role: m.role as 'user' | 'assistant',
                content: m.content,
                timestamp: m.created_at,
                phase: (m.phase || undefined) as AgentPhase | undefined,
            }))

            // 建立 WebSocket 连接
            _setupWebSocket()
            wsManager.connect(sid)
        } catch (e) {
            console.error('恢复会话失败:', e)
            throw e
        }
    }

    /**
     * 发送用户消息
     *
     * 1. 添加到本地消息列表（立即显示）
     * 2. 通过 WebSocket 发送给后端
     */
    function sendMessage(content: string) {
        if (!canSendMessage.value) return

        // 立即添加到消息列表（用户体验：不等后端确认）
        const msg: ChatMessage = {
            id: `user_${Date.now()}`,
            role: 'user',
            content,
            timestamp: new Date().toISOString(),
            phase: currentPhase.value,
        }
        messages.value.push(msg)

        // 通过 WebSocket 发送
        wsManager.sendMessage(content)
    }

    /**
     * 发送确认操作
     *
     * 对应 4 个确认节点的用户操作
     */
    function sendConfirm(
        action: 'approve' | 'reject' | 'remove' | 'add' | 'skip' | 'change_type',
        data: Record<string, any> = {},
    ) {
        wsManager.sendConfirm(action, data)
        pendingConfirm.value = null  // 清除确认请求（UI 隐藏确认面板）
    }

    /**
     * 等待后端完成当前这一轮 Graph 处理。
     *
     * 后端每一轮只处理一个 confirm action，且对同一会话的并发执行做了
     * 保护（"上一条消息仍在处理中"）。因此当法条/案例确认需要"先移除、
     * 再补充、最后确认"这类组合操作时，必须把它们拆成串行的多条 confirm
     * 消息，并在每条之间等待后端回到"空闲 + 待确认"状态。
     *
     * 空闲判定：收到新的 confirm_request（pendingConfirm 再次出现），
     * 或进入了下一阶段 / 完成 / 报错（isProcessing 归位且不再流式）。
     */
    function _waitForConfirmRound(prevPhase: string, timeoutMs = 60000): Promise<void> {
        return new Promise((resolve, reject) => {
            const start = Date.now()
            const timer = setInterval(() => {
                const idle = !isProcessing.value && !isStreaming.value
                // 后端重新要求确认（同阶段的下一轮），或已经离开该确认阶段
                const backToConfirm =
                    pendingConfirm.value !== null &&
                    pendingConfirm.value.phase === prevPhase
                const movedOn = currentPhase.value !== prevPhase || isCompleted.value

                if (idle && (backToConfirm || movedOn)) {
                    clearInterval(timer)
                    resolve()
                    return
                }
                if (Date.now() - start > timeoutMs) {
                    clearInterval(timer)
                    reject(new Error('确认操作超时'))
                }
            }, 120)
        })
    }

    /**
     * 批量确认：把用户在确认面板中暂存的"移除 + 补充 + 确认"一次性提交。
     *
     * 由于后端一轮只消费一个 action，这里按顺序串行发送：
     *   1) remove（如有排除项）
     *   2) add（如有补充关键词）
     *   3) approve / skip（最终动作）
     * 每步之间等待后端回到空闲状态，避免"上一条仍在处理中"被拒绝。
     *
     * @param phase   当前确认阶段（statute_confirm / case_confirm）
     * @param opts    暂存的本地修改
     */
    async function submitRetrievalConfirm(
        phase: 'statute_confirm' | 'case_confirm',
        opts: {
            removedIndices?: number[]
            addedQueries?: string[]
            finalAction?: 'approve' | 'skip'
        },
    ): Promise<void> {
        const removed = opts.removedIndices ?? []
        const added = opts.addedQueries ?? []
        const finalAction = opts.finalAction ?? 'approve'

        // 1) 移除所选（后端按 1-based 序号解析，这里 +1 还原用户可见序号）
        if (removed.length > 0) {
            wsManager.sendConfirm('remove', {
                indices: removed.map((i) => i + 1),
            })
            await _waitForConfirmRound(phase)
        }

        // 2) 补充检索关键词
        if (added.length > 0) {
            wsManager.sendConfirm('add', { queries: added })
            await _waitForConfirmRound(phase)
        }

        // 3) 最终动作：确认全部 / 跳过
        wsManager.sendConfirm(finalAction, {})
        pendingConfirm.value = null
    }

    /**
     * 自动确认放行：当用户在设置中开启"自动确认检索结果"时，
     * 无需展示确认 UI，直接发送 approve 让流程继续。
     *
     * @returns 是否执行了自动放行
     */
    function _maybeAutoConfirmRetrieval(phase: string): boolean {
        const appStore = useAppStore()
        if (!appStore.autoConfirmRetrieval) return false
        if (phase !== 'statute_confirm' && phase !== 'case_confirm') return false

        wsManager.sendConfirm('approve', {})
        pendingConfirm.value = null
        return true
    }

    /**
     * 发送满意度反馈
     */
    function sendFeedback(rating: number, comment: string = '') {
        wsManager.sendFeedback(rating, comment)
    }

    /**
     * 动态修改执行计划（node_groups toggle）
     *
     * 发送 toggle_plan 消息给后端，后端验证安全窗口后更新 session_plan。
     *
     * @param nodeGroups - 前端勾选的节点组列表
     */
    function togglePlan(nodeGroups: string[]) {
        wsManager.send({
            type: 'toggle_plan',
            node_groups: nodeGroups,
        } as any)
    }

    /**
     * 断开连接并重置状态
     */
    function disconnect() {
        wsManager.disconnect()
        _reset()
    }

    // ============================================================
    // WebSocket 消息处理（内部方法）
    //
    // 收到后端消息后，更新对应的状态
    // 组件通过响应式绑定自动刷新 UI
    // ============================================================

    /** 注册 WebSocket 监听器（只调用一次） */
    let _wsSetup = false
    function _setupWebSocket() {
        if (_wsSetup) return
        _wsSetup = true

        // 监听连接状态变化
        wsManager.onStateChange((state) => {
            connectionState.value = state
        })

        // 监听所有消息
        wsManager.onMessage((msg: ServerMessage) => {
            switch (msg.type) {
                case 'connected':
                    _handleConnected(msg)
                    break
                case 'processing':
                    _handleProcessing(msg)
                    break
                case 'stream_start':
                    _handleStreamStart(msg)
                    break
                case 'stream':
                    _handleStream(msg)
                    break
                case 'stream_end':
                    _handleStreamEnd(msg)
                    break
                case 'phase_update':
                    _handlePhaseUpdate(msg)
                    break
                case 'confirm_request':
                    _handleConfirmRequest(msg)
                    break
                case 'complete':
                    _handleComplete(msg)
                    break
                case 'error':
                    _handleError(msg)
                    break
                case 'feedback_received':
                    // 不需要特殊处理
                    break
                case 'quality_warning':
                    _handleQualityWarning(msg)
                    break
                case 'plan_updated':
                    _handlePlanUpdated(msg)
                    break
                default:
                    console.warn('[session] Unknown WS event type:', (msg as any).type)
                    break
            }
        })
    }

    /**
     * 处理 'connected' 消息
     * 连接成功，显示欢迎语
     */
    function _handleConnected(msg: any) {
        currentPhase.value = msg.phase as AgentPhase

        // 只在新会话时添加欢迎消息（恢复会话时已有历史消息）
        if (messages.value.length === 0) {
            messages.value.push({
                id: 'welcome',
                role: 'assistant',
                content: msg.message,
                timestamp: new Date().toISOString(),
                phase: msg.phase,
            })
        }
    }

    /**
     * 处理 'processing' 消息
     * 后端开始处理，显示 loading
     */
    function _handleProcessing(msg: any) {
        isProcessing.value = true
        processingMessage.value = msg.message
    }

    /**
     * 处理 'stream_start' 消息
     * 流式输出开始，准备接收内容
     */
    function _handleStreamStart(msg: any) {
        isProcessing.value = false       // 取消 loading
        isStreaming.value = true          // 开始流式
        streamingContent.value = ''      // 清空累积内容
        streamingPhase.value = msg.phase
    }

    /**
     * 处理 'stream' 消息
     * 收到一小段文字，累积到 streamingContent
     */
    function _handleStream(msg: any) {
        streamingContent.value += msg.content
    }

    /**
     * 处理 'stream_end' 消息
     * 流式输出结束，把完整内容添加为一条消息
     */
    function _handleStreamEnd(msg: any) {
        const fullContent = streamingContent.value

        if (fullContent) {
            messages.value.push({
                id: `assistant_${Date.now()}`,
                role: 'assistant',
                content: fullContent,
                timestamp: msg.metadata?.timestamp || new Date().toISOString(),
                phase: msg.phase,
            })
        }

        // 重置流式状态
        isStreaming.value = false
        streamingContent.value = ''
        streamingPhase.value = ''
    }

    /**
     * 处理 'phase_update' 消息
     * 阶段切换，更新进度条
     */
    function _handlePhaseUpdate(msg: any) {
        currentPhase.value = msg.to as AgentPhase

        // 记录阶段切换历史
        phaseHistory.value.push({
            from: msg.from,
            to: msg.to,
            timestamp: new Date().toISOString(),
        })

        // 添加系统消息（显示在对话中）
        messages.value.push({
            id: `phase_${Date.now()}`,
            role: 'system',
            content: msg.data?.message || `进入 ${PHASE_META[msg.to as AgentPhase]?.label || msg.to} 阶段`,
            timestamp: new Date().toISOString(),
            phase: msg.to,
        })
    }

    /**
     * 处理 'confirm_request' 消息
     * 后端要求用户确认，弹出确认面板
     */
    function _handleConfirmRequest(msg: any) {
        isProcessing.value = false

        // 设置待确认数据（UI 会根据这个值显示对应的确认面板）
        pendingConfirm.value = {
            phase: msg.phase,
            data: msg.data,
        } as ConfirmRequestData

        // 同时保存检索结果到持久化状态（侧边面板展示）
        if (msg.phase === 'statute_confirm') {
            statutes.value = msg.data.statutes || []
        } else if (msg.phase === 'case_confirm') {
            cases.value = msg.data.cases || []
        } else if (msg.phase === 'document_confirm') {
            document.value = msg.data.document || null
            docScore.value = msg.data.doc_score || 0
        }

        // 自动确认：法条/案例检索若开启了"自动确认"设置，直接放行、不展示确认 UI。
        // 需放在保存检索结果之后，确保侧边面板仍能看到本轮结果。
        _maybeAutoConfirmRetrieval(msg.phase)
    }

    /**
     * 处理 'complete' 消息
     * 会话完成，显示总结
     */
    function _handleComplete(msg: any) {
        isProcessing.value = false
        isCompleted.value = true
        completeSummary.value = msg.summary
        currentPhase.value = 'completed' as AgentPhase
    }

    /**
     * 处理 'error' 消息
     * 显示错误提示
     */
    function _handleError(msg: any) {
        isProcessing.value = false
        isStreaming.value = false

        messages.value.push({
            id: `error_${Date.now()}`,
            role: 'system',
            content: `⚠️ ${msg.message}`,
            timestamp: new Date().toISOString(),
            metadata: { isError: true, recoverable: msg.recoverable },
        })
    }

    /**
     * 处理 'quality_warning' 消息
     * 质量提示（软警告），展示为系统消息
     */
    function _handleQualityWarning(msg: any) {
        qualityWarning.value = msg.message
        messages.value.push({
            id: `warning_${Date.now()}`,
            role: 'system',
            content: msg.message,
            timestamp: new Date().toISOString(),
            metadata: { isWarning: true },
        })
    }

    /**
     * 处理 'plan_updated' 消息
     * 执行计划更新后同步 node_status
     */
    function _handlePlanUpdated(msg: any) {
        nodeStatus.value = msg.node_status || {}
        qualityWarning.value = msg.quality_warning || ''
        if (msg.quality_warning) {
            messages.value.push({
                id: `plan_${Date.now()}`,
                role: 'system',
                content: `🔄 执行计划已更新：${msg.quality_warning || '无变更提示'}`,
                timestamp: new Date().toISOString(),
            })
        }
    }

    // ============================================================
    // 工具方法
    // ============================================================

    /** 重置所有状态（新建会话 / 断开连接时） */
    function _reset() {
        sessionId.value = ''
        messages.value = []
        isProcessing.value = false
        processingMessage.value = ''
        isStreaming.value = false
        streamingContent.value = ''
        streamingPhase.value = ''
        currentPhase.value = 'intake' as AgentPhase
        phaseHistory.value = []
        pendingConfirm.value = null
        statutes.value = []
        cases.value = []
        document.value = null
        docScore.value = 0
        isCompleted.value = false
        completeSummary.value = null
        qualityWarning.value = ''
        nodeStatus.value = {}
    }

    // ============================================================
    // 暴露给组件使用的内容
    // ============================================================

    return {
        // 状态（只读）
        sessionId,
        userId,
        connectionState,
        messages,
        isProcessing,
        processingMessage,
        isStreaming,
        streamingContent,
        streamingPhase,
        currentPhase,
        phaseHistory,
        pendingConfirm,
        statutes,
        cases,
        document,
        docScore,
        isCompleted,
        completeSummary,
        qualityWarning,
        nodeStatus,

        // 计算属性
        isConnected,
        currentPhaseMeta,
        canSendMessage,
        hasConfirmPending,
        completedPhaseCount,
        recentMessages,

        // 操作方法
        createSession,
        resumeSession,
        sendMessage,
        sendConfirm,
        submitRetrievalConfirm,
        sendFeedback,
        togglePlan,
        disconnect,
    }
})
