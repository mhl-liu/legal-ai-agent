/**
 * 全局应用状态（Pinia Store）
 *
 * 管理：
 * - 用户登录状态
 * - 历史会话列表（侧边栏展示）
 * - UI 设置（侧边栏开关、暗色模式）
 * - Toast 提示消息
 */
import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { SessionHistory } from '@/types'
import { sessionApi, authApi } from '@/services/api'

export const useAppStore = defineStore('app', () => {

    // ============================================================
    // 状态
    // ============================================================

    // --- 用户信息 ---
    const isAuthenticated = ref(authApi.isAuthenticated())  // 是否已登录
    const userId = ref(authApi.getUserId())                 // 用户 ID
    const username = ref('')                                // 用户名

    // --- 历史会话列表 ---
    const sessionHistory = ref<SessionHistory[]>([])        // 历史记录
    const isLoadingHistory = ref(false)                     // 加载中

    // --- UI 设置 ---
    const sidebarOpen = ref(true)                           // 侧边栏是否展开
    const darkMode = ref(false)                             // 暗色模式

    // --- HITL 检索确认设置 ---
    // 自动确认法条/案例检索结果：为 true 时跳过人工确认 UI，自动放行。
    // 持久化到 localStorage，跨会话保持。
    const AUTO_CONFIRM_KEY = 'auto_confirm_retrieval'
    const autoConfirmRetrieval = ref(
        localStorage.getItem(AUTO_CONFIRM_KEY) === 'true',
    )

    // --- Toast 提示 ---
    const toasts = ref<Array<{
        id: string
        message: string
        type: 'info' | 'success' | 'error'
    }>>([])

    // ============================================================
    // Actions
    // ============================================================

    /**
     * 登录（可选）
     *
     * 成功后自动加载历史会话。
     * 登录是可选的：authApi.login 失败时返回 null，不会抛异常打断游客流程。
     *
     * @returns 登录是否成功
     */
    async function login(user: string, password: string): Promise<boolean> {
        const resp = await authApi.login(user, password)
        if (!resp) {
            // 登录失败，保持游客状态
            return false
        }
        isAuthenticated.value = true
        userId.value = resp.user_id
        username.value = user
        await loadHistory()
        return true
    }

    /**
     * 登出
     *
     * 清除所有用户数据
     */
    function logout() {
        authApi.logout()
        isAuthenticated.value = false
        userId.value = ''
        username.value = ''
        sessionHistory.value = []
    }

    /**
     * 加载历史会话列表
     *
     * 用于侧边栏展示
     */
    async function loadHistory() {
        if (!userId.value) return

        isLoadingHistory.value = true
        try {
            const resp = await sessionApi.getUserSessions(userId.value)
            // 列表端点返回的是 SessionListItem（缺少 summary/case_type/tags 等字段），
            // 映射到侧边栏使用的 SessionHistory 形状，为缺失字段提供合理默认值。
            sessionHistory.value = resp.sessions.map((s) => ({
                session_id: s.session_id,
                summary: `咨询会话（${s.current_phase}）`,
                case_type: '',
                importance: '',
                tags: [],
                created_at: s.created_at,
            }))
        } catch (e) {
            console.error('加载历史失败:', e)
            addToast('加载历史记录失败', 'error')
        } finally {
            isLoadingHistory.value = false
        }
    }

    /**
     * 添加 Toast 提示
     *
     * 4 秒后自动消失
     */
    function addToast(message: string, type: 'info' | 'success' | 'error' = 'info') {
        const id = `toast_${Date.now()}`
        toasts.value.push({ id, message, type })

        // 4 秒后自动移除
        setTimeout(() => {
            toasts.value = toasts.value.filter((t) => t.id !== id)
        }, 4000)
    }

    /**
     * 切换侧边栏
     */
    function toggleSidebar() {
        sidebarOpen.value = !sidebarOpen.value
    }

    /**
     * 切换暗色模式
     */
    function toggleDarkMode() {
        darkMode.value = !darkMode.value
        // 在 body 上添加/移除 class，CSS 变量会自动切换
        document.body.classList.toggle('dark', darkMode.value)
    }

    /**
     * 设置「自动确认检索结果」开关
     *
     * 为 true 时，法条/案例确认阶段会跳过人工确认 UI 自动放行。
     * 值持久化到 localStorage，跨会话保持。
     */
    function setAutoConfirmRetrieval(value: boolean) {
        autoConfirmRetrieval.value = value
        localStorage.setItem(AUTO_CONFIRM_KEY, value ? 'true' : 'false')
    }

    // ============================================================
    // 暴露
    // ============================================================

    return {
        // 状态
        isAuthenticated,
        userId,
        username,
        sessionHistory,
        isLoadingHistory,
        sidebarOpen,
        darkMode,
        autoConfirmRetrieval,
        toasts,

        // 操作
        login,
        logout,
        loadHistory,
        addToast,
        toggleSidebar,
        toggleDarkMode,
        setAutoConfirmRetrieval,
    }
})