<script setup lang="ts">
/**
 * ChatView.vue
 *
 * 聊天主界面容器（WebSocket 主导流程）。
 *
 * 职责：
 * - 挂载时按路由参数 sessionId 恢复会话，或新建会话并 router.replace 到带 id 的地址
 * - 顶部头部：会话 ID（短）+ 当前阶段（图标 + 名称）+ 连接状态指示器
 * - 主体布局：头部（固定） + MessageList（flex-grow 可滚动） + 底部 MessageInput
 * - ConfirmDialog 始终挂载（自身依据 store 控制显隐）
 * - 加载态 / 错误态 / 连接失败横幅 / 完成横幅
 * - 卸载时断开 WebSocket
 *
 * 需求：6.1–6.6, 4.3, 4.7, 20.5, 20.6, 20.7, 19.3
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Loading } from '@element-plus/icons-vue'
import { useSessionStore } from '@/stores/session'
import { useAppStore } from '@/stores/app'
import { ConnectionState } from '@/services/websocket'
import MessageList from '@/components/chat/MessageList.vue'
import MessageInput from '@/components/chat/MessageInput.vue'
import ConfirmDialog from '@/components/chat/ConfirmDialog.vue'

const route = useRoute()
const router = useRouter()
const sessionStore = useSessionStore()
const appStore = useAppStore()

// ============================================================
// 本地状态（Req 6.4 / 6.5）
// ============================================================

/** 初始化加载中（恢复 / 新建会话期间显示 spinner） */
const loading = ref(true)
/** 初始化错误信息（非空时显示错误态） */
const error = ref('')

// ============================================================
// 计算属性
// ============================================================

/** 会话 ID 的短展示形式（Req 6.1） */
const shortSessionId = computed(() => {
  const id = sessionStore.sessionId
  if (!id) return '—'
  return id.length > 12 ? `${id.slice(0, 8)}…${id.slice(-4)}` : id
})

/**
 * 连接状态指示器（Req 20.5 / 20.6 / 20.7）
 * 将 connectionState 映射为 { 文案, el-tag type, 圆点颜色类 }
 */
const connectionIndicator = computed<{
  label: string
  tagType: 'success' | 'warning' | 'danger' | 'info'
  dotClass: string
}>(() => {
  switch (sessionStore.connectionState) {
    case ConnectionState.CONNECTED:
      return { label: '已连接', tagType: 'success', dotClass: 'dot--success' }
    case ConnectionState.CONNECTING:
    case ConnectionState.RECONNECTING:
      return { label: '连接中…', tagType: 'warning', dotClass: 'dot--warning' }
    case ConnectionState.DISCONNECTED:
    case ConnectionState.FAILED:
    default:
      return { label: '未连接', tagType: 'danger', dotClass: 'dot--danger' }
  }
})

/** 是否处于连接彻底失败态（持久横幅，Req 4.7 / 19.3） */
const isConnectionFailed = computed(
  () => sessionStore.connectionState === ConnectionState.FAILED,
)

// ============================================================
// 生命周期（Req 6.2 / 6.3 / 4.3）
// ============================================================

onMounted(async () => {
  loading.value = true
  error.value = ''

  try {
    const routeSessionId = route.params.sessionId as string | undefined

    if (routeSessionId) {
      // 已有会话：恢复历史并重新连接（Req 4.3）
      await sessionStore.resumeSession(routeSessionId)
    } else {
      // 新会话：游客传 undefined（app.userId 为空串时）
      await sessionStore.createSession(appStore.userId || undefined)
      // 建好后把 URL 补上 sessionId，便于刷新 / 分享（Req 6.2）
      if (sessionStore.sessionId) {
        await router.replace(`/chat/${sessionStore.sessionId}`)
      }
    }
  } catch (err) {
    error.value =
      err instanceof Error ? err.message : '会话初始化失败，请稍后重试'
  } finally {
    loading.value = false
  }
})

onBeforeUnmount(() => {
  // 离开页面时断开 WebSocket，释放连接（Req 6.x）
  sessionStore.disconnect()
})

// ============================================================
// 导航
// ============================================================

function goHome() {
  void router.push('/')
}
</script>

