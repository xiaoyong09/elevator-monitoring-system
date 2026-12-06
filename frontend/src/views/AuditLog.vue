<template>
  <div class="audit-log">
    <AdminPageHeader
      :title="pageTitle"
      eyebrow="操作留痕"
      :breadcrumbs="[{ label: '系统管理' }, { label: '审计日志' }]"
    >
      <template #actions>
        <el-button type="primary" :loading="loading" @click="refreshLogs">
          {{ refreshLabel }}
        </el-button>
      </template>
    </AdminPageHeader>

    <AdminStatStrip :items="auditStatItems" />

    <section class="audit-command-board">
      <div class="audit-command-board__summary">
        <div class="command-copy">
          <span>操作留痕</span>
          <strong>{{ auditCommandSummary.title }}</strong>
          <p>{{ auditCommandSummary.description }}</p>
        </div>
        <div class="command-metrics">
          <div
            v-for="item in auditCommandMetrics"
            :key="item.label"
            class="command-metric"
            :class="`is-${item.tone}`"
          >
            <span>{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
            <small>{{ item.hint }}</small>
          </div>
        </div>
      </div>

      <div class="audit-command-board__flow">
        <div class="board-title-row">
          <span>业务流向</span>
          <strong>{{ events.length }} 条</strong>
        </div>
        <div class="audit-flow-list">
          <div
            v-for="item in auditFlowItems"
            :key="item.label"
            class="audit-flow-item"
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

      <div class="audit-command-board__recent">
        <div class="board-title-row">
          <span>最近留痕</span>
          <strong>{{ auditRecentHighlights.length }} 项</strong>
        </div>
        <div v-if="auditRecentHighlights.length" class="audit-recent-list">
          <button
            v-for="item in auditRecentHighlights"
            :key="item.key"
            type="button"
            class="audit-recent-item"
            :class="`is-${item.tone}`"
            @click="focusAuditResource(item.raw)"
          >
            <span>{{ item.actionLabel }}</span>
            <strong>{{ item.resourceLabel }}</strong>
            <small>{{ item.timeLabel }}</small>
          </button>
        </div>
        <div v-else class="audit-recent-empty">暂无审计记录</div>
      </div>
    </section>

    <el-card class="audit-table-card">
      <template #header>
        <div class="card-header">
          <div>
            <div class="card-title">日志检索</div>
          </div>
          <el-tag type="info">{{ events.length }} 条</el-tag>
        </div>
      </template>

      <div
        v-if="readFallbackNotice"
        class="read-state-message is-error audit-alert"
      >
        <div>
          <strong>{{ readFallbackNotice.title }}</strong>
          <p>{{ readFallbackNotice.message }}</p>
        </div>
        <el-button size="small" @click="refreshLogs">重新读取</el-button>
      </div>

      <div class="filter-bar">
        <el-select v-model="filters.action" class="filter-item" :placeholder="actionPlaceholder">
          <el-option
            v-for="option in AUDIT_ACTION_OPTIONS"
            :key="option.value || 'all-action'"
            :label="option.label"
            :value="option.value"
          />
        </el-select>
        <el-select
          v-model="filters.resource_type"
          class="filter-item"
          :placeholder="resourceTypePlaceholder"
        >
          <el-option
            v-for="option in AUDIT_RESOURCE_TYPE_OPTIONS"
            :key="option.value || 'all-resource'"
            :label="option.label"
            :value="option.value"
          />
        </el-select>
        <el-input
          v-model="filters.resource_id"
          class="filter-item"
          clearable
          :placeholder="auditResourceIdPlaceholder"
          @keyup.enter="refreshLogs"
        />
        <el-input
          v-model="filters.query"
          class="filter-item filter-query"
          clearable
          :placeholder="queryPlaceholder"
          @keyup.enter="refreshLogs"
        />
        <el-button @click="resetFilters">{{ resetLabel }}</el-button>
      </div>

      <div class="date-filter-bar">
        <div class="date-filter-label">{{ dateFilterLabel }}</div>
        <el-date-picker
          v-model="filterDateRange"
          type="daterange"
          unlink-panels
          clearable
          size="small"
          range-separator="至"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          value-format="YYYY-MM-DD"
          @change="refreshLogs"
        />
        <div class="date-preset-actions">
          <el-button
            v-for="option in AUDIT_DATE_PRESET_OPTIONS"
            :key="option.value"
            size="small"
            :type="activeDatePreset === option.value ? 'primary' : 'default'"
            @click="applyDatePreset(option.value)"
          >
            {{ option.label }}
          </el-button>
          <el-button
            v-if="filterDateRange.length === 2"
            size="small"
            @click="clearDateRange"
          >
            {{ clearDateRangeLabel }}
          </el-button>
        </div>
      </div>

      <div v-if="activeFilterTags.length" class="context-bar">
        <div class="context-title">{{ auditContextTitle }}</div>
        <div class="context-tags">
          <el-tag
            v-for="item in activeFilterTags"
            :key="item.key"
            size="small"
            class="context-tag"
          >
            {{ item.label }}
          </el-tag>
        </div>
        <el-button link type="primary" @click="resetFilters">
          {{ clearAuditContextLabel }}
        </el-button>
      </div>

      <div v-if="showWorkOrderTimelineGroups" class="grouped-section">
        <div class="grouped-section-header">
          <div class="grouped-section-title">{{ workOrderTimelineTitle }}</div>
          <div class="grouped-section-subtitle">{{ workOrderTimelineSubtitle }}</div>
        </div>

        <div class="work-order-groups">
          <div
            v-for="group in workOrderAuditGroups"
            :key="group.resourceId"
            class="work-order-group"
          >
            <div class="work-order-group-header">
              <div class="work-order-group-title-row">
                <div class="work-order-group-title">{{ group.resourceName || group.resourceId }}</div>
                <el-tag
                  v-if="group.latestStatus"
                  size="small"
                  :type="getWorkOrderStatusTag(group.latestStatus)"
                >
                  {{ getWorkOrderStatusText(group.latestStatus) }}
                </el-tag>
              </div>
              <div class="work-order-group-meta">
                <span v-if="group.elevatorName">
                  {{ workOrderElevatorPrefix }}{{ group.elevatorName }}
                </span>
                <span v-if="group.assigneeName">
                  {{ workOrderAssigneePrefix }}{{ group.assigneeName }}
                </span>
                <span>
                  {{ workOrderLatestPrefix }}{{ formatAuditTimestamp(group.latestTimestamp) }}
                </span>
              </div>
            </div>

            <el-timeline>
              <el-timeline-item
                v-for="item in group.timelineItems"
                :key="`${group.resourceId}-${item.timestamp}-${item.action}`"
                :timestamp="formatAuditTimestamp(item.timestamp)"
              >
                <div class="timeline-action-row">
                  <el-tag size="small" :type="item.tagType">
                    {{ item.actionLabel }}
                  </el-tag>
                </div>
                <div class="detail-cell timeline-detail">{{ item.detailSummary }}</div>
              </el-timeline-item>
            </el-timeline>
          </div>
        </div>
      </div>

      <div class="summary-line">
        {{ showWorkOrderTimelineGroups ? rawLogSummaryPrefix : summaryPrefix }}{{ events.length }}{{ summarySuffix }}
      </div>

      <div
        v-if="!loading && workOrderAuditEmptyNotice"
        class="read-state-message audit-alert"
      >
        <div>
          <strong>{{ workOrderAuditEmptyNotice.title }}</strong>
          <p>{{ workOrderAuditEmptyNotice.message }}</p>
        </div>
        <el-button size="small" @click="resetFilters">{{ resetLabel }}</el-button>
      </div>

      <el-table
        v-if="events.length"
        :data="events"
        v-loading="loading"
        stripe
        max-height="620"
        class="audit-table"
      >
        <el-table-column :label="timeColumnLabel" width="180">
          <template #default="{ row }">
            {{ formatAuditTimestamp(row.timestamp) }}
          </template>
        </el-table-column>
        <el-table-column :label="actionColumnLabel" width="150">
          <template #default="{ row }">
            <StatusPill :tone="getAuditActionTone(row.action)">
              {{ getAuditActionLabel(row.action) }}
            </StatusPill>
          </template>
        </el-table-column>
        <el-table-column :label="resourceColumnLabel" min-width="220">
          <template #default="{ row }">
            <div class="resource-cell">{{ getResourceLabel(row) }}</div>
          </template>
        </el-table-column>
        <el-table-column :label="actorColumnLabel" min-width="220">
          <template #default="{ row }">
            <div class="detail-cell">{{ buildAuditActorSummary(row) }}</div>
          </template>
        </el-table-column>
        <el-table-column :label="detailColumnLabel" min-width="320">
          <template #default="{ row }">
            <div class="detail-cell">{{ buildAuditDetailSummary(row) }}</div>
          </template>
        </el-table-column>
      </el-table>

      <el-empty v-else :description="emptyLabel" />
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ElDatePicker,
  ElTable,
  ElTableColumn,
  ElTimeline,
  ElTimelineItem,
} from 'element-plus'
import AdminPageHeader from '../components/AdminPageHeader.vue'
import AdminStatStrip from '../components/AdminStatStrip.vue'
import StatusPill from '../components/StatusPill.vue'
import { apiClient as api } from '../utils/api'
import {
  AUDIT_ACTION_OPTIONS,
  AUDIT_DATE_PRESET_OPTIONS,
  AUDIT_RESOURCE_TYPE_OPTIONS,
  buildAuditActorSummary,
  buildAuditDatePresetRange,
  buildAuditDetailSummary,
  buildAuditLogRouteQuery,
  buildWorkOrderAuditGroups,
  formatAuditResourceIdentifier,
  formatAuditResourceName,
  formatAuditTimestamp,
  getAuditActionLabel,
  getAuditActionTagType,
  normalizeAuditLogFilters,
  resolveAuditDatePreset,
} from '../utils/auditLog'
import { localizeFreeText } from '../utils/chineseDisplay'
import { buildReadFallbackNotice } from '../utils/readFallbackNotice'
import { buildWorkOrderAuditEmptyNotice } from '../utils/workOrderGuidance'
import { getWorkOrderStatusTag, getWorkOrderStatusText } from '../utils/workOrderStatus'

