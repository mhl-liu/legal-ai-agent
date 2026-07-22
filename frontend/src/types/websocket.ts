/**
 * WebSocket 消息类型定义
 *
 * 严格对应后端 websocket.py 的消息协议
 *
 * 通信方向：
 *   Client（前端）→ Server（后端）：4 种消息
 *   Server（后端）→ Client（前端）：10 种消息
 */
import type {
    AgentPhase,
    CaseConfirmData,
    StatuteConfirmData,
    CaseSearchConfirmData,
    DocumentConfirmData,
    CompleteSummary,
} from './index'

// ============================================================
// Client → Server 消息（前端发给后端）
// ============================================================

/** 所有客户端消息的联合类型 */
export type ClientMessage =
    | ClientTextMessage
    | ClientConfirmMessage
    | ClientFeedbackMessage
    | ClientTogglePlanMessage
    | ClientPingMessage

/** 用户发送文本消息 */
export interface ClientTextMessage {
    type: 'message'
    content: string               // 用户输入的文字
}

/**
 * 用户发送确认操作
 *
 * 对应 4 个确认节点的不同操作：
 * - approve: 确认通过
 * - reject: 拒绝/要求修改（附带修改意见）
 * - remove: 排除某些项（附带索引列表）
 * - add: 补充检索（附带关键词）
 * - skip: 跳过确认
 * - change_type: 更换文书类型
 */
export interface ClientConfirmMessage {
    type: 'confirm'
    action: 'approve' | 'reject' | 'remove' | 'add' | 'skip' | 'change_type'
    data: {
        modification?: string       // reject 时：用户的修改意见
        indices?: number[]          // remove 时：要排除的项的索引
        queries?: string[]          // add 时：补充检索的关键词
        document_type?: string      // change_type 时：新的文书类型
    }
}

/** 用户发送满意度反馈（会话结束后） */
export interface ClientFeedbackMessage {
    type: 'feedback'
    rating: number                // 1-5 分
    comment: string               // 文字评价
}

/** 用户动态修改执行计划（node_groups toggle） */
export interface ClientTogglePlanMessage {
    type: 'toggle_plan'
    node_groups: string[]          // 前端勾选的 node_group 列表
}

/** 心跳 ping */
export interface ClientPingMessage {
    type: 'ping'
}

// ============================================================
// Server → Client 消息（后端发给前端）
// ============================================================

/** 所有服务端消息的联合类型 */
export type ServerMessage =
    | ServerConnectedMessage
    | ServerProcessingMessage
    | ServerStreamStartMessage
    | ServerStreamMessage
    | ServerStreamEndMessage
    | ServerPhaseUpdateMessage
    | ServerConfirmRequestMessage
    | ServerCompleteMessage
    | ServerErrorMessage
    | ServerPongMessage
    | ServerFeedbackReceivedMessage
    | ServerPlanUpdatedMessage
    | ServerQualityWarningMessage

/** 连接成功确认 */
export interface ServerConnectedMessage {
    type: 'connected'
    session_id: string            // 会话 ID
    phase: AgentPhase             // 当前阶段
    message: string               // 欢迎消息
    quality_warning?: string      // 质量提示（可选）
}

/** 正在处理中（显示 loading） */
export interface ServerProcessingMessage {
    type: 'processing'
    phase: AgentPhase
    message: string               // 如 "正在分析您的案情..."
}

/** 流式输出开始 */
export interface ServerStreamStartMessage {
    type: 'stream_start'
    phase: AgentPhase
}

/** 流式输出内容（逐字/逐段发送） */
export interface ServerStreamMessage {
    type: 'stream'
    content: string               // 本次发送的文字片段
}

/** 流式输出结束 */
export interface ServerStreamEndMessage {
    type: 'stream_end'
    phase: AgentPhase
    metadata: {
        content_length: number      // 完整内容长度
        timestamp: string           // 完成时间
    }
}

/** 阶段切换通知 */
export interface ServerPhaseUpdateMessage {
    type: 'phase_update'
    from: AgentPhase              // 从哪个阶段
    to: AgentPhase                // 到哪个阶段
    data: {
        message: string             // 切换说明
        intake_score?: number       // 案情评分（进入法条检索时）
        statutes_count?: number     // 法条数量（进入案例检索时）
        cases_count?: number        // 案例数量（进入文书生成时）
    }
}

/**
 * 确认请求（需要用户操作）
 *
 * 前端收到后应该弹出对应的确认面板
 */
export interface ServerConfirmRequestMessage {
    type: 'confirm_request'
    phase: 'human_confirm' | 'statute_confirm' | 'case_confirm' | 'document_confirm'
    data: CaseConfirmData | StatuteConfirmData | CaseSearchConfirmData | DocumentConfirmData
}

/** 会话完成 */
export interface ServerCompleteMessage {
    type: 'complete'
    summary: CompleteSummary      // 咨询总结
}

/** 错误消息 */
export interface ServerErrorMessage {
    type: 'error'
    message: string               // 错误描述
    recoverable: boolean          // 是否可恢复（true=可以重试）
}

/** 心跳 pong 响应 */
export interface ServerPongMessage {
    type: 'pong'
}

/** 反馈已收到确认 */
export interface ServerFeedbackReceivedMessage {
    type: 'feedback_received'
    message: string
}

/** 执行计划更新通知（toggle_plan 后后端推送） */
export interface ServerPlanUpdatedMessage {
    type: 'plan_updated'
    plan: string[]
    node_status: Record<string, string>
    quality_warning: string
}

/** 质量提示通知 */
export interface ServerQualityWarningMessage {
    type: 'quality_warning'
    message: string
}