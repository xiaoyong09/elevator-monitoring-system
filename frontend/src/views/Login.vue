<template>
  <div class="login-page">
    <main class="login-shell">
      <section class="login-overview" aria-labelledby="loginTitle">
        <div class="login-brand">
          <span class="login-brand__mark">
            <img :src="iconAssets.brand" alt="" />
          </span>
          <div>
            <strong>电梯监控系统</strong>
            <small>系统管理员控制台</small>
          </div>
        </div>

        <div class="login-copy">
          <p>管理员授权</p>
          <h1 id="loginTitle">管理项目、设备与员工权限</h1>
          <span>管理员使用操作令牌进入后台。启用项目隔离后，后台数据需要管理员授权；员工请使用独立账号登录手机端。</span>
          <p><router-link to="/m">前往员工手机端 →</router-link></p>
        </div>

        <div class="access-grid" aria-label="授权说明">
          <div
            v-for="item in accessNotes"
            :key="item.label"
            class="access-note"
          >
            <span>{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
            <small>{{ item.detail }}</small>
          </div>
        </div>

        <div class="redirect-note">
          <span>登录成功后返回</span>
          <strong>{{ redirectLabel }}</strong>
        </div>
      </section>

      <section class="login-panel" aria-label="写入授权登录">
        <div class="login-header">
          <p>当前浏览器</p>
          <h2>管理员登录</h2>
          <span>管理员令牌具备全平台权限，请勿分发给项目员工。</span>
        </div>

        <el-alert
          v-if="errorMessage"
          :title="errorMessage"
          type="error"
          :closable="false"
          class="login-alert"
        />

        <el-form class="login-form" label-position="top" @submit.prevent="submitLogin">
          <el-form-item label="操作人姓名">
            <el-input
              v-model="form.operatorName"
              maxlength="24"
              placeholder="用于工单备注和处理记录署名"
            >
              <template #prefix>
                <el-icon><User /></el-icon>
              </template>
            </el-input>
          </el-form-item>

          <el-form-item label="共享操作令牌">
            <el-input
              v-model="form.operatorToken"
              type="password"
              show-password
              placeholder="输入当前现场使用的共享令牌"
              @keyup.enter="submitLogin"
            >
              <template #prefix>
                <el-icon><Lock /></el-icon>
              </template>
            </el-input>
          </el-form-item>

          <div class="login-actions">
            <el-button type="primary" :loading="submitting" @click="submitLogin">
              进入管理后台
            </el-button>
            <el-button @click="goDashboard">
              返回看板
            </el-button>
          </div>
        </el-form>

        <div class="login-hint">
          令牌仅保存在当前浏览器。本地操作人姓名只用于处置署名，不代表独立账号。
        </div>
      </section>
    </main>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Lock,
  User,
} from '@element-plus/icons-vue'

import { useAuthStore } from '../stores/auth'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

const iconAssets = {
  brand: '/assets/generated-icons/brand-shield.png',
}

const accessNotes = [
  {
    label: '授权范围',
    value: '配置、工单、责任人',
    detail: '管理员可管理全平台数据',
  },
  {
    label: '会话存储',
    value: '仅当前浏览器',
    detail: '可主动退出并清除本地令牌',
  },
  {
    label: '处置署名',
    value: '使用操作人姓名',
    detail: '用于工单备注和审计记录',
  },
]

function getSafeRedirectTarget(value, fallback = '/') {
  const normalized = String(value || '').trim()
  if (!normalized || !normalized.startsWith('/') || normalized.startsWith('//')) {
    return fallback
  }
  return normalized
}

const form = reactive({
  operatorName: authStore.currentOperatorName || '',
  operatorToken: '',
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
    '/assignees': '责任人管理',
    '/lifecycle': '生命周期管理',
    '/elevators': '设备管理',
  }

  return knownTargets[target] || target
})

const submitLogin = async () => {
  const operatorName = form.operatorName.trim()
  const operatorToken = form.operatorToken.trim()

  if (!operatorName) {
    errorMessage.value = '请先填写当前操作人姓名。'
    return
  }

  if (!operatorToken) {
    errorMessage.value = '请输入共享操作令牌。'
    return
  }

  submitting.value = true
  errorMessage.value = ''

  try {
    await authStore.login({ operatorName, operatorToken })
    await router.replace(getSafeRedirectTarget(route.query.redirect, '/'))
  } catch (e) {
    errorMessage.value = e?.response?.status === 401
      ? '共享操作令牌不正确，请重新输入。'
      : '登录失败，请稍后重试。'
  } finally {
    submitting.value = false
  }
}

const goDashboard = async () => {
  await router.replace('/')
}
</script>

<style scoped>
.login-page {
  min-height: 100svh;
  display: grid;
  place-items: center;
  padding: clamp(24px, 4vw, 48px);
  background: #f5f7fb;
  color: #172033;
  overflow-x: hidden;
}

.login-shell {
  width: min(100%, 1120px);
  min-height: min(720px, calc(100svh - 48px));
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(360px, 440px);
  border: 1px solid #dfe6f1;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 18px 48px rgba(22, 35, 55, 0.08);
  overflow: hidden;
}

.login-brand {
  display: inline-flex;
  align-items: center;
  gap: 12px;
}

.login-brand__mark {
  overflow: hidden;
  display: inline-grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 8px;
  background: #eef4ff;
  box-shadow: inset 0 0 0 1px #d7e3f8;
}

.login-brand__mark img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.login-brand strong {
  display: block;
  color: #13213a;
  font-size: 17px;
  line-height: 1.2;
}

