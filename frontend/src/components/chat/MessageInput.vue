<script setup lang="ts">
/**
 * MessageInput.vue
 *
 * 底部消息输入框（WebSocket 主导流程）。
 * - 多行自增高的 textarea，v-model 绑定本地 draft
 * - Enter 发送，Shift+Enter 换行（Req 10.4 / 10.5）
 * - 连接断开 / 处理中 / 流式中 / 已完成 / 有待确认时禁用（Req 10.6–10.8）
 * - 空白内容不发送（Req 10.3）
 * - 有待确认请求时整体隐藏，交给 ConfirmDialog（Req 20.2）
 * - 发送走 sessionStore.sendMessage（WS-primary，不使用 REST）
 *
 * 需求：10.1–10.9, 20.2
 */
import { ref } from 'vue'
import { ElNotification } from 'element-plus'
import { useSessionStore } from '@/stores/session'

const sessionStore = useSessionStore()

/** 输入框草稿内容 */
const draft = ref('')

/**
 * 发送消息（Req 10.1–10.3, 10.9）
 * - 去除首尾空白后校验，空白不发送
 * - 调用 store.sendMessage（内部通过 WebSocket 发送）
 * - 成功后清空草稿；失败时保留草稿并弹出错误通知
 */
async function handleSend(): Promise<void> {
  // 禁用态下（未连接/处理中/流式中/已完成/待确认）直接忽略
  if (!sessionStore.canSendMessage) return

  const trimmed = draft.value.trim()
  if (!trimmed) return // 空白/纯空格不发送（Req 10.3）

  try {
    await sessionStore.sendMessage(trimmed)
    draft.value = '' // 成功后清空输入
  } catch (error) {
    // 发送失败：保留草稿，提示用户（Req 10.9）
    const message = error instanceof Error ? error.message : String(error)
    ElNotification.error({
      title: '发送失败',
      message: message || '消息发送失败，请重试',
    })
  }
}

/**
 * 键盘处理（Req 10.4 / 10.5）
 * - Enter：发送（阻止默认换行）
 * - Shift+Enter：插入换行（放行默认行为）
 * el-input 会转发 textarea 的原生 keydown 事件。
 */
function onEnter(event: KeyboardEvent): void {
  if (event.shiftKey) return // Shift+Enter：换行，放行默认行为
  event.preventDefault() // 阻止默认换行
  void handleSend()
}
</script>

<template>
  <!-- 有待确认请求时隐藏输入区，交给 ConfirmDialog（Req 20.2） -->
  <div v-if="!sessionStore.hasConfirmPending" class="message-input">
    <el-input
      v-model="draft"
      class="message-input__textarea"
      type="textarea"
      :autosize="{ minRows: 1, maxRows: 5 }"
      :disabled="!sessionStore.canSendMessage"
      placeholder="输入你的法律问题…（Enter 发送，Shift+Enter 换行）"
      resize="none"
      @keydown.enter="onEnter"
    />
    <el-button
      class="message-input__send"
      type="primary"
      :disabled="!sessionStore.canSendMessage"
      @click="handleSend"
    >
      发送
    </el-button>
  </div>
</template>

<style scoped>
/* ============================================================
   输入行：底部固定，textarea 撑开，发送按钮靠右
   ============================================================ */
.message-input {
  display: flex;
  align-items: flex-end;
  gap: 10px;
  padding: 12px 16px;
  border-top: 1px solid var(--color-border, #e5e7eb);
  background: var(--color-bg-input, #ffffff);
}

.message-input__textarea {
  flex: 1 1 auto;
  min-width: 0;
}

.message-input__send {
  flex: 0 0 auto;
  height: 40px;
}
</style>
