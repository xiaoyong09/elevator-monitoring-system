<template>
  <div class="dashboard">
    <div v-if="isBackendReconnecting" class="backend-reconnect-banner" role="status" aria-live="polite">
      <div>
        <strong>后端未就绪/不可用</strong>
        <span>已暂停实时刷新，恢复后自动同步当前缓存。</span>
      </div>
      <em>{{ backendReconnectHint }}</em>
    </div>

    <el-row :gutter="20" class="stat-row">
      <el-col :xs="24" :sm="12" :lg="6">
        <div class="stat-card">
          <div class="stat-icon icon-blue">
            <el-icon :size="32"><Location /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ elevatorStore.elevators.length }}</div>
            <div class="stat-label">电梯总数</div>
          </div>
        </div>
      </el-col>
      <el-col :xs="24" :sm="12" :lg="6">
        <div class="stat-card">
          <div class="stat-icon icon-green">
            <el-icon :size="32"><VideoPlay /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ elevatorStore.runningCount }}</div>
            <div class="stat-label">运行中</div>
          </div>
        </div>
      </el-col>
      <el-col :xs="24" :sm="12" :lg="6">
        <div class="stat-card" :class="{ 'alarm-card': alarmStore.pendingCount > 0 }">
          <div class="stat-icon icon-red">
            <el-icon :size="32"><Bell /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ alarmStore.pendingCount }}</div>
            <div class="stat-label">待处理报警</div>
          </div>
        </div>
      </el-col>
      <el-col :xs="24" :sm="12" :lg="6">
        <div class="stat-card">
          <div class="stat-icon icon-orange">
            <el-icon :size="32"><Timer /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ alarmStore.todayCount }}</div>
            <div class="stat-label">今日报警</div>
          </div>
        </div>
      </el-col>
    </el-row>

    <el-row :gutter="20" class="stat-row work-order-stat-row">
      <el-col :xs="24" :sm="12" :xl="6">
        <button class="stat-card stat-card-button" type="button" @click="openWorkOrderFilter('overdue')">
          <div class="stat-icon icon-amber">
            <el-icon :size="32"><Timer /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ workOrderStore.summary.overdueCount }}</div>
            <div class="stat-label">待处理超时单</div>
          </div>
        </button>
      </el-col>
      <el-col :xs="24" :sm="12" :xl="6">
        <button class="stat-card stat-card-button" type="button" @click="openWorkOrderFilter('push_failed')">
          <div class="stat-icon icon-rose">
            <el-icon :size="32"><Bell /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ workOrderStore.summary.pushFailedCount }}</div>
            <div class="stat-label">推送失败单</div>
          </div>
        </button>
      </el-col>
      <el-col :xs="24" :sm="12" :xl="6">
        <button class="stat-card stat-card-button" type="button" @click="openWorkOrderFilter('reminded')">
          <div class="stat-icon icon-violet">
            <el-icon :size="32"><VideoPlay /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ workOrderStore.summary.remindedCount }}</div>
            <div class="stat-label">已提醒工单</div>
          </div>
        </button>
      </el-col>
      <el-col :xs="24" :sm="12" :xl="6">
        <button class="stat-card stat-card-button" type="button" @click="openWorkOrderFilter('unassigned')">
          <div class="stat-icon icon-cyan">
            <el-icon :size="32"><UserFilled /></el-icon>
          </div>
          <div class="stat-info">
            <div class="stat-value">{{ workOrderStore.summary.unassignedCount }}</div>
            <div class="stat-label">未分派工单</div>
          </div>
        </button>
      </el-col>
    </el-row>

    <el-card class="work-order-trend-card">
      <div class="work-order-trend-header">
        <div>
          <h3>工单态势</h3>
        </div>
        <el-button link @click="router.push('/work-orders')">查看工单</el-button>
      </div>
      <div class="work-order-trend-grid">
        <button
          class="trend-metric-card trend-metric-button"
          type="button"
          @click="openWorkOrderMetric('created_recent')"
        >
          <div class="trend-metric-value">{{ workOrderTrendReport.summary.createdTotal }}</div>
          <div class="trend-metric-label">近 7 天新工单</div>
        </button>
        <button
          class="trend-metric-card trend-metric-button"
          type="button"
          @click="openWorkOrderMetric('reminded_recent')"
        >
          <div class="trend-metric-value">{{ workOrderTrendReport.summary.remindedTotal }}</div>
          <div class="trend-metric-label">近 7 天催办</div>
        </button>
        <button
          class="trend-metric-card trend-metric-button"
          type="button"
          @click="openWorkOrderMetric('resolved_recent')"
        >
          <div class="trend-metric-value">{{ workOrderTrendReport.summary.resolvedTotal }}</div>
          <div class="trend-metric-label">近 7 天已闭环</div>
        </button>
        <button
          class="trend-metric-card trend-metric-button"
          type="button"
          @click="openWorkOrderMetric('open_current')"
        >
          <div class="trend-metric-value">{{ workOrderSnapshot.openCount }}</div>
          <div class="trend-metric-label">当前待闭环</div>
        </button>
      </div>
      <div class="work-order-week-grid">
        <div
          v-for="item in workOrderTrendReport.series"
          :key="item.date"
          class="trend-day-card trend-day-button"
          :class="{ 'is-today': item.isToday }"
          role="button"
          tabindex="0"
          @click="openWorkOrderTrendDay(item.date)"
          @keydown.enter.prevent="openWorkOrderTrendDay(item.date)"
          @keydown.space.prevent="openWorkOrderTrendDay(item.date)"
        >
          <div class="trend-day-heading">
            <span class="trend-day-week">{{ item.weekdayLabel }}</span>
            <span class="trend-day-date">{{ item.label }}</span>
          </div>
          <div class="trend-day-total">总活跃 {{ item.totalActivity }}</div>
          <div class="trend-day-metrics">
            <div class="trend-day-metric">
              <div class="trend-day-metric-meta">
                <span>新建</span>
                <strong>{{ item.createdCount }}</strong>
              </div>
              <div class="trend-day-bar-track">
                <span
                  class="trend-day-bar-fill trend-day-bar-created"
                  :style="{ width: getTrendBarWidth(item.createdCount, workOrderTrendReport.maxCreatedCount) }"
                ></span>
              </div>
            </div>
            <div class="trend-day-metric">
              <div class="trend-day-metric-meta">
                <span>催办</span>
                <strong>{{ item.remindedCount }}</strong>
              </div>
              <div class="trend-day-bar-track">
                <span
                  class="trend-day-bar-fill trend-day-bar-reminded"
                  :style="{ width: getTrendBarWidth(item.remindedCount, workOrderTrendReport.maxRemindedCount) }"
                ></span>
              </div>
            </div>
            <div class="trend-day-metric">
              <div class="trend-day-metric-meta">
                <span>闭环</span>
                <strong>{{ item.resolvedCount }}</strong>
              </div>
              <div class="trend-day-bar-track">
                <span
                  class="trend-day-bar-fill trend-day-bar-resolved"
                  :style="{ width: getTrendBarWidth(item.resolvedCount, workOrderTrendReport.maxResolvedCount) }"
                ></span>
              </div>
            </div>
          </div>
        </div>
      </div>
      <div class="work-order-trend-foot">
        工单总计 {{ workOrderSnapshot.total }} 单 · 闭环率 {{ workOrderSnapshot.closureRate }} · 超时 {{ workOrderSnapshot.overdueCount }} 单 · 未分派 {{ workOrderSnapshot.unassignedCount }} 单
      </div>
    </el-card>

    <el-card class="field-checklist-card">
      <div class="field-checklist-header">
        <div>
          <h3>现场试跑留档清单</h3>
        </div>
        <el-tag type="warning" effect="light">现场联调</el-tag>
      </div>
      <ul class="field-checklist-list">
        <li><span class="list-dot"></span><span>现场运行报告</span></li>
        <li><span class="list-dot"></span><span>测试记录表</span></li>
        <li><span class="list-dot"></span><span>试点验收检查清单</span></li>
        <li><span class="list-dot"></span><span>关键截图与抓拍</span></li>
        <li><span class="list-dot"></span><span>异常诊断文件</span></li>
      </ul>
      <div class="field-checklist-actions">
        <a class="field-doc-link" :href="getFieldDocUrl('rtsp-runbook')" target="_blank" rel="noopener">
          现场联调运行手册
        </a>
        <a class="field-doc-link" :href="getFieldDocUrl('acceptance-checklist')" target="_blank" rel="noopener">
          试点验收检查清单
        </a>
        <a class="field-doc-link" :href="getFieldDocUrl('test-record')" target="_blank" rel="noopener">
          测试记录表
        </a>
      </div>
    </el-card>

    <div class="elevator-grid">
      <div class="grid-header">
        <h3>电梯监控</h3>
        <div class="grid-actions">
          <el-button size="small" @click="preloadDiagnostics">刷新诊断</el-button>
          <el-button type="primary" size="small" @click="goToElevators">
            <el-icon><Plus /></el-icon>
            添加电梯
          </el-button>
        </div>
      </div>

      <el-row :gutter="20" v-loading="elevatorStore.loading">
        <el-col
          v-for="elevator in elevatorStore.elevators"
          :key="elevator.id"
          :xs="24"
          :md="12"
          :xl="8"
        >
          <div
            class="elevator-card"
            :class="{ 'alarm-elevator': elevator.state === 'alarm' }"
            @click="openDetail(elevator.id)"
          >
            <div class="elevator-header">
              <span class="elevator-name">{{ getDisplayElevatorName(elevator) }}</span>
              <el-tag :type="getStateType(elevator.state)" size="small">
                {{ getStateText(elevator.state) }}
              </el-tag>
            </div>

            <div v-if="elevator.is_online" class="elevator-video">
              <img
                v-if="shouldShowSnapshot(elevator.id)"
                :src="getSnapshotUrl(elevator.id)"
                alt="监控画面"
                @load="handleSnapshotLoad(elevator.id)"
                @error="handleSnapshotError(elevator.id)"
              />
              <div v-else class="snapshot-placeholder">
                <el-icon :size="36"><VideoPause /></el-icon>
                <strong>暂无可用画面/监控未产出首帧</strong>
                <small>前端已暂停抓拍请求，刷新诊断后首帧可用再恢复画面。</small>
              </div>
              <div class="video-overlay">
                <span class="fps">帧率 {{ elevator.fps || 0 }}</span>
              </div>
            </div>
            <div v-else class="elevator-video offline">
              <el-icon :size="48"><VideoPause /></el-icon>
              <span>离线</span>
            </div>

            <div class="elevator-info">
              <div class="info-row">
                <span class="info-label">位置</span>
                <span class="info-value">{{ getElevatorLocationLabel(elevator) }}</span>
              </div>
              <div class="info-row">
                <span class="info-label">在线状态</span>
                <span class="info-value">
                  <span :class="['status-dot', elevator.is_online ? 'online' : 'offline']"></span>
                  {{ elevator.is_online ? '在线' : '离线' }}
                </span>
              </div>
            </div>

            <MonitorHealthCard
              :model="getMonitorHealth(elevator)"
              :diagnostics="elevatorStore.getMonitorDiagnostics(elevator.id)"
              :loading="Boolean(elevatorStore.getMonitorActionState(elevator.id))"
              compact
              title="监控健康"
              class="health-card-inline"
              @action="handleMonitorAction($event, elevator)"
              @click.stop
            />

            <div class="elevator-actions">
              <el-button
                :type="elevator.is_online ? 'danger' : 'primary'"
                size="small"
                :loading="Boolean(elevatorStore.getMonitorActionState(elevator.id))"
                @click.stop="toggleMonitor(elevator)"
              >
                {{ elevator.is_online ? '停止' : '启动' }}
              </el-button>
              <el-button size="small" @click.stop="openConfig(elevator.id)">
                配置
              </el-button>
            </div>
          </div>
        </el-col>

        <el-col v-if="elevatorStore.elevators.length === 0 && !elevatorStore.loading" :xs="24" :md="12" :xl="8">
          <div class="empty-card" @click="goToElevators">
            <el-icon :size="64"><Plus /></el-icon>
            <p>点击添加电梯</p>
          </div>
        </el-col>
      </el-row>
    </div>

    <div v-if="alarmStore.alarms.length > 0" class="alarm-list">
      <div class="list-header">
        <h3>最近报警</h3>
        <el-button link @click="router.push('/alarms')">查看全部</el-button>
      </div>

      <el-table :data="alarmStore.alarms.slice(0, 5)" style="width: 100%">
        <el-table-column label="电梯" width="150">
          <template #default="{ row }">
            {{ getDisplayAlarmElevator(row) }}
          </template>
        </el-table-column>
        <el-table-column prop="alarm_type" label="类型" width="120">
          <template #default="{ row }">
            {{ getAlarmTypeText(row.alarm_type) }}
          </template>
        </el-table-column>
        <el-table-column label="描述">
          <template #default="{ row }">
            {{ localizeFreeText(row.description, '现场告警记录') }}
          </template>
        </el-table-column>
        <el-table-column prop="occurred_at" label="时间" width="180">
          <template #default="{ row }">
            {{ formatTime(row.occurred_at) }}
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="getStatusType(row.status)" size="small">
              {{ getStatusText(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ElMessage,
  ElTable,
  ElTableColumn,
} from 'element-plus'
import {
  Bell,
  Location,
  Plus,
  Timer,
  UserFilled,
  VideoPause,
  VideoPlay,
} from '@element-plus/icons-vue'

import MonitorHealthCard from '../components/MonitorHealthCard.vue'
import { useAlarmStore } from '../stores/alarm'
import { useElevatorStore } from '../stores/elevator'
import { useWorkOrderStore } from '../stores/workOrder'
import { buildApiUrl } from '../utils/api'
import {
  createDashboardPoller,
  refreshDashboardLiveData,
  useDashboardBackendConnection,
} from '../utils/dashboardRefresh'
import {
  buildDashboardSnapshotUrl,
  createSnapshotBackoffController,
  shouldRequestSnapshotImage,
} from '../utils/dashboardSnapshot'
import {
  buildWorkOrderDashboardMetricRouteQuery,
  buildWorkOrderDashboardSnapshot,
  buildWorkOrderDashboardTrendReport,
  buildWorkOrderListRouteQuery,
  buildWorkOrderTrendDayRouteQuery,
} from '../utils/workOrderFollowup'
import {
  formatEntityName,
  formatFloorLabel,
  formatLocationLabel,
  localizeFreeText,
  localizeStatusCode,
} from '../utils/chineseDisplay'

const router = useRouter()
const elevatorStore = useElevatorStore()
const alarmStore = useAlarmStore()
const workOrderStore = useWorkOrderStore()
const backendConnection = useDashboardBackendConnection()

let refreshTimer = null
const snapshotTick = ref(Date.now())
const snapshotBackoffTick = ref(0)
const snapshotBackoff = createSnapshotBackoffController({ cooldownMs: 30_000 })
const isBackendReconnecting = computed(() => backendConnection.reconnecting)
const backendReconnectHint = computed(() => (
  backendConnection.message || '后端服务还没有准备好，实时刷新已暂停'
))

const workOrderSnapshot = computed(() => (
  buildWorkOrderDashboardSnapshot(workOrderStore.workOrders, snapshotTick.value)
))

const workOrderTrendReport = computed(() => (
  buildWorkOrderDashboardTrendReport(workOrderStore.workOrders, snapshotTick.value)
))

function bumpSnapshotTick() {
  snapshotTick.value = Date.now()
}

function touchSnapshotBackoff() {
  snapshotBackoffTick.value += 1
}

function getStateType(state) {
  const map = {
    alarm: 'danger',
    suspect: 'warning',
    running: 'success',
    idle: 'info',
    offline: 'info',
  }

  return map[state] || 'info'
}

function getStateText(state) {
  const map = {
    alarm: '报警',
    suspect: '疑似困人',
    running: '运行中',
    idle: '空闲',
    offline: '离线',
  }

  return map[state] || localizeStatusCode(state)
}

function getAlarmTypeText(type) {
  const map = {
    trap: '困人报警',
    door_block: '挡门报警',
    door_cycle: '反复开关门',
    ebike: '电动车入梯',
    offline: '设备离线',
  }

  return map[type] || localizeStatusCode(type, '未知')
}

function getStatusText(status) {
  const map = {
    pending: '待处理',
    handling: '处理中',
    resolved: '已解决',
    closed: '已关闭',
  }

  return map[status] || localizeStatusCode(status)
}

function getDisplayElevatorName(elevator = {}) {
  return formatEntityName(elevator?.name || elevator?.id, '电梯')
}

function getDisplayAlarmElevator(alarm = {}) {
  return formatEntityName(alarm?.elevator_name || alarm?.elevator_id, '电梯')
}

function getElevatorLocationLabel(elevator = {}) {
  if (elevator?.location) {
    return formatLocationLabel(elevator.location)
  }
  const building = formatLocationLabel(elevator?.building, '')
  const floor = formatFloorLabel(elevator?.floor)
  return [building && building !== '-' ? building : '', floor && floor !== '-' ? floor : ''].filter(Boolean).join('-') || '-'
}

function getStatusType(status) {
  const map = {
    pending: 'danger',
    handling: 'warning',
    resolved: 'success',
    closed: 'info',
  }

  return map[status] || ''
}

function formatTime(time) {
  if (!time) {
    return '-'
  }

  return new Date(time).toLocaleString('zh-CN')
}

function getTrendBarWidth(value, maxValue) {
  const numericValue = Number(value)
  const numericMax = Number(maxValue)

  if (!Number.isFinite(numericValue) || numericValue <= 0) {
    return '0%'
  }

  if (!Number.isFinite(numericMax) || numericMax <= 0) {
    return '0%'
  }

  return `${Math.round((numericValue / numericMax) * 100)}%`
}

function getSnapshotUrl(elevatorId) {
  return buildDashboardSnapshotUrl(elevatorId, {
    token: snapshotTick.value,
  })
}

function shouldShowSnapshot(elevatorId) {
  snapshotBackoffTick.value
  const diagnostics = elevatorStore.getMonitorDiagnostics(elevatorId)
  return shouldRequestSnapshotImage(elevatorId, diagnostics, snapshotBackoff)
}

function getFieldDocUrl(docKey) {
  return buildApiUrl(`/api/field-docs/${docKey}`)
}

function getMonitorHealth(elevator) {
  return elevatorStore.getMonitorHealth(elevator.id, {
    defaultAction: elevator.is_online ? 'view-diagnostics' : 'start-monitor',
  })
}

function openDetail(elevatorId) {
  router.push(`/elevators/${elevatorId}`)
}

function openConfig(elevatorId) {
  router.push(`/elevators/${elevatorId}/config`)
}

function goToElevators() {
  router.push('/elevators')
}

function openWorkOrderFilter(filterKey) {
  router.push({
    path: '/work-orders',
    query: buildWorkOrderListRouteQuery({}, {
      quickFilter: filterKey,
    }),
  })
}

function openWorkOrderTrendDay(date) {
  const query = buildWorkOrderTrendDayRouteQuery(date)
  router.push({
    path: '/work-orders',
    query,
  })
}

function openWorkOrderMetric(metricKey) {
  const query = buildWorkOrderDashboardMetricRouteQuery(metricKey, snapshotTick.value)
  router.push({
    path: '/work-orders',
    query,
  })
}

async function preloadDiagnostics() {
  const elevatorIds = elevatorStore.elevators.map((elevator) => elevator.id).filter(Boolean)
  if (elevatorIds.length === 0) {
    return
  }

  await elevatorStore.fetchMonitorDiagnosticsBatch(elevatorIds)
}

async function refreshData() {
  await runPollingRefresh({
    fullRefresh: true,
    includeDiagnostics: true,
    forceProbe: true,
  })
}

const runPollingRefresh = createDashboardPoller(async (options = {}) => {
  return refreshDashboardLiveData({
    elevatorStore,
    alarmStore,
    workOrderStore,
    bumpSnapshotTick,
    preloadDiagnostics,
    fullRefresh: Boolean(options.fullRefresh),
    includeDiagnostics: Boolean(options.includeDiagnostics),
    forceProbe: Boolean(options.forceProbe),
    useBackendProbe: true,
  })
})

async function recoverDashboardView() {
  await runPollingRefresh()
}

async function handleVisibilityChange() {
  if (document.visibilityState !== 'visible') {
    stopDashboardRefreshTimer()
    return
  }

  startDashboardRefreshTimer()
  await recoverDashboardView()
}

async function handleWindowFocus() {
  if (document.visibilityState !== 'visible') {
    return
  }

  startDashboardRefreshTimer()
  await recoverDashboardView()
}

async function handlePageShow() {
  await resumeDashboardRefresh()
}

async function handleSnapshotError(elevatorId) {
  snapshotBackoff.recordSnapshotError(elevatorId)
  touchSnapshotBackoff()
  if (isBackendReconnecting.value) {
    return
  }
  await elevatorStore.fetchMonitorDiagnostics(elevatorId)
}

function handleSnapshotLoad(elevatorId) {
  snapshotBackoff.recordSnapshotLoad(elevatorId)
  touchSnapshotBackoff()
}

async function handleMonitorAction(actionKey, elevator) {
  if (actionKey === 'start-monitor') {
    await toggleMonitor(elevator)
    return
  }

  if (actionKey === 'refresh-diagnostics') {
    await elevatorStore.fetchMonitorDiagnostics(elevator.id)
    ElMessage.success('诊断信息已刷新')
    return
  }

  if (actionKey === 'view-config') {
    openConfig(elevator.id)
    return
  }

  openDetail(elevator.id)
}

async function toggleMonitor(elevator) {
  if (elevator.is_online) {
    const success = await elevatorStore.stopMonitor(elevator.id)
    if (success) {
      ElMessage.success('监控已停止')
    } else {
      ElMessage.error(elevatorStore.getMonitorError(elevator.id)?.message || '停止失败，请刷新诊断后重试')
    }
  } else {
    const success = await elevatorStore.startMonitor(elevator.id)
    if (success) {
      ElMessage.success('监控启动请求已完成')
    } else {
      const errorInfo = elevatorStore.getMonitorError(elevator.id)
      ElMessage.error(errorInfo?.message || '启动失败，请检查现场诊断')
    }
  }

  await elevatorStore.fetchElevators()
  await alarmStore.fetchAlarms()
  await workOrderStore.fetchWorkOrders()
  await elevatorStore.fetchMonitorDiagnostics(elevator.id)
  bumpSnapshotTick()
}

function isDashboardVisible() {
  return document.visibilityState === 'visible'
}

function startDashboardRefreshTimer() {
  if (refreshTimer) {
    return
  }

  refreshTimer = setInterval(() => {
    if (isDashboardVisible()) {
      runPollingRefresh()
    }
  }, 5000)
}

function stopDashboardRefreshTimer() {
  if (refreshTimer) {
    clearInterval(refreshTimer)
    refreshTimer = null
  }
}

async function resumeDashboardRefresh() {
  if (!isDashboardVisible()) {
    stopDashboardRefreshTimer()
    return
  }

  await refreshData()
  startDashboardRefreshTimer()
}

function handleDashboardPageHide() {
  stopDashboardRefreshTimer()
}

onMounted(() => {
  document.addEventListener('visibilitychange', handleVisibilityChange)
  window.addEventListener('focus', handleWindowFocus)
  window.addEventListener('pageshow', handlePageShow)
  window.addEventListener('pagehide', handleDashboardPageHide)
  void resumeDashboardRefresh()
})

function stopDashboardRefresh() {
  stopDashboardRefreshTimer()
  document.removeEventListener('visibilitychange', handleVisibilityChange)
  window.removeEventListener('focus', handleWindowFocus)
  window.removeEventListener('pageshow', handlePageShow)
  window.removeEventListener('pagehide', handleDashboardPageHide)
}

onUnmounted(stopDashboardRefresh)

if (import.meta.hot) {
  import.meta.hot.dispose(stopDashboardRefresh)
}
</script>

<style scoped>
.dashboard {
  padding: 0;
}

.backend-reconnect-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
  padding: 12px 14px;
  border: 1px solid #f3d19e;
  border-radius: 8px;
  color: #8a5a00;
  background: #fff8eb;
}

.backend-reconnect-banner div {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.backend-reconnect-banner strong {
  color: #7a4d00;
  white-space: nowrap;
}

.backend-reconnect-banner span,
.backend-reconnect-banner em {
  font-style: normal;
  line-height: 1.35;
}

.backend-reconnect-banner span {
  color: #8a6d3b;
}

.backend-reconnect-banner em {
  color: #a26d00;
  font-size: 13px;
  text-align: right;
}

.stat-row {
  margin-bottom: 20px;
}

.stat-card {
  display: flex;
  align-items: center;
  gap: 18px;
  padding: 20px;
  background: #fff;
  border-radius: 8px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.05);
}

.stat-card-button {
  width: 100%;
  border: 0;
  cursor: pointer;
  text-align: left;
  transition: transform 0.2s ease, box-shadow 0.2s ease;
}

.stat-card-button:hover {
  transform: translateY(-2px);
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.12);
}

