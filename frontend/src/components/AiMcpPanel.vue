<template>
  <div class="ai-mcp-panel">
    <nav class="amp-tabs" role="tablist" aria-label="AI 大模型与 MCP 功能分区">
      <button
        v-for="tab in sections"
        :key="tab.key"
        type="button"
        role="tab"
        :aria-selected="activeSection === tab.key"
        class="amp-tab"
        :class="{ 'is-active': activeSection === tab.key }"
        @click="activeSection = tab.key"
      >
        {{ tab.label }}
      </button>
    </nav>

    <!-- 1. AI 大模型 API 配置 -->
    <div v-show="activeSection === 'llm'" class="amp-section">
      <section class="amp-card">
        <header class="amp-card__head">
          <div>
            <h3>OpenAI 兼容大模型 API 接入</h3>
          </div>
          <div class="amp-actions">
            <el-tag :type="llmTestTagType">{{ llmTestTagText }}</el-tag>
            <el-button size="small" :loading="busy.llmLoad" @click="loadLlmConfig({ notifyError: true })">刷新</el-button>
          </div>
        </header>

        <div class="amp-form-grid">
          <label class="amp-check">
            <el-switch v-model="llmForm.enabled" />
            <span>启用 AI 大模型能力</span>
          </label>

          <label class="amp-field">
            <span>厂商预设</span>
            <el-select v-model="llmForm.provider" @change="applyProviderPreset">
              <el-option
                v-for="(preset, key) in providerPresets"
                :key="key"
                :label="preset.label"
                :value="key"
              />
            </el-select>
          </label>

          <label class="amp-field amp-field--wide">
            <span>接口地址（Base URL）</span>
            <el-input
              v-model="llmForm.base_url"
              placeholder="例如 https://api.deepseek.com/v1 或 http://127.0.0.1:11434/v1"
            />
          </label>

          <label class="amp-field">
            <span>文本对话模型（Model）</span>
            <el-input v-model="llmForm.model" placeholder="例如 deepseek-chat / qwen-plus / gpt-4o-mini" />
          </label>

          <label class="amp-field">
            <span>视觉复核模型（Vision Model，可选）</span>
            <el-input v-model="llmForm.vision_model" placeholder="留空则退回纯文本研判，如 qwen-vl-plus" />
          </label>

          <label class="amp-field amp-field--wide">
            <span>API Key（已加密保存：{{ llmForm.api_key_configured ? '是' : '未设置' }}）</span>
            <div class="amp-key-row">
              <el-input
                v-model="llmForm.api_key"
                type="password"
                show-password
                placeholder="输入新 API Key（留空或保持脱敏占位不覆盖原密钥）"
              />
              <el-button v-if="llmForm.api_key_configured" @click="clearLlmApiKey">清空密钥</el-button>
            </div>
          </label>

          <label class="amp-field">
            <span>Temperature（0.0 - 1.5）</span>
            <el-input-number v-model="llmForm.temperature" :min="0" :max="1.5" :step="0.1" />
          </label>

          <label class="amp-field">
            <span>Max Tokens</span>
            <el-input-number v-model="llmForm.max_tokens" :min="64" :max="8192" :step="128" />
          </label>

          <label class="amp-field">
            <span>超时时间（秒）</span>
            <el-input-number v-model="llmForm.timeout_seconds" :min="3" :max="120" :step="1" />
          </label>

          <label class="amp-field amp-field--wide">
            <span>系统角色提示词（System Prompt）</span>
            <el-input v-model="llmForm.system_prompt" type="textarea" :rows="3" />
          </label>
        </div>

        <div class="amp-actions">
          <el-button type="primary" :loading="busy.llmSave" @click="saveLlmConfig">保存大模型配置</el-button>
          <el-button :loading="busy.llmTest" @click="testLlmConnection">连通性测试</el-button>
        </div>

        <el-alert
          v-if="llmTestResult"
          :type="llmTestResult.ok ? 'success' : 'error'"
          :title="llmTestResult.ok ? `连通性测试通过 · 耗时 ${llmTestResult.latency_ms}ms · 回复：${llmTestResult.content}` : (llmTestResult.message || '连通性测试失败')"
          show-icon
          :closable="false"
        />
      </section>
    </div>

    <!-- 2. MCP Server（方向 A） -->
    <div v-show="activeSection === 'mcp'" class="amp-section">
      <section class="amp-card">
        <header class="amp-card__head">
          <div>
            <h3>平台对外 MCP Server（方向 A · Streamable HTTP）</h3>
          </div>
          <div class="amp-actions">
            <el-tag :type="mcpForm.enabled ? 'success' : 'info'">
              {{ mcpForm.enabled ? 'MCP 已开放' : '默认关闭' }}
            </el-tag>
            <el-button size="small" :loading="busy.mcpLoad" @click="loadMcpConfig({ notifyError: true })">刷新</el-button>
          </div>
        </header>

        <div class="amp-meta-grid">
          <div class="amp-meta-item">
            <span>接入端点（POST /api/mcp）</span>
            <code>{{ mcpEndpointUrl }}</code>
            <small>支持协议：{{ mcpMeta.supported_protocols.join(' / ') }}</small>
          </div>
          <div class="amp-meta-item">
            <span>已启用工具数</span>
            <strong>{{ activeToolCount }} / {{ mcpTools.length }} 个</strong>
            <small>{{ mcpForm.allow_write_tools ? '含受控写操作工具' : '纯只读安全模式' }}</small>
          </div>
          <div class="amp-meta-item">
            <span>鉴权模式</span>
            <strong>{{ mcpForm.auth_mode === 'mcp_token' ? '独立 MCP Token' : '复用管理员 Token' }}</strong>
            <small>每分钟上限 {{ mcpForm.max_requests_per_minute }} 次请求</small>
          </div>
        </div>

        <div class="amp-form-grid">
          <label class="amp-check">
            <el-switch v-model="mcpForm.enabled" />
            <span>启用对外 MCP Server</span>
          </label>

          <label class="amp-check">
            <el-switch v-model="mcpForm.allow_write_tools" />
            <span>允许外部 MCP 执行写操作（新增电梯 / 绘制 ROI / 门基线 / 启停监控 / 告警工单 / 安全参数）</span>
          </label>

          <label class="amp-field">
            <span>鉴权方式</span>
            <el-select v-model="mcpForm.auth_mode">
              <el-option label="独立 MCP 访问令牌（推荐）" value="mcp_token" />
              <el-option label="复用管理员 X-Operator-Token / 会话" value="operator_token" />
            </el-select>
          </label>

          <label class="amp-field">
            <span>限流阈值（次/分钟）</span>
            <el-input-number v-model="mcpForm.max_requests_per_minute" :min="5" :max="600" :step="5" />
          </label>

          <label class="amp-field amp-field--wide">
            <span>对外访问基地址（可选，用于生成客户端配置 JSON，默认使用当前域名）</span>
            <el-input v-model="mcpForm.public_endpoint_base_url" placeholder="例如 http://192.168.1.50:8000" />
          </label>

          <div v-if="mcpForm.auth_mode === 'mcp_token'" class="amp-field amp-field--wide">
            <span>MCP 访问令牌（加密状态：{{ mcpForm.mcp_token_configured ? '已配置' : '未配置' }}）</span>
            <div class="amp-key-row">
              <el-input
                v-model="mcpForm.mcp_token"
                type="password"
                show-password
                placeholder="保存时留空会自动签发；或点右侧按钮生成并查看一次明文"
              />
              <el-button :loading="busy.mcpRotate" @click="rotateMcpToken">生成 / 轮换 Token</el-button>
            </div>
          </div>
        </div>

        <el-alert
          v-if="rotatedPlainToken"
          type="warning"
          :closable="false"
          class="amp-token-banner"
        >
          <template #title>请立即复制新的 MCP 访问令牌（仅本次明文展示，刷新后将不可见）：</template>
          <div class="amp-token-row">
            <code>{{ rotatedPlainToken }}</code>
            <el-button size="small" @click="copyText(rotatedPlainToken, '已复制新 MCP Token')">复制 Token</el-button>
          </div>
        </el-alert>

        <div class="amp-actions">
          <el-button type="primary" :loading="busy.mcpSave" @click="saveMcpConfig">保存 MCP 配置</el-button>
          <el-button :loading="busy.mcpTest" @click="runMcpSelfTest">协议自检（initialize + tools/call）</el-button>
        </div>

        <el-alert
          v-if="mcpSelfTestResult"
          :type="mcpSelfTestResult.ok ? 'success' : 'error'"
          :title="mcpSelfTestResult.ok
            ? `MCP 协议自检通过 · 协商版本 ${mcpSelfTestResult.protocol_version} · 开放工具 ${mcpSelfTestResult.tool_count} 个 · 耗时 ${mcpSelfTestResult.latency_ms}ms`
            : 'MCP 协议自检未通过'"
          show-icon
          :closable="false"
        />

        <div class="amp-subsection">
          <div class="amp-subsection__head">
            <div>
              <h4>MCP 工具暴露矩阵</h4>
              <small>未勾选“自定义白名单”时，默认开放全部已授权工具；只读模式会自动屏蔽写操作工具。</small>
            </div>
            <el-button size="small" @click="resetToolSelection">重置为全部允许</el-button>
          </div>

          <div class="amp-tool-grid">
            <label
              v-for="tool in mcpTools"
              :key="tool.name"
              class="amp-tool-item"
              :class="{ 'is-disabled': !tool.read_only && !mcpForm.allow_write_tools }"
            >
              <input
                type="checkbox"
                :checked="isToolSelected(tool.name)"
                :disabled="!tool.read_only && !mcpForm.allow_write_tools"
                @change="toggleToolSelection(tool.name, $event.target.checked)"
              />
              <div class="amp-tool-item__body">
                <div class="amp-tool-item__title">
                  <code>{{ tool.name }}</code>
                  <el-tag size="small" :type="tool.read_only ? 'success' : 'warning'">
                    {{ tool.read_only ? '只读' : '写操作' }}
                  </el-tag>
                </div>
                <strong>{{ tool.title }}</strong>
                <small>{{ tool.description }}</small>
              </div>
            </label>
          </div>
        </div>

        <div class="amp-subsection">
          <div class="amp-subsection__head">
            <div>
              <h4>外部客户端配置模板（Streamable HTTP）</h4>
              <small>可直接复制到 Antigravity、Cursor 或 Claude Desktop 的 MCP 配置文件中使用。</small>
            </div>
            <div class="amp-actions">
              <el-select v-model="snippetTarget" size="small" style="width: 210px">
                <el-option label="Antigravity / Cursor 格式" value="antigravity_or_cursor" />
                <el-option label="Claude Desktop HTTP 格式" value="claude_desktop" />
              </el-select>
              <el-button size="small" @click="copyText(clientSnippetText, '已复制客户端配置 JSON')">复制 JSON</el-button>
            </div>
          </div>
          <pre class="amp-code-box">{{ clientSnippetText }}</pre>
        </div>

        <div class="amp-subsection">
          <div class="amp-subsection__head">
            <h4>近期 MCP 调用日志（最新 30 条）</h4>
          </div>
          <el-table :data="mcpRecentCalls" size="small" class="amp-table" empty-text="暂无外部 MCP 调用记录">
            <el-table-column prop="timestamp" label="时间" min-width="165" />
            <el-table-column prop="method" label="RPC 方法" width="140" />
            <el-table-column prop="tool_name" label="工具 / 资源" min-width="160" />
            <el-table-column label="状态" width="90">
              <template #default="{ row }">
                <el-tag size="small" :type="row.status === 'ok' || row.status === 'accepted' ? 'success' : 'danger'">
                  {{ row.status }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="client_ip" label="来源 IP" width="120" />
            <el-table-column prop="duration_ms" label="耗时(ms)" width="90" />
          </el-table>
        </div>
      </section>
    </div>

    <!-- 3. AI 全自动配置助手 -->
    <div v-show="activeSection === 'assistant'" class="amp-section">
      <section class="amp-card">
        <header class="amp-card__head">
          <div>
            <h3>AI 全自动配置代理（可新增电梯、绑责任人、自动画 ROI 与调优参数）</h3>
          </div>
          <div class="amp-actions">
            <el-tag :type="llmForm.enabled ? 'success' : 'warning'">
              {{ llmForm.enabled ? `当前模型：${llmForm.model || '已配置'}` : '需先启用大模型 API' }}
            </el-tag>
            <el-button v-if="!llmForm.enabled" size="small" type="primary" @click="activeSection = 'llm'">
              前往启用
            </el-button>
          </div>
        </header>

        <div class="amp-prompt-grid">
          <button
            v-for="item in quickAssistantPrompts"
            :key="item.title"
            type="button"
            class="amp-prompt-card"
            @click="assistantQuestion = item.prompt"
          >
            <div class="amp-prompt-card__top">
              <span class="amp-prompt-card__tag" :class="`is-${item.tone}`">{{ item.tag }}</span>
              <small>点击填入指令 →</small>
            </div>
            <strong>{{ item.title }}</strong>
            <p>{{ item.desc }}</p>
          </button>
        </div>

        <div class="amp-stack-fields">
          <div class="amp-actions">
            <el-select v-model="assistantMode" size="small" style="width: 220px">
              <el-option label="全自动配置执行（调用工具落库）" value="auto" />
              <el-option label="仅生成配置方案（只读）" value="plan" />
            </el-select>
          </div>
          <el-input
            v-model="assistantQuestion"
            type="textarea"
            :rows="3"
            placeholder="例如：帮我添加1栋3号客梯，地址rtsp://admin:pass@192.168.1.88/h264，责任人张工13800138000，并自动画好ROI、启动监控"
          />
          <div class="amp-actions">
            <el-button
              type="primary"
              :loading="busy.assistant"
              :disabled="!assistantQuestion.trim()"
              @click="sendAssistantQuestion"
            >
              {{ assistantMode === 'auto' ? '执行全自动配置' : '生成配置方案' }}
            </el-button>
            <el-button v-if="assistantMessages.length" @click="assistantMessages = []">清空会话</el-button>
          </div>
        </div>

        <div v-if="assistantMessages.length" class="amp-chat-list">
          <article
            v-for="(msg, index) in assistantMessages"
            :key="index"
            class="amp-chat-item"
            :class="`is-${msg.role}`"
          >
            <header>
              <strong>{{ msg.role === 'user' ? '管理员指令' : 'AI 配置代理' }}</strong>
              <small v-if="msg.meta">{{ msg.meta }}</small>
            </header>
            <div v-if="msg.actions && msg.actions.length" class="amp-trace-list">
              <div
                v-for="(act, aIdx) in msg.actions"
                :key="aIdx"
                class="amp-trace-item"
              >
                <div class="amp-trace-item__head">
                  <code>#{{ act.step }} {{ act.tool }}</code>
                  <el-tag size="small" :type="act.ok ? 'success' : 'danger'">
                    {{ act.ok ? '已执行' : '失败' }} · {{ act.duration_ms ?? 0 }}ms
                  </el-tag>
                </div>
                <small>{{ act.summary }}</small>
              </div>
            </div>
            <pre class="amp-chat-body">{{ msg.content }}</pre>
          </article>
        </div>
      </section>

      <section class="amp-card">
        <header class="amp-card__head">
          <div>
            <h3>一键全自动接入新梯（免写提示词 · 视觉/CV 自动画 ROI）</h3>
          </div>
        </header>

        <div class="amp-form-grid">
          <label class="amp-field">
            <span>电梯名称（必填）</span>
            <el-input v-model="provisionForm.name" placeholder="例如 1栋2号货梯" />
          </label>
          <label class="amp-field">
            <span>RTSP 流地址</span>
            <el-input v-model="provisionForm.rtsp_url" placeholder="rtsp://admin:pass@192.168.1.88:554/stream1" />
          </label>
          <label class="amp-field">
            <span>楼栋</span>
            <el-input v-model="provisionForm.building" placeholder="例如 1栋" />
          </label>
          <label class="amp-field">
            <span>安装位置</span>
            <el-input v-model="provisionForm.location" placeholder="例如 东区大堂" />
          </label>
          <label class="amp-field">
            <span>责任人姓名（自动创建/复用）</span>
            <el-input v-model="provisionForm.assignee_name" placeholder="例如 李维保" />
          </label>
          <label class="amp-field">
            <span>责任人电话</span>
            <el-input v-model="provisionForm.assignee_phone" placeholder="例如 13800138000" />
          </label>
          <label class="amp-check">
            <el-switch v-model="provisionForm.auto_roi" />
            <span>自动识别并绘制 ROI</span>
          </label>
          <label class="amp-check">
            <el-switch v-model="provisionForm.start_monitor" />
            <span>创建后自动启动监控</span>
          </label>
        </div>

        <div class="amp-actions">
          <el-button
            type="primary"
            :loading="busy.provision"
            :disabled="!provisionForm.name.trim()"
            @click="runAutoProvision"
          >
            一键全自动配置上线
          </el-button>
        </div>

        <div v-if="provisionResult" class="amp-trace-list">
          <div class="amp-trace-item">
            <div class="amp-trace-item__head">
              <strong>电梯 ID: {{ provisionResult.elevator_id }}（{{ provisionResult.elevator_name }}）</strong>
              <el-tag size="small" type="success">ROI: {{ provisionResult.rois?.length || 0 }} 个 · {{ provisionResult.roi_source || '未绘制' }}</el-tag>
            </div>
            <small v-for="(s, idx) in (provisionResult.steps || [])" :key="idx">
              [{{ s.ok ? '✓' : '!' }}] {{ s.step }}: {{ s.detail }}
            </small>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElInputNumber, ElMessage, ElTable, ElTableColumn } from 'element-plus'
