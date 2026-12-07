<template>
  <el-drawer
    :model-value="visible"
    direction="rtl"
    size="520px"
    class="ai-assistant-drawer"
    :append-to-body="true"
    @update:model-value="emit('update:visible', $event)"
  >
    <template #header>
      <div class="aad-header">
        <div class="aad-header__title">
          <span class="aad-header__badge">
            <Sparkles :size="16" />
          </span>
          <div>
            <strong>AI 全自动配置助手</strong>
          </div>
        </div>
        <el-tag size="small" :type="statusTagType">{{ statusTagText }}</el-tag>
      </div>
    </template>

    <div class="aad-body">
      <el-alert
        v-if="needsLogin"
        type="warning"
        show-icon
        :closable="false"
        title="当前处于只读模式，需先登录管理员写入权限后才可执行自动配置。"
      >
        <div class="aad-alert-action">
          <el-button size="small" type="primary" @click="goToLogin">立即登录</el-button>
        </div>
      </el-alert>

      <el-alert
        v-else-if="!llmConfigured"
        type="info"
        show-icon
        :closable="false"
        title="尚未启用 AI 大模型 API（仍可使用右侧「一键接梯」通过 OpenCV 算法自动画 ROI）"
      >
        <div class="aad-alert-action">
          <el-button size="small" type="primary" plain @click="goToAiSettings">去配置大模型 API Key</el-button>
        </div>
      </el-alert>

      <div class="aad-mode-switch" role="tablist" aria-label="AI 助手功能模式">
        <button
          type="button"
          role="tab"
          :aria-selected="activeMode === 'chat'"
          class="aad-mode-tab"
          :class="{ 'is-active': activeMode === 'chat' }"
          @click="activeMode = 'chat'"
        >
          <Sparkles :size="14" />
          <span>对话全自动配置</span>
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="activeMode === 'provision'"
          class="aad-mode-tab"
          :class="{ 'is-active': activeMode === 'provision' }"
          @click="activeMode = 'provision'"
        >
          <Wand2 :size="14" />
          <span>一键接梯（自动画 ROI）</span>
        </button>
      </div>

      <Transition name="panel-swap" mode="out-in">
        <div v-if="activeMode === 'chat'" key="chat" class="aad-mode-pane">
          <div class="aad-section-head">
            <span>常用自动配置指令（点击填入或直接执行）</span>
            <button type="button" class="aad-link-btn" @click="goToAiSettings">
              <Settings :size="13" />
              <span>模型与 MCP 设置</span>
            </button>
          </div>

          <div class="aad-prompt-grid">
            <button
              v-for="card in quickCards"
              :key="card.title"
              type="button"
              class="aad-prompt-card"
              @click="applyQuickPrompt(card.prompt)"
            >
              <div class="aad-prompt-card__top">
                <span class="aad-prompt-card__tag" :class="`is-${card.tone}`">{{ card.tag }}</span>
                <ArrowRight :size="14" class="aad-prompt-card__arrow" />
              </div>
              <strong>{{ card.title }}</strong>
              <small>{{ card.desc }}</small>
            </button>
          </div>

          <div class="aad-composer">
            <div class="aad-composer__bar">
              <el-select v-model="executionMode" size="small" style="width: 210px">
                <el-option label="全自动配置执行（调用工具落库）" value="auto" />
                <el-option label="仅生成方案（只读预览）" value="plan" />
              </el-select>
              <el-button v-if="messages.length" size="small" text @click="messages = []">清空记录</el-button>
            </div>
            <el-input
              v-model="instruction"
              type="textarea"
              :rows="3"
              placeholder="例如：帮我添加1栋3号客梯，RTSP地址 rtsp://admin:pass@192.168.1.88/h264，责任人张工13800138000，并自动画ROI"
            />
            <el-button
              type="primary"
              class="aad-submit-btn"
              :loading="runningAgent"
              :disabled="needsLogin || !instruction.trim()"
              @click="submitInstruction"
            >
              <Sparkles :size="15" />
              <span>{{ executionMode === 'auto' ? '立即执行全自动配置' : '生成只读配置方案' }}</span>
            </el-button>
          </div>

          <div v-if="messages.length" class="aad-chat-list">
            <article
              v-for="(msg, idx) in messages"
              :key="idx"
              class="aad-chat-item"
              :class="`is-${msg.role}`"
            >
              <header>
                <strong>{{ msg.role === 'user' ? '管理员指令' : 'AI 配置代理' }}</strong>
                <small v-if="msg.meta">{{ msg.meta }}</small>
              </header>
              <div v-if="msg.actions && msg.actions.length" class="aad-trace-list">
                <div v-for="(act, aIdx) in msg.actions" :key="aIdx" class="aad-trace-item">
                  <div class="aad-trace-item__head">
                    <code>#{{ act.step }} {{ act.tool }}</code>
                    <el-tag size="small" :type="act.ok ? 'success' : 'danger'">
                      {{ act.ok ? '已执行' : '失败' }} · {{ act.duration_ms ?? 0 }}ms
                    </el-tag>
                  </div>
                  <small>{{ act.summary }}</small>
                </div>
              </div>
              <pre class="aad-chat-body">{{ msg.content }}</pre>
            </article>
          </div>
        </div>

        <div v-else key="provision" class="aad-mode-pane">
          <div class="aad-provision-box">
            <div class="aad-form-grid">
              <label class="aad-field">
                <span>电梯名称（必填）</span>
                <el-input v-model="provision.name" placeholder="例如 1栋2号货梯" />
              </label>
              <label class="aad-field">
                <span>RTSP 流地址</span>
                <el-input v-model="provision.rtsp_url" placeholder="rtsp://admin:pass@192.168.1.88:554/stream1" />
              </label>
              <label class="aad-field">
                <span>楼栋 / 位置</span>
                <el-input v-model="provision.location" placeholder="例如 1栋东区大堂" />
              </label>
              <label class="aad-field">
                <span>责任人姓名</span>
                <el-input v-model="provision.assignee_name" placeholder="例如 李工" />
              </label>
              <label class="aad-field">
                <span>责任人电话</span>
                <el-input v-model="provision.assignee_phone" placeholder="例如 13800138000" />
              </label>
              <div class="aad-switches">
                <label class="aad-check">
                  <el-switch v-model="provision.auto_roi" />
                  <span>自动画 ROI</span>
                </label>
                <label class="aad-check">
                  <el-switch v-model="provision.start_monitor" />
                  <span>启动监控</span>
                </label>
              </div>
            </div>

            <el-button
              type="primary"
              class="aad-submit-btn"
              :loading="runningProvision"
              :disabled="needsLogin || !provision.name.trim()"
              @click="submitProvision"
            >
              <Wand2 :size="15" />
              <span>一键全自动配置上线</span>
            </el-button>

            <div v-if="provisionResult" class="aad-trace-list">
              <div class="aad-trace-item">
                <div class="aad-trace-item__head">
                  <strong>{{ provisionResult.elevator_name }}（{{ provisionResult.elevator_id }}）</strong>
                  <el-tag size="small" type="success">
                    ROI {{ provisionResult.rois?.length || 0 }} 个 · {{ provisionResult.roi_source || '未绘制' }}
                  </el-tag>
                </div>
                <small v-for="(step, idx) in (provisionResult.steps || [])" :key="idx">
                  [{{ step.ok ? '✓' : '!' }}] {{ step.step }}: {{ step.detail }}
                </small>
              </div>
            </div>
          </div>
        </div>
      </Transition>
    </div>
  </el-drawer>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowRight, Settings, Sparkles, Wand2 } from '@lucide/vue'

