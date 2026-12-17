<template>
  <div class="elevator-detail">
    <AdminPageHeader
      :title="getDisplayElevatorName(elevator) || '电梯详情'"
      :subtitle="detailCommandSummary.description"
    >
      <template #actions>
        <el-button size="small" @click="router.back()">返回</el-button>
        <el-button type="primary" size="small" @click="router.push(`/elevators/${elevator?.id || elevatorId}/config`)">
          参数配置
        </el-button>
      </template>
    </AdminPageHeader>

    <AdminStatStrip :items="detailCommandMetrics" />

    <el-row class="detail-layout" :gutter="16" v-loading="loading">
      <!-- 视频监控 -->
      <el-col :xs="24" :sm="24" :md="15" :lg="16" :xl="16">
        <el-card class="video-card">
          <template #header>
            <div class="card-header">
              <div class="video-header-title">
                <span>实时视频</span>
                <div v-if="isMonitoring" class="video-mode-switch">
                  <el-button
                    size="small"
                    :type="activeVideoMode === 'live' ? 'primary' : ''"
                    @click="setPreviewMode('live')"
                  >
                    流畅实时流
                  </el-button>
                  <el-button
                    size="small"
                    :type="activeVideoMode === 'decision' ? 'primary' : ''"
                    @click="setPreviewMode('decision')"
                  >
                    同步判定帧
                  </el-button>
                </div>
              </div>
              <el-button-group>
                <el-button :type="isMonitoring ? 'danger' : 'success'" size="small" @click="toggleMonitor">
                  {{ isMonitoring ? '停止监控' : '启动监控' }}
                </el-button>
                <el-button size="small" @click="refreshFrame">刷新</el-button>
                <el-button size="small" @click="downloadSnapshotEvidence" :loading="snapshotDownloading">
                  下载抓拍
                </el-button>
              </el-button-group>
            </div>
          </template>

          <MonitorHealthCard
            :model="monitorHealth"
            :diagnostics="currentDiagnostics"
            :loading="diagnosticsLoading || Boolean(elevatorStore.getMonitorActionState(elevatorId))"
            title="现场诊断总览"
            class="detail-health-card"
            compact
            @action="handleHealthAction"
          />

          <div class="video-container">
            <img
              v-if="showLiveFrame && (activeVideoMode === 'live' || decisionImage)"
              :src="activeVideoMode === 'live' ? previewUrl : (decisionImage || undefined)"
              :alt="activeVideoMode === 'live' ? '实时视频流' : '与状态对应的判定画面'"
              class="video-stream"
              @error="handlePreviewError"
            />
            <div v-else-if="isMonitoring && activeVideoMode === 'decision' && !decisionImage" class="video-placeholder">
              <p>等待有效的判定画面与状态</p>
              <p class="video-placeholder-tip">暂不使用其他时刻的实时画面替代，请检查视频与检测状态。</p>
            </div>
            <div v-else class="video-placeholder">
              <el-icon :size="46"><VideoPause /></el-icon>
              <p>{{ videoPlaceholderTitle }}</p>
              <p class="video-placeholder-tip">{{ videoPlaceholderSummary }}</p>
              <div class="video-placeholder-actions">
                <el-button type="primary" @click="handleHealthAction(monitorHealth.primaryAction?.key || 'start-monitor')">
                  {{ monitorHealth.primaryAction?.label || '启动监控' }}
                </el-button>
                <el-button @click="refreshDiagnostics">刷新诊断</el-button>
              </div>
            </div>
          </div>

          <p v-if="isMonitoring" class="decision-sample-note">
            <template v-if="activeVideoMode === 'live'">
              流畅实时流（20 FPS）；下方状态与最新判定帧同步。
            </template>
            <template v-else>
              与下方状态严格同帧的判定画面。
            </template>
            {{ decisionSample ? `画面采集：${decisionSample.captured_at} · 帧号：${decisionSample.frame_id}` : '等待有效判定画面；当前不能确认门态或运行状态。' }}
            {{ decisionSample?.age_seconds > 3 ? '画面已过期，请检查取流与检测。' : '' }}
          </p>

          <div
            v-if="monitorError"
            class="read-state-message is-error diagnostics-alert"
          >
            <div>
              <strong>{{ monitorError.title }}</strong>
              <p>{{ localizeFreeText(monitorError.message, '监控操作失败') }}</p>
              <p v-if="monitorError.diagnostics?.summary">
                诊断摘要：{{ localizeDiagnosticText(monitorError.diagnostics.summary) }}
              </p>
              <p v-if="monitorError.diagnostics?.lastError">
                最近错误：{{ localizeDiagnosticText(monitorError.diagnostics.lastError) }}
              </p>
              <div v-if="monitorError.diagnostics?.suggestedActions?.length" class="diagnostics-actions">
                <div
                  v-for="(action, index) in monitorError.diagnostics.suggestedActions"
                  :key="`${index}-${action}`"
                >
                  {{ index + 1 }}. {{ localizeDiagnosticText(action) }}
                </div>
              </div>
            </div>
            <el-button size="small" @click="dismissMonitorError">关闭</el-button>
          </div>

          <!-- 实时状态 -->
          <div class="status-bar" v-if="isMonitoring && stats">
            <div class="status-item">
              <span class="label">门状态</span>
              <span :class="['value', stats.door?.is_open ? 'open' : 'closed']">
                {{ formatDoorState(stats.door) }}
              </span>
            </div>
            <div class="status-item">
              <span class="label">运行证据</span>
              <span :class="['value', stats.motion?.is_running ? 'moving' : 'still']">
                {{ stats.motion?.running_evidence?.confirmed ? '确认运行' : '未确认运行' }}
              </span>
            </div>
            <div class="status-item">
              <span class="label">光流幅度</span>
              <span class="value">{{ formatStatNumber(stats.motion?.flow_mag, 4) }}</span>
            </div>
            <div class="status-item">
              <span class="label">门缝方差</span>
              <span class="value">{{ formatStatNumber(stats.door?.variance, 0) }}</span>
            </div>
            <div class="status-item">
              <span class="label">帧率</span>
              <span class="value">{{ fps }}</span>
            </div>
          </div>
        </el-card>
      </el-col>

      <!-- 电梯信息 -->
      <el-col :xs="24" :sm="24" :md="9" :lg="8" :xl="8" class="detail-side-col">
        <el-card class="info-card">
          <template #header>
            <span>电梯信息</span>
          </template>

          <el-descriptions :column="1" size="small" class="detail-descriptions">
            <el-descriptions-item label="名称">{{ getDisplayElevatorName(elevator) }}</el-descriptions-item>
            <el-descriptions-item label="位置">{{ formatLocationLabel(elevator?.location) }}</el-descriptions-item>
            <el-descriptions-item label="楼栋-楼层">{{ getBuildingFloorLabel(elevator) }}</el-descriptions-item>
            <el-descriptions-item label="摄像机地址">{{ maskTechnicalValue(elevator?.camera_ip) }}</el-descriptions-item>
            <el-descriptions-item label="摄像机厂商">{{ localizeCameraVendor(elevator?.camera_vendor) }}</el-descriptions-item>
            <el-descriptions-item label="摄像机型号">{{ localizeFreeText(elevator?.camera_model, '现场设备型号') }}</el-descriptions-item>
            <el-descriptions-item label="视频流地址">
              <el-tooltip :content="maskTechnicalValue(elevator?.rtsp_url, '视频流已配置', '未配置视频流')" placement="top">
                <span class="rtsp-text">{{ maskTechnicalValue(elevator?.rtsp_url, '视频流已配置', '未配置') }}</span>
              </el-tooltip>
            </el-descriptions-item>
            <el-descriptions-item label="状态">
              <el-tag :type="getStateType(elevator?.state)">{{ getStateText(elevator?.state) }}</el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="支持语音">
              <el-icon v-if="elevator?.has_audio" color="#67c23a"><CircleCheck /></el-icon>
              <el-icon v-else color="#909399"><CircleClose /></el-icon>
            </el-descriptions-item>
          </el-descriptions>

          <div class="card-actions">
            <el-button type="primary" @click="$router.push(`/elevators/${elevator?.id}/config`)">
              参数配置
            </el-button>
            <el-button @click="showEditDialog = true">编辑信息</el-button>
          </div>
        </el-card>

        <!-- 检测配置 -->
        <el-card class="config-card">
          <template #header>
            <span>检测配置</span>
          </template>

          <el-descriptions :column="1" size="small" class="detail-descriptions">
            <el-descriptions-item label="困人阈值">
              {{ elevator?.config?.suspect_threshold || 180 }}秒
            </el-descriptions-item>
            <el-descriptions-item label="提示音时间">
              {{ elevator?.config?.tip_notification_time || 60 }}秒
            </el-descriptions-item>
            <el-descriptions-item label="挡门超时">
              {{ elevator?.config?.door_block_time || 60 }}秒
            </el-descriptions-item>
            <el-descriptions-item label="门方差阈值">
              {{ elevator?.config?.door_variance_threshold || 500 }}
            </el-descriptions-item>
            <el-descriptions-item label="光流阈值">
              {{ elevator?.config?.flow_threshold || 0.3 }}
            </el-descriptions-item>
          </el-descriptions>
        </el-card>

        <el-card class="config-card">
          <template #header>
            <div class="card-header">
              <span>现场诊断</span>
              <el-button size="small" @click="refreshDiagnostics" :loading="diagnosticsLoading">
                刷新诊断
              </el-button>
            </div>
          </template>

          <div v-if="currentDiagnostics" class="diagnostics-panel">
            <el-tag :type="currentDiagnostics.latestFrameAvailable ? 'success' : 'warning'" size="small">
              {{ localizeDiagnosticText(currentDiagnostics.summary) || '状态待确认' }}
            </el-tag>

            <div class="diagnostics-toolbar">
              <el-button size="small" @click="copyDiagnosticsSummary">
                复制摘要
              </el-button>
              <el-button size="small" @click="copyFieldRecordTemplate">
                复制留档模板
              </el-button>
              <el-button size="small" @click="exportDiagnosticsJson">
                导出诊断文件
              </el-button>
            </div>

            <el-descriptions :column="1" size="small" class="diagnostics-descriptions detail-descriptions">
              <el-descriptions-item label="监控实例">
                {{ currentDiagnostics.monitorPresent ? '已创建' : '未创建' }}
              </el-descriptions-item>
              <el-descriptions-item label="运行状态">
                {{ currentDiagnostics.isRunning ? '运行中' : '未运行' }}
              </el-descriptions-item>
              <el-descriptions-item label="视频连接">
                {{ currentDiagnostics.isConnected ? '已连接' : '未连接' }}
              </el-descriptions-item>
              <el-descriptions-item label="最新画面">
                {{ currentDiagnostics.latestFrameAvailable ? '可用' : '不可用' }}
              </el-descriptions-item>
              <el-descriptions-item label="视频流状态">
                {{ localizeDiagnosticText(currentDiagnostics.streamState) || '-' }}
              </el-descriptions-item>
              <el-descriptions-item label="流地址协议">
                {{ localizeDiagnosticText(currentDiagnostics.streamUrlScheme) || '-' }}
              </el-descriptions-item>
              <el-descriptions-item label="流自检">
                {{ localizeDiagnosticText(currentDiagnostics.streamSelfCheckSummary) || '-' }}
              </el-descriptions-item>
              <el-descriptions-item label="最近错误">
                {{ localizeDiagnosticText(currentDiagnostics.lastError) || '-' }}
              </el-descriptions-item>
              <el-descriptions-item label="最后一帧年龄(秒)">
                {{ currentDiagnostics.lastFrameAgeSeconds ?? '-' }}
              </el-descriptions-item>
              <el-descriptions-item label="重连次数">
                {{ currentDiagnostics.reconnectAttempts ?? 0 }}
              </el-descriptions-item>
              <el-descriptions-item label="读帧失败次数">
                {{ currentDiagnostics.readFailures }}
              </el-descriptions-item>
              <el-descriptions-item label="帧率">
                {{ currentDiagnostics.fps }}
              </el-descriptions-item>
              <el-descriptions-item label="智能复核">
                {{ formatAIVisionStatus(currentDiagnostics.aiVision) }}
              </el-descriptions-item>
              <el-descriptions-item label="智能结果">
                {{ formatAIVisionState(currentDiagnostics.aiVision) }}
              </el-descriptions-item>
              <el-descriptions-item label="智能目标">
                {{ formatAIVisionTargets(currentDiagnostics.aiVision) }}
              </el-descriptions-item>
              <el-descriptions-item label="目标追踪">
                {{ formatAIVisionTracking(currentDiagnostics.aiVision) }}
              </el-descriptions-item>
              <el-descriptions-item label="推理耗时">
                {{ formatAIVisionInference(currentDiagnostics.aiVision) }}
              </el-descriptions-item>
            </el-descriptions>

            <div v-if="currentDiagnostics.suggestedActions?.length" class="diagnostics-actions diagnostics-panel-actions">
              <div
                v-for="(action, index) in currentDiagnostics.suggestedActions"
                :key="`${index}-${action}`"
              >
                {{ index + 1 }}. {{ localizeDiagnosticText(action) }}
              </div>
            </div>
          </div>

          <el-empty v-else description="暂无诊断信息，点击“刷新诊断”获取当前状态" />
        </el-card>
      </el-col>
    </el-row>

    <!-- 编辑对话框 -->
    <el-dialog v-model="showEditDialog" title="编辑电梯" width="500px">
      <el-form :model="editForm" label-width="100px">
        <el-form-item label="名称">
          <el-input v-model="editForm.name" />
        </el-form-item>
        <el-form-item label="位置">
          <el-input v-model="editForm.location" />
        </el-form-item>
        <el-form-item label="楼栋">
          <el-input v-model="editForm.building" />
        </el-form-item>
        <el-form-item label="楼层">
          <el-input v-model="editForm.floor" />
        </el-form-item>
        <el-form-item label="厂商">
          <el-select v-model="editForm.camera_vendor" placeholder="厂商" style="width: 100%">
            <el-option
              v-for="option in cameraVendorOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="型号">
          <el-input v-model="editForm.camera_model" />
        </el-form-item>
        <el-form-item label="视频流">
          <el-input v-model="editForm.rtsp_url" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showEditDialog = false">取消</el-button>
        <el-button type="primary" @click="handleEdit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useElevatorStore } from '../stores/elevator'