import { apiClient } from '../utils/api'
import { buildMcpClientSnippet, LLM_PROVIDER_PRESETS } from '../utils/aiMcpPresets'

const sections = [
  { key: 'llm', label: 'AI 大模型 API' },
  { key: 'mcp', label: 'MCP Server（方向 A）' },
  { key: 'assistant', label: 'AI 全自动配置助手' },
]

const quickAssistantPrompts = [
  {
    tag: '自动标定',
    tone: 'blue',
    title: '盘点并补齐缺失 ROI',
    desc: '自动识别所有未画 ROI 的电梯并保存门缝与检测区',
    prompt: '盘点所有还没画 ROI 的电梯，自动帮它们生成并保存标准 ROI',
  },
  {
    tag: '快速接梯',
    tone: 'green',
    title: '一键新建 1栋2号客梯',
    desc: '自动创建/绑定责任人王工、画好 ROI 并确认门状态基线',
    prompt: '帮我新增一台「1栋2号客梯」，责任人王工(13800138000)，自动标定 ROI 并确认门基线',
  },
  {
    tag: '策略优化',
    tone: 'amber',
    title: '优化存储清理与热备份',
    desc: '开启自动清理、保留 30 天证据并打开定时 SQLite 热备份',
    prompt: '检查并优化存储保留策略（开启自动清理、保留30天证据、开启定时热备份）',
  },
  {
    tag: '全面体检',
    tone: 'purple',
    title: '巡检设备、告警与交付就绪度',
    desc: '汇总在线状态、阻塞项与待处置告警并自动补齐缺失项',
    prompt: '检查当前全部电梯的运行状态、ROI 完整度与待处理告警，如有缺失请自动补充。',
  },
]

