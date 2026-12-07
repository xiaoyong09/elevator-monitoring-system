<template>
  <div class="login-page">
    <header class="login-topbar">
      <div class="login-topbar__nav">
        <button type="button" class="login-ghost-btn" @click="goAdmin">
          <span>← 管理后台</span>
        </button>
        <button type="button" class="login-ghost-btn" @click="goDashboard">
          <span>监控大屏</span>
        </button>
      </div>
      <button
        type="button"
        class="login-ghost-btn"
        :title="uiStore.isDarkTheme ? '切换到浅色模式' : '切换到深色模式'"
        :aria-label="uiStore.isDarkTheme ? '切换到浅色模式' : '切换到深色模式'"
        @click="uiStore.toggleTheme"
      >
        <Sun v-if="uiStore.isDarkTheme" :size="15" />
        <Moon v-else :size="15" />
        <span>{{ uiStore.isDarkTheme ? '浅色' : '深色' }}</span>
      </button>
    </header>

    <main class="login-card" aria-labelledby="loginTitle">
      <div class="login-brand">
        <span class="login-brand__mark">
          <img :src="iconAssets.brand" alt="" />
        </span>
        <h1 id="loginTitle">电梯监控系统</h1>
        <p>管理员授权登录</p>
      </div>

      <div class="login-mode-tabs" role="tablist" aria-label="登录方式">
        <button
          type="button"
          role="tab"
          :aria-selected="loginMode === 'token'"
          class="login-mode-tab"
          :class="{ 'is-active': loginMode === 'token' }"
          @click="loginMode = 'token'; errorMessage = ''"
        >
          共享令牌
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="loginMode === 'account'"
          class="login-mode-tab"
          :class="{ 'is-active': loginMode === 'account' }"
          @click="loginMode = 'account'; errorMessage = ''"
        >
          管理员账号
        </button>
      </div>

      <el-alert
        v-if="errorMessage"
        :title="errorMessage"
        type="error"
        :closable="false"
        class="login-alert"
      />
      <el-alert
        v-else-if="authStore.authenticated && !authStore.writeAccess"
        :title="`当前为只读审计账号 (${authStore.displayName || authStore.username || '审计员'})，请使用可写管理员账号或共享令牌登录`"
        type="info"
        :closable="false"
        class="login-alert"
      />

      <Transition name="panel-swap" mode="out-in">
        <el-form v-if="loginMode === 'token'" key="token" class="login-form" label-position="top" @submit.prevent="submitLogin">
        <el-form-item label="操作人">
          <el-input
            v-model="form.operatorName"
            maxlength="24"
            size="large"
            placeholder="姓名（用于操作署名）"
          >
            <template #prefix>
              <el-icon><User /></el-icon>
            </template>
          </el-input>
        </el-form-item>

        <el-form-item label="操作令牌">
          <el-input
            v-model="form.operatorToken"
            type="password"
            size="large"
            show-password
            placeholder="输入管理员令牌"
            @keyup.enter="submitLogin"
          >
            <template #prefix>
              <el-icon><Lock /></el-icon>
            </template>
          </el-input>
        </el-form-item>

        <el-button
          type="primary"
          native-type="submit"
          size="large"
          class="login-submit"
          :loading="submitting"
        >
          登录
        </el-button>
      </el-form>

      <el-form v-else key="account" class="login-form" label-position="top" @submit.prevent="submitAccountLogin">
        <el-form-item label="管理员账号">
          <el-input
            v-model="accountForm.username"
            maxlength="64"
            size="large"
            placeholder="输入独立管理员账号"
          >
            <template #prefix>
              <el-icon><User /></el-icon>
            </template>
          </el-input>
        </el-form-item>

        <el-form-item label="登录密码">
          <el-input
            v-model="accountForm.password"
            type="password"
            size="large"
            show-password
            placeholder="输入管理员密码"
            @keyup.enter="submitAccountLogin"
          >
            <template #prefix>
              <el-icon><Lock /></el-icon>
            </template>
          </el-input>
        </el-form-item>

        <el-button
          type="primary"
          native-type="submit"
          size="large"
          class="login-submit"
          :loading="submitting"
        >
          账号登录
        </el-button>
      </el-form>
      </Transition>

      <footer class="login-footer">
        <span>{{ redirectHint }}</span>
        <router-link to="/m" class="login-mobile-link">员工手机端 →</router-link>
      </footer>
    </main>

    <div class="login-spacer" aria-hidden="true"></div>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Lock, User } from '@element-plus/icons-vue'
