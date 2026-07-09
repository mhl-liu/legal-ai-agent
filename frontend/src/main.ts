/**
 * 应用入口
 *
 * 组装：Vue + Pinia + Router
 */
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { createRouter, createWebHistory } from 'vue-router'
import ElementPlus from 'element-plus'
import * as ElementPlusIconsVue from '@element-plus/icons-vue'
import App from './App.vue'
import { authApi } from '@/services/api'

// Element Plus 样式
import 'element-plus/dist/index.css'

// 样式（下一步会创建这些文件）
import './styles/reset.css'
import './styles/variables.css'
import './styles/main.css'

// ============================================================
// 路由配置
// ============================================================

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      name: 'home',
      component: () => import('./views/Home.vue'),
    },
    {
      path: '/chat/:sessionId?',
      name: 'chat',
      component: () => import('./components/chat/ChatView.vue'),
    },
    {
      path: '/login',
      name: 'login',
      component: () => import('./views/Login.vue'),
    },
  ],
})

// ============================================================
// 导航守卫（游客优先 / Guest-first）
//
// 策略：
//   1. 没有 auth_token 视为「合法游客」，绝不重定向到 /login。
//   2. '/' 和 '/chat/:sessionId?' 对所有人开放（游客 + 已登录用户）。
//   3. '/login' 始终可达，但只是可选项。已登录用户访问 /login 时，
//      作为便利可重定向到 '/'（可选 nicety），但绝不强制游客跳转。
//   4. 不为游客拦截任何路由 —— 守卫默认放行所有导航。
//
// 认证状态直接通过 authApi.isAuthenticated()（读取 localStorage 的 auth_token）判断，
// 不依赖 Pinia，避免 store 尚未就绪导致的问题。
// ============================================================

router.beforeEach((to) => {
  const isAuthenticated = authApi.isAuthenticated()

  // 可选便利：已登录用户访问 /login 时，重定向到首页。
  // 游客（无 token）不做任何强制跳转，一切放行。
  if (to.name === 'login' && isAuthenticated) {
    return { name: 'home' }
  }

  // 其余情况一律放行（游客与已登录用户皆可访问所有路由）
  return true
})

// ============================================================
// 创建并挂载应用
// ============================================================

const app = createApp(App)

app.use(createPinia())  // 状态管理
app.use(router)         // 路由
app.use(ElementPlus)    // Element Plus UI 组件库

// 全局注册所有 Element Plus 图标
for (const [name, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(name, component)
}

app.mount('#app')       // 挂载到 index.html 的 <div id="app">