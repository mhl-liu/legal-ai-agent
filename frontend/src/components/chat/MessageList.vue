<script setup lang="ts">
/**
 * MessageList.vue
 *
 * 聊天消息列表容器。
 * - 按时间顺序渲染 sessionStore.messages 中的所有消息（MessageBubble）
 * - 流式输出中：在末尾额外渲染一条 assistant 气泡（闪烁光标由气泡内部实现）
 * - 处理中（非流式）：在末尾显示三点跳动的“正在输入”指示器
 * - 自动滚动到底部（新消息 / 流式内容更新 / 挂载时）
 *
 * 需求：7.1–7.6, 9.1–9.4, 20.3
 */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useSessionStore } from '@/stores/session'
import MessageBubble from '@/components/chat/MessageBubble.vue'

const sessionStore = useSessionStore()

// 滚动容器引用（Req 7.2）
const scrollContainer = ref<HTMLElement | null>(null)

/** 已持久化的消息列表（按时间顺序，Req 7.1） */
const messages = computed(() => sessionStore.messages)

/** 是否显示末尾的流式气泡（Req 9.1–9.4） */
const showStreamingBubble = computed(() => sessionStore.isStreaming)

/** 是否显示“正在输入”指示器：处理中且未在流式输出（Req 7.6, 20.3） */
const showTypingIndicator = computed(
  () => sessionStore.isProcessing && !sessionStore.isStreaming,
)

/**
 * 滚动到底部。
 * 在 DOM 更新后（nextTick）再设置 scrollTop，确保读取到最新的 scrollHeight。
 */
async function scrollToBottom(): Promise<void> {
  await nextTick()
  const el = scrollContainer.value
  if (el) {
    el.scrollTop = el.scrollHeight
  }
}

// 新消息时自动滚动（Req 7.2）
watch(
  () => sessionStore.messages.length,
  () => {
    void scrollToBottom()
  },
)

// 流式内容更新时自动滚动（Req 7.2, 9.x）
watch(
  () => sessionStore.streamingContent,
  () => {
    void scrollToBottom()
  },
)

// 处理中 / 流式状态切换时也滚动，确保指示器可见
watch(
  () => [sessionStore.isProcessing, sessionStore.isStreaming],
  () => {
    void scrollToBottom()
  },
)

// 挂载后滚动到底部（恢复会话时已有历史消息）
onMounted(() => {
  void scrollToBottom()
})
</script>

<template>
  <div ref="scrollContainer" class="message-list">
    <!-- 历史消息（按时间顺序） -->
    <MessageBubble
      v-for="msg in messages"
      :key="msg.id"
      :role="msg.role"
      :content="msg.content"
      :timestamp="msg.timestamp"
    />

    <!-- 流式输出中的临时 assistant 气泡（Req 9.1–9.4） -->
    <MessageBubble
      v-if="showStreamingBubble"
      key="__streaming__"
      role="assistant"
      :content="sessionStore.streamingContent"
      :is-streaming="true"
    />

    <!-- “正在输入”指示器（Req 7.6, 20.3） -->
    <div v-if="showTypingIndicator" class="typing-indicator" role="status" aria-live="polite">
      <div class="typing-indicator__bubble">
        <span class="typing-dot"></span>
        <span class="typing-dot"></span>
        <span class="typing-dot"></span>
      </div>
      <span v-if="sessionStore.processingMessage" class="typing-indicator__text">
        {{ sessionStore.processingMessage }}
      </span>
    </div>
  </div>
</template>

<style scoped>
/* ============================================================
   列表容器：可滚动、占满可用高度（Req 7.x）
   ============================================================ */
.message-list {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 16px;
  display: flex;
  flex-direction: column;
  scroll-behavior: smooth;
}

/* ============================================================
   “正在输入”指示器（三点跳动动画）
   ============================================================ */
.typing-indicator {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 8px 0;
  align-self: flex-start;
}

.typing-indicator__bubble {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 10px 14px;
  background: var(--color-bg-bubble-ai, #f3f4f6);
  border-radius: var(--radius-lg, 12px);
  border-bottom-left-radius: var(--radius-sm, 4px);
  box-shadow: var(--shadow-sm, 0 1px 2px rgba(0, 0, 0, 0.05));
}

.typing-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--color-text-muted, #9ca3af);
  animation: typing-bounce 1.4s infinite ease-in-out both;
}

.typing-dot:nth-child(1) {
  animation-delay: -0.32s;
}

.typing-dot:nth-child(2) {
  animation-delay: -0.16s;
}

.typing-dot:nth-child(3) {
  animation-delay: 0s;
}

.typing-indicator__text {
  font-size: 12px;
  color: var(--color-text-muted, #9ca3af);
}

@keyframes typing-bounce {
  0%,
  80%,
  100% {
    transform: scale(0.6);
    opacity: 0.5;
  }
  40% {
    transform: scale(1);
    opacity: 1;
  }
}

/* 尊重减少动效偏好 */
@media (prefers-reduced-motion: reduce) {
  .message-list {
    scroll-behavior: auto;
  }
  .typing-dot {
    animation: none;
  }
}
</style>