.stat-card.alarm-card {
  animation: pulse 2s infinite;
}

.stat-icon {
  width: 60px;
  height: 60px;
  border-radius: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
}

.icon-blue {
  background: #409eff;
}

.icon-green {
  background: #67c23a;
}

.icon-red {
  background: #f56c6c;
}

.icon-orange {
  background: #e6a23c;
}

.icon-amber {
  background: #d9a441;
}

.icon-rose {
  background: #d96b7d;
}

.icon-violet {
  background: #7d78d9;
}

.icon-cyan {
  background: #3ba7a7;
}

.stat-info {
  flex: 1;
}

.stat-value {
  font-size: 32px;
  font-weight: 700;
  color: #303133;
}

.stat-label {
  font-size: 14px;
  color: #909399;
}

.stat-hint {
  margin-top: 6px;
  color: #b0b4bb;
  font-size: 12px;
}

.work-order-trend-card {
  margin-bottom: 20px;
}

.work-order-trend-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 14px;
}

.work-order-trend-header h3 {
  margin: 0 0 6px;
  font-size: 16px;
  color: #303133;
}

.work-order-trend-subtitle {
  margin: 0;
  color: #909399;
  font-size: 13px;
}

.work-order-trend-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.trend-metric-card {
  border: 1px solid #ebeef5;
  border-radius: 8px;
  padding: 16px;
  background: #fff;
}