import { useAuthStore } from '../stores/auth'
import { useElevatorStore } from '../stores/elevator'
import { apiClient } from '../utils/api'

const props = defineProps({
  visible: {
    type: Boolean,
    default: false,
  },
})

const emit = defineEmits(['update:visible'])

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const elevatorStore = useElevatorStore()

const activeMode = ref('chat')
const executionMode = ref('auto')
const instruction = ref('')
const messages = ref([])
const runningAgent = ref(false)
const runningProvision = ref(false)
const llmStatus = reactive({
  checked: false,
  enabled: false,
  model: '',
})

const provision = reactive({
  name: '',
  rtsp_url: '',
  location: '',
  assignee_name: '',
  assignee_phone: '',
  auto_roi: true,
  start_monitor: true,
})
const provisionResult = ref(null)

const needsLogin = computed(() => authStore.authEnabled && !authStore.writeAccess)
const llmConfigured = computed(() => Boolean(llmStatus.enabled && llmStatus.model))

const statusTagType = computed(() => {
  if (needsLogin.value) return 'warning'
  if (llmConfigured.value) return 'success'
  return 'info'
})

const statusTagText = computed(() => {
  if (needsLogin.value) return '待登录授权'
  if (llmConfigured.value) return llmStatus.model
  return '大模型未启用'
})

