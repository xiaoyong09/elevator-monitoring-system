<template>
  <div class="lifecycle-page">
    <AdminPageHeader
      title="生命周期管理"
      eyebrow="设备全寿命"
      :breadcrumbs="[{ label: '运维处置' }, { label: '生命周期' }]"
    >
      <template #actions>
        <el-button type="primary" :loading="lifecycleStore.loading" @click="loadData">
          刷新
        </el-button>
      </template>
    </AdminPageHeader>

    <AdminStatStrip :items="lifecycleStatItems" />

    <section class="lifecycle-command-board">
      <div class="lifecycle-command-board__summary">
        <div class="command-hero">
          <div class="command-copy">
            <span>寿命台账</span>
            <strong>{{ lifecycleCommandSummary.title }}</strong>
            <p>{{ lifecycleCommandSummary.description }}</p>
          </div>
        </div>
        <div class="command-metrics">
          <div
            v-for="item in commandMetrics"
            :key="item.label"
            class="command-metric"
            :class="`is-${item.tone}`"
          >
            <span>{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
          </div>
        </div>
      </div>

      <div class="lifecycle-command-board__flow">
        <div class="board-title-row">
          <span>阶段分布</span>
          <strong>{{ lifecycleStore.items.length }} 台</strong>
        </div>
        <div class="flow-list">
          <div
            v-for="item in stageFlowItems"
            :key="item.stage"
            class="flow-item"
            :class="`is-${item.tone}`"
          >
            <div>
              <span>{{ item.label }}</span>
              <strong>{{ item.value }}</strong>
            </div>
            <em><i :style="{ width: `${item.percent}%` }"></i></em>
          </div>
        </div>
      </div>

      <div class="lifecycle-command-board__queue">
        <div class="board-title-row">
          <span>风险队列</span>
          <strong>{{ lifecycleStore.riskQueue.length }} 项</strong>
        </div>
        <div v-if="lifecycleStore.riskQueue.length" class="risk-list">
          <button
            v-for="item in lifecycleStore.riskQueue"
            :key="item.event.id"
            type="button"
            class="risk-item"
            :class="`is-${item.tone}`"
            @click="openDetailByElevator(item.elevator.id)"
          >
            <span>{{ item.elevator.name || item.elevator.id }}</span>
            <strong>{{ item.event.stage_label }}</strong>
            <small>{{ item.event.title }} · {{ formatLifecycleDate(item.event.due_at) }}</small>
          </button>
        </div>
        <div v-else class="risk-empty">暂无临期或逾期生命周期事项</div>
      </div>
    </section>

    <el-card class="lifecycle-table-card">
      <template #header>
        <div class="card-header">
          <div>
            <span>生命周期台账</span>
            <small>没有维护记录的电梯会按现有台账自动推导阶段</small>
          </div>
          <div class="header-actions">
            <el-select v-model="filters.stage" clearable placeholder="生命周期阶段" style="width: 156px" @change="loadData">
              <el-option
                v-for="option in LIFECYCLE_STAGE_OPTIONS"
                :key="option.value"
                :label="option.label"
                :value="option.value"
              />
            </el-select>
            <el-select v-model="filters.status" clearable placeholder="记录状态" style="width: 132px" @change="loadData">
              <el-option
                v-for="option in LIFECYCLE_STATUS_OPTIONS"
                :key="option.value"
                :label="option.label"
                :value="option.value"
              />
            </el-select>
            <el-select v-model="filters.due_state" clearable placeholder="到期状态" style="width: 140px" @change="loadData">
              <el-option
                v-for="option in LIFECYCLE_DUE_STATE_OPTIONS"
                :key="option.value"
                :label="option.label"
                :value="option.value"
              />
            </el-select>
            <el-input
              v-model="filters.keyword"
              clearable
              placeholder="搜索电梯/责任方/证书"
              style="width: 220px"
              @input="scheduleKeywordSearch"
              @keyup.enter="flushKeywordSearch"
              @clear="flushKeywordSearch"
            />
            <el-button @click="resetFilters">重置</el-button>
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
        <el-button size="small" @click="loadData">重新读取</el-button>
      </div>

      <el-table
        :data="lifecycleStore.items"
        v-loading="lifecycleStore.loading"
        stripe
        class="lifecycle-table"
        empty-text="暂无生命周期台账"
        max-height="640"
      >
        <el-table-column label="电梯" min-width="190">
          <template #default="{ row }">
            <div class="elevator-cell">
              <span class="elevator-cell__mark" :class="`is-${getLifecycleDueTone(row.due_state)}`"></span>
              <div>
                <strong>{{ getElevatorName(row.elevator) }}</strong>
                <small>{{ getElevatorLocation(row.elevator) }}</small>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="当前阶段" min-width="132">
          <template #default="{ row }">
            <StatusPill :tone="row.event_count > 0 ? 'blue' : 'amber'">
              {{ row.current_stage_label }}
            </StatusPill>
          </template>
        </el-table-column>
        <el-table-column label="最近记录" min-width="210">
          <template #default="{ row }">
            <div class="event-cell">
              <strong>{{ row.latest_event?.title || '暂无维护记录' }}</strong>
              <small>{{ row.latest_event ? `${row.latest_event.stage_label} · ${formatLifecycleDate(row.latest_event.occurred_at || row.latest_event.created_at)}` : '按台账状态推导' }}</small>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="下次到期" min-width="184">
          <template #default="{ row }">
            <div class="due-cell">
              <StatusPill :tone="getLifecycleDueTone(row.due_state)">
                {{ row.due_state_label }}
              </StatusPill>
              <small>{{ row.next_due_event ? `${row.next_due_event.title} · ${formatLifecycleDate(row.next_due_event.due_at)}` : '暂无计划日期' }}</small>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="责任/维保方" min-width="172">
          <template #default="{ row }">
            <div class="event-cell">
              <strong>{{ row.next_due_event?.responsible_party || row.latest_event?.responsible_party || '待明确' }}</strong>
              <small>{{ row.next_due_event?.vendor || row.latest_event?.vendor || '未填写维保单位' }}</small>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="记录数" width="96">
          <template #default="{ row }">
            <strong class="count-cell">{{ row.event_count }}</strong>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="136" fixed="right">
          <template #default="{ row }">
            <div class="row-actions row-actions--compact">
              <el-button size="small" type="primary" @click="openDetail(row)">详情</el-button>
              <el-dropdown
                trigger="click"
                @command="(command) => handleLifecycleRowCommand(command, row)"
              >
                <el-button size="small" class="row-more-button">
                  更多
                  <el-icon><MoreFilled /></el-icon>
                </el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="create">新增记录</el-dropdown-item>
                    <el-dropdown-item command="alarms">关联告警</el-dropdown-item>
                    <el-dropdown-item command="work-orders">关联工单</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="lifecycleStore.items.length" class="lifecycle-mobile-list">
        <article
          v-for="row in lifecycleStore.items"
          :key="row.elevator.id"
          class="lifecycle-mobile-card"
        >
          <div class="mobile-card-head">
            <span class="elevator-cell__mark" :class="`is-${getLifecycleDueTone(row.due_state)}`"></span>
            <div>
              <strong>{{ getElevatorName(row.elevator) }}</strong>
              <small>{{ getElevatorLocation(row.elevator) }}</small>
            </div>
            <StatusPill :tone="row.event_count > 0 ? 'blue' : 'amber'">
              {{ row.current_stage_label }}
            </StatusPill>
          </div>
          <dl class="mobile-card-facts">
            <div>
              <dt>最近记录</dt>
              <dd>{{ row.latest_event?.title || '暂无维护记录' }}</dd>
            </div>
            <div>
              <dt>下次到期</dt>
              <dd>{{ row.next_due_event ? formatLifecycleDate(row.next_due_event.due_at) : '暂无计划日期' }}</dd>
            </div>
            <div>
              <dt>风险状态</dt>
              <dd>{{ row.due_state_label }}</dd>
            </div>
            <div>
              <dt>责任/维保方</dt>
              <dd>{{ row.next_due_event?.responsible_party || row.latest_event?.responsible_party || '待明确' }}</dd>
            </div>
          </dl>
          <div class="mobile-card-foot">
            <span>{{ row.event_count }} 条记录</span>
            <div class="row-actions">
              <el-button size="small" type="primary" @click="openDetail(row)">详情</el-button>
              <el-button size="small" @click="openCreateFromRow(row)">新增</el-button>
            </div>
          </div>
        </article>
      </div>
      <el-empty v-else class="lifecycle-mobile-empty" description="暂无生命周期台账" />
    </el-card>

    <el-drawer v-model="detailVisible" title="生命周期详情" size="760px" @closed="resetEventForm">
      <div v-if="selectedElevator.id" class="detail-stack" v-loading="lifecycleStore.detailLoading">
        <section class="detail-card detail-overview">
          <div>
            <span>电梯档案</span>
            <strong>{{ getElevatorName(selectedElevator) }}</strong>
            <small>{{ getElevatorLocation(selectedElevator) }}</small>
          </div>
          <div class="detail-overview__tags">
            <StatusPill :tone="getLifecycleDueTone(detailLifecycle?.due_state)">
              {{ detailLifecycle?.due_state_label || '无到期' }}
            </StatusPill>
            <StatusPill tone="blue">
              {{ detailLifecycle?.current_stage_label || '建档接入' }}
            </StatusPill>
          </div>
        </section>

        <section class="detail-card">
          <div class="detail-card-title">记录维护</div>
          <el-form :model="eventForm" label-width="96px" class="event-form">
            <el-form-item label="阶段">
              <el-select v-model="eventForm.stage" style="width: 100%">
                <el-option
                  v-for="option in LIFECYCLE_STAGE_OPTIONS"
                  :key="option.value"
                  :label="option.label"
                  :value="option.value"
                />
              </el-select>
            </el-form-item>
            <el-form-item label="标题">
              <el-input v-model="eventForm.title" maxlength="60" placeholder="如：2026年半年度维保" />
            </el-form-item>
            <el-form-item label="状态">
              <el-select v-model="eventForm.status" style="width: 100%">
                <el-option
                  v-for="option in LIFECYCLE_STATUS_OPTIONS"
                  :key="option.value"
                  :label="option.label"
                  :value="option.value"
                />
              </el-select>
            </el-form-item>
            <div class="form-grid">
              <el-form-item label="发生日期">
                <el-date-picker
                  v-model="eventForm.occurred_at"
                  type="date"
                  value-format="YYYY-MM-DD"
                  placeholder="选择日期"
                  style="width: 100%"
                />
              </el-form-item>
              <el-form-item label="到期日期">
                <el-date-picker
                  v-model="eventForm.due_at"
                  type="date"
                  value-format="YYYY-MM-DD"
                  placeholder="选择日期"
                  style="width: 100%"
                />
              </el-form-item>
              <el-form-item label="完成日期">
                <el-date-picker
                  v-model="eventForm.completed_at"
                  type="date"
                  value-format="YYYY-MM-DD"
                  placeholder="选择日期"
                  :disabled="completionDateDisabled"
                  style="width: 100%"
                />
              </el-form-item>
            </div>
            <div class="form-grid">
              <el-form-item label="责任方">
                <el-input v-model="eventForm.responsible_party" placeholder="物业/维保/监管责任人" />
              </el-form-item>
              <el-form-item label="维保单位">
                <el-input v-model="eventForm.vendor" placeholder="维保或检测单位" />
              </el-form-item>
              <el-form-item label="证书编号">
                <el-input v-model="eventForm.certificate_no" placeholder="年检/合格证编号" />
              </el-form-item>
            </div>
            <el-form-item label="附件文本">
              <el-input
                v-model="eventForm.attachmentsText"
                type="textarea"
                :rows="2"
                placeholder="一行一个文件名或链接"
              />
            </el-form-item>
            <el-form-item label="备注">
              <el-input
                v-model="eventForm.notes"
                type="textarea"
                :rows="3"
                maxlength="240"
                show-word-limit
                placeholder="记录现场结论、整改要求或后续计划"
              />
            </el-form-item>
            <div class="detail-actions">
              <el-button type="primary" :loading="lifecycleStore.saving" @click="submitEventForm">
                {{ eventForm.id ? '保存记录' : '新增记录' }}
              </el-button>
              <el-button @click="resetEventForm">清空</el-button>
            </div>
          </el-form>
        </section>

        <section class="detail-card">
          <div class="detail-card-title">生命周期时间线</div>
          <el-timeline v-if="currentEvents.length">
            <el-timeline-item
              v-for="event in currentEvents"
              :key="event.id"
              :timestamp="formatLifecycleDate(event.occurred_at || event.created_at)"
            >
              <div class="timeline-row">
                <div>
                  <strong>{{ event.title }}</strong>
                  <small>{{ event.stage_label }} · {{ event.status_label }}</small>
                </div>
                <div class="timeline-actions">
                  <el-button link type="primary" @click="editEvent(event)">编辑</el-button>
                  <el-button link type="danger" @click="deleteEvent(event)">删除</el-button>
                </div>
              </div>
              <div class="timeline-meta">
                到期：{{ formatLifecycleDate(event.due_at) }} · 责任方：{{ event.responsible_party || '待明确' }} · 单位：{{ event.vendor || '未填写' }}
              </div>
              <div v-if="event.notes" class="timeline-note">{{ event.notes }}</div>
              <div v-if="event.attachments?.length" class="timeline-note">
                附件：{{ event.attachments.join('，') }}
              </div>
            </el-timeline-item>
          </el-timeline>
          <el-empty v-else description="暂无生命周期记录，可先新增维保、年检或投运记录" />
        </section>

        <section class="detail-card">
          <div class="detail-card-title">相关处置</div>
          <div class="related-grid">
            <button type="button" @click="goRelatedAlarms">
              <span>告警记录</span>
              <strong>{{ currentAlarms.length }}</strong>
            </button>
            <button type="button" @click="goRelatedWorkOrders">
              <span>工单记录</span>
              <strong>{{ currentWorkOrders.length }}</strong>
            </button>
            <button type="button" @click="goLifecycleAudit">
              <span>审计留痕</span>
              <strong>查看</strong>
            </button>
          </div>
        </section>
      </div>
      <el-empty v-else description="请选择一台电梯查看生命周期详情" />
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ElDatePicker,
  ElDrawer,
  ElMessage,
  ElMessageBox,
  ElTable,
  ElTableColumn,
  ElTimeline,
  ElTimelineItem,
} from 'element-plus'
import { MoreFilled } from '@element-plus/icons-vue'