const activeSection = ref('llm')
const providerPresets = reactive({ ...LLM_PROVIDER_PRESETS })

const llmForm = reactive({
  enabled: false,
  provider: 'openai_compatible',
  base_url: '',
  api_key: '',
  api_key_configured: false,
  model: '',
  vision_model: '',
  temperature: 0.2,
  max_tokens: 1024,
  timeout_seconds: 25,
  system_prompt: '',
  last_tested_at: '',
  last_test_ok: null,
  last_test_message: '',
  last_test_latency_ms: null,
})
const llmTestResult = ref(null)

const mcpForm = reactive({
  enabled: false,
  auth_mode: 'mcp_token',
  mcp_token: '',
  mcp_token_configured: false,
  allow_write_tools: false,
  enabled_tools: [],
  max_requests_per_minute: 60,
  public_endpoint_base_url: '',
})
const mcpMeta = reactive({
  endpoint_path: '/api/mcp',
  supported_protocols: ['2025-06-18', '2025-03-26', '2024-11-05'],
})
const mcpTools = ref([])
const mcpRecentCalls = ref([])
const rotatedPlainToken = ref('')
const mcpSelfTestResult = ref(null)
const snippetTarget = ref('antigravity_or_cursor')

const assistantQuestion = ref('')
const assistantMode = ref('auto')
const assistantMessages = ref([])

