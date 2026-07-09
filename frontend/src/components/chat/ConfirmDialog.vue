<script setup lang="ts">
/**
 * ConfirmDialog.vue
 *
 * 处理 4 个 HITL 确认点的统一确认对话框（WebSocket-primary）。
 * 根据 sessionStore.pendingConfirm.phase 切换 UI，并通过
 * sessionStore.sendConfirm(action, data) 经 WebSocket 发送确认操作。
 *
 * 4 个确认点：
 * - human_confirm    案情确认：Markdown 案情描述 + approve / reject(modification)
 * - statute_confirm  法条确认：法条表格 + approve / remove(indices) / add(queries) / skip
 * - case_confirm     案例确认：案例表格 + approve / remove(indices) / add(queries) / skip
 * - document_confirm 文书确认：Markdown 文书 + approve / reject(modification) / change_type(document_type)
 *
 * 需求：11.1–11.12, 20.4
 * 后端契约：backend/app/api/websocket.py _handle_confirm
 */
import { computed, ref, watch } from 'vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import { ElNotification } from 'element-plus'
import { useSessionStore } from '@/stores/session'
import type {
  CaseConfirmData,
  StatuteConfirmData,
  CaseSearchConfirmData,
  DocumentConfirmData,
} from '@/types'

const sessionStore = useSessionStore()

// ============================================================
// 本地状态
// ============================================================

/** 对话框是否可见（跟随 store 的待确认状态） */
const visible = computed<boolean>(() => sessionStore.hasConfirmPending)

/** 当前确认阶段 */
const phase = computed(() => sessionStore.pendingConfirm?.phase ?? null)

/** 处理中标志（Req 20.4：禁用按钮 + loading） */
const processing = ref(false)

/** 是否展示反馈输入框（reject / request-changes 时） */
const showFeedback = ref(false)
/** 用户反馈文本（modification） */
const feedbackText = ref('')

/**
 * 法条/案例确认的本地暂存（先在本地"审阅、增删"，点击"确认"时一次性提交）
 * - stagedRemoved: 用户标记要排除的原始条目索引（0-based，对应后端列表顺序）
 * - stagedAdded:   用户补充的检索关键词（尚未发送）
 */
const stagedRemoved = ref<Set<number>>(new Set())
const stagedAdded = ref<string[]>([])

/** 补充检索关键词输入框 */
const addQueryInput = ref('')

/** 更换文书类型输入（change_type 操作） */
const newDocumentType = ref('')
/** 是否展示更换文书类型输入框 */
const showChangeType = ref(false)

// ============================================================
// 类型收窄的数据访问器
// pendingConfirm.data 依据 phase 断言为具体类型
// ============================================================

const caseData = computed<CaseConfirmData | null>(() =>
  phase.value === 'human_confirm'
    ? (sessionStore.pendingConfirm?.data as CaseConfirmData)
    : null,
)

const statuteData = computed<StatuteConfirmData | null>(() =>
  phase.value === 'statute_confirm'
    ? (sessionStore.pendingConfirm?.data as StatuteConfirmData)
    : null,
)

const caseSearchData = computed<CaseSearchConfirmData | null>(() =>
  phase.value === 'case_confirm'
    ? (sessionStore.pendingConfirm?.data as CaseSearchConfirmData)
    : null,
)

const documentData = computed<DocumentConfirmData | null>(() =>
  phase.value === 'document_confirm'
    ? (sessionStore.pendingConfirm?.data as DocumentConfirmData)
    : null,
)

// ============================================================
// 计算属性
// ============================================================

/** 对话框标题（依据 phase，Req 11.2） */
const dialogTitle = computed<string>(() => {
  switch (phase.value) {
    case 'human_confirm':
      return '确认案情摘要'
    case 'statute_confirm':
      return '确认检索法条'
    case 'case_confirm':
      return '确认参考案例'
    case 'document_confirm':
      return '确认法律文书'
    default:
      return '请确认'
  }
})

/** 案情确认：Markdown → HTML → 消毒（Req 11.12） */
const renderedCaseContent = computed<string>(() => {
  const d = caseData.value
  if (!d) return ''
  const raw = d.professional_description || d.structured_case?.summary || ''
  const html = marked.parse(raw, { async: false }) as string
  return DOMPurify.sanitize(html)
})

/** 文书确认：Markdown → HTML → 消毒（Req 11.12） */
const renderedDocumentContent = computed<string>(() => {
  const d = documentData.value
  if (!d) return ''
  const raw = d.document?.content || ''
  const html = marked.parse(raw, { async: false }) as string
  return DOMPurify.sanitize(html)
})