import AdminPageHeader from '../components/AdminPageHeader.vue'
import AdminStatStrip from '../components/AdminStatStrip.vue'
import StatusPill from '../components/StatusPill.vue'
import { useElevatorLifecycleStore } from '../stores/elevatorLifecycle'
import {
  LIFECYCLE_DUE_STATE_OPTIONS,
  LIFECYCLE_STAGE_OPTIONS,
  LIFECYCLE_STATUS_OPTIONS,
  buildLifecycleEventForm,
  buildLifecycleEventPayload,
  formatLifecycleDate,
  getLifecycleDueTone,
  isLifecycleTerminalStatus,
  syncLifecycleCompletionDateForStatus,
  validateLifecycleEventPayload,
} from '../utils/elevatorLifecycle'
import {
  formatEntityName,
  formatFloorLabel,
  formatLocationLabel,
} from '../utils/chineseDisplay'
import { buildReadFallbackNotice } from '../utils/readFallbackNotice'

const route = useRoute()
const router = useRouter()
const lifecycleStore = useElevatorLifecycleStore()
const filters = reactive({
  stage: '',
  status: '',
  due_state: '',
  keyword: '',
})
const KEYWORD_FILTER_DEBOUNCE_MS = 320
const detailVisible = ref(false)
const selectedElevatorId = ref('')
const selectedRow = ref(null)
const eventForm = reactive(buildLifecycleEventForm())
let keywordFilterTimer = null
const readFallbackNotice = computed(() => buildReadFallbackNotice({
  error: lifecycleStore.error,
  itemCount: lifecycleStore.items.length,
  entityLabel: '生命周期台账',
}))

