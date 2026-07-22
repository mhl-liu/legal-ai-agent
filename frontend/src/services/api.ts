/**
 * REST API 封装
 *
 * 把后端的 HTTP 接口封装成简洁的函数
 * 组件只需要：
 *   import { sessionApi } from '@/services/api'
 *   const session = await sessionApi.create()
 *
 * 不需要关心 URL、请求头、错误处理等细节
 */
import type { Session } from '@/types'

// ============================================================
// 后端返回类型（与 backend/app/api/routes.py 对齐）
// ============================================================

/**
 * GET /api/v1/sessions/{id} 的响应
 * 对应后端 SessionStatusResponse
 */
export interface SessionStatusResponse {
    session_id: string
    user_id: string
    current_phase: string
    created_at: string | null
    updated_at: string | null
    message_count: number
    recent_messages: Array<{
        role: string
        content: string
        phase: string | null
        created_at: string
    }>
    state_data: {
        intake_score?: number
        document_score?: number
        metadata?: Record<string, any>
    }
}

/**
 * GET /api/v1/sessions 列表中的单条记录
 * 对应后端 list_sessions 的 session_list 元素
 */
export interface SessionListItem {
    session_id: string
    user_id: string
    is_guest: boolean
    current_phase: string
    intake_score: number
    document_score: number
    created_at: string
    updated_at: string
}

// ============================================================
// 第1部分：通用请求方法
//
// 所有 API 调用都走这个方法，统一处理：
// - 请求头（Content-Type, Authorization）
// - 错误处理
// - JSON 解析
// ============================================================

async function request<T>(url: string, options: RequestInit = {}): Promise<T> {
    // 从 localStorage 读取登录 token（如果有）
    const token = localStorage.getItem('auth_token')

    const response = await fetch(url, {
        headers: {
            'Content-Type': 'application/json',
            // 如果已登录，带上 token
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
            // 允许调用方覆盖 headers
            ...((options.headers as Record<string, string>) || {}),
        },
        ...options,
    })

    // 请求失败时抛出错误
    if (!response.ok) {
        const error = await response.json().catch(() => ({ detail: response.statusText }))
        throw new Error(error.detail || `HTTP ${response.status}`)
    }

    return response.json()
}

// ============================================================
// 第2部分：会话 API
//
// 对应后端 /api/v1/sessions 路由（routes.py，挂载在 /api/v1 前缀下）
// ============================================================

export const sessionApi = {
    /**
     * 创建新会话
     *
     * 调用后获得 session_id 和 ws_url，
     * 然后用 wsManager.connect(session_id) 建立 WebSocket 连接
     *
     * @param userId - 可选，游客模式不传（后端用临时 UUID）
     * @param nodeGroups - 可选，用户勾选的节点组列表（如 ["intake_group", "statute_group"]）
     * @returns { session_id, user_id, ws_url, created_at, quality_warning }
     */
    async create(userId?: string, nodeGroups?: string[]): Promise<Session> {
        const body: Record<string, any> = { user_id: userId }
        if (nodeGroups && nodeGroups.length > 0) {
            body.node_groups = nodeGroups
        }
        return request('/api/v1/sessions', {
            method: 'POST',
            body: JSON.stringify(body),
        })
    },

    /**
     * 获取会话详情
     *
     * 用于断线重连时恢复状态。
     * 返回后端 SessionStatusResponse：包含 recent_messages / current_phase / state_data。
     *
     * @returns 会话的当前阶段、消息数、历史消息、状态数据等
     */
    async get(sessionId: string): Promise<SessionStatusResponse> {
        return request<SessionStatusResponse>(`/api/v1/sessions/${sessionId}`)
    },

    /**
     * 获取用户的历史会话列表
     *
     * 用于侧边栏展示历史咨询记录。
     * 走已挂载的列表端点 GET /api/v1/sessions（用 user_id 查询参数过滤）。
     */
    async getUserSessions(userId: string, limit = 20): Promise<{
        total: number
        sessions: SessionListItem[]
    }> {
        const params = new URLSearchParams({ user_id: userId, limit: String(limit) })
        return request(`/api/v1/sessions?${params.toString()}`)
    },

    // 注意：已挂载的 routes.py 没有 DELETE 端点，故移除 delete() 辅助方法，
    // 避免产生调用不存在后端接口的死代码。若后续后端新增 DELETE，再补回。
}