const route = useRoute()
const router = useRouter()

const pageTitle = '\u5ba1\u8ba1\u65e5\u5fd7'
const pageSubtitle = '\u67e5\u770b\u7cfb\u7edf\u914d\u7f6e\u3001\u7535\u68af\u76d1\u63a7\u548c\u62a5\u8b66\u5904\u7406\u7684\u5173\u952e\u64cd\u4f5c\u8bb0\u5f55\u3002'
const refreshLabel = '\u5237\u65b0'
const actionPlaceholder = '\u52a8\u4f5c'
const resourceTypePlaceholder = '\u8d44\u6e90\u7c7b\u578b'
const auditResourceIdPlaceholder = '\u6309\u8d44\u6e90\u7f16\u53f7\u7cbe\u786e\u5b9a\u4f4d'
const queryPlaceholder = '\u6309\u8d44\u6e90\u540d\u3001\u52a8\u4f5c\u6216\u5907\u6ce8\u641c\u7d22'
const resetLabel = '\u91cd\u7f6e\u7b5b\u9009'
const dateFilterLabel = '\u65f6\u95f4\u7b5b\u9009'
const clearDateRangeLabel = '\u6e05\u7a7a\u65f6\u95f4'
const auditContextTitle = '\u5f53\u524d\u4e0a\u4e0b\u6587'
const clearAuditContextLabel = '\u6e05\u7a7a\u4e0a\u4e0b\u6587'
const summaryPrefix = '\u5171\u52a0\u8f7d '
const summarySuffix = ' \u6761\u65e5\u5fd7'
const timeColumnLabel = '\u65f6\u95f4'
const actionColumnLabel = '\u52a8\u4f5c'
const resourceColumnLabel = '\u8d44\u6e90'
const actorColumnLabel = '\u64cd\u4f5c\u8005'
const detailColumnLabel = '\u8be6\u60c5'
const emptyLabel = '\u6682\u65e0\u5ba1\u8ba1\u65e5\u5fd7'
const actionTagPrefix = '\u52a8\u4f5c\uff1a'
const resourceTagPrefix = '\u8d44\u6e90\uff1a'
const resourceIdTagPrefix = '\u7f16\u53f7\uff1a'
const queryTagPrefix = '\u641c\u7d22\uff1a'
const workOrderTimelineTitle = '\u5de5\u5355\u4e1a\u52a1\u65f6\u95f4\u7ebf'
const workOrderTimelineSubtitle = '\u6309\u5de5\u5355\u5f52\u7ec4\u67e5\u770b\u5206\u6d3e\u3001\u901a\u77e5\u3001\u5904\u7406\u548c\u50ac\u529e\u8fc7\u7a0b\u3002'
const workOrderElevatorPrefix = '\u7535\u68af\uff1a'
const workOrderAssigneePrefix = '\u8d23\u4efb\u4eba\uff1a'
const workOrderLatestPrefix = '\u6700\u65b0\u66f4\u65b0\uff1a'
const rawLogSummaryPrefix = '\u539f\u59cb\u65e5\u5fd7 '