.login-brand small {
  display: block;
  margin-top: 4px;
  color: #69758a;
  font-size: 12px;
}

.login-overview {
  position: relative;
  display: grid;
  grid-template-rows: auto 1fr auto auto;
  gap: 32px;
  padding: clamp(32px, 5vw, 56px);
  background:
    linear-gradient(180deg, #fbfdff 0%, #f4f7fb 100%);
  border-right: 1px solid #e2e8f2;
}

.login-overview::before {
  content: "";
  position: absolute;
  inset: 0 auto 0 0;
  width: 4px;
  background: #326dff;
}

.login-copy {
  align-self: center;
  max-width: 560px;
}

.login-copy p,
.login-header p {
  margin: 0 0 10px;
  color: #326dff;
  font-size: 12px;
  font-weight: 800;
}

.login-copy h1 {
  margin: 0;
  max-width: 620px;
  color: #111d33;
  font-size: clamp(32px, 5vw, 54px);
  line-height: 1.08;
  font-weight: 820;
  letter-spacing: 0;
  overflow-wrap: anywhere;
}

.login-copy > span {
  display: block;
  max-width: 520px;
  margin-top: 18px;
  color: #526070;
  font-size: 15px;
  line-height: 1.75;
}

.access-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.access-note {
  min-width: 0;
  padding: 16px;
  border: 1px solid #dde5f0;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.78);
}

.access-note span,
.redirect-note span {
  display: block;
  color: #6b7788;
  font-size: 12px;
  font-weight: 700;
}

.access-note strong {
  display: block;
  margin-top: 8px;
  color: #17233a;
  font-size: 18px;
  line-height: 1.2;
}

.access-note small {
  display: block;
  margin-top: 8px;
  color: #6d7a8e;
  font-size: 12px;
  line-height: 1.5;
}

.redirect-note {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 14px 16px;
  border: 1px solid #dfe6f1;
  border-radius: 8px;
  background: #fff;
}

.redirect-note strong {
  min-width: 0;
  color: #17233a;
  font-size: 14px;
  overflow-wrap: anywhere;
}

.login-panel {
  display: grid;
  align-content: center;
  gap: 22px;
  padding: clamp(30px, 4vw, 48px);
}

.login-header {
  margin: 0;
}

.login-header h2 {
  margin: 0;
  color: #141f34;
  font-size: 28px;
  line-height: 1.2;
}

.login-header span {
  display: block;
  margin-top: 10px;
  color: #677487;
  line-height: 1.6;
}

.login-alert {
  margin: 0;
}

.login-form {
  display: grid;
  gap: 4px;
}

.login-form :deep(.el-form-item) {
  margin-bottom: 16px;
}

.login-form :deep(.el-form-item__label) {
  color: #34415a;
  font-weight: 700;
}

.login-form :deep(.el-input__wrapper) {
  min-height: 42px;
  border-radius: 8px;
  box-shadow: 0 0 0 1px #dce4ef inset;
}

.login-form :deep(.el-input__wrapper.is-focus) {
  box-shadow: 0 0 0 1px #326dff inset, 0 0 0 3px rgba(50, 109, 255, 0.12);
}

.login-actions {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 116px;
  gap: 12px;
  margin-top: 2px;
}

.login-actions .el-button {
  min-height: 42px;
  border-radius: 8px;
  font-weight: 700;
}

.login-hint {
  padding-top: 16px;
  border-top: 1px solid #edf1f6;
  color: #7a8597;
  font-size: 13px;
  line-height: 1.7;
}

@media (max-width: 1040px) {
  .login-shell {
    grid-template-columns: 1fr;
    min-height: 0;
  }

  .login-overview {
    gap: 26px;
    border-right: 0;
    border-bottom: 1px solid #e2e8f2;
  }

  .login-copy {
    align-self: auto;
  }

  .login-panel {
    align-content: start;
  }
}

@media (max-width: 640px) {
  .login-page {
    display: block;
    padding: 12px;
    background: #fff;
  }

  .login-shell {
    display: flex;
    flex-direction: column;
    min-height: calc(100svh - 24px);
    border-left: 4px solid #326dff;
    border-radius: 8px;
    box-shadow: none;
    overflow: visible;
  }

  .login-overview {
    display: contents;
  }

  .login-overview::before {
    display: none;
  }

  .login-brand,
  .login-copy,
  .access-grid,
  .redirect-note {
    margin-right: 18px;
    margin-left: 18px;
  }

  .login-brand {
    order: 1;
    margin-top: 22px;
  }

  .login-brand__mark {
    width: 40px;
    height: 40px;
  }

  .login-copy {
    order: 2;
    margin-top: 18px;
  }

  .login-copy h1 {
    font-size: 27px;
    line-height: 1.18;
  }

  .login-copy > span {
    margin-top: 12px;
    font-size: 14px;
    line-height: 1.65;
  }

  .login-panel {
    order: 3;
    padding: 20px 18px 22px;
    border-top: 1px solid #e2e8f2;
  }

  .access-grid {
    order: 4;
    grid-template-columns: 1fr;
    gap: 10px;
    margin-top: 4px;
    margin-bottom: 0;
  }

  .access-note {
    padding: 13px 14px;
  }

  .access-note strong {
    font-size: 16px;
  }

  .redirect-note {
    order: 5;
    align-items: flex-start;
    flex-direction: column;
    gap: 6px;
    margin-top: 10px;
    margin-bottom: 20px;
  }

  .login-actions {
    grid-template-columns: 1fr;
  }
  .login-header h2 {
    font-size: 24px;
  }
}
</style>