const provisionForm = reactive({
  name: '',
  rtsp_url: '',
  building: '',
  location: '',
  assignee_name: '',
  assignee_phone: '',
  auto_roi: true,
  start_monitor: true,
})
const provisionResult = ref(null)

const busy = reactive({
  llmLoad: false,
  llmSave: false,
  llmTest: false,
  mcpLoad: false,
  mcpSave: false,
  mcpRotate: false,
  mcpTest: false,
  assistant: false,
  provision: false,
})

const llmTestTagType = computed(() => {
  if (llmForm.last_test_ok === true) return 'success'
  if (llmForm.last_test_ok === false) return 'danger'
  return 'info'
})

const llmTestTagText = computed(() => {
  if (llmForm.last_test_ok === true) {
    return `最近测试正常 (${llmForm.last_test_latency_ms ?? 0}ms)`
  }
  if (llmForm.last_test_ok === false) {
    return '最近测试失败'
  }
  return '尚未测试'
})

const mcpEndpointUrl = computed(() => {
  const custom = String(mcpForm.public_endpoint_base_url || '').trim().replace(/\/+$/, '')
  if (custom) {
    return `${custom}/api/mcp`
  }
  if (typeof window !== 'undefined' && window.location?.origin) {
    return `${window.location.origin}/api/mcp`
  }
  return 'http://127.0.0.1:8000/api/mcp'
})

