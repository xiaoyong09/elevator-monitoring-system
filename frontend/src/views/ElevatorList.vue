<template>
  <div class="elevator-list">
    <AdminPageHeader
      title="设备管理"
      eyebrow="设备台账"
      :breadcrumbs="[{ label: '监控态势' }, { label: '设备管理' }]"
    >
      <template #actions>
        <el-button type="primary" @click="openAddDialog">
          <el-icon><Plus /></el-icon>
          添加电梯
        </el-button>
      </template>
    </AdminPageHeader>

    <AdminStatStrip :items="elevatorStatItems" />

    <section class="elevator-command-board">
      <div class="elevator-command-board__summary">
        <div class="overview-hero">
          <div class="overview-copy">
            <span>接入状态</span>
            <strong>{{ elevatorCommandSummary.title }}</strong>
            <p>{{ elevatorCommandSummary.description }}</p>
          </div>
        </div>
        <div class="readiness-inline">
          <div
            v-for="item in readinessChecks"
            :key="item.label"
            class="readiness-check"
            :class="`is-${item.tone}`"
          >
            <img v-if="item.icon" class="readiness-check__icon" :src="item.icon" alt="" loading="lazy" />
            <span>{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
          </div>
        </div>
      </div>

      <div class="elevator-command-board__queue">
        <div class="queue-head">
          <span>接入队列</span>
          <strong>{{ onboardingQueue.length }} 项待处理</strong>
        </div>
        <div v-if="onboardingQueue.length" class="queue-list">
          <button
            v-for="item in onboardingQueue"
            :key="item.id"
            type="button"
            class="queue-item"
            @click="openCompletionTarget(item)"
          >
            <span>{{ getDisplayElevatorName(item) }}</span>
            <strong>{{ getCompletionActionLabel(item) }}</strong>
          </button>
        </div>
        <div v-else class="queue-empty">接入完整</div>
      </div>
    </section>

    <el-card class="elevator-table-card">
      <template #header>
        <div class="card-header">
          <div>
            <span>设备接入列表</span>
          </div>
          <div class="header-actions">
            <el-tag>{{ elevatorStore.elevators.length }} 台设备</el-tag>
            <el-button size="small" @click="elevatorStore.fetchElevators()">刷新</el-button>
          </div>
        </div>
      </template>

      <div
        v-if="readFallbackNotice"
        class="read-state-message"
        :class="`is-${readFallbackNotice.type}`"
      >
        <strong>{{ readFallbackNotice.title }}</strong>
        <p>{{ readFallbackNotice.message }}</p>
        <el-button size="small" @click="elevatorStore.fetchElevators()">重新读取</el-button>
      </div>

      <el-table
        :data="elevatorStore.elevators"
        v-loading="elevatorStore.loading"
        stripe
        class="elevator-table"
        empty-text="暂无电梯档案"
        max-height="620"
      >
        <el-table-column label="设备" min-width="172">
          <template #default="{ row }">
            <div class="device-identity">
              <span class="device-identity__mark" :class="`is-${getStateTone(row.state)}`"></span>
              <div>
                <strong>{{ getDisplayElevatorName(row) }}</strong>
                <small>{{ row.is_online ? '监控运行中' : '监控未启动' }}</small>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="位置" min-width="176">
          <template #default="{ row }">
            <div class="location-cell">
              <strong>{{ formatLocationLabel(row.location) }}</strong>
              <small>{{ getBuildingFloorLabel(row) }}</small>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="视频" min-width="174">
          <template #default="{ row }">
            <div class="camera-cell">
              <strong>{{ getCameraLabel(row) }}</strong>
              <StatusPill :tone="row.rtsp_url ? 'green' : 'amber'">
                {{ row.rtsp_url ? '视频流已配置' : '等待视频流' }}
              </StatusPill>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="责任人" width="124">
          <template #default="{ row }">
            <StatusPill :tone="row.assignee_id ? 'green' : 'amber'">
              {{ row.assignee_id ? assigneeStore.getAssigneeName(row.assignee_id) : '待绑定' }}
            </StatusPill>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="108">
          <template #default="{ row }">
            <StatusPill :tone="getStateTone(row.state)">
              {{ getStateText(row.state) }}
            </StatusPill>
          </template>
        </el-table-column>
        <el-table-column label="进度" min-width="124">
          <template #default="{ row }">
            <div class="progress-cell" :class="{ 'is-complete': getOnboardingProgress(row).complete }">
              <div>
                <span>{{ getOnboardingProgress(row).label }}</span>
                <strong>{{ getOnboardingProgressPercent(row) }}%</strong>
              </div>
              <em><i :style="{ width: `${getOnboardingProgressPercent(row)}%` }"></i></em>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="136" fixed="right">
          <template #default="{ row }">
            <div class="row-actions row-actions--compact">
              <el-button size="small" type="primary" @click="$router.push(`/elevators/${row.id}`)">
                详情
              </el-button>
              <el-dropdown
                trigger="click"
                @command="(command) => handleRowCommand(command, row)"
              >
                <el-button size="small" class="row-more-button">
                  更多
                  <el-icon><MoreFilled /></el-icon>
                </el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item
                      v-if="!getOnboardingProgress(row).complete"
                      command="complete"
                    >
                      {{ getCompletionActionLabel(row) }}
                    </el-dropdown-item>
                    <el-dropdown-item command="bind">绑定责任人</el-dropdown-item>
                    <el-dropdown-item command="toggle">
                      {{ row.is_online ? '停止监控' : '启动监控' }}
                    </el-dropdown-item>
                    <el-dropdown-item command="delete" divided>删除电梯</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 添加电梯对话框 -->
    <el-dialog v-model="showAddDialog" title="添加电梯" width="500px">
      <el-form :model="form" :rules="rules" ref="formRef" label-width="100px">
        <el-form-item label="名称" prop="name">
          <el-input v-model="form.name" placeholder="如：A栋电梯1号" />
        </el-form-item>
        <el-form-item label="视频流" prop="rtsp_url">
          <el-input v-model="form.rtsp_url" placeholder="现场视频流地址" />
        </el-form-item>
        <el-form-item label="位置" prop="location">
          <el-input v-model="form.location" placeholder="如：大楼大堂" />
        </el-form-item>
        <el-form-item label="楼栋" prop="building">
          <el-input v-model="form.building" placeholder="如：A栋" />
        </el-form-item>
        <el-form-item label="楼层" prop="floor">
          <el-input v-model="form.floor" placeholder="如：1层" />
        </el-form-item>
        <el-form-item label="摄像机地址" prop="camera_ip">
          <el-input v-model="form.camera_ip" placeholder="摄像机网络地址" />
        </el-form-item>
        <el-form-item label="厂商" prop="camera_vendor">
          <el-select v-model="form.camera_vendor" placeholder="厂商" style="width: 100%">
            <el-option
              v-for="option in cameraVendorOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="型号" prop="camera_model">
          <el-input v-model="form.camera_model" placeholder="如：现场设备型号" />
        </el-form-item>
        <el-form-item label="支持语音">
          <el-switch v-model="form.has_audio" />
        </el-form-item>
      </el-form>

      <template #footer>
        <el-button @click="showAddDialog = false">取消</el-button>
        <el-button type="primary" @click="handleAdd" :loading="submitting">添加</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="showBindDialog" title="绑定责任人" width="420px">
      <el-form :model="bindForm" label-width="100px">
        <el-form-item label="责任人">
          <el-select v-model="bindForm.assigneeId" placeholder="请选择责任人" style="width: 100%">
            <el-option
              v-for="assignee in assigneeStore.assignees"
              :key="assignee.id"
              :label="assignee.name"
              :value="assignee.id"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showBindDialog = false">取消</el-button>
        <el-button type="primary" @click="submitBinding">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, ref, reactive, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { MoreFilled } from '@element-plus/icons-vue'
import { useElevatorStore } from '../stores/elevator'
import { useAssigneeStore } from '../stores/assignee'
import {
  ElMessage,
  ElMessageBox,
  ElTable,
  ElTableColumn,
} from 'element-plus'

import AdminPageHeader from '../components/AdminPageHeader.vue'
import AdminStatStrip from '../components/AdminStatStrip.vue'
import StatusPill from '../components/StatusPill.vue'
import {
  formatEntityName,
  formatFloorLabel,
  formatLocationLabel,
  localizeCameraVendor,
  localizeFreeText,
  localizeStatusCode,
} from '../utils/chineseDisplay'
import { deriveDraftProgress } from '../utils/elevatorOnboarding'
import { metricIcons } from '../utils/metricIcons'
import { buildReadFallbackNotice } from '../utils/readFallbackNotice'

const router = useRouter()
const elevatorStore = useElevatorStore()
const assigneeStore = useAssigneeStore()

const showAddDialog = ref(false)
const showBindDialog = ref(false)
const submitting = ref(false)
const formRef = ref(null)
const bindForm = reactive({
  elevatorId: '',
  assigneeId: '',
})
const readFallbackNotice = computed(() => buildReadFallbackNotice({
  error: elevatorStore.error,
  itemCount: elevatorStore.elevators.length,
  entityLabel: '电梯',
}))
const elevatorStatItems = computed(() => {
  const total = elevatorStore.elevators.length
  const running = elevatorStore.runningCount
  const drafts = elevatorStore.elevators.filter((item) => !getOnboardingProgress(item).complete).length
  const unassigned = elevatorStore.elevators.filter((item) => !item.assignee_id).length
  const runningPercent = total > 0 ? Math.round((running / total) * 100) : 0
  const draftPercent = total > 0 ? Math.round((drafts / total) * 100) : 0
  const unassignedPercent = total > 0 ? Math.round((unassigned / total) * 100) : 0

  return [
    {
      label: '已接入设备',
      value: total,
      hint: total > 0 ? '电梯档案总量' : '等待添加首台电梯',
      tone: total > 0 ? 'blue' : 'amber',
      percent: Math.min(100, total * 12),
      trend: total > 0 ? { direction: 'up', value: `${total} 台` } : null,
      trendLabel: '在册',
    },
    {
      label: '实时运行',
      value: running,
      hint: total > 0 ? `在线率 ${runningPercent}%` : '暂无运行设备',
      tone: running > 0 ? 'green' : 'amber',
      percent: runningPercent,
      trend: total > 0 ? {
        direction: runningPercent >= 80 ? 'up' : runningPercent >= 50 ? 'flat' : 'down',
        value: `${runningPercent}%`,
      } : null,
      trendLabel: '在线率',
    },
    {
      label: '待完善接入',
      value: drafts,
      hint: drafts > 0 ? '可继续完成配置' : '接入资料完整',
      tone: drafts > 0 ? 'amber' : 'green',
      percent: draftPercent,
      trend: drafts > 0 ? { direction: 'down', value: `${draftPercent}%` } : null,
      trendLabel: '占比',
    },
    {
      label: '未绑定责任人',
      value: unassigned,
      hint: unassigned > 0 ? '影响告警派单' : '派单对象完整',
      tone: unassigned > 0 ? 'red' : 'green',
      percent: unassignedPercent,
      trend: unassigned > 0 ? { direction: 'down', value: `${unassignedPercent}%` } : null,
      trendLabel: '占比',
    },
  ]
})
const fullyConfiguredCount = computed(() => (
  elevatorStore.elevators.filter((item) => getOnboardingProgress(item).complete).length
))
const streamConfiguredCount = computed(() => (
  elevatorStore.elevators.filter((item) => Boolean(item.rtsp_url)).length
))
const assigneeReadyCount = computed(() => (
  elevatorStore.elevators.filter((item) => Boolean(item.assignee_id)).length
))
const audioReadyCount = computed(() => (
  elevatorStore.elevators.filter((item) => Boolean(item.has_audio)).length
))
const onboardingQueue = computed(() => {
  return elevatorStore.elevators
    .filter((item) => !getOnboardingProgress(item).complete)
    .sort((left, right) => {
      const leftStep = getOnboardingProgress(left).stepIndex
      const rightStep = getOnboardingProgress(right).stepIndex
      if (leftStep !== rightStep) {
        return rightStep - leftStep
      }

      const leftTime = new Date(left.updated_at || left.created_at || 0).getTime()
      const rightTime = new Date(right.updated_at || right.created_at || 0).getTime()
      return rightTime - leftTime
    })
    .slice(0, 4)
})
const readinessChecks = computed(() => {
  const total = elevatorStore.elevators.length
  const formatRatio = (value) => `${value}/${total}`

  return [
    {
      label: '视频流',
      value: formatRatio(streamConfiguredCount.value),
      hint: streamConfiguredCount.value === total && total > 0 ? '已配置' : '需补充',
      icon: metricIcons.videoStream,
      tone: streamConfiguredCount.value === total && total > 0 ? 'green' : 'amber',
    },
    {
      label: '责任人',
      value: formatRatio(assigneeReadyCount.value),
      hint: assigneeReadyCount.value === total && total > 0 ? '可派单' : '待绑定',
      icon: metricIcons.assignee,
      tone: assigneeReadyCount.value === total && total > 0 ? 'green' : 'amber',
    },
    {
      label: '语音能力',
      value: formatRatio(audioReadyCount.value),
      hint: audioReadyCount.value > 0 ? '可联动播报' : '待确认',
      icon: metricIcons.voice,
      tone: audioReadyCount.value > 0 ? 'blue' : 'amber',
    },
  ]
})
const elevatorCommandSummary = computed(() => {
  const total = elevatorStore.elevators.length
  const completionPercent = total > 0 ? Math.round((fullyConfiguredCount.value / total) * 100) : 0
  const pending = Math.max(total - fullyConfiguredCount.value, 0)

  if (total === 0) {
    return {
      title: '等待首台设备接入',
      description: '添加后查看接入、视频和责任人。',
    }
  }

  return {
    title: `接入完整度 ${completionPercent}%`,
    description: pending > 0
      ? `还有 ${pending} 台设备需要补齐接入资料，优先处理右侧队列。`
      : '所有设备资料已闭环，可进入实时监控与告警联动。',
  }
})
const cameraVendorOptions = [
  { label: '海康威视', value: 'hikvision' },
  { label: '大华', value: 'dahua' },
  { label: '萤石云', value: 'ezviz' },
]

const form = reactive({
  name: '',
  rtsp_url: '',
  location: '',
  building: '',
  floor: '',
  camera_ip: '',
  camera_port: 554,
  camera_vendor: '',
  camera_model: '',
  has_audio: true
})

const rules = {
  name: [{ required: true, message: '请输入电梯名称', trigger: 'blur' }],
  rtsp_url: [{ required: true, message: '请输入视频流地址', trigger: 'blur' }]
}

const getStateText = (state) => {
  const map = {
    'alarm': '报警',
    'suspect': '疑似',
    'running': '运行',
    'idle': '空闲',
    'offline': '离线'
  }
  return map[state] || localizeStatusCode(state)
}

const getStateTone = (state) => {
  const map = {
    alarm: 'red',
    suspect: 'amber',
    running: 'green',
    idle: 'blue',
    offline: 'amber',
  }
  return map[state] || 'blue'
}

const getDisplayElevatorName = (elevator = {}) => {
  return formatEntityName(elevator.name || elevator.id, '电梯')
}

const getCameraLabel = (elevator = {}) => {
  const vendor = localizeCameraVendor(elevator.camera_vendor)
  const model = localizeFreeText(elevator.camera_model, '')
  return [vendor, model && model !== '-' ? model : ''].filter(Boolean).join('，') || '-'
}

const getAssignee = (assigneeId) => {
  return assigneeStore.assignees.find((item) => item.id === assigneeId) || null
}

const getOnboardingProgress = (elevator) => {
  return deriveDraftProgress({
    elevator,
    assignee: getAssignee(elevator?.assignee_id),
  })
}

const getOnboardingProgressPercent = (elevator) => {
  const progress = getOnboardingProgress(elevator)
  if (progress.complete) {
    return 100
  }
  return Math.max(12, Math.min(92, Math.round((progress.stepIndex / 6) * 100)))
}

const getCompletionActionLabel = (elevator) => {
  const progress = getOnboardingProgress(elevator)
  if (progress.key === 'connectivity' || progress.key === 'snapshot') {
    return '诊断'
  }
  if (progress.key === 'preflight') {
    return '绑定'
  }
  return '配置'
}

const getBuildingFloorLabel = (elevator = {}) => {
  const building = formatLocationLabel(elevator.building, '楼栋待补')
  const floor = formatFloorLabel(elevator.floor)
  return `${building}，${floor}`
}

const openAddDialog = () => {
  showAddDialog.value = true
}

const openCompletionTarget = (elevator = {}) => {
  if (!elevator?.id) {
    openAddDialog()
    return
  }

  const progress = getOnboardingProgress(elevator)
  if (progress.key === 'connectivity' || progress.key === 'snapshot') {
    router.push(`/elevators/${elevator.id}`)
    return
  }
  if (progress.key === 'preflight') {
    openBindDialog(elevator)
    return
  }
  router.push(`/elevators/${elevator.id}/config`)
}

const handleRowCommand = (command, elevator) => {
  if (command === 'complete') {
    openCompletionTarget(elevator)
    return
  }
  if (command === 'bind') {
    openBindDialog(elevator)
    return
  }
  if (command === 'toggle') {
    toggleMonitor(elevator)
    return
  }
  if (command === 'delete') {
    handleDelete(elevator)
  }
}

const handleAdd = async () => {
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  submitting.value = true
  const result = await elevatorStore.createElevator(form)
  submitting.value = false

  if (result) {
    ElMessage.success('添加成功')
    showAddDialog.value = false
    Object.assign(form, {
      name: '',
      rtsp_url: '',
      location: '',
      building: '',
      floor: '',
      camera_ip: '',
      camera_port: 554,
      camera_vendor: '',
      camera_model: '',
      has_audio: true,
    })
  } else {
    ElMessage.error('添加失败')
  }
  await elevatorStore.fetchElevators()
}

const toggleMonitor = async (elevator) => {
  if (elevator.is_online) {
    const success = await elevatorStore.stopMonitor(elevator.id)
    if (!success) {
      ElMessage.error(localizeFreeText(elevatorStore.getMonitorError(elevator.id)?.message, '停止失败'))
      return
    }
    ElMessage.success('监控已停止')
  } else {
    const success = await elevatorStore.startMonitor(elevator.id)
    if (!success) {
      ElMessage.error(localizeFreeText(elevatorStore.getMonitorError(elevator.id)?.message, '启动失败'))
      return
    }
    if (success) {
      ElMessage.success('监控已启动')
    } else {
      ElMessage.error('启动失败')
    }
  }
  await elevatorStore.fetchElevators()
}

const handleDelete = async (elevator) => {
  try {
    await ElMessageBox.confirm(
      `确定要删除电梯 "${elevator.name}" 吗？`,
      '确认删除',
      { type: 'warning' }
    )
    const result = await elevatorStore.deleteElevator(elevator.id)
    if (result) {
      ElMessage.success('删除成功')
    }
  } catch {
    // 取消删除
  }
}

const openBindDialog = (elevator) => {
  bindForm.elevatorId = elevator.id
  bindForm.assigneeId = elevator.assignee_id || ''
  showBindDialog.value = true
}

const submitBinding = async () => {
  const result = await elevatorStore.updateElevator(bindForm.elevatorId, {
    assignee_id: bindForm.assigneeId,
  })
  if (result) {
    ElMessage.success('责任人绑定已保存')
    showBindDialog.value = false
  } else {
    ElMessage.error('责任人绑定失败')
  }
}

onMounted(() => {
  assigneeStore.fetchAssignees()
  elevatorStore.fetchElevators()
})
</script>

<style scoped>
.elevator-list {
  width: 100%;
  max-width: 100%;
  min-width: 0;
  overflow-x: hidden;
  padding: 0;
}

.elevator-command-board {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(244px, 0.34fr);
  gap: 8px;
  min-width: 0;
}

.elevator-command-board__summary,
.elevator-command-board__queue {
  position: relative;
  min-width: 0;
  overflow: hidden;
  border: 1px solid #dde7f5;
  border-radius: 7px;
  background: #ffffff;
  box-shadow: none;
}

.elevator-command-board__summary::before,
.elevator-command-board__queue::before {
  position: absolute;
  top: 0;
  left: 0;
  width: 2px;
  height: 100%;
  background: #326dff;
  content: "";
}

.elevator-command-board__summary {
  display: grid;
  grid-template-columns: minmax(220px, 0.48fr) minmax(0, 1fr);
  align-items: start;
  gap: 10px;
  padding: 12px 12px 12px 16px;
}

.overview-hero {
  display: grid;
  align-content: center;
  min-width: 0;
}

.overview-copy {
  display: grid;
  gap: 4px;
  min-width: 0;
}

.overview-copy span,
.queue-head span,
.readiness-check span {
  display: block;
  color: #2f6fd8;
  font-size: 12px;
  font-weight: 700;
}

.overview-copy strong {
  display: block;
  overflow: hidden;
  color: #10233f;
  font-size: 19px;
  line-height: 1.18;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.overview-copy p {
  display: -webkit-box;
  margin: 2px 0 0;
  overflow: hidden;
  color: #64748b;
  font-size: 12px;
  line-height: 1.5;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.progress-cell em {
  display: block;
  height: 5px;
  margin-top: 6px;
  overflow: hidden;
  border-radius: 999px;
  background: rgba(17, 42, 82, 0.08);
}

.progress-cell i {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: #2f7df6;
  box-shadow: none;
}

.readiness-check.is-green::after,
.progress-cell.is-complete i {
  background: #13a782;
}

.readiness-check.is-amber::after {
  background: #d9931b;
}

.elevator-command-board__queue {
  padding: 12px 12px 12px 14px;
}

.queue-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 7px;
}

.queue-head strong {
  color: #162b4c;
  font-size: 13px;
}

.queue-list {
  display: grid;
  gap: 5px;
}

.queue-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  width: 100%;
  min-height: 29px;
  padding: 5px 8px;
  border: 1px solid #dbe7f8;
  border-radius: 5px;
  color: #10233f;
  background: #f8fafc;
  cursor: pointer;
  transition: border-color 160ms ease, background 160ms ease;
}

.queue-item:hover {
  border-color: #9bbcf7;
  background: #eef5ff;
}

.queue-item span,
.queue-item strong {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.queue-item span {
  font-weight: 700;
}

.queue-item strong {
  flex: 0 0 auto;
  color: #ef9b25;
  font-size: 12px;
}

.queue-empty {
  display: grid;
  min-height: 54px;
  place-items: center;
  color: #6f7f9c;
  font-size: 12px;
  text-align: center;
}

.readiness-inline {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
  min-width: 0;
}

.readiness-check {
  position: relative;
  min-width: 0;
  padding: 7px 32px 7px 9px;
  border: 1px solid #dce8f7;
  border-radius: 5px;
  background: #f8fafc;
}

.readiness-check::after {
  position: absolute;
  top: 9px;
  right: 9px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #2f7df6;
  box-shadow: none;
  content: "";
}

.readiness-check__icon {
  display: none;
}

.readiness-check strong {
  display: block;
  margin-top: 3px;
  color: #10233f;
  font-size: 15px;
  font-variant-numeric: tabular-nums;
  line-height: 1;
}

.readiness-check small {
  display: block;
  margin-top: 3px;
  color: #70829f;
  font-size: 11px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}

.card-header small {
  display: block;
  margin-top: 4px;
  color: #73839e;
  font-size: 12px;
  font-weight: 400;
}

.header-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  min-width: 0;
}

.elevator-table-card {
  max-width: 100%;
  overflow: hidden;
  border-color: #dfe7f2;
  border-radius: 7px;
  box-shadow: none;
}

.elevator-table-card :deep(.el-card__header) {
  padding: 12px 14px;
}

.elevator-table-card :deep(.el-card__body) {
  padding: 14px;
}

.elevator-table-card :deep(.el-table) {
  max-width: 100%;
}

.elevator-table-card :deep(.el-table__inner-wrapper) {
  overflow-x: auto;
}

.elevator-table :deep(.el-table__row) {
  transition: background 160ms ease, box-shadow 160ms ease;
}

.elevator-table :deep(.el-table__row:hover) {
  background: #f6faff;
  box-shadow: inset 2px 0 0 #2f7df6;
}

.elevator-table :deep(td.el-table__cell) {
  padding: 7px 0;
}

.device-identity,
.location-cell,
.camera-cell {
  display: grid;
  min-width: 0;
}

.device-identity {
  grid-template-columns: 12px minmax(0, 1fr);
  align-items: center;
  gap: 10px;
}

.device-identity__mark {
  width: 10px;
  height: 34px;
  border-radius: 999px;
  background: #2f7df6;
  box-shadow: none;
}

.device-identity__mark.is-green {
  background: #13a782;
}

.device-identity__mark.is-amber {
  background: #d9931b;
}

.device-identity__mark.is-red {
  background: #df4b45;
}

.device-identity strong,
.location-cell strong,
.camera-cell strong {
  min-width: 0;
  overflow: hidden;
  color: #16233f;
  font-weight: 800;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.device-identity small,
.location-cell small {
  min-width: 0;
  margin-top: 4px;
  overflow: hidden;
  color: #7587a1;
  font-size: 12px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.camera-cell {
  gap: 6px;
}

.camera-cell .status-pill {
  width: fit-content;
  color: #d8efff;
}

.progress-cell {
  min-width: 0;
}

.progress-cell div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.progress-cell span {
  min-width: 0;
  overflow: hidden;
  color: #5d6f8d;
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.progress-cell strong {
  color: #132945;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}

.row-actions {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(48px, max-content));
  gap: 5px;
  align-items: center;
  justify-content: start;
  min-width: 0;
}

.row-actions .el-button {
  min-width: 48px;
  height: 26px;
  padding: 0 7px;
  font-size: 12px;
}

.row-actions .el-button + .el-button {
  margin-left: 0;
}

.row-actions--compact {
  grid-template-columns: repeat(2, max-content);
}

.row-more-button :deep(.el-icon) {
  margin-left: 3px;
}

.read-state-message {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 4px 12px;
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid #ead8a6;
  border-radius: 6px;
  color: #6a4a0d;
  background: #fffaf0;
}

.read-state-message strong {
  font-size: 13px;
  line-height: 1.35;
}

.read-state-message p {
  margin: 0;
  color: #856323;
  font-size: 12px;
  line-height: 1.45;
}

.read-state-message .el-button {
  grid-row: 1 / span 2;
  grid-column: 2;
}

.read-state-message.is-error {
  border-color: #ead8a6;
  color: #7c4a03;
  background: #fffaf0;
}

.read-state-message.is-error p {
  color: #8a5f16;
}

@media (max-width: 1180px) {
  .elevator-command-board {
    grid-template-columns: 1fr;
  }

  .elevator-command-board__summary {
    grid-template-columns: 1fr;
  }

  .readiness-inline {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 720px) {
  .overview-hero {
    grid-template-columns: minmax(0, 1fr);
  }

  .readiness-inline {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .readiness-check {
    min-height: 54px;
  }

  .overview-copy strong {
    font-size: 18px;
  }

  .card-header {
    align-items: flex-start;
    flex-direction: column;
  }

  .header-actions {
    width: 100%;
    justify-content: flex-start;
  }

  .read-state-message {
    grid-template-columns: 1fr;
  }

  .read-state-message .el-button {
    grid-row: auto;
    grid-column: auto;
    width: fit-content;
  }

  .elevator-table-card :deep(.el-card__body) {
    padding: 12px;
  }
}

@media (max-width: 520px) {
  .elevator-list :deep(.admin-stat-strip) {
    width: 100%;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .readiness-inline {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