// ============================================================
// 状态重置（对话框打开 / 阶段变化时，Req 6 里的重置要求）
// ============================================================

watch(
  () => sessionStore.pendingConfirm,
  () => {
    showFeedback.value = false
    feedbackText.value = ''
    stagedRemoved.value = new Set()
    stagedAdded.value = []
    addQueryInput.value = ''
    newDocumentType.value = ''
    showChangeType.value = false
    processing.value = false
  },
)

// ============================================================
// 通用发送封装（Req 20.4：loading + try/catch）
// ============================================================

async function emitConfirm(
  action: 'approve' | 'reject' | 'remove' | 'add' | 'skip' | 'change_type',
  data: Record<string, unknown> = {},
) {
  if (processing.value) return
  processing.value = true
  try {
    // sendConfirm 会经 WebSocket 发送并清除 pendingConfirm（对话框随之隐藏）
    await Promise.resolve(sessionStore.sendConfirm(action, data))
  } catch (e) {
    processing.value = false
    console.error('[ConfirmDialog] 发送确认失败:', e)
    ElNotification.error({
      title: '发送失败',
      message: '确认操作发送失败，请检查连接后重试',
    })
  }
}

// ============================================================
// 各操作处理函数
// ============================================================

/** 确认 / 确认全部（approve，Req 11.7） */
function handleApprove() {
  emitConfirm('approve', {})
}

/** 展开反馈输入框（reject / request-changes，Req 11.8） */
function handleShowFeedback() {
  showFeedback.value = true
}

/** 提交反馈（reject，Req 11.9） */
function handleReject() {
  const text = feedbackText.value.trim()
  if (!text) {
    ElNotification.warning({
      title: '请填写修改意见',
      message: '提交前请先输入具体的修改意见',
    })
    return
  }
  emitConfirm('reject', { modification: text })
}

// ============================================================
// 法条 / 案例检索确认：本地暂存模型
//
// 用户可以逐条移除、逐条补充检索关键词，所有修改先暂存在本地，
// 直到点击"确认"才通过 sessionStore.submitRetrievalConfirm 一次性提交。
// ============================================================

/** 当前检索确认阶段（statute_confirm / case_confirm），否则 null */
const retrievalPhase = computed<'statute_confirm' | 'case_confirm' | null>(() =>
  phase.value === 'statute_confirm' || phase.value === 'case_confirm'
    ? phase.value
    : null,
)

/** 已暂存移除的条目数量 */
const removedCount = computed<number>(() => stagedRemoved.value.size)

/** 法条表格行样式：被移除的行置灰划线 */
function statuteRowClass({ rowIndex }: { rowIndex: number }): string {
  return isRemoved(rowIndex) ? 'row-removed' : ''
}

/** 案例表格行样式：被移除的行置灰划线 */
function caseRowClass({ rowIndex }: { rowIndex: number }): string {
  return isRemoved(rowIndex) ? 'row-removed' : ''
}

/** 某条目是否已被暂存移除（按原始索引判断） */
function isRemoved(index: number): boolean {
  return stagedRemoved.value.has(index)
}

/** 切换某条目的移除状态（逐条 Remove / 撤销移除） */
function toggleRemove(index: number) {
  const next = new Set(stagedRemoved.value)
  if (next.has(index)) {
    next.delete(index)
  } else {
    next.add(index)
  }
  stagedRemoved.value = next
}

/** 添加一条补充检索关键词到本地暂存列表 */
function stageAddQuery() {
  const raw = addQueryInput.value.trim()
  if (!raw) {
    ElNotification.warning({
      title: '请输入检索关键词',
      message: '请输入要补充检索的关键词后再添加',
    })
    return
  }
  // 支持一次粘贴多个（逗号 / 空格分隔），去重去空
  const parts = raw
    .split(/[,，\s]+/)
    .map((q) => q.trim())
    .filter((q) => q.length > 0)
  for (const p of parts) {
    if (!stagedAdded.value.includes(p)) {
      stagedAdded.value.push(p)
    }
  }
  addQueryInput.value = ''
}

/** 从本地暂存列表移除一条补充关键词（按索引） */
function unstageAddQuery(index: number) {
  stagedAdded.value.splice(index, 1)
}

/**
 * 提交检索确认（确认全部 / 跳过）
 *
 * 把本地暂存的"移除 + 补充"连同最终动作一次性交给 store，
 * 由 store 串行发送给后端（remove → add → approve/skip）。
 */