import { Moon, Sun } from '@lucide/vue'

import { useAuthStore } from '../stores/auth'
import { useUiStore } from '../stores/ui'
import { getSafeRedirectTarget, resolveAdminReturnTarget } from '../utils/loginNavigation'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const uiStore = useUiStore()

const iconAssets = {
  brand: '/assets/generated-icons/brand-shield.png?v=2',
}

const loginMode = ref('token')
const form = reactive({
  operatorName: authStore.currentOperatorName || '',
  operatorToken: '',
})
const accountForm = reactive({
  username: '',
  password: '',
})

const submitting = ref(false)
const errorMessage = ref('')

const redirectLabel = computed(() => {
  const target = getSafeRedirectTarget(route.query.redirect, '/')
  const knownTargets = {
    '/': '监控大屏',
    '/settings': '系统配置',
    '/work-orders': '工单管理',
    '/alarms': '告警记录',
    '/assignees': '责任人档案',
    '/lifecycle': '生命周期',
    '/elevators': '电梯台账',
    '/audit': '审计日志',
    '/project-access': '项目与员工',
    '/voice-lab': '语音联调',
  }

  return knownTargets[target] || target
})

const redirectHint = computed(() => {
  if (authStore.authenticated && !authStore.writeAccess) {
    return '当前账号无修改权限'
  }
  const target = getSafeRedirectTarget(route.query.redirect, '/')
  return route.query.redirect && target !== '/'
    ? `登录后前往 ${redirectLabel.value}`
    : '仅在当前浏览器生效'
})

const submitLogin = async () => {
  const operatorName = form.operatorName.trim()
  const operatorToken = form.operatorToken.trim()

  if (!operatorName) {
    errorMessage.value = '请先填写操作人姓名。'
    return
  }

  if (!operatorToken) {
    errorMessage.value = '请输入操作令牌。'
    return
  }

  submitting.value = true
  errorMessage.value = ''

  try {
    await authStore.login({ operatorName, operatorToken })
    await router.replace(getSafeRedirectTarget(route.query.redirect, '/'))
  } catch (e) {
    errorMessage.value = e?.response?.status === 401
      ? '操作令牌不正确，请重新输入。'
      : '登录失败，请稍后重试。'
  } finally {
    submitting.value = false
  }
}

const submitAccountLogin = async () => {
  const username = accountForm.username.trim()
  const password = accountForm.password
  if (!username || !password) {
    errorMessage.value = '请填写管理员账号和密码。'
    return
  }
  submitting.value = true
  errorMessage.value = ''
  try {
    const status = await authStore.loginAccount({ username, password })
    const target = getSafeRedirectTarget(route.query.redirect, '/')
    if (!status.writeAccess) {
      await router.replace('/')
    } else {
      await router.replace(target)
    }
  } catch (e) {
    const status = e?.response?.status
    if (status === 429) {
      errorMessage.value = '尝试次数过多，请 15 分钟后再试。'
    } else if (status === 401) {
      errorMessage.value = '管理员账号或密码不正确。'
    } else {
      errorMessage.value = '登录失败，请稍后重试。'
    }
  } finally {
    submitting.value = false
  }
}

const goAdmin = async () => {
  const historyBack = typeof window !== 'undefined' ? window.history.state?.back : ''
  const target = resolveAdminReturnTarget({
    redirect: route.query.redirect,
    historyBack,
    resolveRoute: (path) => router.resolve(path),
  })
  await router.replace(target)
}

const goDashboard = async () => {
  await router.replace('/')
}
</script>

<style scoped>
.login-page {
  min-height: 100svh;
  overflow-x: clip;
  display: grid;
  grid-template-rows: auto 1fr auto;
  align-items: center;
  padding: 0 20px 28px;
  background:
    radial-gradient(ellipse 70% 45% at 50% 0%, color-mix(in srgb, var(--admin-accent) 7%, transparent), transparent 72%),
    linear-gradient(180deg, var(--admin-canvas) 0%, var(--admin-bg) 100%);
  color: var(--admin-text);
  font-family: var(--admin-font-display);
  box-sizing: border-box;
}