.trend-metric-button {
  width: 100%;
  cursor: pointer;
  text-align: left;
  transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease;
}

.trend-metric-button:hover {
  transform: translateY(-1px);
  border-color: #d4e7ff;
  box-shadow: 0 6px 16px rgba(64, 158, 255, 0.08);
}

.trend-metric-button:focus-visible {
  outline: 2px solid #409eff;
  outline-offset: 2px;
}

.trend-metric-value {
  color: #303133;
  font-size: 24px;
  font-weight: 700;
}

.trend-metric-label {
  margin-top: 6px;
  color: #909399;
  font-size: 13px;
}

.work-order-week-grid {
  margin-top: 16px;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 12px;
}

.trend-day-card {
  display: grid;
  gap: 10px;
  min-height: 170px;
  padding: 14px;
  border: 1px solid #ebeef5;
  border-radius: 8px;
  background: #fff;
}

.trend-day-button {
  width: 100%;
  cursor: pointer;
  text-align: left;
  transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease;
}

.trend-day-button:hover {
  transform: translateY(-1px);
  border-color: #d4e7ff;
  box-shadow: 0 6px 16px rgba(64, 158, 255, 0.08);
}

.trend-day-button:focus-visible {
  outline: 2px solid #409eff;
  outline-offset: 2px;
}

