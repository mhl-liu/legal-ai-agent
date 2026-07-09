<template>
  <!--
    首页 / 引导页

    用户未开始对话时看到的页面
    点击"开始咨询"后创建会话并跳转到 ChatView
  -->
  <div class="home">
    <div class="home-content">

      <!-- Logo + 标题 -->
      <div class="home-hero">
        <div class="hero-icon">⚖️</div>
        <h1 class="hero-title">法律智能客服</h1>
        <p class="hero-subtitle">
          基于 AI 的专业法律咨询助手，为您提供案情分析、法条检索、案例参考和法律文书生成服务
        </p>
        <p class="hero-identity">当前身份：{{ app.username || '游客' }}</p>
      </div>

      <!-- 开始按钮 -->
      <button
        class="btn-start"
        :disabled="isCreating"
        @click="handleStart"
      >
        {{ isCreating ? '正在创建...' : '开始法律咨询' }}
      </button>

      <!-- 功能介绍 -->
      <div class="home-features">
        <div class="feature-item">
          <span class="feature-icon">📝</span>
          <div class="feature-text">
            <strong>智能案情采集</strong>
            <p>AI 引导您描述案情，自动追问补充关键信息</p>
          </div>
        </div>
        <div class="feature-item">
          <span class="feature-icon">📜</span>
          <div class="feature-text">
            <strong>精准法条检索</strong>
            <p>基于语义理解，自动匹配最相关的法律条文</p>
          </div>
        </div>
        <div class="feature-item">
          <span class="feature-icon">📂</span>
          <div class="feature-text">
            <strong>案例智能匹配</strong>
            <p>从指导性案例库中找到最具参考价值的判例</p>
          </div>
        </div>
        <div class="feature-item">
          <span class="feature-icon">📄</span>
          <div class="feature-text">
            <strong>文书自动生成</strong>
            <p>一键生成法律意见书、起诉状、律师函等文书</p>
          </div>
        </div>
      </div>

      <!-- 支持的案件类型 -->
      <div class="home-types">
        <span class="type-label">支持案件类型：</span>
        <span class="type-tag" v-for="t in caseTypes" :key="t">{{ t }}</span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useSessionStore } from '@/stores/session'
import { useAppStore } from '@/stores/app'

const router = useRouter()
const session = useSessionStore()
const app = useAppStore()

const isCreating = ref(false)

const caseTypes = [
  '劳动纠纷', '合同纠纷', '侵权责任', '婚姻家庭',
  '知识产权', '民间借贷', '交通事故', '继承纠纷',
]

/** 开始咨询 */
async function handleStart() {
  isCreating.value = true
  try {
    await session.createSession(app.userId || undefined)
    router.push({ name: 'chat', params: { sessionId: session.sessionId } })
  } catch (e) {
    app.addToast('创建会话失败，请检查网络连接', 'error')
  } finally {
    isCreating.value = false
  }
}
</script>

<style scoped>
.home {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  padding: 24px;
  overflow-y: auto;
}

.home-content {
  max-width: 600px;
  width: 100%;
  text-align: center;
}

/* Hero 区域 */
.home-hero {
  margin-bottom: 32px;
}

.hero-icon {
  font-size: 64px;
  margin-bottom: 16px;
}

.hero-title {
  font-size: 28px;
  font-weight: 700;
  color: var(--color-text-primary);
  margin-bottom: 12px;
}

.hero-subtitle {
  font-size: 15px;
  color: var(--color-text-secondary);
  line-height: 1.6;
}

.hero-identity {
  margin-top: 10px;
  font-size: 13px;
  color: var(--color-text-muted);
}

/* 开始按钮 */
.btn-start {
  display: inline-block;
  padding: 14px 48px;
  background: var(--color-primary);
  color: #fff;
  border: none;
  border-radius: 12px;
  font-size: 16px;
  font-weight: 600;
  cursor: pointer;
  transition: transform 0.2s, box-shadow 0.2s;
  margin-bottom: 40px;
}

.btn-start:hover:not(:disabled) {
  transform: translateY(-2px);
  box-shadow: 0 8px 24px rgba(59, 130, 246, 0.3);
}

.btn-start:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

/* 功能介绍 */
.home-features {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  text-align: left;
  margin-bottom: 32px;
}

.feature-item {
  display: flex;
  gap: 12px;
  padding: 16px;
  background: var(--color-bg-card);
  border-radius: 12px;
  border: 1px solid var(--color-border);
}

.feature-icon {
  font-size: 24px;
  flex-shrink: 0;
}

.feature-text strong {
  font-size: 14px;
  color: var(--color-text-primary);
}

.feature-text p {
  font-size: 12px;
  color: var(--color-text-muted);
  margin-top: 4px;
  line-height: 1.4;
}

/* 案件类型标签 */
.home-types {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-wrap: wrap;
  gap: 8px;
}

.type-label {
  font-size: 13px;
  color: var(--color-text-muted);
}

.type-tag {
  padding: 4px 10px;
  background: var(--color-tag-bg);
  border-radius: 16px;
  font-size: 12px;
  color: var(--color-text-secondary);
}
</style>
