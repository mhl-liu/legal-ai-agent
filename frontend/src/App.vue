<template>
  <!--
    应用根组件
    布局：顶部导航 + 侧边栏 + 主内容区
  -->
  <div class="app" :class="{ 'sidebar-collapsed': !appStore.sidebarOpen }">

    <!-- 顶部导航栏 -->
    <header class="app-header">
      <div class="header-left">
        <button class="btn-icon" @click="appStore.toggleSidebar()" title="切换侧边栏">
          ☰
        </button>
        <h1 class="app-title">⚖️ 法律智能客服</h1>
      </div>
      <div class="header-right">
        <span class="user-info" v-if="appStore.isAuthenticated">
          👤 {{ appStore.username || appStore.userId }}
        </span>
        <button
          v-if="appStore.isAuthenticated"
          class="btn-text"
          @click="handleLogout"
        >
          退出
        </button>
        <router-link v-else to="/login" class="btn-text">
          登录
        </router-link>
      </div>
    </header>

    <!-- 主体区域 -->
    <div class="app-body">

      <!-- 侧边栏：历史会话列表 -->
      <aside class="app-sidebar" v-show="appStore.sidebarOpen">
        <div class="sidebar-header">
          <button class="btn-new-chat" @click="handleNewChat">
            ＋ 新建咨询
          </button>
        </div>

        <div class="sidebar-list">
          <div
            v-if="appStore.isLoadingHistory"
            class="sidebar-loading"
          >
            加载中...
          </div>

          <div
            v-else-if="appStore.sessionHistory.length === 0"
            class="sidebar-empty"
          >
            暂无历史记录
          </div>

          <div
            v-else
            v-for="item in appStore.sessionHistory"
            :key="item.session_id"
            class="sidebar-item"
            :class="{ active: item.session_id === sessionStore.sessionId }"
            @click="handleResumeSession(item.session_id)"
          >
            <div class="sidebar-item-title">{{ item.summary || '未命名咨询' }}</div>
            <div class="sidebar-item-meta">
              <span class="tag">{{ item.case_type }}</span>
              <span class="time">{{ formatDate(item.created_at) }}</span>
            </div>
          </div>
        </div>
      </aside>

      <!-- 主内容区域（路由视图） -->
      <main class="app-main">
        <router-view />
      </main>
    </div>

    <!-- Toast 提示（浮动） -->
    <div class="toast-container">
      <div
        v-for="toast in appStore.toasts"
        :key="toast.id"
        class="toast"
        :class="toast.type"
      >
        {{ toast.message }}
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, onErrorCaptured } from 'vue'
import { useRouter } from 'vue-router'
import { useAppStore } from '@/stores/app'
import { useSessionStore } from '@/stores/session'

const router = useRouter()
const appStore = useAppStore()
const sessionStore = useSessionStore()

// 页面加载时，如果已登录则加载历史
onMounted(() => {
  if (appStore.isAuthenticated) {
    appStore.loadHistory()
  }
})

// 全局错误兜底：捕获子组件未处理的异常，记录日志并提示用户
// （不阻断游客流程；返回 false 让错误继续向上传播以便控制台可见）
onErrorCaptured((err) => {
  console.error('[App] 未捕获的组件错误:', err)
  appStore.addToast('发生了一个错误，请稍后重试', 'error')
  return false
})

/** 新建咨询 */
async function handleNewChat() {
  try {
    await sessionStore.createSession(appStore.userId || undefined)
    router.push({ name: 'chat', params: { sessionId: sessionStore.sessionId } })
  } catch (e) {
    appStore.addToast('创建会话失败，请重试', 'error')
  }
}

/** 恢复历史会话 */
async function handleResumeSession(sessionId: string) {
  try {
    await sessionStore.resumeSession(sessionId)
    router.push({ name: 'chat', params: { sessionId } })
  } catch (e) {
    appStore.addToast('恢复会话失败', 'error')
  }
}

/** 退出登录 */
function handleLogout() {
  sessionStore.disconnect()
  appStore.logout()
  router.push({ name: 'login' })
}