const quickCards = computed(() => {
  const base = [
    {
      tag: '自动标定',
      tone: 'blue',
      title: '补齐缺失 ROI 区域',
      desc: '自动识别所有尚未绘制 ROI 的电梯并保存门缝/检测区',
      prompt: '盘点所有还没有 ROI 的电梯，自动调用工具帮它们识别并保存标准 ROI。',
    },
    {
      tag: '快速接梯',
      tone: 'green',
      title: '新增电梯并绑定责任人',
      desc: '创建梯台账、关联维保负责人、画好 ROI 并确认门基线',
      prompt: '帮我新增一台「1栋2号客梯」，责任人王工(13800138000)，自动标定 ROI 并确认门状态基线。',
    },
    {
      tag: '策略优化',
      tone: 'amber',
      title: '规范清理与热备份策略',
      desc: '开启磁盘自动清理、保留 30 天证据并打开定时热备份',
      prompt: '帮我检查并优化系统策略：开启磁盘自动清理、证据保留30天、启用定时热备份。',
    },
    {
      tag: '全面体检',
      tone: 'purple',
      title: '全局状态与交付检查',
      desc: '扫描当前设备、告警与可交付阻塞项并给出处理动作',
      prompt: '检查当前全部电梯的运行状态、ROI 完整度与待处理告警，如有缺失请自动补充。',
    },
  ]

  const routeElevatorId = String(route.params?.id || '').trim()
  if (routeElevatorId && route.path.startsWith('/elevators/')) {
    return [
      {
        tag: '当前电梯',
        tone: 'blue',
        title: `为当前梯自动绘制 ROI`,
        desc: `针对电梯 ${routeElevatorId} 识别门缝与检测区并保存`,
        prompt: `请直接为电梯 ${routeElevatorId} 自动识别并绘制保存 ROI（门缝区、检测区、门槛区）。`,
      },
      ...base.slice(0, 3),
    ]
  }
  return base
})

const loadLlmStatus = async () => {
  if (needsLogin.value) {
    llmStatus.checked = true
    llmStatus.enabled = false
    llmStatus.model = ''
    return
  }
  try {
    const { data } = await apiClient.get('/ai/llm/config')
    llmStatus.checked = true
    llmStatus.enabled = Boolean(data?.config?.enabled)
    llmStatus.model = String(data?.config?.model || '')
  } catch {
    llmStatus.checked = true
  }
}

watch(
  () => props.visible,
  (isOpen) => {
    if (isOpen) {
      void loadLlmStatus()
    }
  },
)

const applyQuickPrompt = (promptText) => {
  instruction.value = promptText
}

const goToAiSettings = async () => {
  emit('update:visible', false)
  await router.push({ path: '/settings', query: { tab: 'aiMcp' } })
}

const goToLogin = async () => {
  emit('update:visible', false)
  await router.push({ path: '/login', query: { redirect: route.fullPath } })
}

const submitInstruction = async () => {
  const text = instruction.value.trim()
  if (!text || runningAgent.value || needsLogin.value) return
  const historyPayload = messages.value
    .slice(-6)
    .map((item) => ({ role: item.role, content: item.content }))
  messages.value.push({ role: 'user', content: text, meta: '', actions: [] })
  instruction.value = ''
  runningAgent.value = true
  try {
    const { data } = await apiClient.post('/ai/agent/execute', {
      instruction: text,
      mode: executionMode.value,
      history: historyPayload,
    })
    messages.value.push({
      role: 'assistant',
      content: data?.reply || '',
      meta: `${data?.model || ''} · ${data?.steps_executed ?? 0} 步操作 · ${data?.total_latency_ms ?? 0}ms`,
      actions: Array.isArray(data?.actions_taken) ? data.actions_taken : [],
    })
    if (executionMode.value === 'auto' && Number(data?.steps_executed || 0) > 0) {
      void elevatorStore.fetchElevators()
    }
  } catch (err) {
    const msg = err?.response?.data?.detail || err?.message || 'AI 配置执行失败'
    messages.value.push({
      role: 'assistant',
      content: `调用失败：${msg}`,
      meta: '错误',
      actions: [],
    })
  } finally {
    runningAgent.value = false
  }
}

const submitProvision = async () => {
  if (!provision.name.trim() || runningProvision.value || needsLogin.value) return
  runningProvision.value = true
  provisionResult.value = null
  try {
    const { data } = await apiClient.post('/ai/auto-provision', {
      name: provision.name.trim(),
      rtsp_url: provision.rtsp_url.trim(),
      location: provision.location.trim(),
      assignee_name: provision.assignee_name.trim(),
      assignee_phone: provision.assignee_phone.trim(),
      auto_roi: Boolean(provision.auto_roi),
      start_monitor: Boolean(provision.start_monitor),
    })
    provisionResult.value = data
    void elevatorStore.fetchElevators()
    ElMessage.success(`已完成「${data?.elevator_name || provision.name}」全自动配置`)
  } catch (err) {
    ElMessage.error(err?.response?.data?.detail || '一键自动接入失败')
  } finally {
    runningProvision.value = false
  }
}
</script>

<style scoped>
.aad-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  width: 100%;
  padding-right: 12px;
}