const loading = ref(false)
const error = ref('')
const events = ref([])
const syncingRoute = ref(false)
const readFallbackNotice = ref(null)
let activeLogsRequest = null
let activeLogsRequestKey = ''
let logsRequestId = 0
let disposed = false
const filters = reactive(normalizeAuditLogFilters(route.query))
const filterDateRange = computed({
  get: () => {
    if (!filters.start_date || !filters.end_date) {
      return []
    }
    return [filters.start_date, filters.end_date]
  },
  set: (value) => {
    const normalized = normalizeAuditLogFilters({
      ...filters,
      start_date: value?.[0],
      end_date: value?.[1],
    })
    filters.start_date = normalized.start_date
    filters.end_date = normalized.end_date
  },
})
const activeDatePreset = computed(() => resolveAuditDatePreset(filterDateRange.value))

const activeFilterTags = computed(() => {
  const items = []

  if (filters.action) {
    items.push({ key: 'action', label: `${actionTagPrefix}${getAuditActionLabel(filters.action)}` })
  }
  if (filters.resource_type) {
    items.push({
      key: 'resource_type',
      label: `${resourceTagPrefix}${getResourceTypeLabel(filters.resource_type)}`,
    })
  }
  if (filters.resource_id) {
    items.push({
      key: 'resource_id',
      label: `${resourceIdTagPrefix}${formatAuditResourceIdentifier(filters.resource_id, filters.resource_type)}`,
    })
  }
  if (filters.query) {
    items.push({ key: 'query', label: `${queryTagPrefix}${localizeFreeText(filters.query, '检索条件')}` })
  }
  if (filters.start_date && filters.end_date) {
    items.push({
      key: 'date_range',
      label: `\u65f6\u95f4\uff1a${filters.start_date} \u81f3 ${filters.end_date}`,
    })
  }

  return items
})

