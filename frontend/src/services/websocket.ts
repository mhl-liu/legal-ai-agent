/**
 * WebSocket 连接管理服务
 *
 * 职责：
 * 1. 建立/断开 WebSocket 连接
 * 2. 自动重连（指数退避：1s, 2s, 4s, 8s, 16s）
 * 3. 心跳保活（30s 一次 ping）
 * 4. 消息收发 + 事件分发
 * 5. 连接状态管理
 *
 * 使用方式：
 *   import { wsManager } from '@/services/websocket'
 *   wsManager.connect('session-id-xxx')
 *   wsManager.onMessage((msg) => { ... })
 *   wsManager.sendMessage('你好')
 */
import type { ClientMessage, ServerMessage } from '@/types/websocket'

// ============================================================
// 第1部分：连接状态枚举
// ============================================================

export enum ConnectionState {
  DISCONNECTED = 'disconnected',     // 未连接
  CONNECTING = 'connecting',         // 正在连接
  CONNECTED = 'connected',           // 已连接
  RECONNECTING = 'reconnecting',     // 正在重连
  FAILED = 'failed',                 // 重连失败（达到上限）
}

// ============================================================
// 第2部分：事件监听器类型
// ============================================================

/** 消息处理函数：收到后端消息时调用 */
export type MessageHandler = (message: ServerMessage) => void

/** 状态变化处理函数：连接状态改变时调用 */
export type StateChangeHandler = (state: ConnectionState) => void

// ============================================================
// 第3部分：WebSocket 管理器类
// ============================================================

export class WebSocketManager {
  // --- 内部状态 ---
  private ws: WebSocket | null = null
  private sessionId: string = ''
  private state: ConnectionState = ConnectionState.DISCONNECTED

  // --- 重连配置 ---
  // 规范最低要求：>=3 次重连，指数退避（1s/2s/4s）。
  // 此处采用更健壮的超集：5 次重连，1s/2s/4s/8s/16s（已满足并超出规范最低要求）。
  private reconnectAttempts = 0
  private readonly maxReconnectAttempts = 5       // 最多重连 5 次
  private readonly baseReconnectDelay = 1000      // 首次重连等 1 秒
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null

  // --- 心跳配置 ---
  private heartbeatTimer: ReturnType<typeof setInterval> | null = null
  private readonly heartbeatInterval = 30000      // 每 30 秒 ping 一次
  private lastPongTime = 0                        // 上次收到 pong 的时间

  // --- 事件监听器集合 ---
  private messageHandlers: Set<MessageHandler> = new Set()
  private stateChangeHandlers: Set<StateChangeHandler> = new Set()

  // ============================================================
  // 第4部分：公共 API（组件调用这些方法）
  // ============================================================

  /**
   * 建立连接
   *
   * @param sessionId - 会话 ID（从 POST /api/sessions/ 获取）
   *
   * 调用后会：
   * 1. 断开旧连接（如果有）
   * 2. 创建新的 WebSocket 连接到 /ws/{sessionId}
   * 3. 连接成功后开始心跳
   */
  connect(sessionId: string): void {
    // 如果已经连接到同一个会话，不重复连接
    if (this.state === ConnectionState.CONNECTED && this.sessionId === sessionId) {
      return
    }

    this.disconnect()  // 先断开旧连接
    this.sessionId = sessionId
    this._connect()
  }

  /**
   * 主动断开连接
   *
   * 调用后会：
   * 1. 停止心跳和重连定时器
   * 2. 关闭 WebSocket
   * 3. 状态变为 DISCONNECTED
   */
  disconnect(): void {
    this._clearTimers()
    this.reconnectAttempts = 0

    if (this.ws) {
      this.ws.onclose = null  // 防止触发自动重连
      this.ws.close(1000, 'Client disconnect')
      this.ws = null
    }

    this._setState(ConnectionState.DISCONNECTED)
  }