import {
  ElButtonGroup,
  ElMessage,
} from 'element-plus'
import { useMonitorSession } from '../composables/useMonitorSession'
import { buildApiUrl, apiClient as api } from '../utils/api'
import AdminPageHeader from '../components/AdminPageHeader.vue'
import AdminStatStrip from '../components/AdminStatStrip.vue'
import MonitorHealthCard from '../components/MonitorHealthCard.vue'
import {
  buildMonitorDiagnosticsExportPayload,
  buildMonitorDiagnosticsSummaryText,
  formatAIVisionInference,
  formatAIVisionState,
  formatAIVisionStatus,
  formatAIVisionTargets,
  formatAIVisionTracking,
  localizeDiagnosticText,
} from '../utils/monitorDiagnostics'
import {
  createMonitorRecoveryRunner,
  shouldRefreshPreviewAfterRecovery,
} from '../utils/monitorRecovery'
import {
  buildDiagnosticsEvidenceFileName,
  buildFieldRecordTemplateText,
  buildSnapshotEvidenceFileName,
} from '../utils/fieldEvidence'
import { buildElevatorLivePreviewUrl } from '../utils/dashboardSnapshot'
import {
  formatEntityName,
  formatFloorLabel,
  formatLocationLabel,
  localizeCameraVendor,
  localizeFreeText,
  localizeStatusCode,
  maskTechnicalValue,
} from '../utils/chineseDisplay'
import { fetchWithTimeout, readResponseBlobWithTimeout, triggerBlobDownload } from '../utils/fileDownload'