const auditStatItems = computed(() => {
  const total = events.value.length
  const actionCount = new Set(events.value.map((item) => item.action).filter(Boolean)).size
  const resourceCount = new Set(events.value.map((item) => item.resource_type).filter(Boolean)).size
  const filterCount = activeFilterTags.value.length

  return [
    {
      label: '已加载日志',
      value: total,
      hint: total > 0 ? '当前检索结果' : '暂无操作记录',
      tone: total > 0 ? 'blue' : 'green',
      percent: Math.min(100, total / 2),
    },
    {
      label: '动作类型',
      value: actionCount,
      hint: actionCount > 0 ? '覆盖操作类别' : '等待筛选结果',
      tone: actionCount > 0 ? 'green' : 'blue',
      percent: Math.min(100, actionCount * 18),
    },
    {
      label: '资源类型',
      value: resourceCount,
      hint: resourceCount > 0 ? '覆盖业务对象' : '暂无资源分布',
      tone: resourceCount > 0 ? 'green' : 'blue',
      percent: Math.min(100, resourceCount * 22),
    },
    {
      label: '筛选条件',
      value: filterCount,
      hint: filterCount > 0 ? '正在精确定位' : '显示全部日志',
      tone: filterCount > 0 ? 'amber' : 'blue',
      percent: Math.min(100, filterCount * 25),
    },
  ]
})

const auditCommandSummary = computed(() => {
  const total = events.value.length
  const filterCount = activeFilterTags.value.length
  const latest = events.value[0]

  if (!total) {
    return {
      title: filterCount > 0 ? '当前条件暂无记录' : '审计留痕待生成',
      description: filterCount > 0
        ? '可以放宽动作、资源或时间范围，继续定位相关操作。'
        : '系统发生配置、监控、告警和工单操作后，会在这里形成可追溯记录。',
    }
  }

  if (filterCount > 0) {
    return {
      title: '筛选结果已锁定',
      description: `当前条件命中 ${total} 条记录，最近操作为 ${getAuditActionLabel(latest?.action)}。`,
    }
  }

  return {
    title: '审计链路在线',
    description: `已加载 ${total} 条最近记录，覆盖配置、设备、告警和工单关键操作。`,
  }
})

