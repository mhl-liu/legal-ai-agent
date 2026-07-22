/**
 * 全局类型定义
 *
 * 与后端 state.py / websocket.py 严格对齐
 */

// ============================================================
// 阶段枚举
// 对应后端 graph.py 的 11 个节点
// ============================================================

export enum AgentPhase {
  INTAKE = 'intake',                         // 案情采集
  SCORING = 'scoring',                       // 案情评分
  HUMAN_CONFIRM = 'human_confirm',           // 案情确认 ← 第1个确认点
  STATUTE_RETRIEVAL = 'statute_retrieval',   // 法条检索
  STATUTE_CONFIRM = 'statute_confirm',       // 法条确认 ← 第2个确认点
  CASE_SEARCH = 'case_search',               // 案例检索
  CASE_CONFIRM = 'case_confirm',             // 案例确认 ← 第3个确认点
  DOCUMENT_GENERATION = 'document_generation', // 文书生成
  DOCUMENT_SCORING = 'document_scoring',     // 文书评分
  DOCUMENT_CONFIRM = 'document_confirm',     // 文书确认 ← 第4个确认点
  COMPLETED = 'completed',                   // 咨询完成
}

// ============================================================
// 节点组枚举（node_groups）— 前端 toggle 使用
// 与后端 app.agents.plan.NodeGroup 一一对应
// ============================================================

export enum NodeGroup {
  INTAKE = 'intake_group',           // 案情摘要组
  STATUTE = 'statute_group',         // 法条搜索组
  CASE = 'case_group',               // 案例搜索组
  DOCUMENT = 'document_group',       // 法律文书组
}

export const NODE_GROUP_LABELS: Record<NodeGroup, { label: string; icon: string }> = {
  [NodeGroup.INTAKE]:   { label: '案情摘要', icon: '📋' },
  [NodeGroup.STATUTE]:  { label: '法条搜索', icon: '📜' },
  [NodeGroup.CASE]:     { label: '案例搜索', icon: '📂' },
  [NodeGroup.DOCUMENT]: { label: '法律文书', icon: '📄' },
}

// 阶段的中文名称和图标（用于 UI 展示）
export const PHASE_META: Record<AgentPhase, { label: string; icon: string; order: number }> = {
  [AgentPhase.INTAKE]: { label: '案情采集', icon: '📝', order: 1 },
  [AgentPhase.SCORING]: { label: '案情评估', icon: '📊', order: 2 },
  [AgentPhase.HUMAN_CONFIRM]: { label: '案情确认', icon: '✅', order: 3 },
  [AgentPhase.STATUTE_RETRIEVAL]: { label: '法条检索', icon: '📜', order: 4 },
  [AgentPhase.STATUTE_CONFIRM]: { label: '法条确认', icon: '⚖️', order: 5 },
  [AgentPhase.CASE_SEARCH]: { label: '案例检索', icon: '📂', order: 6 },
  [AgentPhase.CASE_CONFIRM]: { label: '案例确认', icon: '🔍', order: 7 },
  [AgentPhase.DOCUMENT_GENERATION]: { label: '文书生成', icon: '📄', order: 8 },
  [AgentPhase.DOCUMENT_SCORING]: { label: '文书评分', icon: '⭐', order: 9 },
  [AgentPhase.DOCUMENT_CONFIRM]: { label: '文书确认', icon: '✍️', order: 10 },
  [AgentPhase.COMPLETED]: { label: '咨询完成', icon: '🎉', order: 11 },

}

// ============================================================
// 消息模型
// 对应后端 messages 列表中的每条消息
// ============================================================

export interface ChatMessage {
  id: string                    // 前端生成的唯一 ID
  role: 'user' | 'assistant' | 'system'
  content: string               // 消息内容（可能包含 Markdown）
  timestamp: string             // ISO 时间字符串
  phase?: AgentPhase            // 该消息属于哪个阶段
  metadata?: Record<string, any>  // 附加信息（如错误标记）
  isStreaming?: boolean         // 是否正在流式输出中
}

// ============================================================
// 确认数据模型
// 后端有 4 个确认节点，每个节点发给前端的数据结构不同
// ============================================================

/**
 * 第1个确认点：案情确认
 *
 * 后端字段：case_confirmed
 * 用户操作：approve（确认）/ reject（修改）
 */
export interface CaseConfirmData {
  structured_case: {
    summary: string             // 案情摘要
    case_type: string           // 案件类型（如 "劳动纠纷"）
    key_facts: string[]         // 关键事实列表
    parties: Record<string, string>  // 当事人（如 {"原告": "张三", "被告": "某公司"}）
    timeline?: string[]         // 时间线
    claims?: string[]           // 诉求
  }
  professional_description: string  // AI 专业改写后的案情描述
  intake_score: number              // 案情完整度评分（0-100）
  intake_retry_count: number
  actions: ('approve' | 'reject')[] // 可执行的操作
  message: string                   // 提示文字
}