const route = useRoute()
const router = useRouter()
const elevatorStore = useElevatorStore()

const loading = ref(true)
const elevator = ref(null)
const stats = ref(null)
const decisionImage = ref('')
const decisionSample = ref(null)
let decisionLoading = false
let lastDecisionFetch = 0
const fps = ref(0)
const isMonitoring = ref(false)
const showEditDialog = ref(false)
const editForm = ref({})
const diagnosticsLoading = ref(false)
const snapshotDownloading = ref(false)
const SNAPSHOT_DOWNLOAD_TIMEOUT_MS = 12000
const SNAPSHOT_BLOB_TIMEOUT_MS = 5000
const previewToken = ref(Date.now())
const previewMode = ref('live')
const livePreviewFallback = ref(false)
const activeVideoMode = computed(() => (
  isMonitoring.value && (previewMode.value === 'decision' || livePreviewFallback.value)
    ? 'decision'
    : 'live'
))
const cameraVendorOptions = [
  { label: '海康威视', value: 'hikvision' },
  { label: '大华', value: 'dahua' },
  { label: '萤石云', value: 'ezviz' },
]

let statsTimer = null
let warmupTimer = null

const isDetailVisible = () => (
  typeof document === 'undefined' || document.visibilityState === 'visible'
)
const detailVisible = ref(isDetailVisible())