.trend-day-card.is-today {
  border-color: #409eff;
  box-shadow: 0 0 0 1px rgba(64, 158, 255, 0.14);
}

.trend-day-heading,
.trend-day-metric-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.trend-day-week {
  color: #303133;
  font-size: 14px;
  font-weight: 600;
}

.trend-day-date,
.trend-day-total,
.trend-day-metric-meta {
  color: #909399;
  font-size: 12px;
}

.trend-day-metrics {
  display: grid;
  gap: 8px;
}

.trend-day-metric {
  display: grid;
  gap: 4px;
}

.trend-day-metric-meta strong {
  color: #303133;
  font-size: 13px;
}

.trend-day-bar-track {
  height: 6px;
  border-radius: 999px;
  background: #f0f2f5;
  overflow: hidden;
}

.trend-day-bar-fill {
  display: block;
  height: 100%;
  border-radius: 999px;
}

.trend-day-bar-created {
  background: #409eff;
}

.trend-day-bar-reminded {
  background: #e6a23c;
}

.trend-day-bar-resolved {
  background: #67c23a;
}

.work-order-trend-foot {
  margin-top: 14px;
  color: #606266;
  font-size: 13px;
}

.field-checklist-card {
  margin-bottom: 20px;
  border: 1px solid #f2d5a0;
  background: linear-gradient(135deg, #fff8eb 0%, #ffffff 70%);
}

.field-checklist-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
}