  /**
   * 发送消息（通用方法）
   *
   * @returns true 发送成功，false 未连接
   */
  send(message: ClientMessage): boolean {
    if (this.state !== ConnectionState.CONNECTED || !this.ws) {
      console.warn('[WS] 未连接，无法发送消息')
      return false
    }

    try {
      this.ws.send(JSON.stringify(message))
      return true
    } catch (e) {
      console.error('[WS] 发送失败:', e)
      return false
    }
  }

  /**
   * 发送文本消息（快捷方法）
   *
   * 等价于 send({ type: 'message', content: '...' })
   */
  sendMessage(content: string): boolean {
    return this.send({ type: 'message', content })
  }

  /**
   * 发送确认操作（快捷方法）
   *
   * 用于 4 个确认节点的用户操作
   */
  sendConfirm(
    action: 'approve' | 'reject' | 'remove' | 'add' | 'skip' | 'change_type',
    data: Record<string, any> = {},
  ): boolean {
    return this.send({ type: 'confirm', action, data })
  }

  /**
   * 发送满意度反馈（快捷方法）
   *
   * 会话结束后调用
   */
  sendFeedback(rating: number, comment: string = ''): boolean {
    return this.send({ type: 'feedback', rating, comment })
  }

  /**
   * 注册消息监听器
   *
   * @returns 取消注册的函数（在组件销毁时调用）
   *
   * 使用示例：
   *   const unsubscribe = wsManager.onMessage((msg) => { ... })
   *   // 组件销毁时
   *   unsubscribe()
   */
  onMessage(handler: MessageHandler): () => void {
    this.messageHandlers.add(handler)
    return () => this.messageHandlers.delete(handler)
  }

  /**
   * 注册状态变化监听器
   *
   * @returns 取消注册的函数
   */
  onStateChange(handler: StateChangeHandler): () => void {
    this.stateChangeHandlers.add(handler)
    return () => this.stateChangeHandlers.delete(handler)
  }

  /** 获取当前连接状态 */
  getState(): ConnectionState {
    return this.state
  }

  /** 获取当前会话 ID */
  getSessionId(): string {
    return this.sessionId
  }

  // ============================================================
  // 第5部分：内部实现（组件不需要关心）
  // ============================================================

  /**
   * 构建 WebSocket URL（访客安全）
   *
   * 后端 /ws/{session_id} 端点不做任何鉴权校验，访客可自由连接，token 是可选的。
   *
   * 规则：
   * - 仅当 localStorage 中存在有效的 `auth_token` 时，才追加 `?token=...` 查询参数。
   * - 当 token 缺失、为空、或为字符串字面量 "null"/"undefined" 时，绝不追加 token 参数。
   * - 最终 URL 绝不会包含 "null" 或 "undefined" 字面子串（访客场景为 ws://host/ws/{id}）。
   */
  private _buildUrl(): string {
    // 开发环境：通过 vite proxy 转发，所以用相对路径
    // 生产环境：用实际的服务器地址
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const host = window.location.host
    const baseUrl = `${protocol}//${host}/ws/${this.sessionId}`

    // 读取 token；localStorage.getItem 可能返回 null，也可能存入了字符串 "null"/"undefined"
    const token = localStorage.getItem('auth_token')
    if (token && token !== 'null' && token !== 'undefined') {
      return `${baseUrl}?token=${encodeURIComponent(token)}`
    }

    // 访客：不带 token，URL 干净且不含 "null"/"undefined"
    return baseUrl
  }

  /**
   * 创建 WebSocket 连接
   */
  private _connect(): void {
    // 防御：没有有效的 sessionId 时不发起连接
    if (!this.sessionId) {
      console.warn('[WS] sessionId 为空，跳过连接')
      return
    }

    this._setState(
      this.reconnectAttempts > 0
        ? ConnectionState.RECONNECTING
        : ConnectionState.CONNECTING,
    )

    // 构建访客安全的 WebSocket URL（有 token 时才追加，否则纯净 URL）
    const url = this._buildUrl()

    try {
      this.ws = new WebSocket(url)
      this.ws.onopen = this._onOpen.bind(this)
      this.ws.onmessage = this._onMessage.bind(this)
      this.ws.onclose = this._onClose.bind(this)
      this.ws.onerror = this._onError.bind(this)
    } catch (e) {
      console.error('[WS] 创建连接失败:', e)
      this._scheduleReconnect()
    }
  }