const summary = computed(() => lifecycleStore.summary || {})
const detailLifecycle = computed(() => lifecycleStore.currentDetail?.lifecycle || selectedRow.value || null)
const selectedElevator = computed(() => (
  lifecycleStore.currentDetail?.elevator || selectedRow.value?.elevator || {}
))
const currentEvents = computed(() => lifecycleStore.currentDetail?.events || [])
const currentAlarms = computed(() => lifecycleStore.currentDetail?.alarms || [])
const currentWorkOrders = computed(() => lifecycleStore.currentDetail?.work_orders || [])
const completionDateDisabled = computed(() => !isLifecycleTerminalStatus(eventForm.status))

const lifecycleStatItems = computed(() => {
  const total = summary.value.total_elevators || 0
  const overdue = summary.value.overdue_count || 0
  const upcoming = summary.value.upcoming_count || 0
  const eventCount = summary.value.event_count || 0

  return [
    {
      label: '纳管电梯',
      value: total,
      hint: total > 0 ? '进入生命周期台账' : '暂无设备',
      tone: total > 0 ? 'blue' : 'amber',
      percent: Math.min(100, total * 12),
    },
    {
      label: '生命周期记录',
      value: eventCount,
      hint: eventCount > 0 ? '可追溯事件总量' : '等待新增记录',
      tone: eventCount > 0 ? 'green' : 'blue',
      percent: Math.min(100, eventCount * 10),
    },
    {
      label: '已逾期',
      value: overdue,
      hint: overdue > 0 ? '需优先处理' : '暂无逾期事项',
      tone: overdue > 0 ? 'red' : 'green',
      percent: Math.min(100, overdue * 20),
    },
    {
      label: '30天内到期',
      value: upcoming,
      hint: upcoming > 0 ? '建议提前排期' : '近期无到期',
      tone: upcoming > 0 ? 'amber' : 'green',
      percent: Math.min(100, upcoming * 18),
    },
  ]
})