/** 格式化日期 */
function formatDate(isoString: string): string {
  if (!isoString) return ''
  const date = new Date(isoString)
  const now = new Date()
  const diffDays = Math.floor((now.getTime() - date.getTime()) / 86400000)

  if (diffDays === 0) return '今天'
  if (diffDays === 1) return '昨天'
  if (diffDays < 7) return `${diffDays}天前`
  return `${date.getMonth() + 1}/${date.getDate()}`
}
</script>

<style scoped>
/* ============================================================
   整体布局
   ============================================================ */
.app {
  display: flex;
  flex-direction: column;
  height: 100vh;
  overflow: hidden;
}

/* ============================================================
   顶部导航栏
   ============================================================ */
.app-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 56px;
  padding: 0 16px;
  background: var(--color-bg-header);
  border-bottom: 1px solid var(--color-border);
  flex-shrink: 0;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.app-title {
  font-size: 18px;
  font-weight: 600;
  color: var(--color-text-primary);
}

.header-right {
  display: flex;
  align-items: center;
  gap: 12px;
}

.user-info {
  font-size: 14px;
  color: var(--color-text-secondary);
}

/* ============================================================
   主体区域（侧边栏 + 内容）
   ============================================================ */
.app-body {
  display: flex;
  flex: 1;
  overflow: hidden;
}

/* ============================================================
   侧边栏
   ============================================================ */
.app-sidebar {
  width: 260px;
  background: var(--color-bg-sidebar);
  border-right: 1px solid var(--color-border);
  display: flex;
  flex-direction: column;
  flex-shrink: 0;
  overflow: hidden;
}

.sidebar-collapsed .app-sidebar {
  display: none;
}

.sidebar-header {
  padding: 12px;
  border-bottom: 1px solid var(--color-border);
}

.btn-new-chat {
  width: 100%;
  padding: 10px;
  border: 1px dashed var(--color-border);
  border-radius: 8px;
  background: transparent;
  color: var(--color-text-primary);
  font-size: 14px;
  cursor: pointer;
  transition: all 0.2s;
}

.btn-new-chat:hover {
  border-color: var(--color-primary);
  color: var(--color-primary);
  background: var(--color-primary-light);
}

.sidebar-list {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
}

.sidebar-loading,
.sidebar-empty {
  padding: 24px 12px;
  text-align: center;
  color: var(--color-text-muted);
  font-size: 14px;
}

.sidebar-item {
  padding: 10px 12px;
  border-radius: 8px;
  cursor: pointer;
  margin-bottom: 4px;
  transition: background 0.2s;
}

.sidebar-item:hover {
  background: var(--color-bg-hover);
}

.sidebar-item.active {
  background: var(--color-primary-light);
}

.sidebar-item-title {
  font-size: 14px;
  color: var(--color-text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.sidebar-item-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 4px;
  font-size: 12px;
  color: var(--color-text-muted);
}

.tag {
  background: var(--color-tag-bg);
  padding: 1px 6px;
  border-radius: 4px;
  font-size: 11px;
}

/* ============================================================
   主内容区域
   ============================================================ */
.app-main {
  flex: 1;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

/* ============================================================
   通用按钮
   ============================================================ */
.btn-icon {
  width: 36px;
  height: 36px;
  border: none;
  background: transparent;
  border-radius: 8px;
  font-size: 20px;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: background 0.2s;
}

.btn-icon:hover {
  background: var(--color-bg-hover);
}

.btn-text {
  border: none;
  background: transparent;
  color: var(--color-text-secondary);
  font-size: 14px;
  cursor: pointer;
  padding: 4px 8px;
  border-radius: 4px;
  text-decoration: none;
}

.btn-text:hover {
  color: var(--color-primary);
}

/* ============================================================
   Toast 提示
   ============================================================ */
.toast-container {
  position: fixed;
  top: 72px;
  right: 16px;
  z-index: 1000;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.toast {
  padding: 12px 20px;
  border-radius: 8px;
  font-size: 14px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
  animation: slideIn 0.3s ease;
}

.toast.info {
  background: var(--color-bg-toast-info);
  color: var(--color-text-primary);
}

.toast.success {
  background: var(--color-bg-toast-success);
  color: #fff;
}

.toast.error {
  background: var(--color-bg-toast-error);
  color: #fff;
}

@keyframes slideIn {
  from {
    transform: translateX(100%);
    opacity: 0;
  }
  to {
    transform: translateX(0);
    opacity: 1;
  }
}
</style>
