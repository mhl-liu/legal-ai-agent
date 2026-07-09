<script setup lang="ts">
/**
 * MessageBubble.vue
 *
 * 渲染单条聊天消息。
 * - user:      纯文本，右对齐蓝色气泡（不解析 Markdown）
 * - assistant: 使用 marked 解析 Markdown，再经 DOMPurify 消毒后 v-html 渲染
 * - system:    小号、居中、弱化的系统提示（纯文本）
 *
 * 需求：8.1–8.6, 9.5
 */
import { computed } from 'vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'

interface Props {
  role: 'user' | 'assistant' | 'system'
  content: string
  timestamp?: string
  isStreaming?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  isStreaming: false,
})

/**
 * assistant 消息：Markdown → HTML → 消毒（Req 8.3, 8.4, 9.5）
 * marked v12 默认同步返回 string，这里显式关闭 async 并断言为 string。
 */
const renderedContent = computed<string>(() => {
  const raw = marked.parse(props.content ?? '', { async: false }) as string
  return DOMPurify.sanitize(raw)
})

/**
 * 将 ISO 时间字符串格式化为短本地时间（HH:MM）。
 * 无效时间时回退为原始字符串。
 */
function formatTimestamp(ts?: string): string {
  if (!ts) return ''
  const date = new Date(ts)
  if (Number.isNaN(date.getTime())) return ts
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}
</script>

<template>
  <!-- system 消息：居中弱化提示 -->
  <div v-if="role === 'system'" class="system-notice">
    <span class="system-notice__text">{{ content }}</span>
    <span v-if="timestamp" class="system-notice__time">{{ formatTimestamp(timestamp) }}</span>
  </div>

  <!-- user / assistant 消息气泡 -->
  <div
    v-else
    class="message-row"
    :class="{
      'message-row--user': role === 'user',
      'message-row--assistant': role === 'assistant',
    }"
  >
    <div
      class="message-bubble"
      :class="{
        'message-bubble--user': role === 'user',
        'message-bubble--assistant': role === 'assistant',
        'message-bubble--streaming': isStreaming,
      }"
    >
      <!-- assistant：渲染消毒后的 Markdown HTML -->
      <div
        v-if="role === 'assistant'"
        class="message-content markdown-body"
        v-html="renderedContent"
      ></div>

      <!-- user：纯文本，保留换行 -->
      <div v-else class="message-content message-content--plain">{{ content }}</div>

      <!-- 流式输出时的闪烁光标（Req 9.5） -->
      <span v-if="isStreaming" class="streaming-cursor" aria-hidden="true"></span>

      <!-- 时间戳（Req 8.6） -->
      <div v-if="timestamp" class="message-timestamp">
        {{ formatTimestamp(timestamp) }}
      </div>
    </div>
  </div>
</template>

<style scoped>
/* ============================================================
   行布局：控制左右对齐
   ============================================================ */
.message-row {
  display: flex;
  width: 100%;
  margin: 8px 0;
}

.message-row--user {
  justify-content: flex-end;
}

.message-row--assistant {
  justify-content: flex-start;
}

/* ============================================================
   气泡
   ============================================================ */
.message-bubble {
  position: relative;
  max-width: 72%;
  padding: 10px 14px;
  border-radius: var(--radius-lg, 12px);
  line-height: 1.6;
  font-size: 15px;
  word-break: break-word;
  overflow-wrap: anywhere;
  box-shadow: var(--shadow-sm, 0 1px 2px rgba(0, 0, 0, 0.05));
}

.message-bubble--user {
  background: var(--color-bg-bubble-user, #3b82f6);
  color: #ffffff;
  border-bottom-right-radius: var(--radius-sm, 4px);
}

.message-bubble--assistant {
  background: var(--color-bg-bubble-ai, #f3f4f6);
  color: var(--color-text-primary, #1f2937);
  border-bottom-left-radius: var(--radius-sm, 4px);
}

/* ============================================================
   消息内容
   ============================================================ */
.message-content--plain {
  white-space: pre-wrap;
}

.message-timestamp {
  margin-top: 4px;
  font-size: 11px;
  line-height: 1;
  color: var(--color-text-muted, #9ca3af);
  text-align: right;
}

.message-bubble--user .message-timestamp {
  color: rgba(255, 255, 255, 0.75);
}

/* ============================================================
   系统提示（居中、弱化）
   ============================================================ */
.system-notice {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  margin: 10px auto;
  padding: 4px 12px;
  max-width: 80%;
  font-size: 12px;
  color: var(--color-text-muted, #9ca3af);
  background: var(--color-bg-system, #f3f4f6);
  border-radius: var(--radius-md, 8px);
  text-align: center;
}

.system-notice__time {
  font-size: 11px;
  opacity: 0.8;
}

/* ============================================================
   流式光标（闪烁动画）
   ============================================================ */
.streaming-cursor {
  display: inline-block;
  width: 2px;
  height: 1em;
  margin-left: 2px;
  vertical-align: text-bottom;
  background: currentColor;
  animation: blink 1s step-start infinite;
}

@keyframes blink {
  50% {
    opacity: 0;
  }
}

/* ============================================================
   Markdown 排版（assistant 消息）
   使用 :deep() 穿透到 v-html 生成的元素
   ============================================================ */
.markdown-body :deep(h1),
.markdown-body :deep(h2),
.markdown-body :deep(h3),
.markdown-body :deep(h4) {
  margin: 12px 0 8px;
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
.markdown-body :deep(h4) {
  font-size: 1em;
}

.markdown-body :deep(p) {
  margin: 6px 0;
}

.markdown-body :deep(ul),
.markdown-body :deep(ol) {
  margin: 6px 0;
  padding-left: 22px;
}

.markdown-body :deep(li) {
  margin: 3px 0;
}

.markdown-body :deep(strong) {
  font-weight: 600;
}

.markdown-body :deep(em) {
  font-style: italic;
}

.markdown-body :deep(a) {
  color: var(--color-primary, #3b82f6);
  text-decoration: underline;
}

.markdown-body :deep(blockquote) {
  margin: 8px 0;
  padding: 4px 12px;
  border-left: 3px solid var(--color-border, #e5e7eb);
  color: var(--color-text-secondary, #4b5563);
}

/* 行内代码 */
.markdown-body :deep(code) {
  padding: 2px 5px;
  font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace;
  font-size: 0.9em;
  background: var(--color-bg-code, #f3f4f6);
  border-radius: var(--radius-sm, 4px);
}

/* 代码块 */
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

.markdown-body :deep(hr) {
  border: none;
  border-top: 1px solid var(--color-border, #e5e7eb);
  margin: 10px 0;
}

/* 首尾元素去除多余外边距，避免气泡内空白 */
.markdown-body :deep(> :first-child) {
  margin-top: 0;
}
.markdown-body :deep(> :last-child) {
  margin-bottom: 0;
}
</style>