const elevatorId = computed(() => route.params.id)
const monitorError = computed(() => elevatorStore.getMonitorError(elevatorId.value))
const currentDiagnostics = computed(() => elevatorStore.getMonitorDiagnostics(elevatorId.value))
const monitorHealth = computed(() => elevatorStore.getMonitorHealth(elevatorId.value, {
  defaultAction: isMonitoring.value ? 'refresh-diagnostics' : 'start-monitor',
}))
const detailHeaderSubtitle = computed(() => {
  const location = formatLocationLabel(elevator.value?.location, '')
  const buildingFloor = getBuildingFloorLabel(elevator.value)
  const parts = [location && location !== '-' ? location : '', buildingFloor && buildingFloor !== '-' ? buildingFloor : ''].filter(Boolean)
  return parts.length ? parts.join(' · ') : '单梯实时监控、现场诊断与参数联动'
})
const detailCommandSummary = computed(() => {
  if (monitorError.value) {
    return {
      title: '现场链路需要处理',
      description: localizeFreeText(monitorError.value.message, '监控启动或取流失败，请刷新诊断后按建议动作处理。'),
    }
  }

  if (!currentDiagnostics.value) {
    return {
      title: '等待现场诊断',
      description: '先刷新诊断，确认监控实例、视频连接、最新画面和智能复核状态。',
    }
  }

  if (currentDiagnostics.value.latestFrameAvailable) {
    return {
      title: isMonitoring.value ? '实时画面已接入' : '画面可用，监控未启动',
      description: isMonitoring.value
        ? '视频、诊断和抓拍留档链路已形成闭环，可继续观察门状态和运动状态。'
        : '已能读取最新画面，可启动监控进入实时值守。',
    }
  }

  return {
    title: isMonitoring.value ? '监控运行中，画面待恢复' : '监控未启动',
    description: '当前最新画面不可用，建议刷新诊断或检查视频流地址、网络和摄像机在线状态。',
  }
})
const detailCommandMetrics = computed(() => [
  {
    label: '监控状态',
    value: isMonitoring.value ? '运行中' : '未启动',
    hint: currentDiagnostics.value?.monitorPresent ? '实例已创建' : '实例待创建',
    tone: isMonitoring.value ? 'green' : 'amber',
  },
  {
    label: '视频连接',
    value: currentDiagnostics.value?.isConnected ? '已连接' : '未连接',
    hint: localizeDiagnosticText(currentDiagnostics.value?.streamUrlScheme) || '等待流自检',
    tone: currentDiagnostics.value?.isConnected ? 'green' : 'amber',
  },
  {
    label: '最新画面',
    value: currentDiagnostics.value?.latestFrameAvailable ? '可用' : '不可用',
    hint: `帧率 ${currentDiagnostics.value?.fps ?? fps.value ?? 0}`,
    tone: currentDiagnostics.value?.latestFrameAvailable ? 'green' : 'red',
  },
  {
    label: '运行状态',
    value: getStateText(elevator.value?.state),
    hint: elevator.value?.has_audio ? '语音联动可用' : '语音联动未配置',
    tone: getStateTone(elevator.value?.state),
  },
  {
    label: '门状态',
    value: stats.value?.door ? formatDoorState(stats.value.door) : '待采样',
    hint: stats.value?.door?.evidence_valid === false
      ? `证据暂停：${stats.value.door.evidence_reason || '等待有效画面'}`
      : stats.value?.door?.variance != null ? `方差 ${formatStatNumber(stats.value.door.variance, 0)}` : '等待实时数据',
    tone: stats.value?.door?.evidence_valid === false ? 'red' : stats.value?.door?.is_open ? 'amber' : 'green',
  },
  {
    label: '智能复核',
    value: formatAIVisionStatus(currentDiagnostics.value?.aiVision),
    hint: formatAIVisionTracking(currentDiagnostics.value?.aiVision),
    tone: currentDiagnostics.value?.aiVision?.enabled ? 'green' : 'blue',
  },
])
const detailCommandActions = computed(() => [
  {
    key: 'toggle-monitor',
    label: isMonitoring.value ? '停止监控' : '启动监控',
    hint: isMonitoring.value ? '结束当前实时值守' : '接入实时画面',
    primary: true,
  },
  {
    key: 'refresh-frame',
    label: '刷新画面',
    hint: '同步诊断和预览帧',
  },
  {
    key: 'download-snapshot',
    label: snapshotDownloading.value ? '抓拍中' : '下载抓拍',
    hint: '生成现场留档附件',
  },
  {
    key: 'edit-info',
    label: '编辑档案',
    hint: '更新位置和流地址',
  },
])
const showLiveFrame = computed(() => {
  if (!isMonitoring.value || !detailVisible.value) {
    return false
  }

  return currentDiagnostics.value ? currentDiagnostics.value.latestFrameAvailable : true
})
const videoPlaceholderTitle = computed(() => {
  if (!isMonitoring.value) {
    return '监控未启动'
  }

  return monitorHealth.value.healthTitle || '暂时无法显示画面'
})
const videoPlaceholderSummary = computed(() => monitorHealth.value.healthSummary || '请根据现场诊断继续排查')

const previewUrl = computed(() => {
  return buildElevatorLivePreviewUrl(elevatorId.value, {
    baseApiUrl: buildApiUrl('/api'),
    token: previewToken.value,
    targetFps: 20,
    quality: 82,
  })
})

const setPreviewMode = (mode) => {
  previewMode.value = mode === 'decision' ? 'decision' : 'live'
  if (previewMode.value === 'live') {
    livePreviewFallback.value = false
    bumpPreviewToken()
  } else {
    void loadStats()
  }
}

const bumpPreviewToken = () => {
  previewToken.value = Date.now()
}

const clearWarmupTimer = () => {
  if (warmupTimer) {
    clearInterval(warmupTimer)
    warmupTimer = null
  }
}

const scheduleWarmupRefresh = () => {
  clearWarmupTimer()

  warmupTimer = setInterval(async () => {
    if (!isDetailVisible() || !isMonitoring.value) {
      clearWarmupTimer()
      return
    }

    const diagnostics = await elevatorStore.fetchMonitorDiagnostics(elevatorId.value)
    if (diagnostics?.latestFrameAvailable) {
      clearWarmupTimer()
      bumpPreviewToken()
    }
  }, 2000)
}

const performMonitorRecovery = async ({
  reason = 'manual',
  forcePreviewRefresh = false,
} = {}) => {
  if (!isDetailVisible() && reason !== 'manual') {
    return currentDiagnostics.value
  }

  const previousDiagnostics = currentDiagnostics.value
  const diagnostics = await elevatorStore.fetchMonitorDiagnostics(elevatorId.value)

  if (!diagnostics) {
    if (isMonitoring.value && forcePreviewRefresh) {
      bumpPreviewToken()
    }
    return null
  }

  if (diagnostics.latestFrameAvailable) {
    clearWarmupTimer()
  } else if (isMonitoring.value) {
    scheduleWarmupRefresh()
  }

  if (isMonitoring.value) {
    if (['visibility', 'focus', 'pageshow', 'preview-error', 'ws-close'].includes(reason)) {
      connectWs()
    }
    await loadStats()

    if (shouldRefreshPreviewAfterRecovery({
      isMonitoring: isMonitoring.value,
      reason,
      previousDiagnostics,
      nextDiagnostics: diagnostics,
      forcePreviewRefresh,
    })) {
      bumpPreviewToken()
    }
  }

  return diagnostics
}