const lifecycleCommandSummary = computed(() => {
  if ((summary.value.overdue_count || 0) > 0) {
    return {
      title: '存在逾期生命周期事项',
      description: `当前有 ${summary.value.overdue_count} 项逾期记录，优先处理维保、年检和异常处置。`,
    }
  }
  if ((summary.value.upcoming_count || 0) > 0) {
    return {
      title: '近期到期事项已排队',
      description: `${summary.value.upcoming_count} 项生命周期记录将在30天内到期，可提前安排责任方。`,
    }
  }
  return {
    title: '生命周期风险平稳',
    description: '当前没有逾期或临期事项，可继续完善空白台账和关键证照记录。',
  }
})

const commandMetrics = computed(() => [
  {
    label: '维保/年检',
    value: (summary.value.maintenance_due_count || 0) + (summary.value.inspection_due_count || 0),
    hint: '临期与逾期合计',
    tone: ((summary.value.maintenance_due_count || 0) + (summary.value.inspection_due_count || 0)) > 0 ? 'amber' : 'green',
  },
  {
    label: '空白台账',
    value: summary.value.empty_record_count || 0,
    hint: '暂无维护记录',
    tone: (summary.value.empty_record_count || 0) > 0 ? 'amber' : 'green',
  },
  {
    label: '风险队列',
    value: lifecycleStore.riskQueue.length,
    hint: '当前筛选内待办',
    tone: lifecycleStore.riskQueue.length > 0 ? 'red' : 'green',
  },
])