async function submitRetrieval(finalAction: 'approve' | 'skip') {
  const rp = retrievalPhase.value
  if (!rp || processing.value) return

  processing.value = true
  try {
    await sessionStore.submitRetrievalConfirm(rp, {
      removedIndices: [...stagedRemoved.value],
      addedQueries: [...stagedAdded.value],
      finalAction,
    })
  } catch (e) {
    processing.value = false
    console.error('[ConfirmDialog] 提交检索确认失败:', e)
    ElNotification.error({
      title: '提交失败',
      message: '确认操作发送失败，请检查连接后重试',
    })
  }
}

/** 确认全部（应用暂存修改后放行） */
function handleRetrievalApprove() {
  submitRetrieval('approve')
}

/** 跳过检索确认（忽略暂存修改，直接跳过） */
function handleRetrievalSkip() {
  submitRetrieval('skip')
}

/** 展开更换文书类型输入框 */
function handleShowChangeType() {
  showChangeType.value = true
}

/** 提交更换文书类型（change_type，data.document_type） */
function handleChangeType() {
  const type = newDocumentType.value.trim()
  if (!type) {
    ElNotification.warning({
      title: '请填写文书类型',
      message: '请输入希望更换的文书类型',
    })
    return
  }
  emitConfirm('change_type', { document_type: type })
}
</script>