<template>
  <div class="chat-view">
    <!-- ============================================================
         加载态（Req 6.4）
         ============================================================ -->
    <div v-if="loading" class="chat-view__center">
      <el-icon class="chat-view__spinner" :size="36">
        <Loading />
      </el-icon>
      <p class="chat-view__center-text">正在准备咨询会话…</p>
    </div>

    <!-- ============================================================
         错误态（Req 6.5）
         ============================================================ -->
    <div v-else-if="error" class="chat-view__center">
      <el-result icon="error" title="会话初始化失败" :sub-title="error">
        <template #extra>
          <el-button type="primary" @click="goHome">返回首页</el-button>
        </template>
      </el-result>
    </div>

    <!-- ============================================================
         正常聊天界面（Req 6.6 布局）
         ============================================================ -->
    <template v-else>
      <!-- 顶部头部（固定，Req 6.1） -->
      <header class="chat-header">
        <div class="chat-header__left">
          <span class="chat-header__phase">
            <span class="chat-header__phase-icon">{{
              sessionStore.currentPhaseMeta.icon
            }}</span>
            <span class="chat-header__phase-label">{{
              sessionStore.currentPhaseMeta.label
            }}</span>
          </span>
          <span class="chat-header__session">会话 {{ shortSessionId }}</span>
        </div>

        <!-- 连接状态指示器（Req 20.5 / 20.6 / 20.7）+ 自动确认开关 -->
        <div class="chat-header__right">
          <el-tooltip
            content="开启后，法条 / 案例检索结果将自动确认放行，跳过人工确认面板"
            placement="bottom"
          >
            <span class="chat-header__auto-confirm">
              <span class="chat-header__auto-confirm-label">自动确认检索</span>
              <el-switch
                :model-value="appStore.autoConfirmRetrieval"
                size="small"
                @update:model-value="(v: string | number | boolean) => appStore.setAutoConfirmRetrieval(!!v)"
              />
            </span>
          </el-tooltip>
          <el-tag :type="connectionIndicator.tagType" size="small" effect="light">
            <span class="dot" :class="connectionIndicator.dotClass"></span>
            {{ connectionIndicator.label }}
          </el-tag>
        </div>
      </header>

      <!-- 连接失败持久横幅（Req 4.7 / 19.3） -->
      <el-alert
        v-if="isConnectionFailed"
        class="chat-banner"
        type="error"
        :closable="false"
        show-icon
        title="连接已断开"
        description="无法重新连接到服务器，请检查网络后刷新页面重试。"
      />

      <!-- 完成横幅（可选 nicety，Req 6.x） -->
      <el-alert
        v-else-if="sessionStore.isCompleted && sessionStore.completeSummary"
        class="chat-banner"
        type="success"
        :closable="false"
        show-icon
        title="咨询已完成"
        :description="sessionStore.completeSummary.one_line_summary"
      />

      <!-- 消息列表（flex-grow 可滚动） -->
      <MessageList class="chat-view__messages" />

      <!-- 底部输入区（有待确认时自身隐藏，交给 ConfirmDialog） -->
      <footer class="chat-view__footer">
        <MessageInput />
      </footer>

      <!-- 确认对话框：始终挂载，自身依据 store 控制显隐 -->
      <ConfirmDialog />
    </template>
  </div>
</template>

<style scoped>
/* ============================================================
   整体布局：纵向 flex，占满视口高度（Req 6.6）
   ============================================================ */
.chat-view {
  display: flex;
  flex-direction: column;
  height: 100vh;
  min-height: 0;
  background: var(--color-bg, #f9fafb);
}

/* ============================================================
   头部：固定高度，左右布局（Req 6.1）
   ============================================================ */
.chat-header {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 20px;
  border-bottom: 1px solid var(--color-border, #e5e7eb);
  background: var(--color-bg-header, #ffffff);
}

.chat-header__left {
  display: flex;
  align-items: center;
  gap: 16px;
  min-width: 0;
}

.chat-header__phase {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  color: var(--color-text-primary, #1f2937);
}

.chat-header__phase-icon {
  font-size: 18px;
  line-height: 1;
}

.chat-header__session {
  font-size: 12px;
  color: var(--color-text-muted, #9ca3af);
  white-space: nowrap;
}

.chat-header__right {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  gap: 12px;
}

.chat-header__auto-confirm {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.chat-header__auto-confirm-label {
  font-size: 12px;
  color: var(--color-text-muted, #9ca3af);
  white-space: nowrap;
}

/* 连接状态圆点 */
.dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  margin-right: 4px;
  border-radius: 50%;
  vertical-align: middle;
}

.dot--success {
  background: var(--el-color-success, #67c23a);
}

.dot--warning {
  background: var(--el-color-warning, #e6a23c);
}

.dot--danger {
  background: var(--el-color-danger, #f56c6c);
}

/* ============================================================
   横幅（连接失败 / 完成）
   ============================================================ */
.chat-banner {
  flex: 0 0 auto;
  border-radius: 0;
}

/* ============================================================
   消息列表：撑满剩余空间并可滚动
   ============================================================ */
.chat-view__messages {
  flex: 1 1 auto;
  min-height: 0;
}

/* ============================================================
   底部输入区：固定在底部
   ============================================================ */
.chat-view__footer {
  flex: 0 0 auto;
}

/* ============================================================
   居中容器（加载态 / 错误态）
   ============================================================ */
.chat-view__center {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 24px;
}

.chat-view__spinner {
  color: var(--el-color-primary, #409eff);
  animation: chat-spin 1s linear infinite;
}

.chat-view__center-text {
  margin: 0;
  color: var(--color-text-muted, #9ca3af);
  font-size: 14px;
}

@keyframes chat-spin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .chat-view__spinner {
    animation: none;
  }
}
</style>