const stageFlowItems = computed(() => {
  const total = Math.max(lifecycleStore.items.length, 1)
  return LIFECYCLE_STAGE_OPTIONS.map((option) => {
    const count = lifecycleStore.items.filter((item) => item.current_stage === option.value).length
    return {
      stage: option.value,
      label: option.label,
      value: count,
      percent: lifecycleStore.items.length ? Math.max(5, Math.round((count / total) * 100)) : 0,
      tone: count > 0 ? 'blue' : 'green',
    }
  }).filter((item) => item.value > 0 || ['onboarding', 'operation', 'maintenance', 'inspection'].includes(item.stage))
})

function getElevatorName(elevator = {}) {
  return formatEntityName(elevator.name || elevator.id, '电梯')
}

function getElevatorLocation(elevator = {}) {
  const location = formatLocationLabel(elevator.location, '')
  const building = formatLocationLabel(elevator.building, '')
  const floor = formatFloorLabel(elevator.floor)
  return [location, building, floor].filter((item) => item && item !== '-').join(' · ') || '-'
}

async function loadData() {
  await lifecycleStore.fetchOverview(filters)
  await syncRouteElevatorDetail()
}

function clearKeywordFilterTimer() {
  if (keywordFilterTimer) {
    clearTimeout(keywordFilterTimer)
    keywordFilterTimer = null
  }
}

function scheduleKeywordSearch() {
  clearKeywordFilterTimer()
  keywordFilterTimer = setTimeout(() => {
    keywordFilterTimer = null
    void loadData()
  }, KEYWORD_FILTER_DEBOUNCE_MS)
}

function flushKeywordSearch() {
  clearKeywordFilterTimer()
  void loadData()
}

function resetFilters() {
  clearKeywordFilterTimer()
  Object.assign(filters, {
    stage: '',
    status: '',
    due_state: '',
    keyword: '',
  })
  void loadData()
}

async function openDetail(row) {
  selectedRow.value = row
  selectedElevatorId.value = row?.elevator?.id || ''
  detailVisible.value = true
  resetEventForm(row?.elevator?.id)
  if (selectedElevatorId.value) {
    await lifecycleStore.fetchDetail(selectedElevatorId.value)
  }
}

async function openDetailByElevator(elevatorId) {
  const normalizedElevatorId = String(elevatorId || '').trim()
  if (!normalizedElevatorId) {
    return
  }
  const row = lifecycleStore.items.find((item) => item.elevator.id === normalizedElevatorId)
  if (row) {
    await openDetail(row)
    return
  }
  selectedRow.value = null
  selectedElevatorId.value = normalizedElevatorId
  detailVisible.value = true
  resetEventForm(normalizedElevatorId)
  await lifecycleStore.fetchDetail(normalizedElevatorId)
}

async function syncRouteElevatorDetail() {
  const routeElevatorId = String(route.query.elevator_id || '').trim()
  if (!routeElevatorId) {
    return
  }
  if (detailVisible.value && selectedElevatorId.value === routeElevatorId) {
    return
  }
  await openDetailByElevator(routeElevatorId)
}

async function openCreateFromRow(row) {
  await openDetail(row)
  resetEventForm(row?.elevator?.id)
}