<template>
  <el-dialog
    :model-value="visible"
    :title="dialogTitle"
    width="70%"
    :close-on-click-modal="false"
    :close-on-press-escape="false"
    :show-close="false"
    append-to-body
    class="confirm-dialog"
  >
    <!-- 可滚动内容区（Req 11.3） -->
    <div class="confirm-body">
      <!-- ============================================================
           1) 案情确认 human_confirm
           ============================================================ -->
      <template v-if="phase === 'human_confirm' && caseData">
        <div class="confirm-meta">
          <el-tag type="info">案情完整度评分：{{ caseData.intake_score }}</el-tag>
        </div>
        <p v-if="caseData.message" class="confirm-message">{{ caseData.message }}</p>
        <div class="markdown-body" v-html="renderedCaseContent"></div>
      </template>

      <!-- ============================================================
           2) 法条确认 statute_confirm
           ============================================================ -->
      <template v-else-if="phase === 'statute_confirm' && statuteData">
        <p v-if="statuteData.message" class="confirm-message">{{ statuteData.message }}</p>
        <el-table
          :data="statuteData.statutes"
          border
          stripe
          size="small"
          max-height="420"
          :row-class-name="statuteRowClass"
        >
          <el-table-column type="index" label="#" width="52" />
          <el-table-column prop="law_name" label="法律名称" min-width="160" />
          <el-table-column prop="article_number" label="条号" width="140" />
          <el-table-column prop="content" label="内容" min-width="240" show-overflow-tooltip />
          <el-table-column prop="score" label="相关度" width="82" />
          <el-table-column label="操作" width="92" fixed="right">
            <template #default="{ $index }">
              <el-button
                v-if="!isRemoved($index)"
                link
                type="danger"
                size="small"
                :disabled="processing"
                @click="toggleRemove($index)"
              >
                移除
              </el-button>
              <el-button
                v-else
                link
                type="info"
                size="small"
                :disabled="processing"
                @click="toggleRemove($index)"
              >
                撤销
              </el-button>
            </template>
          </el-table-column>
        </el-table>

        <!-- 补充检索关键词（本地暂存，确认时统一提交） -->
        <div class="add-queries">
          <div class="add-queries__input">
            <el-input
              v-model="addQueryInput"
              placeholder="补充检索关键词（可多次添加，回车或点击添加）"
              clearable
              :disabled="processing"
              @keyup.enter="stageAddQuery"
            />
            <el-button :disabled="processing" @click="stageAddQuery">添加</el-button>
          </div>
          <div v-if="stagedAdded.length" class="staged-queries">
            <el-tag
              v-for="(q, i) in stagedAdded"
              :key="`${q}-${i}`"
              closable
              type="success"
              :disable-transitions="false"
              @close="unstageAddQuery(i)"
            >
              {{ q }}
            </el-tag>
          </div>
        </div>

        <p v-if="removedCount || stagedAdded.length" class="staging-summary">
          待提交：移除 {{ removedCount }} 条，补充 {{ stagedAdded.length }} 个关键词
        </p>
      </template>

      <!-- ============================================================
           3) 案例确认 case_confirm
           ============================================================ -->
      <template v-else-if="phase === 'case_confirm' && caseSearchData">
        <p v-if="caseSearchData.message" class="confirm-message">{{ caseSearchData.message }}</p>
        <el-table
          :data="caseSearchData.cases"
          border
          stripe
          size="small"
          max-height="420"
          :row-class-name="caseRowClass"
        >
          <el-table-column type="index" label="#" width="52" />
          <el-table-column prop="title" label="标题" min-width="180" show-overflow-tooltip />
          <el-table-column prop="case_number" label="案号" width="160" show-overflow-tooltip />
          <el-table-column prop="ruling_points" label="裁判要点" min-width="240" show-overflow-tooltip />
          <el-table-column prop="relevance_score" label="相关度" width="82" />
          <el-table-column label="操作" width="92" fixed="right">
            <template #default="{ $index }">
              <el-button
                v-if="!isRemoved($index)"
                link
                type="danger"
                size="small"
                :disabled="processing"
                @click="toggleRemove($index)"
              >
                移除
              </el-button>
              <el-button
                v-else
                link
                type="info"
                size="small"
                :disabled="processing"
                @click="toggleRemove($index)"
              >
                撤销
              </el-button>
            </template>
          </el-table-column>
        </el-table>

        <!-- 补充检索关键词（本地暂存，确认时统一提交） -->
        <div class="add-queries">
          <div class="add-queries__input">
            <el-input
              v-model="addQueryInput"
              placeholder="补充检索关键词（可多次添加，回车或点击添加）"
              clearable
              :disabled="processing"
              @keyup.enter="stageAddQuery"
            />
            <el-button :disabled="processing" @click="stageAddQuery">添加</el-button>
          </div>
          <div v-if="stagedAdded.length" class="staged-queries">
            <el-tag
              v-for="(q, i) in stagedAdded"
              :key="`${q}-${i}`"
              closable
              type="success"
              :disable-transitions="false"
              @close="unstageAddQuery(i)"
            >
              {{ q }}
            </el-tag>
          </div>
        </div>

        <p v-if="removedCount || stagedAdded.length" class="staging-summary">
          待提交：移除 {{ removedCount }} 个，补充 {{ stagedAdded.length }} 个关键词
        </p>
      </template>

      <!-- ============================================================
           4) 文书确认 document_confirm
           ============================================================ -->
      <template v-else-if="phase === 'document_confirm' && documentData">
        <div class="confirm-meta">
          <el-tag>{{ documentData.document.title || documentData.document_type }}</el-tag>
          <el-tag type="info">类型：{{ documentData.document_type }}</el-tag>
          <el-tag type="success">文书评分：{{ documentData.doc_score }}</el-tag>
        </div>
        <p v-if="documentData.message" class="confirm-message">{{ documentData.message }}</p>
        <div class="markdown-body" v-html="renderedDocumentContent"></div>

        <!-- 更换文书类型输入 -->
        <div v-if="showChangeType" class="change-type">
          <el-input
            v-model="newDocumentType"
            placeholder="请输入新的文书类型（如：法律意见书 / 起诉状 / 律师函）"
            clearable
            :disabled="processing"
          />
        </div>
      </template>

      <!-- 反馈输入框（human_confirm / document_confirm 的 reject） -->
      <div v-if="showFeedback" class="feedback-area">
        <el-input
          v-model="feedbackText"
          type="textarea"
          :rows="4"
          placeholder="请输入具体的修改意见"
          :disabled="processing"
        />
      </div>
    </div>

    <!-- ============================================================
         底部操作按钮（依 phase 切换）
         ============================================================ -->
    <template #footer>
      <!-- 案情确认 -->
      <template v-if="phase === 'human_confirm'">
        <template v-if="!showFeedback">
          <el-button :disabled="processing" @click="handleShowFeedback">修改</el-button>
          <el-button type="primary" :loading="processing" @click="handleApprove">确认</el-button>
        </template>
        <template v-else>
          <el-button :disabled="processing" @click="showFeedback = false">返回</el-button>
          <el-button type="primary" :loading="processing" @click="handleReject">提交修改意见</el-button>
        </template>
      </template>

      <!-- 法条确认（逐条移除 / 补充关键词在正文内暂存，此处仅提交） -->
      <template v-else-if="phase === 'statute_confirm'">
        <el-button :disabled="processing" @click="handleRetrievalSkip">跳过</el-button>
        <el-button type="primary" :loading="processing" @click="handleRetrievalApprove">
          确认{{ removedCount || stagedAdded.length ? '并应用修改' : '全部' }}
        </el-button>
      </template>

      <!-- 案例确认（逐条移除 / 补充关键词在正文内暂存，此处仅提交） -->
      <template v-else-if="phase === 'case_confirm'">
        <el-button :disabled="processing" @click="handleRetrievalSkip">跳过</el-button>
        <el-button type="primary" :loading="processing" @click="handleRetrievalApprove">
          确认{{ removedCount || stagedAdded.length ? '并应用修改' : '全部' }}
        </el-button>
      </template>

      <!-- 文书确认 -->
      <template v-else-if="phase === 'document_confirm'">
        <template v-if="showFeedback">
          <el-button :disabled="processing" @click="showFeedback = false">返回</el-button>
          <el-button type="primary" :loading="processing" @click="handleReject">提交修改意见</el-button>
        </template>
        <template v-else-if="showChangeType">
          <el-button :disabled="processing" @click="showChangeType = false">返回</el-button>
          <el-button type="primary" :loading="processing" @click="handleChangeType">提交新类型</el-button>
        </template>
        <template v-else>
          <el-button :disabled="processing" @click="handleShowChangeType">更换文书类型</el-button>
          <el-button :disabled="processing" @click="handleShowFeedback">要求修改</el-button>
          <el-button type="primary" :loading="processing" @click="handleApprove">确认</el-button>
        </template>
      </template>
    </template>
  </el-dialog>