const activeToolCount = computed(() => {
  const allowWrite = Boolean(mcpForm.allow_write_tools)
  const selected = new Set(mcpForm.enabled_tools || [])
  return mcpTools.value.filter((tool) => {
    const permitted = tool.read_only || allowWrite
    if (!permitted) return false
    return selected.size === 0 || selected.has(tool.name)
  }).length
})

const clientSnippetText = computed(() => (
  buildMcpClientSnippet({
    endpointUrl: mcpEndpointUrl.value,
    authMode: mcpForm.auth_mode,
    tokenPlaceholder: rotatedPlainToken.value || undefined,
    target: snippetTarget.value,
  })
))

const notifyLoadFailure = (err, fallback) => {
  const message = err?.response?.data?.detail || err?.message || fallback
  ElMessage.error(message)
}

const syncLlmForm = (cfg = {}) => {
  Object.assign(llmForm, {
    enabled: Boolean(cfg.enabled),
    provider: cfg.provider || 'openai_compatible',
    base_url: cfg.base_url || '',
    api_key: cfg.api_key || '',
    api_key_configured: Boolean(cfg.api_key_configured),
    model: cfg.model || '',
    vision_model: cfg.vision_model || '',
    temperature: Number(cfg.temperature ?? 0.2),
    max_tokens: Number(cfg.max_tokens ?? 1024),
    timeout_seconds: Number(cfg.timeout_seconds ?? 25),
    system_prompt: cfg.system_prompt || '',
    last_tested_at: cfg.last_tested_at || '',
    last_test_ok: cfg.last_test_ok ?? null,
    last_test_message: cfg.last_test_message || '',
    last_test_latency_ms: cfg.last_test_latency_ms ?? null,
  })
}

const syncMcpState = (data = {}) => {
  const cfg = data.config || {}
  Object.assign(mcpForm, {
    enabled: Boolean(cfg.enabled),
    auth_mode: cfg.auth_mode || 'mcp_token',
    mcp_token: cfg.mcp_token || '',
    mcp_token_configured: Boolean(cfg.mcp_token_configured),
    allow_write_tools: Boolean(cfg.allow_write_tools),
    enabled_tools: Array.isArray(cfg.enabled_tools) ? [...cfg.enabled_tools] : [],
    max_requests_per_minute: Number(cfg.max_requests_per_minute ?? 60),
    public_endpoint_base_url: cfg.public_endpoint_base_url || '',
  })
  if (Array.isArray(data.tools)) mcpTools.value = data.tools
  if (Array.isArray(data.recent_calls)) mcpRecentCalls.value = data.recent_calls
  if (Array.isArray(data.supported_protocols)) mcpMeta.supported_protocols = data.supported_protocols
}