  /**
   * 连接成功回调
   */
  private _onOpen(): void {
    console.log('[WS] 连接已建立')
    this.reconnectAttempts = 0       // 重置重连计数
    this._setState(ConnectionState.CONNECTED)
    this._startHeartbeat()           // 开始心跳
  }

  /**
   * 收到消息回调
   */
  private _onMessage(event: MessageEvent): void {
    try {
      const message: ServerMessage = JSON.parse(event.data)

      // pong 消息只更新时间，不分发给监听器
      if (message.type === 'pong') {
        this.lastPongTime = Date.now()
        return
      }

      // 分发给所有监听器
      this.messageHandlers.forEach((handler) => {
        try {
          handler(message)
        } catch (e) {
          console.error('[WS] 消息处理器异常:', e)
        }
      })
    } catch (e) {
      console.error('[WS] 消息解析失败:', event.data)
    }
  }

  /**
   * 连接关闭回调
   */
  private _onClose(event: CloseEvent): void {
    console.log(`[WS] 连接关闭: code=${event.code}, reason=${event.reason}`)
    this.ws = null
    this._clearTimers()

    // code 1000 = 正常关闭（主动断开），不重连
    // 其他 code = 异常关闭，尝试重连
    if (event.code !== 1000) {
      this._scheduleReconnect()
    } else {
      this._setState(ConnectionState.DISCONNECTED)
    }
  }

  /**
   * 连接错误回调
   */
  private _onError(event: Event): void {
    console.error('[WS] 连接错误:', event)
    // onclose 会紧接着触发，重连逻辑在 onclose 里处理
  }

  // --- 重连逻辑（指数退避） ---

  /**
   * 安排重连
   *
   * 等待时间：1s, 2s, 4s, 8s, 16s（指数增长）
   */
  private _scheduleReconnect(): void {
    if (this.reconnectAttempts >= this.maxReconnectAttempts) {
      console.error('[WS] 重连次数已达上限，放弃重连')
      this._setState(ConnectionState.FAILED)
      return
    }

    // 指数退避：baseDelay * 2^attempts
    const delay = this.baseReconnectDelay * Math.pow(2, this.reconnectAttempts)
    console.log(`[WS] ${delay}ms 后重连 (第 ${this.reconnectAttempts + 1} 次)`)

    this._setState(ConnectionState.RECONNECTING)
    this.reconnectTimer = setTimeout(() => {
      this.reconnectAttempts++
      this._connect()
    }, delay)
  }

  // --- 心跳保活 ---

  /**
   * 开始心跳
   *
   * 每 30 秒发一次 ping，如果 60 秒没收到 pong 就认为连接断了
   */
  private _startHeartbeat(): void {
    this._stopHeartbeat()
    this.lastPongTime = Date.now()

    this.heartbeatTimer = setInterval(() => {
      if (this.state !== ConnectionState.CONNECTED) {
        this._stopHeartbeat()
        return
      }

      // 检查上次 pong 是否超时（60 秒）
      if (Date.now() - this.lastPongTime > 60000) {
        console.warn('[WS] 心跳超时，断开重连')
        this.ws?.close(4000, 'Heartbeat timeout')
        return
      }

      // 发送 ping
      this.send({ type: 'ping' })
    }, this.heartbeatInterval)
  }

  private _stopHeartbeat(): void {
    if (this.heartbeatTimer) {
      clearInterval(this.heartbeatTimer)
      this.heartbeatTimer = null
    }
  }

  // --- 工具方法 ---

  private _setState(state: ConnectionState): void {
    if (this.state === state) return
    this.state = state
    // 通知所有状态监听器
    this.stateChangeHandlers.forEach((handler) => handler(state))
  }

  private _clearTimers(): void {
    this._stopHeartbeat()
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer)
      this.reconnectTimer = null
    }
  }
}

// ============================================================
// 全局单例
//
// 整个应用只有一个 WebSocket 连接
// 所有组件通过这个单例来收发消息
// ============================================================

export const wsManager = new WebSocketManager()