</template>

<style scoped>
.confirm-body {
  max-height: 60vh;
  overflow-y: auto;
  padding-right: 4px;
}

.confirm-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}

.confirm-message {
  margin: 0 0 12px;
  color: var(--color-text-secondary, #4b5563);
  line-height: 1.6;
}

.add-queries,
.change-type,
.feedback-area {
  margin-top: 16px;
}

/* 补充检索：输入框 + 添加按钮 */
.add-queries__input {
  display: flex;
  gap: 8px;
}

.add-queries__input .el-input {
  flex: 1;
}

/* 已暂存的补充关键词（chips） */
.staged-queries {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}

/* 暂存汇总提示 */
.staging-summary {
  margin: 10px 0 0;
  font-size: 13px;
  color: var(--color-text-secondary, #4b5563);
}

/* 被标记移除的表格行：置灰 + 划线 */
.confirm-dialog :deep(.row-removed) {
  opacity: 0.55;
}

.confirm-dialog :deep(.row-removed .cell) {
  text-decoration: line-through;
}

/* ============================================================
   Markdown 排版（案情 / 文书内容，:deep 穿透 v-html）
   ============================================================ */
.markdown-body {
  line-height: 1.7;
  font-size: 14px;
  color: var(--color-text-primary, #1f2937);
}

.markdown-body :deep(h1),
.markdown-body :deep(h2),
.markdown-body :deep(h3),
.markdown-body :deep(h4) {
  margin: 14px 0 8px;
  font-weight: 600;
  line-height: 1.3;
}

.markdown-body :deep(h1) {
  font-size: 1.4em;
}
.markdown-body :deep(h2) {
  font-size: 1.25em;
}
.markdown-body :deep(h3) {
  font-size: 1.1em;
}

.markdown-body :deep(p) {
  margin: 8px 0;
}

.markdown-body :deep(ul),
.markdown-body :deep(ol) {
  margin: 8px 0;
  padding-left: 22px;
}

.markdown-body :deep(li) {
  margin: 4px 0;
}

.markdown-body :deep(strong) {
  font-weight: 600;
}

.markdown-body :deep(blockquote) {
  margin: 8px 0;
  padding: 4px 12px;
  border-left: 3px solid var(--color-border, #e5e7eb);
  color: var(--color-text-secondary, #4b5563);
}

.markdown-body :deep(code) {
  padding: 2px 5px;
  font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace;
  font-size: 0.9em;
  background: var(--color-bg-code, #f3f4f6);
  border-radius: var(--radius-sm, 4px);
}

.markdown-body :deep(pre) {
  margin: 8px 0;
  padding: 12px;
  overflow-x: auto;
  background: var(--color-bg-code, #f3f4f6);
  border-radius: var(--radius-md, 8px);
}

.markdown-body :deep(pre code) {
  padding: 0;
  background: transparent;
}

.markdown-body :deep(table) {
  border-collapse: collapse;
  margin: 8px 0;
  width: 100%;
}

.markdown-body :deep(th),
.markdown-body :deep(td) {
  border: 1px solid var(--color-border, #e5e7eb);
  padding: 6px 10px;
  text-align: left;
}
</style>