.field-checklist-header h3 {
  margin: 0 0 6px;
  font-size: 16px;
  color: #303133;
}

.field-checklist-subtitle {
  margin: 0;
  color: #8a6d3b;
  font-size: 13px;
}

.field-checklist-list {
  list-style: none;
  padding: 0;
  margin: 0 0 14px;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 10px 16px;
}

.field-checklist-list li {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  color: #303133;
  font-size: 13px;
}

.list-dot {
  width: 8px;
  height: 8px;
  margin-top: 6px;
  border-radius: 50%;
  background: #e6a23c;
  flex-shrink: 0;
}

.field-checklist-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 10px;
}

.field-doc-link {
  display: inline-flex;
  align-items: center;
  padding: 6px 12px;
  border-radius: 6px;
  background: #fff;
  border: 1px solid #f3d19e;
  color: #a26d00;
  font-size: 13px;
  text-decoration: none;
  transition: all 0.2s ease;
}

.field-doc-link:hover {
  border-color: #e6a23c;
  color: #b88213;
  box-shadow: 0 2px 8px rgba(230, 162, 60, 0.18);
}

.field-checklist-note {
  margin: 0;
  color: #a8a8a8;
  font-size: 12px;
}

.elevator-grid,
.alarm-list {
  background: #fff;
  border-radius: 8px;
  padding: 20px;
}