const runMonitorRecovery = createMonitorRecoveryRunner(performMonitorRecovery)

const getStateType = (state) => {
  const map = { alarm: 'danger', suspect: 'warning', running: 'success', idle: 'info', offline: 'info' }
  return map[state] || 'info'
}

const getStateText = (state) => {
  const map = { alarm: '报警', suspect: '疑似', running: '运行', idle: '空闲', offline: '离线' }
  return map[state] || localizeStatusCode(state)
}

const formatDoorState = (door) => {
  const map = {
    closed: '关闭',
    opening: '正在开启',
    open: '开启',
    closing: '正在关闭',
    unknown: '证据未知',
  }
  if (!door) {
    return '待采样'
  }
  return map[door.state] || (door.is_open ? '开启' : '关闭')
}

const getStateTone = (state) => {
  const map = { alarm: 'red', suspect: 'amber', running: 'green', idle: 'blue', offline: 'amber' }
  return map[state] || 'blue'
}

const formatStatNumber = (value, digits = 0, fallback = '0') => {
  const numericValue = Number(value)
  if (!Number.isFinite(numericValue)) {
    return fallback
  }
  return numericValue.toFixed(digits)
}

const resolveStatsFps = (nextStats, diagnostics = currentDiagnostics.value) => {
  const candidates = [
    nextStats?.fps,
    nextStats?.state?.fps,
    nextStats?.stream?.fps,
    diagnostics?.fps,
  ]
  for (const candidate of candidates) {
    const numericValue = Number(candidate)
    if (Number.isFinite(numericValue)) {
      return numericValue
    }
  }
  return null
}

const getDisplayElevatorName = (target = {}) => {
  return formatEntityName(target?.name || target?.id || elevatorId.value, '电梯')
}

const getBuildingFloorLabel = (target = {}) => {
  const building = formatLocationLabel(target?.building, '')
  const floor = formatFloorLabel(target?.floor)
  return [building && building !== '-' ? building : '', floor && floor !== '-' ? floor : ''].filter(Boolean).join('-') || '-'
}

const loadElevator = async () => {
  loading.value = true
  elevator.value = await elevatorStore.getElevator(elevatorId.value)
  if (elevator.value) {
    Object.assign(editForm.value, elevator.value)
    applyMonitoringState(Boolean(elevator.value.is_online), { refreshPreview: true })
  }
  loading.value = false
}

const refreshDiagnostics = async (options = {}) => {
  diagnosticsLoading.value = true
  try {
    const diagnostics = await runMonitorRecovery(options)
    if (!diagnostics) {
      ElMessage.warning('诊断信息获取失败')
    } else {
      applyMonitoringState(Boolean(diagnostics.isRunning), {
        refreshPreview: Boolean(diagnostics.latestFrameAvailable),
      })
    }
    return diagnostics
  } finally {
    diagnosticsLoading.value = false
  }
}

const refreshDiagnosticsQuietly = (options = {}) => {
  void refreshDiagnostics(options).catch(() => {})
}

const loadStats = async () => {
  if (!isDetailVisible() || !isMonitoring.value || decisionLoading) return
  decisionLoading = true
  lastDecisionFetch = Date.now()
  const requestedId = elevatorId.value
  const needImage = activeVideoMode.value === 'decision'
  try {
    const { data } = await api.get(`/elevators/${requestedId}/decision-sample`, {
      params: { include_image: needImage },
      timeout: 5000,
    })
    if (needImage && data.image) {
      const readyImage = new Image()
      readyImage.src = data.image
      await readyImage.decode()
      if (!isMonitoring.value || requestedId !== elevatorId.value) return
      decisionImage.value = data.image
    } else if (!isMonitoring.value || requestedId !== elevatorId.value) {
      return
    }
    decisionSample.value = data
    stats.value = data.age_seconds <= 3 ? data.stats : null
  } catch {
    if (requestedId === elevatorId.value) {
      stats.value = null
      decisionSample.value = null
      decisionImage.value = ''
    }
  } finally { decisionLoading = false }
  const nextFps = resolveStatsFps(stats.value)
  if (nextFps !== null) {
    fps.value = nextFps
  }
}

const startStatsTimer = () => {
  if (statsTimer || !isDetailVisible()) {
    return
  }

  statsTimer = setInterval(loadStats, 1000)
}

const stopStatsTimer = () => {
  if (statsTimer) {
    clearInterval(statsTimer)
    statsTimer = null
  }
}

const {
  connect: connectWs,
  disconnect: disconnectWs,
} = useMonitorSession({
  isMonitoring,
  elevatorId,
  onStats: (nextStats) => {
    // Independent WebSocket/HTTP responses must not overwrite the state
    // paired with the image already displayed on screen.
    if (Date.now() - lastDecisionFetch > 500) void loadStats()
    const nextFps = resolveStatsFps(nextStats)
    if (nextFps !== null) {
      fps.value = nextFps
    }
  },
  recover: refreshDiagnostics,
})

const pauseDetailRefresh = () => {
  disconnectWs()
  clearWarmupTimer()
  stopStatsTimer()
}

const resumeDetailRefresh = async (reason = 'resume') => {
  if (!isDetailVisible()) {
    pauseDetailRefresh()
    return
  }

  await refreshDiagnostics({ reason })
  startStatsTimer()
}

const applyMonitoringState = (nextMonitoring, { refreshPreview = false } = {}) => {
  const shouldMonitor = Boolean(nextMonitoring)
  if (shouldMonitor === isMonitoring.value) {
    if (shouldMonitor && refreshPreview) {
      bumpPreviewToken()
    }
    return
  }

  isMonitoring.value = shouldMonitor
  if (shouldMonitor) {
    livePreviewFallback.value = false
    connectWs()
    scheduleWarmupRefresh()
    if (refreshPreview) {
      bumpPreviewToken()
    }
  } else {
    disconnectWs()
    clearWarmupTimer()
    stats.value = null
    decisionImage.value = ''
    decisionSample.value = null
    livePreviewFallback.value = false
  }
}