.login-topbar {
  width: min(100%, 1040px);
  margin: 0 auto;
  padding: 20px 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.login-topbar__nav {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.login-ghost-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 12px;
  border: 1px solid transparent;
  border-radius: var(--radius-base);
  background: transparent;
  color: var(--admin-text-soft);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: color var(--duration-fast), border-color var(--duration-fast), background var(--duration-fast);
}

.login-ghost-btn:hover {
  color: var(--admin-text);
  border-color: var(--admin-line);
  background: var(--admin-surface);
}

.login-card {
  width: min(100%, 408px);
  margin: 0 auto;
  padding: 36px 32px 26px;
  border: 1px solid var(--admin-line);
  border-radius: 14px;
  background: var(--admin-surface);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.05),
    var(--admin-shadow-lg);
  box-sizing: border-box;
}

.login-brand {
  display: grid;
  justify-items: center;
  text-align: center;
  gap: 8px;
  margin-bottom: 28px;
}

.login-brand__mark {
  width: 48px;
  height: 48px;
  border-radius: 12px;
  overflow: hidden;
  border: 1px solid var(--admin-line-strong);
  background: var(--admin-surface-raised);
  box-shadow: var(--admin-shadow-xs);
}

.login-brand__mark img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.login-brand h1 {
  margin: 4px 0 0;
  font-size: 21px;
  font-weight: 600;
  letter-spacing: -0.015em;
  color: var(--admin-text);
  line-height: 1.3;
}

.login-brand p {
  margin: 0;
  font-size: 13px;
  letter-spacing: 0.01em;
  color: var(--admin-muted);
}

.login-mode-tabs {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px;
  padding: 4px;
  margin-bottom: 18px;
  border: 1px solid var(--admin-line-soft);
  border-radius: 10px;
  background: var(--admin-inset);
}

.login-mode-tab {
  height: 32px;
  border: 1px solid transparent;
  border-radius: 7px;
  background: transparent;
  color: var(--admin-muted);
  font-family: inherit;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 140ms ease;
}

.login-mode-tab.is-active {
  border-color: var(--admin-line);
  background: var(--admin-surface);
  color: var(--admin-accent);
  font-weight: 600;
  box-shadow: var(--admin-shadow-xs);
}

.login-alert {
  margin-bottom: 18px;
}

.login-form {
  display: grid;
  gap: 4px;
}

.login-form :deep(.el-form-item__label) {
  padding-bottom: 6px;
  font-size: 13px;
  font-weight: 500;
  color: var(--admin-text-soft);
}

.login-form :deep(.el-input__wrapper) {
  height: 42px;
  background: var(--admin-inset);
  box-shadow: 0 0 0 1px var(--admin-line) inset;
  border-radius: var(--radius-md);
  transition: box-shadow var(--duration-fast);
}

.login-form :deep(.el-input__wrapper:hover) {
  box-shadow: 0 0 0 1px var(--admin-line-strong) inset;
}

.login-form :deep(.el-input__wrapper.is-focus) {
  box-shadow: 0 0 0 1px var(--admin-accent) inset, var(--admin-shadow-glow);
}

.login-submit {
  width: 100%;
  height: 42px;
  margin-top: 8px;
  font-size: 14px;
  font-weight: 600;
  border-radius: var(--radius-md);
  background: var(--admin-accent);
  border-color: var(--admin-accent);
  color: var(--admin-accent-contrast);
}

.login-submit:hover {
  background: var(--admin-accent-hover);
  border-color: var(--admin-accent-hover);
}

.login-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 22px;
  padding-top: 16px;
  border-top: 1px solid var(--admin-line-soft);
  font-size: 12px;
  color: var(--admin-muted);
}

.login-mobile-link {
  color: var(--admin-text-soft);
  text-decoration: none;
  font-weight: 500;
  white-space: nowrap;
  transition: color var(--duration-fast);
}

.login-mobile-link:hover {
  color: var(--admin-accent);
}

.login-spacer {
  height: 24px;
}

@media (max-width: 480px) {
  .login-card {
    padding: 28px 20px 22px;
  }

  .login-footer {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