.elevator-grid {
  margin-bottom: 20px;
}

.grid-header,
.list-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 15px;
}

.grid-header h3,
.list-header h3 {
  margin: 0;
  font-size: 16px;
  color: #303133;
}

.grid-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.elevator-card {
  background: #fff;
  border-radius: 8px;
  overflow: hidden;
  margin-bottom: 20px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.08);
  cursor: pointer;
  transition: all 0.3s;
}

.elevator-card:hover {
  transform: translateY(-2px);
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.12);
}

.elevator-card.alarm-elevator {
  border: 2px solid #f56c6c;
  animation: alarm-blink 1s infinite;
}

.elevator-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 15px;
  border-bottom: 1px solid #eee;
}

.elevator-name {
  font-weight: 600;
  color: #303133;
}

.elevator-video {
  position: relative;
  height: 160px;
  background: #000;
  overflow: hidden;
}

.elevator-video img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.snapshot-placeholder {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: #c0c4cc;
  background: #111827;
  font-size: 13px;
}

.snapshot-placeholder strong {
  color: #f8fafc;
  font-size: 13px;
  font-weight: 700;
  line-height: 1.35;
  text-align: center;
}

.snapshot-placeholder small {
  width: min(90%, 240px);
  color: #94a3b8;
  font-size: 12px;
  line-height: 1.45;
  text-align: center;
}