const loadLlmConfig = async ({ notifyError = false } = {}) => {
  busy.llmLoad = true
  try {
    const { data } = await apiClient.get('/ai/llm/config')
    if (data?.presets) Object.assign(providerPresets, data.presets)
    syncLlmForm(data?.config || {})
  } catch (err) {
    if (notifyError) notifyLoadFailure(err, '加载大模型配置失败')
  } finally {
    busy.llmLoad = false
  }
}

const applyProviderPreset = (providerKey) => {
  const preset = providerPresets[providerKey]
  if (!preset) return
  if (preset.base_url) {
    llmForm.base_url = preset.base_url
  }
  if (preset.default_model) {
    llmForm.model = preset.default_model
  }
  if (preset.default_vision_model !== undefined) {
    llmForm.vision_model = preset.default_vision_model
  }
}

const clearLlmApiKey = async () => {
  busy.llmSave = true
  try {
    const { data } = await apiClient.put('/ai/llm/config', { clear_api_key: true })
    syncLlmForm(data?.config || {})
    ElMessage.success('已清空 API Key')
  } catch (err) {
    notifyLoadFailure(err, '清空密钥失败')
  } finally {
    busy.llmSave = false
  }
}

const saveLlmConfig = async () => {
  busy.llmSave = true
  try {
    const payload = {
      enabled: Boolean(llmForm.enabled),
      provider: llmForm.provider,
      base_url: llmForm.base_url,
      api_key: llmForm.api_key,
      model: llmForm.model,
      vision_model: llmForm.vision_model,
      temperature: Number(llmForm.temperature),
      max_tokens: Number(llmForm.max_tokens),
      timeout_seconds: Number(llmForm.timeout_seconds),
      system_prompt: llmForm.system_prompt,
    }
    const { data } = await apiClient.put('/ai/llm/config', payload)
    syncLlmForm(data?.config || {})
    ElMessage.success('大模型配置已保存')
  } catch (err) {
    notifyLoadFailure(err, '保存大模型配置失败')
  } finally {
    busy.llmSave = false
  }
}

const testLlmConnection = async () => {
  busy.llmTest = true
  llmTestResult.value = null
  try {
    const { data } = await apiClient.post('/ai/llm/test', {
      base_url: llmForm.base_url,
      api_key: llmForm.api_key,
      model: llmForm.model,
      timeout_seconds: Number(llmForm.timeout_seconds),
    })
    llmTestResult.value = data
    if (data?.config) syncLlmForm(data.config)
  } catch (err) {
    notifyLoadFailure(err, '大模型连通性测试失败')
  } finally {
    busy.llmTest = false
  }
}

const loadMcpConfig = async ({ notifyError = false } = {}) => {
  busy.mcpLoad = true
  try {
    const { data } = await apiClient.get('/mcp/config')
    syncMcpState(data || {})
  } catch (err) {
    if (notifyError) notifyLoadFailure(err, '加载 MCP 配置失败')
  } finally {
    busy.mcpLoad = false
  }
}

const isToolSelected = (toolName) => {
  if (!mcpForm.enabled_tools || mcpForm.enabled_tools.length === 0) {
    return true
  }
  return mcpForm.enabled_tools.includes(toolName)
}

const toggleToolSelection = (toolName, checked) => {
  const permittedNames = mcpTools.value
    .filter((tool) => tool.read_only || mcpForm.allow_write_tools)
    .map((tool) => tool.name)
  const baseSet = new Set(
    mcpForm.enabled_tools.length > 0 ? mcpForm.enabled_tools : permittedNames,
  )
  if (checked) {
    baseSet.add(toolName)
  } else {
    baseSet.delete(toolName)
  }
  const nextList = permittedNames.filter((name) => baseSet.has(name))
  mcpForm.enabled_tools = nextList.length === permittedNames.length ? [] : nextList
}

const resetToolSelection = () => {
  mcpForm.enabled_tools = []
}

const saveMcpConfig = async () => {
  busy.mcpSave = true
  try {
    const { data } = await apiClient.put('/mcp/config', {
      enabled: Boolean(mcpForm.enabled),
      auth_mode: mcpForm.auth_mode,
      mcp_token: mcpForm.mcp_token,
      allow_write_tools: Boolean(mcpForm.allow_write_tools),
      enabled_tools: [...(mcpForm.enabled_tools || [])],
      max_requests_per_minute: Number(mcpForm.max_requests_per_minute),
      public_endpoint_base_url: mcpForm.public_endpoint_base_url,
    })
    syncMcpState(data || {})
    ElMessage.success('MCP Server 配置已保存')
  } catch (err) {
    notifyLoadFailure(err, '保存 MCP 配置失败')
  } finally {
    busy.mcpSave = false
  }
}