const toggleMonitor = async () => {
  if (isMonitoring.value) {
    const success = await elevatorStore.stopMonitor(elevatorId.value)
    if (!success) {
      ElMessage.error(localizeFreeText(elevatorStore.getMonitorError(elevatorId.value)?.message, '停止失败，请刷新诊断后重试'))
      await refreshDiagnostics()
      return
    }
    applyMonitoringState(false)
    ElMessage.success('监控已停止')
  } else {
    const success = await elevatorStore.startMonitor(elevatorId.value)
    if (success) {
      applyMonitoringState(true, { refreshPreview: true })
      ElMessage.success('监控启动请求已完成')
      refreshDiagnostics()
    } else {
      ElMessage.error(localizeFreeText(monitorError.value?.message, '启动失败'))
      refreshDiagnostics()
    }
  }
}

const handleHealthAction = async (actionKey) => {
  if (actionKey === 'start-monitor') {
    await toggleMonitor()
    return
  }

  if (actionKey === 'refresh-diagnostics') {
    await refreshDiagnostics()
    ElMessage.success('诊断信息已刷新')
    return
  }

  if (actionKey === 'view-config') {
    router.push(`/elevators/${elevatorId.value}/config`)
    return
  }
}

const handleDetailCommand = async (actionKey) => {
  if (actionKey === 'toggle-monitor') {
    await toggleMonitor()
    return
  }

  if (actionKey === 'refresh-frame') {
    refreshFrame()
    return
  }

  if (actionKey === 'download-snapshot') {
    await downloadSnapshotEvidence()
    return
  }

  if (actionKey === 'edit-info') {
    showEditDialog.value = true
  }
}

const dismissMonitorError = () => {
  elevatorStore.clearMonitorError(elevatorId.value)
}

const copyDiagnosticsSummary = async () => {
  if (!currentDiagnostics.value) {
    ElMessage.warning('暂无可复制的诊断信息')
    return
  }

  const summaryText = buildMonitorDiagnosticsSummaryText(currentDiagnostics.value)

  try {
    await navigator.clipboard.writeText(summaryText)
    ElMessage.success('诊断摘要已复制')
  } catch (e) {
    ElMessage.error('复制失败，请检查浏览器权限')
  }
}

const copyFieldRecordTemplate = async () => {
  if (!currentDiagnostics.value) {
    ElMessage.warning('暂无可复制的留档模板')
    return
  }

  const generatedAt = new Date().toISOString()
  const snapshotFileName = buildSnapshotEvidenceFileName({
    elevatorId: elevatorId.value,
    elevatorName: elevator.value?.name || '',
    capturedAt: generatedAt,
  })
  const diagnosticsFileName = buildDiagnosticsEvidenceFileName({
    elevatorId: elevatorId.value,
    exportedAt: generatedAt,
  })
  const templateText = buildFieldRecordTemplateText({
    elevator: {
      id: elevatorId.value,
      name: elevator.value?.name || '',
      location: elevator.value?.location || '',
      building: elevator.value?.building || '',
      floor: elevator.value?.floor || '',
    },
    diagnostics: currentDiagnostics.value,
    snapshotFileName,
    diagnosticsFileName,
    generatedAt,
  })

  try {
    await navigator.clipboard.writeText(templateText)
    ElMessage.success('留档模板已复制')
  } catch (e) {
    ElMessage.error('复制失败，请检查浏览器权限')
  }
}

const exportDiagnosticsJson = () => {
  if (!currentDiagnostics.value) {
    ElMessage.warning('暂无可导出的诊断信息')
    return
  }

  const payload = buildMonitorDiagnosticsExportPayload(currentDiagnostics.value, {
    source: 'detail-page',
  })
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')

  link.href = url
  link.download = buildDiagnosticsEvidenceFileName({
    elevatorId: currentDiagnostics.value.elevatorId || elevatorId.value,
    exportedAt: payload.exported_at,
  })
  link.click()
  URL.revokeObjectURL(url)

  ElMessage.success('诊断文件已导出')
}

const refreshFrame = () => {
  livePreviewFallback.value = false
  if (isMonitoring.value) void loadStats()
  bumpPreviewToken()
  refreshDiagnostics({ reason: 'manual', forcePreviewRefresh: true })
}

const downloadSnapshotEvidence = async () => {
  if (snapshotDownloading.value) {
    return
  }

  snapshotDownloading.value = true

  try {
    if (isMonitoring.value) {
      // Copy once: polling may replace the displayed sample while download
      // encoding runs. Image and JSON must retain the same frame identity.
      let sample = decisionSample.value
      if (!sample || !sample.image) {
        const { data } = await api.get(`/elevators/${elevatorId.value}/decision-sample`, {
          params: { include_image: true },
          timeout: SNAPSHOT_DOWNLOAD_TIMEOUT_MS,
        })
        sample = data
      }
      if (!sample || !sample.image) {
        ElMessage.warning('尚无同步判定画面，不能用其他时刻的图片替代')
        return
      }
      const bytes = Uint8Array.from(atob(sample.image.split(',')[1]), c => c.charCodeAt(0))
      const filename = buildSnapshotEvidenceFileName({elevatorId:elevatorId.value,
        elevatorName:elevator.value?.name || '', capturedAt:sample.captured_at})
      triggerBlobDownload({blob:new Blob([bytes],{type:'image/jpeg'}),filename})
      const {image, ...metadata} = sample
      triggerBlobDownload({blob:new Blob([JSON.stringify({queried_at:new Date().toISOString(),...metadata},null,2)],
        {type:'application/json'}),filename:filename.replace(/\.[^.]+$/,'.json')})
      ElMessage.success('当前判定画面及同帧状态已下载')
      return
    }
    const capturedAt = new Date().toISOString()
    const response = await fetchWithTimeout(
      `${buildApiUrl(`/api/elevators/${elevatorId.value}/snapshot`)}?include_stale=true&t=${Date.now()}`,
      { timeoutMs: SNAPSHOT_DOWNLOAD_TIMEOUT_MS, cache: 'no-store' },
    )

    if (!response.ok || !response.headers.get('content-type')?.startsWith('image/')) {
      refreshDiagnosticsQuietly({ reason: 'snapshot-download-failed' })
      ElMessage.error('抓拍下载失败，请先检查现场诊断')
      return
    }

    const blob = await readResponseBlobWithTimeout(response, {
      timeoutMs: SNAPSHOT_BLOB_TIMEOUT_MS,
    })
    triggerBlobDownload({
      blob,
      filename: buildSnapshotEvidenceFileName({
        elevatorId: elevatorId.value,
        elevatorName: elevator.value?.name || '',
        capturedAt,
      }),
    })
    if (response.headers.get('x-frame-stale') === 'true') {
      refreshDiagnosticsQuietly({ reason: 'snapshot-download-stale' })
    }

    ElMessage.success('抓拍附件已下载')
  } catch (e) {
    refreshDiagnosticsQuietly({ reason: 'snapshot-download-error' })
    ElMessage.error('抓拍下载失败，请检查网络或诊断信息')
  } finally {
    snapshotDownloading.value = false
  }
}