.elevator-video.offline {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: #666;
  background: #f5f7fa;
}

.video-overlay {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  padding: 8px;
  background: linear-gradient(to bottom, rgba(0, 0, 0, 0.5), transparent);
}

.fps {
  color: #fff;
  font-size: 12px;
}

.elevator-info {
  padding: 12px 15px;
}

.info-row {
  display: flex;
  justify-content: space-between;
  margin-bottom: 8px;
  font-size: 14px;
}

.info-row:last-child {
  margin-bottom: 0;
}

.info-label {
  color: #909399;
}

.info-value {
  color: #303133;
}

.status-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-right: 5px;
}

.status-dot.online {
  background: #67c23a;
}

.status-dot.offline {
  background: #909399;
}

.health-card-inline {
  margin: 0 15px 15px;
}

.elevator-actions {
  display: flex;
  justify-content: center;
  gap: 10px;
  padding: 12px 15px;
  border-top: 1px solid #eee;
}

.empty-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 300px;
  background: #f5f7fa;
  border-radius: 8px;
  border: 2px dashed #dcdfe6;
  color: #909399;
  cursor: pointer;
  transition: all 0.3s;
}

.empty-card:hover {
  border-color: #409eff;
  color: #409eff;
}

@media (max-width: 960px) {
  .work-order-trend-header {
    flex-direction: column;
  }

  .work-order-trend-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .backend-reconnect-banner,
  .backend-reconnect-banner div {
    align-items: flex-start;
    flex-direction: column;
  }

  .backend-reconnect-banner em {
    text-align: left;
  }

  .work-order-trend-grid {
    grid-template-columns: 1fr;
  }
}

@keyframes pulse {
  0%,
  100% {
    box-shadow: 0 0 0 0 rgba(245, 108, 108, 0.4);
  }

  50% {
    box-shadow: 0 0 0 10px rgba(245, 108, 108, 0);
  }
}

@keyframes alarm-blink {
  0%,
  100% {
    border-color: #f56c6c;
  }

  50% {
    border-color: #fafafa;
  }
}
</style>