const auditCommandMetrics = computed(() => {
  const total = events.value.length
  const actionCount = new Set(events.value.map((item) => item.action).filter(Boolean)).size
  const actorCount = new Set(events.value.map((item) => buildAuditActorSummary(item)).filter(Boolean)).size
  const importantCount = events.value.filter((item) => getAuditActionTone(item.action) !== 'blue').length

  return [
    {
      label: '当前记录',
      value: total,
      hint: total > 0 ? '可下钻追溯' : '等待操作写入',
      tone: total > 0 ? 'blue' : 'amber',
    },
    {
      label: '动作覆盖',
      value: actionCount,
      hint: actionCount > 0 ? '操作类型分布' : '暂无动作类型',
      tone: actionCount > 0 ? 'green' : 'blue',
    },
    {
      label: '重点动作',
      value: importantCount,
      hint: importantCount > 0 ? '含停止或催办记录' : '无重点提醒',
      tone: importantCount > 0 ? 'amber' : 'green',
    },
    {
      label: '操作者',
      value: actorCount,
      hint: actorCount > 0 ? '来源已归档' : '暂无来源',
      tone: actorCount > 0 ? 'green' : 'blue',
    },
  ]
})

const auditFlowItems = computed(() => {
  const total = Math.max(events.value.length, 1)
  const flowDefinitions = [
    { label: '系统配置', value: 'system_config' },
    { label: '设备监控', value: 'elevator' },
    { label: '告警处置', value: 'alarm' },
    { label: '工单闭环', value: 'work_order' },
  ]

  return flowDefinitions.map((item) => {
    const count = events.value.filter((event) => event.resource_type === item.value).length
    const percent = events.value.length > 0 ? Math.max(6, Math.round((count / total) * 100)) : 0
    return {
      label: item.label,
      value: count,
      percent,
      tone: count > 0 ? 'green' : 'blue',
    }
  })
})

const auditRecentHighlights = computed(() => (
  events.value.slice(0, 5).map((item, index) => ({
    key: `${item.timestamp || index}-${item.action || index}-${item.resource_id || index}`,
    actionLabel: getAuditActionLabel(item.action),
    resourceLabel: getResourceLabel(item),
    timeLabel: formatAuditTimestamp(item.timestamp),
    tone: getAuditActionTone(item.action),
    raw: item,
  }))
))

const workOrderAuditGroups = computed(() => buildWorkOrderAuditGroups(events.value))

const showWorkOrderTimelineGroups = computed(() => (
  filters.resource_type === 'work_order' && workOrderAuditGroups.value.length > 0
))

const workOrderAuditEmptyNotice = computed(() => buildWorkOrderAuditEmptyNotice({
  resourceType: filters.resource_type,
  resourceId: filters.resource_id,
  itemCount: events.value.length,
  error: error.value,
}))

function getResourceTypeLabel(resourceType = '') {
  const labels = {
    system_config: '\u7cfb\u7edf\u914d\u7f6e',
    elevator: '\u7535\u68af',
    alarm: '\u62a5\u8b66',
    work_order: '\u5de5\u5355',
    elevator_lifecycle: '\u751f\u547d\u5468\u671f',
  }
  return labels[resourceType] || localizeFreeText(resourceType, '资源') || '-'
}

function getAuditActionTone(action = '') {
  const tagType = getAuditActionTagType(action)
  if (tagType === 'success') {
    return 'green'
  }
  if (tagType === 'warning') {
    return 'amber'
  }
  if (tagType === 'danger') {
    return 'red'
  }
  return 'blue'
}

function focusAuditResource(item = {}) {
  if (!item.resource_type && !item.resource_id) {
    return
  }
  applyFilters({
    ...filters,
    resource_type: item.resource_type || '',
    resource_id: item.resource_id || '',
  })
  void refreshLogs()
}

function applyFilters(nextFilters = {}) {
  const normalized = normalizeAuditLogFilters(nextFilters)
  filters.action = normalized.action
  filters.resource_type = normalized.resource_type
  filters.resource_id = normalized.resource_id
  filters.query = normalized.query
  filters.start_date = normalized.start_date
  filters.end_date = normalized.end_date
}

function getCurrentRouteQuery() {
  return buildAuditLogRouteQuery(route.query || {})
}

function getNextRouteQuery() {
  return buildAuditLogRouteQuery(filters)
}