function handleLifecycleRowCommand(command, row = {}) {
  const elevatorId = row?.elevator?.id || ''
  if (command === 'create') {
    openCreateFromRow(row)
    return
  }
  if (command === 'alarms') {
    router.push({
      path: '/alarms',
      query: elevatorId ? { elevator_id: elevatorId } : {},
    })
    return
  }
  if (command === 'work-orders') {
    router.push({
      path: '/work-orders',
      query: elevatorId ? { elevator_id: elevatorId } : {},
    })
    return
  }
  openDetail(row)
}

function resetEventForm(elevatorId = selectedElevatorId.value) {
  Object.assign(eventForm, buildLifecycleEventForm({}, elevatorId))
  syncLifecycleCompletionDateForStatus(eventForm)
}

function editEvent(event) {
  Object.assign(eventForm, buildLifecycleEventForm(event, selectedElevatorId.value))
  syncLifecycleCompletionDateForStatus(eventForm)
}

function buildSelectedElevatorQuery() {
  return selectedElevatorId.value ? { elevator_id: selectedElevatorId.value } : {}
}

function goRelatedAlarms() {
  router.push({
    path: '/alarms',
    query: buildSelectedElevatorQuery(),
  })
}

function goRelatedWorkOrders() {
  router.push({
    path: '/work-orders',
    query: buildSelectedElevatorQuery(),
  })
}

function goLifecycleAudit() {
  router.push({
    path: '/audit',
    query: {
      resource_type: 'elevator_lifecycle',
      query: selectedElevatorId.value || '',
    },
  })
}

async function refreshCurrentDetail() {
  if (selectedElevatorId.value) {
    await lifecycleStore.fetchDetail(selectedElevatorId.value)
  }
  await lifecycleStore.fetchOverview(filters)
}

async function submitEventForm() {
  const payload = buildLifecycleEventPayload(eventForm)
  const validationMessage = validateLifecycleEventPayload(payload)
  if (validationMessage) {
    ElMessage.warning(validationMessage)
    return
  }

  const result = eventForm.id
    ? await lifecycleStore.updateEvent(eventForm.id, payload)
    : await lifecycleStore.createEvent(payload)

  if (!result) {
    ElMessage.error(lifecycleStore.error || '生命周期记录保存失败')
    return
  }

  ElMessage.success(eventForm.id ? '生命周期记录已更新' : '生命周期记录已新增')
  resetEventForm(payload.elevator_id)
  await refreshCurrentDetail()
}

async function deleteEvent(event) {
  try {
    await ElMessageBox.confirm(
      `确定要删除生命周期记录“${event.title}”吗？`,
      '确认删除',
      { type: 'warning' },
    )
  } catch {
    return
  }

  const success = await lifecycleStore.deleteEvent(event.id)
  if (!success) {
    ElMessage.error(lifecycleStore.error || '删除失败')
    return
  }
  ElMessage.success('生命周期记录已删除')
  await refreshCurrentDetail()
}

onMounted(loadData)
onUnmounted(clearKeywordFilterTimer)
watch(
  () => route.query.elevator_id,
  () => {
    void syncRouteElevatorDetail()
  },
)
watch(
  () => eventForm.status,
  () => {
    syncLifecycleCompletionDateForStatus(eventForm)
  },
)
</script>

<style scoped>
.lifecycle-page {
  display: grid;
  gap: 10px;
  width: 100%;
  max-width: 100%;
  min-width: 0;
  overflow-x: hidden;
}

.lifecycle-command-board {
  display: grid;
  grid-template-columns: minmax(0, 1.16fr) minmax(240px, 0.82fr) minmax(260px, 0.82fr);
  gap: 8px;
  min-width: 0;
}

.lifecycle-command-board__summary,
.lifecycle-command-board__flow,
.lifecycle-command-board__queue,
.detail-card {
  position: relative;
  min-width: 0;
  overflow: hidden;
  border: 1px solid #d7e5f7;
  border-radius: 7px;
  background: #ffffff;
  box-shadow: none;
}

.lifecycle-command-board__summary::before,
.lifecycle-command-board__flow::before,
.lifecycle-command-board__queue::before {
  position: absolute;
  inset: 0 auto 0 0;
  width: 2px;
  background: #2f7df6;
  content: "";
}

.lifecycle-command-board__summary {
  display: grid;
  gap: 10px;
  padding: 10px 12px 10px 14px;
}

.lifecycle-command-board__flow,
.lifecycle-command-board__queue {
  padding: 10px 12px 10px 14px;
}

.command-hero {
  display: grid;
  align-content: center;
  min-width: 0;
}