/**
 * 第2个确认点：法条确认
 *
 * 后端字段：statutes_confirmed
 * 用户操作：approve / remove（排除某条）/ add（补充检索）/ skip（跳过）
 */
export interface StatuteConfirmData {
  statutes: StatuteItem[]       // 检索到的法条列表
  total: number                 // 总数
  actions: ('approve' | 'remove' | 'add' | 'skip')[]
  message: string
}

export interface StatuteItem {
  article_number: string        // 条号，如 "第一百八十二条"
  content: string               // 法条内容
  law_name: string              // 法律名称，如 "中华人民共和国民法典"
  score: number                 // 相关度评分
  source?: string               // 来源标记（'user_added' 表示用户补充的）
}

/**
 * 第3个确认点：案例确认
 *
 * 后端字段：cases_confirmed
 * 用户操作：approve / remove / add / skip
 */
export interface CaseSearchConfirmData {
  cases: CaseItem[]             // 检索到的案例列表
  total: number
  actions: ('approve' | 'remove' | 'add' | 'skip')[]
  message: string
}

export interface CaseItem {
  title: string                 // 案例标题
  case_number: string           // 案号
  keywords: string              // 关键词
  ruling_points: string         // 裁判要点
  basic_facts?: string          // 基本案情
  ruling_reason?: string        // 裁判理由
  relevance_score: number       // 相关度评分
  relevance_reason: string      // 相关原因说明
  reference_value: string       // 参考价值说明
  key_similarities?: string[]   // 与当前案件的相似点
  key_differences?: string[]    // 与当前案件的不同点
  source?: string               // 来源标记
}

/**
 * 第4个确认点：文书确认
 *
 * 后端字段：document_confirmed
 * 用户操作：approve / reject（修改意见）/ change_type（换文书类型）
 */
export interface DocumentConfirmData {
  document: LegalDocument       // 生成的文书
  doc_score: number             // 文书质量评分（0-10）
  document_type: string         // 文书类型
  actions: ('approve' | 'reject' | 'change_type')[]
  message: string
}

export interface LegalDocument {
  title: string                 // 文书标题
  content: string               // 文书正文
  type: string                  // 类型标识（legal_opinion/complaint/demand_letter 等）
  key_conclusions?: string[]    // 核心结论
  risk_warnings?: string[]      // 风险提示
  suggested_actions?: string[]  // 建议行动
  claims?: string[]             // 诉讼请求（起诉状用）
}

// ============================================================
// 确认请求联合类型
// 前端收到 confirm_request 消息时，根据 phase 判断用哪个类型
// ============================================================

export type ConfirmRequestData =
  | { phase: 'human_confirm'; data: CaseConfirmData }
  | { phase: 'statute_confirm'; data: StatuteConfirmData }
  | { phase: 'case_confirm'; data: CaseSearchConfirmData }
  | { phase: 'document_confirm'; data: DocumentConfirmData }

// ============================================================
// 会话模型
// ============================================================

/** 创建会话后返回的数据 */
export interface Session {
  session_id: string
  user_id: string
  ws_url: string                // WebSocket 连接路径
  created_at: string
  quality_warning?: string      // 质量提示（软警告，不阻止执行）
}

/** 历史会话列表中的单条记录 */
export interface SessionHistory {
  session_id: string
  summary: string               // 一句话摘要
  case_type: string             // 案件类型
  importance: string            // 重要度
  tags: string[]                // 标签
  created_at: string
}

// ============================================================
// 完成摘要
// 会话结束时后端返回的总结
// ============================================================

export interface CompleteSummary {
  one_line_summary: string      // 一句话总结
  case_type: string
  key_issues: string[]          // 核心问题
  resolution: string            // 解决方案
  statutes_used?: string[]      // 引用的法条
  tags?: string[]
}

// ============================================================
// WebSocket 消息类型（补充）
// ============================================================

/** 执行计划更新通知 */
export interface PlanUpdatedMessage {
  type: 'plan_updated'
  plan: string[]
  node_status: Record<string, string>
  quality_warning: string
}

/** 质量提示通知 */
export interface QualityWarningMessage {
  type: 'quality_warning'
  message: string
}

/** connected 消息补充字段 */
export interface ConnectedMessage {
  type: 'connected'
  session_id: string
  phase: string
  message: string
  quality_warning?: string
}