function getAuditLogRequestParams() {
  return {
    limit: 200,
    action: filters.action,
    resource_type: filters.resource_type,
    resource_id: filters.resource_id,
    query: filters.query.trim(),
    start_date: filters.start_date,
    end_date: filters.end_date,
  }
}

function isSameQuery(left = {}, right = {}) {
  return JSON.stringify(left) === JSON.stringify(right)
}

async function syncRouteToFilters() {
  const currentQuery = getCurrentRouteQuery()
  const nextQuery = getNextRouteQuery()
  if (isSameQuery(currentQuery, nextQuery)) {
    return false
  }

  syncingRoute.value = true
  try {
    await router.replace({ path: route.path, query: nextQuery })
  } finally {
    syncingRoute.value = false
  }
  return true
}

function getResourceLabel(row) {
  const resourceType = getResourceTypeLabel(row.resource_type)
  const resourceName = row.resource_name
    ? formatAuditResourceName(row.resource_name, row.resource_type)
    : formatAuditResourceIdentifier(row.resource_id, row.resource_type)
  return `${resourceType}，${resourceName}`
}

async function refreshLogs() {
  const routeChanged = await syncRouteToFilters()
  if (routeChanged) {
    return null
  }

  const params = getAuditLogRequestParams()
  const requestKey = JSON.stringify(params)
  if (activeLogsRequest && activeLogsRequestKey === requestKey) {
    return activeLogsRequest
  }

  const requestId = ++logsRequestId
  loading.value = true
  const request = (async () => {
    try {
      const { data } = await api.get('/audit/logs', { params })
      if (!disposed && requestId === logsRequestId) {
        events.value = Array.isArray(data?.items) ? data.items : []
        error.value = ''
      }
      return events.value
    } catch (err) {
      if (!disposed && requestId === logsRequestId) {
    error.value = localizeFreeText(err?.message || 'audit_log_read_failed', '审计日志读取失败')
      }
      return events.value
    } finally {
      if (activeLogsRequest === request) {
        activeLogsRequest = null
        activeLogsRequestKey = ''
      }
      if (!disposed && requestId === logsRequestId) {
        readFallbackNotice.value = buildReadFallbackNotice({
          error: error.value,
          itemCount: events.value.length,
          entityLabel: pageTitle,
        })
        loading.value = false
      }
    }
  })()

  activeLogsRequest = request
  activeLogsRequestKey = requestKey
  return request
}

function applyDatePreset(presetKey = '') {
  const nextRange = buildAuditDatePresetRange(presetKey)
  if (nextRange.length !== 2) {
    return
  }
  filterDateRange.value = nextRange
  void refreshLogs()
}

function clearDateRange() {
  filterDateRange.value = []
  void refreshLogs()
}

function resetFilters() {
  applyFilters({})
  void refreshLogs()
}

onMounted(() => {
  applyFilters(route.query)
  void refreshLogs()
})

watch(
  () => route.query,
  (nextQuery) => {
    const normalized = normalizeAuditLogFilters(nextQuery)
    const current = normalizeAuditLogFilters(filters)
    if (!isSameQuery(normalized, current)) {
      applyFilters(nextQuery)
    }
    void refreshLogs()
  },
  { deep: true },
)

onUnmounted(() => {
  disposed = true
  logsRequestId += 1
  activeLogsRequest = null
  activeLogsRequestKey = ''
})
</script>

<style scoped>
.audit-log {
  display: grid;
  gap: 12px;
}

.audit-command-board {
  display: grid;
  grid-template-columns: minmax(0, 1.06fr) minmax(244px, 0.8fr) minmax(244px, 0.8fr);
  align-items: start;
  gap: 8px;
  min-width: 0;
}

.audit-command-board__summary,
.audit-command-board__flow,
.audit-command-board__recent {
  position: relative;
  min-width: 0;
  overflow: hidden;
  border: 1px solid #dfe7f2;
  border-radius: 7px;
  background: #ffffff;
  box-shadow: none;
}

.audit-command-board__summary::before,
.audit-command-board__flow::before,
.audit-command-board__recent::before {
  position: absolute;
  top: 0;
  left: 0;
  width: 2px;
  height: 100%;
  background: #2f7df6;
  content: "";
}