.command-copy {
  display: grid;
  gap: 4px;
  min-width: 0;
}

.command-copy span,
.board-title-row span,
.command-metric span,
.flow-item span {
  display: block;
  color: #2f6fd8;
  font-size: 12px;
  font-weight: 700;
}

.command-copy strong {
  display: block;
  overflow: hidden;
  color: #10233f;
  font-size: 19px;
  line-height: 1.18;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.command-copy p {
  display: -webkit-box;
  margin: 2px 0 0;
  overflow: hidden;
  color: #64748b;
  font-size: 12px;
  line-height: 1.5;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.command-copy small {
  display: block;
  margin-top: 4px;
  overflow: hidden;
  color: #71839b;
  font-size: 12px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.command-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr)) !important;
  gap: 8px !important;
  min-width: 0;
}

.command-metric {
  position: relative;
  display: grid;
  gap: 5px;
  min-width: 0;
  height: 58px;
  padding: 7px 10px;
  overflow: hidden;
  border: 1px solid #dce8f7;
  border-radius: 5px;
  background: rgba(246, 250, 255, 0.9);
}

.command-metric::after {
  position: absolute;
  top: 11px;
  right: 11px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #2f7df6;
  box-shadow: none;
  content: "";
}

.command-metric.is-green::after,
.flow-item.is-green i {
  background: #13a782;
}

.command-metric.is-amber::after,
.flow-item.is-amber i {
  background: #d9931b;
}

.command-metric.is-red::after,
.flow-item.is-red i {
  background: #df4b45;
}

.command-metric strong {
  color: #10233f;
  font-size: 18px;
  font-variant-numeric: tabular-nums;
  line-height: 1;
}

.command-metric small {
  overflow: hidden;
  color: #71839b;
  font-size: 12px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.board-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 8px;
}

.board-title-row strong {
  color: #162b4c;
  font-size: 13px;
}

.flow-list,
.risk-list {
  display: grid;
  gap: 8px;
}

.flow-item {
  min-width: 0;
  padding: 7px 9px;
  border: 1px solid #dce8f7;
  border-radius: 5px;
  background: #f8fbff;
}

.flow-item div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.flow-item strong {
  color: #132945;
  font-size: 15px;
  font-variant-numeric: tabular-nums;
}

.flow-item em {
  display: block;
  height: 5px;
  margin-top: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: rgba(17, 42, 82, 0.08);
}

.flow-item i {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: #2f7df6;
}

.risk-item {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 3px 10px;
  width: 100%;
  min-height: 42px;
  padding: 6px 9px;
  border: 1px solid #dbe7f8;
  border-radius: 5px;
  color: #10233f;
  text-align: left;
  background: #f8fafc;
  cursor: pointer;
  transition: border-color 160ms ease, background 160ms ease;
}

.risk-item:hover {
  border-color: #9bbcf7;
  background: #eef5ff;
}

.risk-item.is-red {
  border-color: rgba(255, 93, 113, 0.34);
}