const rotateMcpToken = async () => {
  busy.mcpRotate = true
  try {
    const { data } = await apiClient.post('/mcp/token/rotate')
    rotatedPlainToken.value = data?.token || ''
    syncMcpState({ config: data?.config || {} })
    ElMessage.success('已生成并启用新的 MCP 访问令牌')
  } catch (err) {
    notifyLoadFailure(err, '轮换 MCP Token 失败')
  } finally {
    busy.mcpRotate = false
  }
}

const runMcpSelfTest = async () => {
  busy.mcpTest = true
  try {
    const { data } = await apiClient.post('/mcp/self-test')
    mcpSelfTestResult.value = data
    if (Array.isArray(data?.recent_calls)) {
      mcpRecentCalls.value = data.recent_calls
    }
  } catch (err) {
    notifyLoadFailure(err, 'MCP 协议自检失败')
  } finally {
    busy.mcpTest = false
  }
}

const copyText = async (text, successMsg) => {
  try {
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
    } else {
      throw new Error('clipboard_unavailable')
    }
    ElMessage.success(successMsg)
  } catch {
    ElMessage.warning('浏览器限制自动复制，请手动全选复制')
  }
}

const sendAssistantQuestion = async () => {
  const question = assistantQuestion.value.trim()
  if (!question) return
  const historyPayload = assistantMessages.value
    .slice(-6)
    .map((item) => ({ role: item.role, content: item.content }))
  assistantMessages.value.push({ role: 'user', content: question, meta: '', actions: [] })
  assistantQuestion.value = ''
  busy.assistant = true
  try {
    const { data } = await apiClient.post('/ai/agent/execute', {
      instruction: question,
      mode: assistantMode.value,
      history: historyPayload,
    })
    assistantMessages.value.push({
      role: 'assistant',
      content: data?.reply || '',
      meta: `${data?.model || ''} · ${data?.steps_executed ?? 0} 步操作 · ${data?.total_latency_ms ?? 0}ms`,
      actions: Array.isArray(data?.actions_taken) ? data.actions_taken : [],
    })
  } catch (err) {
    const msg = err?.response?.data?.detail || err?.message || 'AI 配置执行失败'
    assistantMessages.value.push({
      role: 'assistant',
      content: `调用失败：${msg}`,
      meta: '错误',
      actions: [],
    })
  } finally {
    busy.assistant = false
  }
}

const runAutoProvision = async () => {
  if (!provisionForm.name.trim()) return
  busy.provision = true
  provisionResult.value = null
  try {
    const { data } = await apiClient.post('/ai/auto-provision', {
      name: provisionForm.name.trim(),
      rtsp_url: provisionForm.rtsp_url.trim(),
      building: provisionForm.building.trim(),
      location: provisionForm.location.trim(),
      assignee_name: provisionForm.assignee_name.trim(),
      assignee_phone: provisionForm.assignee_phone.trim(),
      auto_roi: Boolean(provisionForm.auto_roi),
      start_monitor: Boolean(provisionForm.start_monitor),
    })
    provisionResult.value = data
    ElMessage.success(`已完成「${data?.elevator_name || provisionForm.name}」自动接入配置`)
  } catch (err) {
    notifyLoadFailure(err, '一键自动接入失败')
  } finally {
    busy.provision = false
  }
}

onMounted(() => {
  void loadLlmConfig()
  void loadMcpConfig()
})
</script>

<style scoped>
.ai-mcp-panel {
  display: grid;
  gap: 16px;
}

.amp-tabs {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 4px;
  border: 1px solid var(--admin-line-soft);
  border-radius: 10px;
  background: var(--admin-inset);
}

.amp-tab {
  height: 32px;
  padding: 0 14px;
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

.amp-tab:hover {
  color: var(--admin-text);
}

.amp-tab.is-active {
  background: var(--admin-surface);
  border-color: var(--admin-line);
  color: var(--admin-accent);
  font-weight: 600;
  box-shadow: var(--admin-shadow-xs);
}

.amp-section {
  display: grid;
  gap: 16px;
}

.amp-card {
  padding: 20px 22px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md, 12px);
  background: var(--admin-surface-raised);
  display: grid;
  gap: 16px;
}

.amp-card__head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--admin-line-soft);
}

.amp-card__head h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--admin-text);
}

.amp-card__head p {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: var(--admin-muted);
  line-height: 1.5;
}

.amp-meta-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 12px;
}

.amp-meta-item {
  padding: 12px 14px;
  border: 1px solid var(--admin-line-soft);
  border-radius: 10px;
  background: var(--admin-surface);
  display: grid;
  gap: 4px;
}

.amp-meta-item span {
  font-size: 12px;
  color: var(--admin-muted);
}

.amp-meta-item strong,
.amp-meta-item code {
  font-family: var(--admin-font-mono);
  font-size: 13.5px;
  font-weight: 600;
  color: var(--admin-text);
  overflow-wrap: anywhere;
}

.amp-meta-item small {
  font-size: 12px;
  color: var(--admin-muted);
}

.amp-form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 12px 16px;
  align-items: end;
}

.amp-stack-fields {
  display: grid;
  gap: 12px;
}

.amp-field {
  display: grid;
  gap: 6px;
}