const handleVisibilityChange = async () => {
  detailVisible.value = isDetailVisible()
  if (!detailVisible.value) {
    pauseDetailRefresh()
    return
  }

  bumpPreviewToken()
  await resumeDetailRefresh('visibility')
}

const handleWindowFocus = async () => {
  if (document.visibilityState !== 'visible') {
    return
  }

  await resumeDetailRefresh('focus')
}

const handlePageShow = async () => {
  await resumeDetailRefresh('pageshow')
}

const handlePageHide = () => {
  pauseDetailRefresh()
}

const handlePreviewError = async () => {
  if (!isMonitoring.value) {
    return
  }

  if (previewMode.value === 'live' && !livePreviewFallback.value) {
    livePreviewFallback.value = true
  }
  await refreshDiagnostics({ reason: 'preview-error', forcePreviewRefresh: true })
}

const handleEdit = async () => {
  const result = await elevatorStore.updateElevator(elevatorId.value, editForm.value)
  if (result) {
    ElMessage.success('保存成功')
    showEditDialog.value = false
    loadElevator()
  } else {
    ElMessage.error('保存失败')
  }
}

async function initializeDetailRefresh() {
  await loadElevator()
  await resumeDetailRefresh()
}

onMounted(() => {
  document.addEventListener('visibilitychange', handleVisibilityChange)
  window.addEventListener('focus', handleWindowFocus)
  window.addEventListener('pageshow', handlePageShow)
  window.addEventListener('pagehide', handlePageHide)
  void initializeDetailRefresh()
})

function stopDetailRefresh() {
  disconnectWs()
  clearWarmupTimer()
  stopStatsTimer()
  document.removeEventListener('visibilitychange', handleVisibilityChange)
  window.removeEventListener('focus', handleWindowFocus)
  window.removeEventListener('pageshow', handlePageShow)
  window.removeEventListener('pagehide', handlePageHide)
}

onUnmounted(stopDetailRefresh)

if (import.meta.hot) {
  import.meta.hot.dispose(stopDetailRefresh)
}

watch(elevatorId, async () => {
  pauseDetailRefresh()
  await loadElevator()
  await resumeDetailRefresh()
  bumpPreviewToken()
})
</script>

<style scoped>
.elevator-detail {
  display: grid;
  gap: 12px;
  padding: 0;
}

.detail-command-board {
  display: grid;
  grid-template-columns: minmax(220px, 0.7fr) minmax(420px, 1.5fr) minmax(250px, 0.72fr);
  align-items: stretch;
  gap: 8px;
  min-width: 0;
}

.detail-command-board__summary,
.detail-command-board__metrics,
.detail-command-board__actions {
  position: relative;
  min-width: 0;
  overflow: hidden;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md);
  background: var(--admin-surface);
  box-shadow: var(--admin-shadow-sm);
}

.detail-command-board__summary::before,
.detail-command-board__metrics::before,
.detail-command-board__actions::before {
  position: absolute;
  inset: 0 auto 0 0;
  width: 2px;
  background: var(--admin-accent);
  content: "";
}

.detail-command-board__summary {
  display: grid;
  align-content: center;
  gap: 4px;
  padding: 12px 14px 12px 16px;
}

.detail-command-board__summary span,
.detail-command-metric span {
  display: block;
  color: var(--admin-accent);
  font-size: 12px;
  font-weight: 700;
}

.detail-command-board__summary strong {
  display: block;
  color: var(--admin-text);
  font-size: 19px;
  line-height: 1.18;
}

.detail-command-board__summary p {
  display: -webkit-box;
  margin: 2px 0 0;
  overflow: hidden;
  color: var(--admin-muted);
  font-size: 12px;
  line-height: 1.5;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.detail-command-board__metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr)) !important;
  align-content: start;
  align-items: start;
  gap: 6px !important;
  padding: 10px 12px 10px 14px;
}

.detail-command-metric {
  position: relative;
  display: grid;
  grid-template-rows: auto 1fr;
  gap: 4px;
  min-width: 0;
  min-height: 48px !important;
  height: auto !important;
  overflow: hidden;
  padding: 7px 9px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  background: var(--admin-surface-raised);
}

.detail-command-metric::after {
  position: absolute;
  top: 10px;
  right: 10px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--admin-blue);
  box-shadow: none;
  content: "";
}

.detail-command-metric.is-green::after {
  background: var(--admin-green);
}

.detail-command-metric.is-amber::after {
  background: var(--admin-amber);
}

.detail-command-metric.is-red::after {
  background: var(--admin-red);
}