.risk-item span,
.risk-item strong,
.risk-item small {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.risk-item span {
  font-weight: 800;
}

.risk-item strong {
  color: #ef9b25;
  font-size: 12px;
}

.risk-item.is-red strong {
  color: #e34d59;
}

.risk-item small {
  grid-column: 1 / -1;
  color: #71839b;
  font-size: 12px;
}

.risk-empty {
  display: grid;
  min-height: 126px;
  place-items: center;
  color: #6f7f9c;
  font-size: 13px;
  text-align: center;
}

.card-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.card-header span {
  color: #10233f;
  font-size: 16px;
  font-weight: 800;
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
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}

.read-fallback-alert {
  margin-bottom: 12px;
}

.lifecycle-table-card {
  max-width: 100%;
  overflow: hidden;
  border-color: #dfe7f2;
  border-radius: 7px;
  box-shadow: none;
}

.lifecycle-table-card :deep(.el-card__header) {
  padding: 12px 14px;
}

.lifecycle-table-card :deep(.el-card__body) {
  padding: 14px;
}

.lifecycle-table-card :deep(.el-table) {
  max-width: 100%;
}

.lifecycle-table-card :deep(.el-table__inner-wrapper) {
  overflow-x: auto;
}

.lifecycle-table :deep(.el-table__row) {
  transition: background 160ms ease, box-shadow 160ms ease;
}

.lifecycle-table :deep(.el-table__row:hover) {
  background: #f6faff;
  box-shadow: inset 2px 0 0 #2f7df6;
}

.lifecycle-table :deep(td.el-table__cell) {
  padding: 7px 0;
}

.elevator-cell {
  display: grid;
  grid-template-columns: 12px minmax(0, 1fr);
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.elevator-cell__mark {
  width: 10px;
  height: 36px;
  border-radius: 999px;
  background: #2f7df6;
}

.elevator-cell__mark.is-red {
  background: #df4b45;
}

.elevator-cell__mark.is-amber {
  background: #d9931b;
}

.elevator-cell__mark.is-green {
  background: #13a782;
}

.elevator-cell strong,
.elevator-cell small,
.event-cell strong,
.event-cell small,
.due-cell small {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.elevator-cell strong,
.event-cell strong,
.count-cell {
  display: block;
  color: #16233f;
  font-weight: 800;
}

.elevator-cell small,
.event-cell small,
.due-cell small {
  display: block;
  margin-top: 4px;
  color: #7587a1;
  font-size: 12px;
}

.due-cell {
  display: grid;
  gap: 4px;
  justify-items: start;
  min-width: 0;
}

.row-actions,
.detail-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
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

.lifecycle-mobile-list,
.lifecycle-mobile-empty {
  display: none;
}

.lifecycle-mobile-card {
  display: grid;
  gap: 12px;
  padding: 12px;
  border: 1px solid #dce8f7;
  border-radius: 6px;
  background: #ffffff;
}

.mobile-card-head {
  display: grid;
  grid-template-columns: 12px minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.mobile-card-head strong,
.mobile-card-head small,
.mobile-card-facts dd {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.mobile-card-head strong {
  display: block;
  color: #10233f;
  font-size: 14px;
  font-weight: 800;
}

.mobile-card-head small {
  display: block;
  margin-top: 4px;
  color: #71839b;
  font-size: 12px;
}

.mobile-card-facts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  margin: 0;
}

.mobile-card-facts div {
  min-width: 0;
  padding: 8px;
  border-radius: 5px;
  background: #f6faff;
}

.mobile-card-facts dt {
  color: #2475ff;
  font-size: 12px;
  font-weight: 800;
}

.mobile-card-facts dd {
  margin: 4px 0 0;
  color: #10233f;
  font-size: 13px;
  font-weight: 700;
}

.mobile-card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.mobile-card-foot > span {
  color: #71839b;
  font-size: 12px;
  font-weight: 700;
}

.detail-stack {
  display: grid;
  gap: 12px;
}

.detail-card {
  padding: 14px;
}

.detail-overview {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.detail-overview span,
.detail-card-title {
  color: #2475ff;
  font-size: 12px;
  font-weight: 800;
}

.detail-overview strong {
  display: block;
  margin-top: 4px;
  color: #10233f;
  font-size: 18px;
}

.detail-overview small {
  display: block;
  margin-top: 4px;
  color: #71839b;
}

.detail-overview__tags {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
}

.detail-card-title {
  margin-bottom: 12px;
}

.event-form :deep(.el-form-item) {
  margin-bottom: 12px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.timeline-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.timeline-row strong {
  color: #10233f;
}

.timeline-row small,
.timeline-meta,
.timeline-note {
  display: block;
  margin-top: 4px;
  color: #6f7f9c;
  font-size: 13px;
  line-height: 1.55;
}

.timeline-actions {
  display: flex;
  flex: 0 0 auto;
  gap: 8px;
}

.related-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.related-grid button {
  display: grid;
  gap: 5px;
  min-height: 58px;
  padding: 10px;
  border: 1px solid #dce8f7;
  border-radius: 5px;
  color: #10233f;
  text-align: left;
  background: #f8fbff;
  cursor: pointer;
}

.related-grid span {
  color: #2475ff;
  font-size: 12px;
  font-weight: 800;
}

.related-grid strong {
  font-size: 18px;
}

@media (max-width: 1180px) {
  .lifecycle-command-board {
    grid-template-columns: 1fr;
  }

  .card-header {
    flex-direction: column;
  }

  .header-actions {
    justify-content: flex-start;
    width: 100%;
  }
}

@media (max-width: 760px) {
  .form-grid,
  .related-grid {
    grid-template-columns: 1fr;
  }

  .command-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
  }

  .detail-overview {
    flex-direction: column;
  }

  .detail-overview__tags {
    justify-content: flex-start;
  }

  .timeline-row {
    flex-direction: column;
  }

  .lifecycle-table {
    display: none;
  }

  .lifecycle-table-card :deep(.el-card__body) {
    padding: 12px;
  }

  .lifecycle-mobile-list {
    display: grid;
    gap: 10px;
  }

  .lifecycle-mobile-empty {
    display: block;
  }

  .mobile-card-facts {
    grid-template-columns: 1fr;
  }
}
</style>
