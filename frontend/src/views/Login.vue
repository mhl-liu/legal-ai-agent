<template>
    <!--
      登录/注册页面
  
      简洁的表单，支持登录和注册切换
    -->
    <div class="login-page">
      <div class="login-card">
  
        <h2 class="login-title">
          {{ isRegister ? '注册账号' : '登录' }}
        </h2>
  
        <form @submit.prevent="handleSubmit">
          <!-- 用户名 -->
          <div class="form-group">
            <label>用户名</label>
            <input
              v-model="username"
              type="text"
              placeholder="请输入用户名"
              required
              autocomplete="username"
            />
          </div>
  
          <!-- 邮箱（仅注册） -->
          <div class="form-group" v-if="isRegister">
            <label>邮箱（可选）</label>
            <input
              v-model="email"
              type="email"
              placeholder="请输入邮箱"
              autocomplete="email"
            />
          </div>
  
          <!-- 密码 -->
          <div class="form-group">
            <label>密码</label>
            <input
              v-model="password"
              type="password"
              placeholder="请输入密码"
              required
              autocomplete="current-password"
            />
          </div>
  
          <!-- 错误提示 -->
          <div class="form-error" v-if="errorMsg">
            {{ errorMsg }}
          </div>
  
          <!-- 提交按钮 -->
          <button
            type="submit"
            class="btn-login"
            :disabled="isLoading"
          >
            {{ isLoading ? '处理中...' : (isRegister ? '注册' : '登录') }}
          </button>
        </form>
  
        <!-- 切换登录/注册 -->
        <div class="login-switch">
          <span v-if="!isRegister">
            没有账号？
            <a href="#" @click.prevent="isRegister = true">立即注册</a>
          </span>
          <span v-else>
            已有账号？
            <a href="#" @click.prevent="isRegister = false">返回登录</a>
          </span>
        </div>
  
        <!-- 跳过登录（开发模式） -->
        <div class="login-skip">
          <a href="#" @click.prevent="handleSkip">跳过登录，直接体验 →</a>
        </div>
      </div>
    </div>
  </template>
  
  <script setup lang="ts">
  import { ref } from 'vue'
  import { useRouter } from 'vue-router'
  import { useAppStore } from '@/stores/app'
  import { authApi } from '@/services/api'
  
  const router = useRouter()
  const app = useAppStore()
  
  const isRegister = ref(false)
  const isLoading = ref(false)
  const errorMsg = ref('')
  
  const username = ref('')
  const password = ref('')
  const email = ref('')
  
  /** 提交表单 */
  async function handleSubmit() {
    errorMsg.value = ''
    isLoading.value = true
  
    try {
      if (isRegister.value) {
        // 注册（注册接口失败会抛异常，由 catch 处理）
        await authApi.register(username.value, password.value, email.value || undefined)
        app.addToast('注册成功，请登录', 'success')
        isRegister.value = false
      } else {
        // 登录：app.login 返回布尔值，认证失败时返回 false（不会抛异常）
        const ok = await app.login(username.value, password.value)
        if (ok) {
          app.addToast('登录成功', 'success')
          router.push({ name: 'home' })
        } else {
          errorMsg.value = '用户名或密码错误，或登录服务不可用'
        }
      }
    } catch (e: any) {
      // 主要处理注册抛出的异常
      errorMsg.value = e.message || '操作失败，请重试'
    } finally {
      isLoading.value = false
    }
  }
  
  /** 跳过登录（开发模式） */
  function handleSkip() {
    // 生成一个临时用户 ID
    const tempId = `guest_${Date.now().toString(36)}`
    localStorage.setItem('user_id', tempId)
    app.userId = tempId
    app.isAuthenticated = true
    router.push({ name: 'home' })
  }
  </script>
  
  <style scoped>
  .login-page {
    display: flex;
    align-items: center;
    justify-content: center;
    height: 100%;
    padding: 24px;
    background: var(--color-bg-sidebar);
  }
  
  .login-card {
    width: 100%;
    max-width: 380px;
    background: var(--color-bg-card);
    border-radius: 16px;
    padding: 32px;
    box-shadow: 0 4px 24px rgba(0, 0, 0, 0.08);
  }
  
  .login-title {
    font-size: 22px;
    font-weight: 700;
    text-align: center;
    margin-bottom: 24px;
    color: var(--color-text-primary);
  }
  
  .form-group {
    margin-bottom: 16px;
  }
  
  .form-group label {
    display: block;
    font-size: 13px;
    font-weight: 500;
    color: var(--color-text-secondary);
    margin-bottom: 6px;
  }
  
  .form-group input {
    width: 100%;
    padding: 10px 12px;
    border: 1px solid var(--color-border);
    border-radius: 8px;
    font-size: 14px;
    outline: none;
    background: var(--color-bg-input);
    color: var(--color-text-primary);
    transition: border-color 0.2s;
  }
  
  .form-group input:focus {
    border-color: var(--color-primary);
  }
  
  .form-error {
    padding: 8px 12px;
    background: #fef2f2;
    color: #dc2626;
    border-radius: 8px;
    font-size: 13px;
    margin-bottom: 16px;
  }
  
  .btn-login {
    width: 100%;
    padding: 12px;
    background: var(--color-primary);
    color: #fff;
    border: none;
    border-radius: 8px;
    font-size: 15px;
    font-weight: 600;
    cursor: pointer;
    transition: opacity 0.2s;
  }
  
  .btn-login:hover:not(:disabled) {
    opacity: 0.9;
  }
  
  .btn-login:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
  
  .login-switch {
    text-align: center;
    margin-top: 16px;
    font-size: 13px;
    color: var(--color-text-muted);
  }
  
  .login-switch a {
    color: var(--color-primary);
    text-decoration: none;
  }
  
  .login-switch a:hover {
    text-decoration: underline;
  }
  
  .login-skip {
    text-align: center;
    margin-top: 12px;
    font-size: 12px;
  }
  
  .login-skip a {
    color: var(--color-text-muted);
    text-decoration: none;
  }
  
  .login-skip a:hover {
    color: var(--color-primary);
  }
  </style>