// ============================================================
// 第3部分：记忆 API
//
// 对应后端 /api/memory/ 路由
// 主要用于调试和展示用户画像
// ============================================================

export const memoryApi = {
    /**
     * 记忆系统健康检查
     */
    async health(): Promise<{ status: string }> {
        return request('/api/memory/health')
    },

    /**
     * 获取用户咨询历史
     *
     * 比 sessionApi.getUserSessions 更详细，
     * 包含 LLM 生成的摘要、案件类型、标签等
     */
    async getHistory(userId: string, limit = 10) {
        return request<{
            user_id: string
            total: number
            consultations: Array<{
                id: string
                session_id: string
                summary: string
                case_type: string
                importance: string
                tags: string[]
                created_at: string
            }>
        }>(`/api/memory/history/${userId}?limit=${limit}`)
    },

    /**
     * 获取用户偏好
     *
     * 包含文书风格、法律素养等级等
     */
    async getPreference(userId: string) {
        return request<{
            user_id: string
            preference: {
                document_style: string
                language_level: string
                preferred_case_types: string[]
                total_consultations: number
                avg_satisfaction: number
                last_consultation: string | null
            } | null
        }>(`/api/memory/preference/${userId}`)
    },
}

// ============================================================
// 第4部分：认证 API
//
// 对应后端 /api/auth/ 路由
// 管理登录状态（JWT token 存在 localStorage）
// ============================================================

export const authApi = {
    /**
     * 登录（可选 —— 游客优先架构下，登录不是必需的）
     *
     * 对齐真实后端契约：POST /api/auth/login
     * 返回 { access_token, refresh_token, token_type, expires_in, user: { id, username, role, ... } }
     *
     * 仅在成功时把 token 和 user_id 写入 localStorage。
     * 登录失败/端点缺失绝不能抛异常打断游客流程 —— 调用方可根据返回值判断是否成功。
     *
     * @returns 成功时返回 { access_token, user_id }，失败时返回 null
     */
    async login(
        username: string,
        password: string,
    ): Promise<{ access_token: string; user_id: string } | null> {
        try {
            const resp = await request<{
                access_token: string
                refresh_token?: string
                token_type?: string
                expires_in?: number
                user: {
                    id: string
                    username?: string
                    role?: string
                    [key: string]: any
                }
            }>('/api/auth/login', {
                method: 'POST',
                body: JSON.stringify({ username, password }),
            })

            const userId = resp.user?.id ?? ''

            // 仅在成功时存储 token 和用户 ID
            localStorage.setItem('auth_token', resp.access_token)
            localStorage.setItem('user_id', userId)

            return { access_token: resp.access_token, user_id: userId }
        } catch (e) {
            // 登录是可选的：失败时不抛异常，保持游客路径可用
            console.warn('登录失败（游客模式仍可继续）:', e)
            return null
        }
    },

    /**
     * 注册
     */
    async register(username: string, password: string, email?: string) {
        return request<{
            user_id: string
            message: string
        }>('/api/auth/register', {
            method: 'POST',
            body: JSON.stringify({ username, password, email }),
        })
    },

    /**
     * 登出
     *
     * 清除本地存储的 token
     */
    logout(): void {
        localStorage.removeItem('auth_token')
        localStorage.removeItem('user_id')
    },

    /**
     * 检查是否已登录
     */
    isAuthenticated(): boolean {
        return !!localStorage.getItem('auth_token')
    },

    /**
     * 获取当前用户 ID
     */
    getUserId(): string {
        return localStorage.getItem('user_id') || ''
    },
}