.audit-command-board__summary {
  display: grid;
  grid-template-columns: minmax(210px, 0.64fr) minmax(0, 1.36fr);
  align-items: start;
  gap: 10px;
  padding: 12px 12px 12px 16px;
}

.audit-command-board__flow,
.audit-command-board__recent {
  padding: 12px 12px 12px 14px;
}

.command-copy {
  display: grid;
  gap: 4px;
  min-height: 0;
  min-width: 0;
  align-content: center;
}

.command-copy span,
.board-title-row span,
.command-metric span,
.audit-flow-item span {
  display: block;
  color: #2f6fd8;
  font-size: 12px;
  font-weight: 700;
}

.command-copy strong {
  display: block;
  color: #10233f;
  font-size: 19px;
  line-height: 1.18;
}

.command-copy p {
  display: -webkit-box;
  max-width: 420px;
  margin: 2px 0 0;
  overflow: hidden;
  color: #64748b;
  font-size: 12px;
  line-height: 1.5;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.command-metrics {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
  align-content: start;
  align-items: start;
  gap: 6px !important;
  min-width: 0;
}

.command-metric {
  position: relative;
  display: grid;
  grid-template-rows: auto auto;
  gap: 4px;
  min-width: 0;
  min-height: 50px !important;
  height: auto !important;
  overflow: hidden;
  padding: 7px 28px 7px 9px;
  border: 1px solid #e2eaf4;
  border-radius: 5px;
  background: #f8fafc;
}

.command-metric::after {
  position: absolute;
  top: 10px;
  right: 10px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #2f7df6;
  box-shadow: none;
  content: "";
}

.command-metric.is-green::after,
.audit-flow-item.is-green i {
  background: #13a782;
}

.command-metric.is-amber::after,
.audit-flow-item.is-amber i {
  background: #d9931b;
}

.command-metric.is-red::after,
.audit-flow-item.is-red i {
  background: #df4b45;
}

.command-metric strong {
  display: block;
  color: #10233f;
  font-size: 17px;
  font-variant-numeric: tabular-nums;
  line-height: 1.12;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.command-metric small {
  display: block;
  min-width: 0;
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
  margin-bottom: 10px;
}

.board-title-row strong {
  color: #162b4c;
  font-size: 13px;
}

.audit-flow-list,
.audit-recent-list {
  display: grid;
  gap: 8px;
}

.audit-flow-list {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.audit-flow-item {
  min-width: 0;
  padding: 7px 9px;
  border: 1px solid #e2eaf4;
  border-radius: 5px;
  background: #f8fafc;
}

.audit-flow-item div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-width: 0;
}

.audit-flow-item strong {
  color: #132945;
  font-size: 15px;
  font-variant-numeric: tabular-nums;
}

.audit-flow-item em {
  display: block;
  height: 5px;
  margin-top: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: rgba(17, 42, 82, 0.08);
}

.audit-flow-item i {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: #2f7df6;
  box-shadow: none;
}

.audit-recent-item {
  display: grid;
  grid-template-columns: minmax(88px, 0.64fr) minmax(0, 1fr);
  gap: 4px 10px;
  width: 100%;
  min-height: 40px;
  padding: 6px 9px;
  border: 1px solid #dfe7f2;
  border-radius: 5px;
  color: #10233f;
  text-align: left;
  background: #f8fafc;
  cursor: pointer;
  transition: border-color 160ms ease, background 160ms ease;
}

.audit-recent-item:hover {
  border-color: #9bbcf7;
  background: #eef5ff;
}

.audit-recent-item.is-amber {
  border-color: rgba(247, 185, 85, 0.42);
}

.audit-recent-item.is-green {
  border-color: rgba(20, 184, 166, 0.32);
}

.audit-recent-item span,
.audit-recent-item strong,
.audit-recent-item small {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.audit-recent-item span {
  color: #2f6fd8;
  font-size: 12px;
  font-weight: 700;
}

.audit-recent-item strong {
  color: #132945;
  font-size: 13px;
}

.audit-recent-item small {
  grid-column: 2;
  color: #74839a;
  font-size: 12px;
}

.audit-recent-empty {
  display: grid;
  min-height: 54px;
  place-items: center;
  color: #64748b;
  font-size: 13px;
  text-align: center;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
}

.card-title {
  color: #10233f;
  font-size: 16px;
  font-weight: 700;
}

.card-subtitle {
  margin-top: 4px;
  color: #73839e;
  font-size: 13px;
}

.audit-table-card :deep(.el-card__body) {
  padding: 14px;
}

.audit-table-card {
  border-color: #dfe7f2;
  border-radius: 7px;
  box-shadow: none;
}

.audit-table-card :deep(.el-card__header) {
  padding: 12px 14px;
}

.audit-table-card :deep(.el-empty) {
  padding: 34px 0;
}

.audit-table-card :deep(.el-empty__image) {
  width: 96px;
}

.audit-table-card :deep(.el-empty__description) {
  margin-top: 6px;
}

.audit-alert {
  margin-bottom: 12px;
}

.filter-bar {
  display: flex;
  gap: 8px;
  margin-bottom: 10px;
  flex-wrap: wrap;
  padding: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
}

.date-filter-bar {
  display: flex;
  gap: 10px;
  margin-bottom: 12px;
  flex-wrap: wrap;
  align-items: center;
  padding: 10px 12px;
  border: 1px solid #e2eaf4;
  border-radius: 6px;
  background: #f8fafc;
}

.date-filter-label {
  color: #10233f;
  font-size: 13px;
  font-weight: 600;
}

.date-preset-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.filter-item {
  width: 180px;
}

.filter-query {
  width: min(360px, 100%);
}

.context-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid #dfe7f2;
  border-radius: 6px;
  background: #f8fafc;
}

.context-title {
  color: #10233f;
  font-size: 13px;
  font-weight: 600;
}

.context-tags {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.context-tag {
  margin: 0;
}

.summary-line {
  margin-bottom: 12px;
  color: #4f627d;
  font-size: 13px;
}

.grouped-section {
  margin-bottom: 16px;
  padding: 14px;
  border: 1px solid #dfe7f2;
  border-radius: 6px;
  background: #f8fafc;
}

.grouped-section-header {
  margin-bottom: 12px;
}

.grouped-section-title {
  color: #10233f;
  font-size: 14px;
  font-weight: 600;
}

.grouped-section-subtitle {
  margin-top: 4px;
  color: #73839e;
  font-size: 13px;
}

.work-order-groups {
  display: grid;
  gap: 12px;
}

.work-order-group {
  border: 1px solid #e2eaf4;
  border-radius: 6px;
  padding: 16px;
  background: #fff;
  box-shadow: none;
}

.work-order-group-header {
  margin-bottom: 12px;
}

.work-order-group-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.work-order-group-title {
  color: #10233f;
  font-size: 14px;
  font-weight: 600;
}

.work-order-group-meta {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 6px;
  color: #647894;
  font-size: 13px;
}

.timeline-action-row {
  margin-bottom: 6px;
}

.timeline-detail {
  margin-top: 4px;
}

.resource-cell,
.detail-cell {
  color: #24364d;
  line-height: 1.6;
  word-break: break-word;
}

.audit-table :deep(.el-table__row) {
  transition: background 160ms ease, box-shadow 160ms ease;
}

.audit-table :deep(.el-table__row:hover) {
  box-shadow: inset 2px 0 0 #2f7df6;
}

@media (min-width: 961px) and (max-width: 1360px) {
  .audit-command-board__summary {
    grid-template-columns: minmax(0, 1fr);
  }

  .audit-command-board__summary .command-copy {
    min-height: 0;
    justify-content: flex-start;
  }

  .audit-command-board__summary .command-copy p {
    max-width: none;
  }

  .audit-command-board__summary .command-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 960px) {
  .audit-command-board {
    grid-template-columns: minmax(0, 1fr);
  }

  .card-header {
    align-items: flex-start;
    flex-direction: column;
  }

  .filter-item,
  .filter-query {
    width: 100%;
  }
}

@media (max-width: 720px) {
  .audit-command-board__summary,
  .command-metrics {
    grid-template-columns: minmax(0, 1fr);
  }

  .command-copy {
    min-height: 0;
  }
}

@media (max-width: 640px) {
  .audit-alert {
    grid-template-columns: minmax(0, 1fr);
  }

  .audit-alert :deep(.el-button) {
    grid-row: auto !important;
    grid-column: auto !important;
    justify-self: start;
  }

  .audit-flow-list {
    grid-template-columns: minmax(0, 1fr);
  }

  .audit-recent-item {
    grid-template-columns: minmax(0, 1fr);
  }

  .audit-recent-item small {
    grid-column: auto;
  }
}
</style>