.detail-command-metric strong {
  display: block;
  overflow: hidden;
  color: var(--admin-text);
  font-size: 17px;
  font-variant-numeric: tabular-nums;
  line-height: 1.12;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.detail-command-metric small {
  display: block;
  overflow: hidden;
  color: var(--admin-muted);
  font-size: 12px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.detail-command-board__actions {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
  align-content: start;
  padding: 10px 12px 10px 14px;
}

.detail-command-board__actions button {
  display: flex;
  align-items: flex-start;
  justify-content: center;
  flex-direction: column;
  gap: 3px;
  width: 100%;
  min-width: 0;
  min-height: 48px;
  padding: 6px 9px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  color: var(--admin-text);
  background: var(--admin-surface-raised);
  cursor: pointer;
  transition: border-color var(--duration-fast) ease, background var(--duration-fast) ease;
}

.detail-command-board__actions button:hover {
  border-color: var(--admin-accent);
  background: var(--admin-accent-soft);
}

.detail-command-board__actions button.primary {
  border-color: var(--admin-accent);
  color: var(--admin-accent-contrast);
  background: var(--admin-accent);
  box-shadow: none;
}

.detail-command-board__actions span {
  font-size: 13px;
  font-weight: 700;
  line-height: 1.2;
  white-space: nowrap;
}

.detail-command-board__actions small {
  overflow: hidden;
  color: inherit;
  font-size: 12px;
  line-height: 1.2;
  opacity: 0.72;
  white-space: nowrap;
  text-overflow: ellipsis;
  width: 100%;
}

.detail-layout {
  align-items: flex-start;
}

.detail-side-col {
  display: grid;
  gap: 16px;
}

.video-card,
.info-card,
.config-card {
  margin-bottom: 0;
  overflow: hidden;
  border-color: var(--admin-line);
  border-radius: var(--radius-md);
  box-shadow: var(--admin-shadow-sm);
}

.video-card :deep(.el-card__body) {
  padding: 14px;
  background: var(--admin-surface);
}

.info-card :deep(.el-card__body),
.config-card :deep(.el-card__body) {
  padding: 14px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}

.card-header span,
.info-card :deep(.el-card__header > span),
.config-card :deep(.el-card__header > span) {
  color: var(--admin-text);
  font-size: 15px;
  font-weight: 700;
}

.video-card :deep(.el-card__header),
.info-card :deep(.el-card__header),
.config-card :deep(.el-card__header) {
  padding: 12px 14px;
}

.video-header-title {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.video-mode-switch {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.video-container {
  position: relative;
  min-height: 360px;
  overflow: hidden;
  border: 1px solid var(--admin-line-strong);
  border-radius: var(--radius-md);
  background:
    repeating-linear-gradient(0deg, rgba(125, 173, 225, 0.08) 0, rgba(125, 173, 225, 0.08) 1px, transparent 1px, transparent 16px),
    radial-gradient(circle at 50% 50%, rgba(47, 125, 246, 0.12), transparent 40%),
    #03152a;
  box-shadow: inset 0 0 0 1px rgba(125, 173, 225, 0.12);
}

.video-stream {
  width: 100%;
  display: block;
  min-height: 360px;
  object-fit: cover;
}

.video-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 360px;
  color: #92b6df;
  gap: 12px;
  text-align: center;
  padding: 24px;
}

.detail-health-card {
  margin-bottom: 12px;
  padding: 12px !important;
  border-color: var(--admin-line) !important;
  background: var(--admin-surface-raised) !important;
  box-shadow: none !important;
}

.detail-health-card::before {
  display: none !important;
}

.detail-health-card :deep(.monitor-health-card__summary) {
  margin-top: 4px;
}

.detail-health-card :deep(.monitor-health-card__signal) {
  width: 8px;
  height: 8px;
  box-shadow: none;
}

.detail-health-card :deep(.monitor-action-list__button) {
  background: var(--admin-surface);
  color: var(--admin-text);
  border-color: var(--admin-line);
  box-shadow: none;
}

.detail-health-card :deep(.monitor-action-list__button.primary) {
  background: var(--admin-accent);
  color: var(--admin-accent-contrast);
  border-color: var(--admin-accent);
}

.video-placeholder-tip {
  max-width: 420px;
  margin: 0;
  line-height: 1.6;
}

.video-placeholder-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.diagnostics-alert {
  margin-top: 12px;
  margin-bottom: 0;
}

.diagnostics-actions {
  margin-top: 8px;
  display: grid;
  gap: 4px;
}

.diagnostics-panel {
  display: grid;
  gap: 12px;
}

.diagnostics-toolbar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.diagnostics-descriptions {
  margin-top: 4px;
}

.diagnostics-panel-actions {
  margin-top: 0;
}

.status-bar {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 10px;
  margin-top: 14px;
  padding: 10px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base);
  background: var(--admin-surface-raised);
}

.status-item {
  min-width: 0;
  padding: 10px 11px;
  border: 1px solid var(--admin-line-soft);
  border-radius: var(--radius-sm);
  background: var(--admin-surface);
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.status-item .label {
  font-size: 12px;
  color: var(--admin-muted);
}

.status-item .value {
  overflow: hidden;
  font-size: 18px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: var(--admin-text);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.status-item .value.open { color: var(--admin-green); }
.status-item .value.closed { color: var(--admin-muted); }
.status-item .value.moving { color: var(--admin-blue); }
.status-item .value.still { color: var(--admin-muted); }

.card-actions {
  display: flex;
  gap: 10px;
  margin-top: 14px;
  flex-wrap: wrap;
}

.rtsp-text {
  display: inline-block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.info-card :deep(.el-descriptions__cell),
.config-card :deep(.el-descriptions__cell) {
  word-break: break-all;
}

.info-card :deep(.el-descriptions__label),
.config-card :deep(.el-descriptions__label) {
  width: 98px;
  color: var(--admin-muted);
  font-weight: 600;
  background: transparent;
}

.detail-descriptions :deep(.el-descriptions__body) {
  background: transparent;
}

.detail-descriptions :deep(.el-descriptions__cell) {
  padding: 8px 10px !important;
  border-bottom: 1px solid var(--admin-line-soft);
}

.detail-descriptions :deep(.el-descriptions__row:last-child .el-descriptions__cell) {
  border-bottom: 0;
}

.config-card :deep(.el-empty) {
  padding: 26px 0;
}

.config-card :deep(.el-empty__image) {
  width: 88px;
}

.config-card :deep(.el-empty__description) {
  margin-top: 4px;
}

@media (max-width: 1200px) {
  .detail-command-board {
    grid-template-columns: minmax(0, 1fr);
  }

  .detail-command-board__metrics {
    grid-template-columns: repeat(3, minmax(0, 1fr)) !important;
  }

  .detail-command-board__actions {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

@media (max-width: 760px) {
  .detail-command-board__metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
  }

  .detail-command-board__actions,
  .status-bar {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .detail-command-board__actions button {
    min-height: 46px;
  }

  .card-header {
    align-items: flex-start;
    flex-direction: column;
  }

  .video-container,
  .video-stream,
  .video-placeholder {
    min-height: 260px;
  }
}
</style>