.aad-header__title {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.aad-header__badge {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  flex-shrink: 0;
  background: var(--admin-accent-soft);
  color: var(--admin-accent);
  border: 1px solid color-mix(in srgb, var(--admin-accent) 32%, transparent);
}

.aad-header__title strong {
  display: block;
  font-size: 15px;
  color: var(--admin-text);
  line-height: 1.25;
}

.aad-header__title small {
  display: block;
  font-size: 12px;
  color: var(--admin-muted);
}

.aad-body,
.aad-mode-pane {
  display: grid;
  gap: 14px;
}

.aad-alert-action {
  margin-top: 8px;
}

.aad-mode-switch {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px;
  padding: 4px;
  border: 1px solid var(--admin-line-soft);
  border-radius: 10px;
  background: var(--admin-inset);
}

.aad-mode-tab {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  border: 1px solid transparent;
  border-radius: 7px;
  background: transparent;
  color: var(--admin-muted);
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 140ms ease;
}

.aad-mode-tab.is-active {
  background: var(--admin-surface);
  border-color: var(--admin-line);
  color: var(--admin-accent);
  font-weight: 600;
  box-shadow: var(--admin-shadow-xs);
}

.aad-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--admin-text-soft);
}

.aad-link-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--admin-accent);
  font: inherit;
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
}

.aad-prompt-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.aad-prompt-card {
  display: grid;
  gap: 6px;
  padding: 12px;
  border: 1px solid var(--admin-line);
  border-radius: 10px;
  background: var(--admin-surface-raised);
  text-align: left;
  cursor: pointer;
  font: inherit;
  transition: border-color 140ms ease, transform 140ms ease, box-shadow 140ms ease;
}

.aad-prompt-card:hover {
  border-color: var(--admin-accent);
  transform: translateY(-1px);
  box-shadow: var(--admin-shadow-sm);
}

.aad-prompt-card__top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.aad-prompt-card__tag {
  padding: 2px 7px;
  border-radius: 6px;
  font-size: 11px;
  font-weight: 600;
}

.aad-prompt-card__tag.is-blue {
  background: var(--admin-accent-soft);
  color: var(--admin-accent);
}

.aad-prompt-card__tag.is-green {
  background: var(--admin-green-soft);
  color: var(--admin-green);
}

.aad-prompt-card__tag.is-amber {
  background: var(--admin-amber-soft);
  color: var(--admin-amber);
}

.aad-prompt-card__tag.is-purple {
  background: var(--admin-blue-soft);
  color: var(--admin-blue);
}

.aad-prompt-card__arrow {
  color: var(--admin-muted);
}

.aad-prompt-card:hover .aad-prompt-card__arrow {
  color: var(--admin-accent);
}

.aad-prompt-card strong {
  font-size: 13px;
  font-weight: 600;
  color: var(--admin-text);
  line-height: 1.3;
}

.aad-prompt-card small {
  font-size: 11.5px;
  color: var(--admin-muted);
  line-height: 1.4;
}

.aad-composer {
  display: grid;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--admin-line);
  border-radius: 10px;
  background: var(--admin-surface);
}

.aad-composer__bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.aad-submit-btn {
  width: 100%;
  height: 38px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
}

.aad-chat-list {
  display: grid;
  gap: 10px;
}

.aad-chat-item {
  display: grid;
  gap: 6px;
  padding: 12px;
  border: 1px solid var(--admin-line-soft);
  border-radius: 10px;
  background: var(--admin-surface);
}

.aad-chat-item.is-assistant {
  border-color: color-mix(in srgb, var(--admin-accent) 32%, transparent);
  background: var(--admin-surface-raised);
}

.aad-chat-item header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  color: var(--admin-muted);
}

.aad-chat-item header strong {
  color: var(--admin-text);
}

.aad-chat-body {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: var(--admin-font-sans);
  font-size: 13px;
  line-height: 1.55;
  color: var(--admin-text);
}

.aad-trace-list {
  display: grid;
  gap: 6px;
}

.aad-trace-item {
  display: grid;
  gap: 3px;
  padding: 8px 10px;
  border: 1px solid var(--admin-line-soft);
  border-radius: 8px;
  background: var(--admin-inset);
}

.aad-trace-item__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.aad-trace-item__head code {
  font-family: var(--admin-font-mono);
  font-size: 12px;
  color: var(--admin-accent);
}

.aad-trace-item small {
  font-family: var(--admin-font-mono);
  font-size: 11px;
  color: var(--admin-muted);
  word-break: break-all;
}

.aad-provision-box {
  display: grid;
  gap: 12px;
}

.aad-form-grid {
  display: grid;
  gap: 10px;
}

.aad-field {
  display: grid;
  gap: 5px;
}

.aad-field > span {
  font-size: 12px;
  font-weight: 500;
  color: var(--admin-text-soft);
}

.aad-switches {
  display: flex;
  align-items: center;
  gap: 18px;
  padding-top: 4px;
}

.aad-check {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--admin-text-soft);
}
</style>