.amp-field--wide {
  grid-column: 1 / -1;
}

.amp-field > span {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--admin-text-soft);
}

.amp-key-row,
.amp-token-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.amp-key-row :deep(.el-input) {
  flex: 1 1 280px;
}

.amp-token-row code {
  font-family: var(--admin-font-mono);
  font-size: 13px;
  padding: 4px 8px;
  border-radius: 6px;
  background: var(--admin-inset);
  color: var(--admin-text);
  word-break: break-all;
}

.amp-check {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  min-height: 36px;
  font-size: 13px;
  color: var(--admin-text-soft);
}

.amp-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.amp-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.amp-subsection {
  display: grid;
  gap: 10px;
  padding-top: 12px;
  border-top: 1px solid var(--admin-line-soft);
}

.amp-subsection__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.amp-subsection__head h4 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--admin-text);
}

.amp-subsection__head small {
  color: var(--admin-muted);
  font-size: 12px;
}

.amp-tool-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 10px;
}

.amp-tool-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--admin-line-soft);
  border-radius: 10px;
  background: var(--admin-surface);
  cursor: pointer;
}

.amp-tool-item.is-disabled {
  opacity: 0.56;
  cursor: not-allowed;
}

.amp-tool-item__body {
  display: grid;
  gap: 4px;
  min-width: 0;
}

.amp-tool-item__title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.amp-tool-item__title code {
  font-family: var(--admin-font-mono);
  font-size: 12.5px;
  color: var(--admin-accent);
  overflow-wrap: anywhere;
}

.amp-tool-item__body strong {
  font-size: 13px;
  color: var(--admin-text);
}

.amp-tool-item__body small {
  font-size: 12px;
  color: var(--admin-muted);
  line-height: 1.45;
}

.amp-code-box {
  margin: 0;
  padding: 12px 14px;
  border: 1px solid var(--admin-line);
  border-radius: 10px;
  background: var(--admin-inset);
  color: var(--admin-text);
  font-family: var(--admin-font-mono);
  font-size: 12px;
  overflow-x: auto;
  max-height: 260px;
}

.amp-prompt-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 10px;
}

.amp-prompt-card {
  display: grid;
  gap: 6px;
  padding: 13px 14px;
  border: 1px solid var(--admin-line);
  border-radius: 10px;
  background: var(--admin-surface);
  text-align: left;
  cursor: pointer;
  font: inherit;
  transition:
    border-color 140ms ease,
    transform 140ms ease,
    box-shadow 140ms ease;
}

.amp-prompt-card:hover {
  border-color: var(--admin-accent);
  transform: translateY(-1px);
  box-shadow: var(--admin-shadow-sm);
}

.amp-prompt-card__top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.amp-prompt-card__top small {
  font-size: 11.5px;
  color: var(--admin-accent);
  font-weight: 500;
}

.amp-prompt-card__tag {
  padding: 2px 8px;
  border-radius: 6px;
  font-size: 11.5px;
  font-weight: 600;
}

.amp-prompt-card__tag.is-blue {
  background: var(--admin-accent-soft);
  color: var(--admin-accent);
}

.amp-prompt-card__tag.is-green {
  background: var(--admin-green-soft);
  color: var(--admin-green);
}

.amp-prompt-card__tag.is-amber {
  background: var(--admin-amber-soft);
  color: var(--admin-amber);
}

.amp-prompt-card__tag.is-purple {
  background: var(--admin-blue-soft);
  color: var(--admin-blue);
}

.amp-prompt-card strong {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--admin-text);
  line-height: 1.3;
}

.amp-prompt-card p {
  margin: 0;
  font-size: 12px;
  color: var(--admin-muted);
  line-height: 1.45;
}

.amp-chat-list {
  display: grid;
  gap: 10px;
}

.amp-chat-item {
  padding: 12px 14px;
  border: 1px solid var(--admin-line-soft);
  border-radius: 10px;
  background: var(--admin-surface);
  display: grid;
  gap: 6px;
}

.amp-chat-item.is-assistant {
  border-color: color-mix(in srgb, var(--admin-accent) 32%, transparent);
  background: var(--admin-surface-raised);
}

.amp-chat-item header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12.5px;
  color: var(--admin-muted);
}

.amp-chat-item header strong {
  color: var(--admin-text);
}

.amp-chat-body {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: var(--admin-font-sans);
  font-size: 13.5px;
  line-height: 1.6;
  color: var(--admin-text);
}

.amp-trace-list {
  display: grid;
  gap: 8px;
}

.amp-trace-item {
  display: grid;
  gap: 4px;
  padding: 10px 12px;
  border: 1px solid var(--admin-line-soft);
  border-radius: 8px;
  background: var(--admin-inset);
}

.amp-trace-item__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.amp-trace-item__head code {
  font-family: var(--admin-font-mono);
  font-size: 12px;
  color: var(--admin-accent);
}

.amp-trace-item small {
  font-family: var(--admin-font-mono);
  font-size: 11.5px;
  color: var(--admin-muted);
  word-break: break-all;
}
</style>
