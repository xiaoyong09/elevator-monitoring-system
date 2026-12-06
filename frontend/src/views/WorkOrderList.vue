<template>
  <div class="work-order-list">
    <AdminPageHeader
      title="工单处置"
      eyebrow="工单闭环"
      :breadcrumbs="[{ label: '运维处置' }, { label: '工单管理' }]"
    >
      <template #actions>
        <el-button type="primary" @click="loadData">刷新</el-button>
      </template>
    </AdminPageHeader>

    <AdminStatStrip :items="workOrderStatItems" />

    <section class="work-order-command-board">
      <div class="work-order-command-board__summary">
        <div class="command-hero">
          <div class="command-copy">
            <span>工单处置</span>
            <strong>{{ workOrderCommandSummary.title }}</strong>
            <p>{{ workOrderCommandSummary.description }}</p>
          </div>
        </div>
        <div class="command-metrics">
          <div
            v-for="item in workOrderCommandMetrics"
            :key="item.label"
            class="command-metric"
            :class="`is-${item.tone}`"
          >
            <img v-if="item.icon" class="metric-inline-icon" :src="item.icon" alt="" loading="lazy" />
            <span>{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
          </div>
        </div>
      </div>

      <div class="work-order-command-board__pipeline">
        <div class="board-title-row">
          <span>闭环阶段</span>
          <strong>{{ displayedWorkOrders.length }} 条</strong>
        </div>
        <div class="pipeline-list">
          <div
            v-for="item in workOrderPipelineItems"
            :key="item.label"
            class="pipeline-item"
            :class="`is-${item.tone}`"
          >
            <div>
              <span>
                <img v-if="item.icon" class="pipeline-item__icon" :src="item.icon" alt="" loading="lazy" />
                {{ item.label }}
              </span>
              <strong>{{ item.value }}</strong>
            </div>
            <em><i :style="{ width: `${item.percent}%` }"></i></em>
          </div>
        </div>
      </div>

      <div class="work-order-command-board__queue">
        <div class="board-title-row">
          <span>优先队列</span>
          <strong>{{ workOrderRiskQueue.length }} 项</strong>
        </div>
        <div v-if="workOrderRiskQueue.length" class="risk-queue">
          <button
            v-for="item in workOrderRiskQueue"
            :key="item.id"
            type="button"
            class="risk-queue-item"
            :class="`is-${getWorkOrderRiskTone(item)}`"
            @click="showDetail(item)"
          >
            <span>{{ formatBusinessCode(item.id, '工单') }}</span>
            <strong>{{ getWorkOrderRiskLabel(item) }}</strong>
          </button>
        </div>
        <div v-else class="risk-queue-empty">暂无优先项</div>
      </div>
    </section>

    <el-card class="work-order-table-card">
      <template #header>
        <div class="card-header">
          <div>
            <span>工单处置列表</span>
          </div>
          <div class="header-actions">
            <el-select v-model="filterStatus" clearable placeholder="工单状态" style="width: 160px">
              <el-option
                v-for="option in WORK_ORDER_STATUS_FILTER_OPTIONS"
                :key="option.value || 'all-status'"
                :label="option.label"
                :value="option.value"
              />
            </el-select>
            <el-select
              v-model="filterAssigneeId"
              clearable
              filterable
              placeholder="责任人"
              style="width: 180px"
            >
              <el-option label="全部责任人" value="" />
              <el-option
                v-for="assignee in assigneeStore.assignees"
                :key="assignee.id"
                :label="formatAssigneeDispatchOption(assignee)"
                :value="assignee.id"
              />
            </el-select>
            <el-button type="primary" size="small" @click="loadData">刷新</el-button>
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

      <div
        v-if="!assigneeStore.loading && assigneeSetupNotice"
        class="read-state-message assignee-setup-alert"
        :class="`is-${assigneeSetupNotice.type}`"
      >
        <div>
          <strong>{{ assigneeSetupNotice.title }}</strong>
          <p>{{ assigneeSetupNotice.message }}</p>
        </div>
        <el-button size="small" @click="goAssigneeManagement">
          {{ assigneeSetupNotice.actionLabel }}
        </el-button>
      </div>

      <div
        v-if="wechatSetupNotice"
        class="read-state-message assignee-setup-alert"
        :class="`is-${wechatSetupNotice.level}`"
      >
        <div>
          <strong>{{ wechatSetupNotice.title }}</strong>
          <p>{{ wechatSetupNotice.description }}</p>
        </div>
        <div class="read-state-message__actions">
          <el-button size="small" type="primary" @click="goWeChatSettings">
            去公众号配置
          </el-button>
          <el-button size="small" @click="goAssigneeManagement">
            去责任人管理
          </el-button>
        </div>
      </div>

      <div class="quick-filter-bar">
        <div class="quick-filter-label">筛选</div>
        <el-radio-group v-model="quickFilter" size="small" class="quick-filter-group">
          <el-radio-button
            v-for="option in WORK_ORDER_QUICK_FILTER_OPTIONS"
            :key="option.value || 'all'"
            :value="option.value"
          >
            {{ option.label }}
            <span class="quick-filter-count">{{ getQuickFilterCount(option.value) }}</span>
          </el-radio-button>
        </el-radio-group>
      </div>

      <div class="date-filter-bar">
        <div class="date-filter-label">时间</div>
        <el-select v-model="filterDateField" size="small" class="date-filter-field" style="width: 150px">
          <el-option
            v-for="option in WORK_ORDER_DATE_FIELD_OPTIONS"
            :key="option.value"
            :label="option.label"
            :value="option.value"
          />
        </el-select>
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
        />
        <div class="date-preset-actions">
          <el-button
            v-for="option in WORK_ORDER_DATE_PRESET_OPTIONS"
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
            清空时间
          </el-button>
        </div>
      </div>

      <div v-if="activeFilters.length > 0" class="filter-summary-bar">
        <div class="filter-summary-content">
          <span class="filter-summary-label">已选</span>
          <div class="filter-summary-tags">
            <el-tag
              v-for="item in activeFilters"
              :key="item.key"
              size="small"
              effect="plain"
              class="filter-summary-tag"
            >
              {{ item.label }}：{{ item.value }}
            </el-tag>
          </div>
        </div>
        <div class="filter-summary-actions">
          <el-button link type="primary" @click="copyCurrentFilterLink">复制当前链接</el-button>
          <el-button v-if="activeFilters.length > 0" link @click="clearFilters">清空筛选</el-button>
        </div>
      </div>

      <el-table
        :data="displayedWorkOrders"
        v-loading="workOrderStore.loading"
        stripe
        class="work-order-table"
        empty-text="暂无工单记录"
        max-height="640"
      >
        <el-table-column label="工单" min-width="204">
          <template #default="{ row }">
            <div class="order-identity">
              <span class="order-identity__mark" :class="`is-${getWorkOrderStatusTone(row.status)}`"></span>
              <div>
                <strong>{{ formatBusinessCode(row.id, '工单') }}</strong>
                <small>{{ getWorkOrderTypeText(row.work_order_type) }}，{{ getDisplayElevatorName(row) }}</small>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="责任" min-width="150">
          <template #default="{ row }">
            <div class="dispatch-cell">
              <StatusPill :tone="row.assignee_id ? 'green' : 'amber'">
                {{ row.assignee_name || '待分派' }}
              </StatusPill>
              <StatusPill :tone="getMessageStatusTone(row.message_status)">
                {{ getMessageStatusText(row.message_status) || '推送待确认' }}
              </StatusPill>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="状态" min-width="148">
          <template #default="{ row }">
            <div class="status-cell">
              <StatusPill :tone="getWorkOrderStatusTone(row.status)">
                {{ getWorkOrderStatusText(row.status) }}
              </StatusPill>
              <small :class="{ 'is-overdue': row.is_overdue }">
                {{ row.is_overdue ? '已超时' : formatTimestamp(row.timeout_due_at) || '无截止时间' }}
              </small>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="催办" min-width="184">
          <template #default="{ row }">
            <div class="followup-cell">
              <div class="followup-summary">{{ getReminderSummary(row) }}</div>
              <div v-if="getPushIssueText(row)" class="followup-issue">
                {{ followupIssuePrefix }}{{ getPushIssueText(row) }}
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="notes" label="备注" min-width="164">
          <template #default="{ row }">
            <div class="note-cell">{{ localizeFreeText(row.notes, '暂无备注') }}</div>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="136" fixed="right">
          <template #default="{ row }">
            <div class="row-actions row-actions--compact">
              <el-button size="small" type="primary" @click="showDetail(row)">详情</el-button>
              <el-dropdown
                trigger="click"
                @command="(command) => handleWorkOrderRowCommand(command, row)"
              >
                <el-button size="small" class="row-more-button">
                  更多
                  <el-icon><MoreFilled /></el-icon>
                </el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item
                      v-if="row.status !== 'closed'"
                      command="remind"
                      :disabled="getWorkOrderNotificationBlocker(row).blocked"
                    >
                      {{ row.is_overdue ? '超时提醒' : '重新推送' }}
                    </el-dropdown-item>
                    <el-dropdown-item command="alarm">关联报警</el-dropdown-item>
                    <el-dropdown-item command="lifecycle">生命周期</el-dropdown-item>
                    <el-dropdown-item command="audit">审计记录</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-drawer v-model="detailVisible" title="工单处置" size="720px">
      <template v-if="currentWorkOrder">
        <div class="detail-stack">
          <el-alert
            v-if="currentWorkOrder.is_overdue"
            title="工单已超时。"
            type="warning"
            :closable="false"
          />
          <el-alert
            v-if="currentWorkOrderHasActivePushIssue"
            :title="pushIssueAlertTitle"
            :type="getPushIssueAlertType(currentWorkOrder)"
            :closable="false"
            class="push-issue-alert"
          >
            <p>{{ currentWorkOrderPushIssueText }}</p>
          </el-alert>

          <el-descriptions :column="2" border>
            <el-descriptions-item label="工单">{{ formatBusinessCode(currentWorkOrder.id, '工单') }}</el-descriptions-item>
            <el-descriptions-item label="告警">{{ formatBusinessCode(currentWorkOrder.alarm_id, '告警') }}</el-descriptions-item>
            <el-descriptions-item label="电梯">{{ getDisplayElevatorName(currentWorkOrder) }}</el-descriptions-item>
            <el-descriptions-item label="类型">{{ getWorkOrderTypeText(currentWorkOrder.work_order_type) }}</el-descriptions-item>
            <el-descriptions-item label="状态">
              <el-tag :type="getWorkOrderStatusTag(currentWorkOrder.status)">
                {{ getWorkOrderStatusText(currentWorkOrder.status) }}
              </el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="推送">
              <el-tag :type="getMessageStatusTag(currentWorkOrder.message_status)">
                {{ getMessageStatusText(currentWorkOrder.message_status) }}
              </el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="责任人">
              {{ currentWorkOrder.assignee_name || '-' }}
            </el-descriptions-item>
            <el-descriptions-item label="截止">
              {{ formatTimestamp(currentWorkOrder.timeout_due_at) || '-' }}
            </el-descriptions-item>
            <el-descriptions-item label="催办">
              {{ getReminderCount(currentWorkOrder) }}
            </el-descriptions-item>
            <el-descriptions-item label="最近">
              {{ formatTimestamp(currentWorkOrder.last_reminded_at) || '-' }}
            </el-descriptions-item>
            <el-descriptions-item label="结果">
              {{ getPushResultText(currentWorkOrder) }}
            </el-descriptions-item>
            <el-descriptions-item label="失败原因">
              {{ currentWorkOrderPushIssueText || '-' }}
            </el-descriptions-item>
            <el-descriptions-item :label="auditEntryLabel" :span="2">
              <el-button
                v-if="currentWorkOrder.id"
                size="small"
                type="primary"
                plain
                @click="goAuditForWorkOrder(currentWorkOrder); detailVisible = false"
              >
                {{ viewAuditLabel }}
              </el-button>
              <span v-else>-</span>
            </el-descriptions-item>
            <el-descriptions-item label="生命周期" :span="2">
              <el-button
                v-if="currentWorkOrder.elevator_id"
                size="small"
                type="primary"
                plain
                @click="goLifecycleForWorkOrder(currentWorkOrder); detailVisible = false"
              >
                  生命周期
              </el-button>
              <span v-else>-</span>
            </el-descriptions-item>
          </el-descriptions>

          <div class="detail-card">
            <div class="detail-card-title">分派</div>
            <el-alert
              v-if="!assigneeStore.loading && assigneeSetupNotice"
              :title="assigneeSetupNotice.title"
              :type="assigneeSetupNotice.type"
              :closable="false"
              class="assignee-setup-alert detail-inline-alert"
            >
              <p>{{ assigneeSetupNotice.message }}</p>
              <el-button link type="primary" @click="openQuickAssigneeDialog">
                {{ quickCreateAssigneeLabel }}
              </el-button>
              <el-button link @click="goAssigneeManagement">
                {{ quickCreateAssigneeManageLabel }}
              </el-button>
            </el-alert>
            <el-alert
              v-if="assignmentNotifyBlocker.blocked && detailForm.assigneeId"
              :title="assignmentNotifyBlocker.title"
              type="error"
              :closable="false"
              class="push-issue-alert"
            >
              <p>{{ assignmentNotifyBlocker.message }}</p>
              <el-button
                v-if="assignmentNotifyBlocker.actionTarget === 'settings-wechat'"
                link
                type="primary"
                @click="goWeChatSettings"
              >
                {{ assignmentNotifyBlocker.actionLabel }}
              </el-button>
              <el-button
                v-else
                link
                type="primary"
                @click="goAssigneeManagement"
              >
                {{ assignmentNotifyBlocker.actionLabel }}
              </el-button>
            </el-alert>
            <div class="followup-inline">
              <span class="followup-summary">{{ getReminderSummary(currentWorkOrder) }}</span>
              <span v-if="currentWorkOrderPushIssueText" class="followup-issue">
                {{ followupIssuePrefix }}{{ currentWorkOrderPushIssueText }}
              </span>
            </div>
            <div class="detail-grid">
              <el-select v-model="detailForm.assigneeId" placeholder="选择责任人" filterable>
                <el-option
                  v-for="assignee in assigneeStore.assignees"
                  :key="assignee.id"
                  :label="formatAssigneeDispatchOption(assignee)"
                  :value="assignee.id"
                />
              </el-select>
              <div class="detail-actions">
                <el-button @click="openQuickAssigneeDialog">
                  {{ quickCreateAssigneeLabel }}
                </el-button>
                <el-button
                  type="primary"
                  :disabled="assignmentNotifyUnavailable"
                  :loading="actionLoading === 'assign-notify'"
                  @click="submitAssignment(true)"
                >
                  分派并通知
                </el-button>
                <el-button
                  :disabled="assignmentUnavailable"
                  :loading="actionLoading === 'assign-only'"
                  @click="submitAssignment(false)"
                >
                  仅分派
                </el-button>
                <el-button
                  type="warning"
                  :loading="actionLoading === 'remind'"
                  :disabled="currentWorkOrder.status === 'closed' || currentWorkOrderNotificationBlocker.blocked"
                  @click="sendReminder()"
                >
                  {{ currentWorkOrder.is_overdue ? '超时提醒' : '重新推送' }}
                </el-button>
              </div>
            </div>
          </div>

          <div class="detail-card">
            <div class="detail-card-title">备注</div>
            <div class="detail-grid">
              <el-input
                v-model="detailForm.note"
                type="textarea"
                :rows="3"
                maxlength="200"
                show-word-limit
                placeholder="处置记录"
              />
              <div class="detail-actions">
                <el-button
                  :loading="actionLoading === 'note'"
                  :disabled="currentWorkOrder.status === 'closed'"
                  @click="submitNote"
                >
                  保存备注
                </el-button>
              </div>
            </div>
          </div>

          <div class="detail-card">
            <div class="detail-card-title">状态流转</div>
            <div class="detail-actions">
              <el-button
                v-for="action in nextStatusActions"
                :key="action.status"
                type="success"
                :loading="actionLoading === `status-${action.status}`"
                @click="advanceStatus(action.status)"
              >
                {{ action.label }}
              </el-button>
            </div>
          </div>

          <div class="detail-card">
            <div class="detail-card-title">处理时间线</div>
            <el-timeline>
              <el-timeline-item
                v-for="(item, index) in timelineItems"
                :key="`${item.at || index}-${index}`"
                :timestamp="formatTimestamp(item.at)"
              >
                <div class="timeline-title">{{ formatTimelineTitle(item) }}</div>
                <div v-if="item.note" class="timeline-note">{{ localizeFreeText(item.note, '现场备注') }}</div>
                <div v-if="item.operator_name" class="timeline-meta">操作人：{{ localizeFreeText(item.operator_name, '值守人员') }}</div>
                <div
                  v-if="item.message_status || item.message_error || item.message_id"
                  class="timeline-meta"
                >
                  推送：{{ formatTimelineMessage(item) }}
                </div>
              </el-timeline-item>
            </el-timeline>
          </div>
        </div>
      </template>
    </el-drawer>

    <el-dialog
      v-model="quickAssigneeVisible"
      :title="quickCreateAssigneeDialogTitle"
      width="520px"
      @closed="resetQuickAssigneeForm"
    >
      <el-form :model="quickAssigneeForm" label-width="110px">
        <el-form-item label="姓名">
          <el-input v-model="quickAssigneeForm.name" />
        </el-form-item>
        <el-form-item label="手机号">
          <el-input v-model="quickAssigneeForm.phone" />
        </el-form-item>
        <el-form-item label="接收标识">
          <el-input v-model="quickAssigneeForm.wechat_openid" />
        </el-form-item>
        <el-form-item label="状态">
          <el-switch v-model="quickAssigneeForm.is_active" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="quickAssigneeForm.notes" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="quickAssigneeVisible = false">取消</el-button>
        <el-button type="primary" :loading="quickAssigneeLoading" @click="submitQuickAssignee">
          保存
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { MoreFilled } from '@element-plus/icons-vue'
import {
  ElDatePicker,
  ElDrawer,
  ElMessage,
  ElRadioButton,
  ElRadioGroup,
  ElTable,
  ElTableColumn,
  ElTimeline,
  ElTimelineItem,
} from 'element-plus'

import AdminPageHeader from '../components/AdminPageHeader.vue'
import AdminStatStrip from '../components/AdminStatStrip.vue'
import StatusPill from '../components/StatusPill.vue'
import { useAssigneeStore } from '../stores/assignee'
import { useWorkOrderStore } from '../stores/workOrder'
import { apiClient as api } from '../utils/api'
import { buildWorkOrderAuditRouteQuery } from '../utils/auditLog'
import { createAssigneeFormModel, normalizeAssigneePayload } from '../utils/assigneeForm'
import { getCurrentOperatorName } from '../utils/operatorSession'
import { buildReadFallbackNotice } from '../utils/readFallbackNotice'
import { metricIcons } from '../utils/metricIcons'
import {
  buildWorkOrderActiveFilters,
  buildWorkOrderDatePresetRange,
  buildWorkOrderListRouteQuery,
  buildWorkOrderListShareUrl,
  buildWorkOrderQuickFilterRouteQuery,
  buildWorkOrderReminderSummary,
  getWorkOrderReminderActionFeedback,
  getWorkOrderPushIssueText,
  matchWorkOrderQuickFilter,
  normalizeWorkOrderAssigneeFilter,
  normalizeWorkOrderDateField,
  normalizeWorkOrderDateRange,
  normalizeWorkOrderElevatorFilter,
  normalizeWorkOrderQuickFilter,
  resolveWorkOrderDatePreset,
  normalizeWorkOrderStatusFilter,
  WORK_ORDER_DATE_FIELD_OPTIONS,
  WORK_ORDER_DATE_PRESET_OPTIONS,
  WORK_ORDER_QUICK_FILTER_OPTIONS,
  WORK_ORDER_STATUS_FILTER_OPTIONS,
} from '../utils/workOrderFollowup'
import { buildWorkOrderAssigneeSetupNotice } from '../utils/workOrderGuidance'
import {
  getMessageStatusTag,
  getMessageStatusText,
  getWorkOrderStatusTag,
  getWorkOrderStatusText,
} from '../utils/workOrderStatus'
import {
  deriveWeChatGuidance,
  deriveWeChatNotificationBlocker,
} from '../utils/wechatStatus'
import {
  formatBusinessCode,
  formatEntityName,
  formatMessageIdentifier,
  localizeFreeText,
  localizeStatusCode,
} from '../utils/chineseDisplay'

const route = useRoute()
const router = useRouter()
const workOrderStore = useWorkOrderStore()
const assigneeStore = useAssigneeStore()

const filterStatus = ref(normalizeWorkOrderStatusFilter(route.query.status))
const filterElevatorId = ref(normalizeWorkOrderElevatorFilter(route.query.elevator_id))
const filterAssigneeId = ref(normalizeWorkOrderAssigneeFilter(route.query.assignee_id))
const quickFilter = ref(normalizeWorkOrderQuickFilter(route.query.quick_filter))
const filterDateField = ref(normalizeWorkOrderDateField(route.query.date_field))
const filterDateRange = ref(normalizeWorkOrderDateRange([route.query.start_date, route.query.end_date]))
const detailVisible = ref(false)
const currentWorkOrder = ref(null)
const actionLoading = ref('')
const quickAssigneeVisible = ref(false)
const quickAssigneeLoading = ref(false)
const currentOperatorName = ref(getCurrentOperatorName())
const wechatStatus = ref(null)

const auditEntryLabel = '工单审计'
const viewAuditLabel = '查看审计'
const auditJumpFailedMessage = '当前工单缺少编号，无法跳转'
const lifecycleJumpFailedMessage = '当前工单缺少电梯编号，无法跳转生命周期'
const quickCreateAssigneeLabel = '新增责任人'
const quickCreateAssigneeDialogTitle = '快速新增责任人'
const quickCreateAssigneeManageLabel = '去责任人管理'
const followupIssuePrefix = '最近异常：'
const pushIssueAlertTitle = '当前工单推送状态需要关注'

const detailForm = reactive({
  assigneeId: '',
  note: '',
})
const quickAssigneeForm = reactive(createAssigneeFormModel())

const readFallbackNotice = computed(() => buildReadFallbackNotice({
  error: workOrderStore.error,
  itemCount: workOrderStore.workOrders.length,
  entityLabel: '工单',
}))

const assigneeSetupNotice = computed(() => buildWorkOrderAssigneeSetupNotice({
  assigneeCount: assigneeStore.assignees.length,
  workOrderCount: currentWorkOrder.value ? 1 : workOrderStore.workOrders.length,
}))

const wechatSetupNotice = computed(() => {
  const guidance = deriveWeChatGuidance(wechatStatus.value)
  if (!guidance.showReminder || workOrderStore.workOrders.length <= 0) {
    return null
  }
  return guidance
})

const selectedDetailAssignee = computed(() => (
  assigneeStore.assignees.find((item) => item.id === detailForm.assigneeId) || null
))

const assignmentNotifyBlocker = computed(() => deriveWeChatNotificationBlocker({
  status: wechatStatus.value,
  assignee: selectedDetailAssignee.value,
}))

const currentWorkOrderNotificationBlocker = computed(() => getWorkOrderNotificationBlocker(currentWorkOrder.value))

const assignmentUnavailable = computed(() => (
  assigneeStore.loading || assigneeStore.assignees.length === 0
))

const assignmentNotifyUnavailable = computed(() => (
  assignmentUnavailable.value || assignmentNotifyBlocker.value.blocked
))

const displayedWorkOrders = computed(() => (
  workOrderStore.workOrders.filter((item) => matchWorkOrderQuickFilter(item, quickFilter.value))
))

const activeDatePreset = computed(() => (
  resolveWorkOrderDatePreset(filterDateRange.value)
))

const activeFilters = computed(() => buildWorkOrderActiveFilters({
  quickFilter: quickFilter.value,
  status: filterStatus.value,
  elevatorId: filterElevatorId.value,
  assigneeId: filterAssigneeId.value,
  dateField: filterDateField.value,
  startDate: filterDateRange.value[0],
  endDate: filterDateRange.value[1],
  assignees: assigneeStore.assignees,
}))

const workOrderStatItems = computed(() => {
  const summary = workOrderStore.summary || {}
  const total = Number(summary.total || 0)
  const overdue = Number(summary.overdueCount || 0)
  const pushFailed = Number(summary.pushFailedCount || 0)
  const unassigned = Number(summary.unassignedCount || 0)
  const openPercent = total > 0 ? 100 : 0
  const overduePercent = total > 0 ? Math.round((overdue / total) * 100) : 0
  const pushFailedPercent = total > 0 ? Math.round((pushFailed / total) * 100) : 0
  const unassignedPercent = total > 0 ? Math.round((unassigned / total) * 100) : 0

  return [
    {
      label: '当前工单',
      value: total,
      hint: total > 0 ? '当前筛选结果' : '暂无工单',
      icon: metricIcons.pending,
      tone: total > 0 ? 'blue' : 'green',
      percent: openPercent,
    },
    {
      label: '超时催办',
      value: overdue,
      hint: overdue > 0 ? '需要优先跟进' : '无超时积压',
      icon: metricIcons.overdue,
      tone: overdue > 0 ? 'red' : 'green',
      percent: overduePercent,
    },
    {
      label: '推送异常',
      value: pushFailed,
      hint: pushFailed > 0 ? '检查公众号配置' : '推送链路稳定',
      icon: metricIcons.voice,
      tone: pushFailed > 0 ? 'amber' : 'green',
      percent: pushFailedPercent,
    },
    {
      label: '未分派',
      value: unassigned,
      hint: unassigned > 0 ? '需要补责任人' : '分派对象完整',
      icon: metricIcons.assignee,
      tone: unassigned > 0 ? 'amber' : 'green',
      percent: unassignedPercent,
    },
  ]
})

const workOrderCommandSummary = computed(() => {
  const total = displayedWorkOrders.value.length
  const overdue = displayedWorkOrders.value.filter((item) => item.is_overdue).length
  const pushIssues = displayedWorkOrders.value.filter((item) => getPushIssueText(item)).length
  const unassigned = displayedWorkOrders.value.filter((item) => !item.assignee_id).length

  if (total === 0) {
    return {
      title: '暂无处置工单',
      description: '当前筛选下没有待处理记录，可切换筛选范围或查看告警记录。',
    }
  }

  if (overdue > 0) {
    return {
      title: `${overdue} 条超时工单待催办`,
      description: '优先处理超时和推送异常项，确保责任人收到现场处置任务。',
    }
  }

  if (pushIssues > 0 || unassigned > 0) {
    return {
      title: '处置链路需要补齐',
      description: `当前有 ${pushIssues} 条推送异常、${unassigned} 条未分派，建议先处理优先队列。`,
    }
  }

  return {
    title: '工单链路运行平稳',
    description: '当前工单均已分派，可继续跟踪闭环。',
  }
})

const workOrderCommandMetrics = computed(() => {
  const total = displayedWorkOrders.value.length
  const open = displayedWorkOrders.value.filter((item) => !['resolved', 'closed'].includes(String(item.status || ''))).length
  const overdue = displayedWorkOrders.value.filter((item) => item.is_overdue).length
  const reminded = displayedWorkOrders.value.filter((item) => getReminderCount(item) > 0).length
  const closed = Math.max(0, total - open)
  const closureRate = total > 0 ? Math.round((closed / total) * 100) : 0

  return [
    {
      label: '待闭环',
      value: open,
      hint: total > 0 ? `闭环 ${closureRate}%` : '暂无',
      icon: metricIcons.pending,
      tone: open > 0 ? 'blue' : 'green',
    },
    {
      label: '超时项',
      value: overdue,
      hint: overdue > 0 ? '优先催办' : '无超时',
      icon: metricIcons.overdue,
      tone: overdue > 0 ? 'red' : 'green',
    },
    {
      label: '已催办',
      value: reminded,
      hint: reminded > 0 ? '继续追踪' : '未触发',
      icon: metricIcons.voice,
      tone: reminded > 0 ? 'amber' : 'blue',
    },
  ]
})

const workOrderPipelineItems = computed(() => {
  const items = displayedWorkOrders.value
  const total = items.length
  const countBy = (statuses) => items.filter((item) => statuses.includes(String(item.status || ''))).length
  const percentOf = (count) => (total > 0 ? Math.round((count / total) * 100) : 0)
  const stages = [
    { label: '待派发', statuses: ['pending'], icon: metricIcons.pending, tone: 'amber' },
    { label: '已通知', statuses: ['notified', 'acknowledged'], icon: metricIcons.voice, tone: 'blue' },
    { label: '处理中', statuses: ['handling'], icon: metricIcons.overdue, tone: 'green' },
    { label: '已闭环', statuses: ['resolved', 'closed'], icon: metricIcons.closedLoop, tone: 'green' },
  ]

  return stages.map((stage) => {
    const value = countBy(stage.statuses)
    return {
      ...stage,
      value,
      percent: percentOf(value),
    }
  })
})

const workOrderRiskQueue = computed(() => (
  [...displayedWorkOrders.value]
    .filter((item) => item.is_overdue || getPushIssueText(item) || !item.assignee_id)
    .sort((left, right) => getWorkOrderRiskScore(right) - getWorkOrderRiskScore(left))
    .slice(0, 4)
))

const currentFilterLink = computed(() => buildWorkOrderListShareUrl({
  origin: typeof window !== 'undefined' && window.location?.origin
    ? window.location.origin
    : 'http://localhost',
  path: route.path,
  routeQuery: route.query,
  quickFilter: quickFilter.value,
  status: filterStatus.value,
  elevatorId: filterElevatorId.value,
  assigneeId: filterAssigneeId.value,
  dateField: filterDateField.value,
  startDate: filterDateRange.value[0],
  endDate: filterDateRange.value[1],
}))

const currentWorkOrderPushIssueText = computed(() => getPushIssueText(currentWorkOrder.value))

const currentWorkOrderHasActivePushIssue = computed(() => {
  const workOrder = currentWorkOrder.value || {}
  if (!currentWorkOrderPushIssueText.value) {
    return false
  }
  return workOrder.message_status === 'failed' || !workOrder.assignee_id
})

const nextStatusActions = computed(() => {
  const status = currentWorkOrder.value?.status
  if (status === 'pending' || status === 'notified') {
    return [{ status: 'handling', label: '开始处理' }]
  }
  if (status === 'handling') {
    return [{ status: 'resolved', label: '标记已解决' }]
  }
  if (status === 'resolved') {
    return [{ status: 'closed', label: '关闭工单' }]
  }
  return []
})

const timelineItems = computed(() => {
  const items = Array.isArray(currentWorkOrder.value?.timeline) ? currentWorkOrder.value.timeline : []
  return [...items].reverse()
})

function resetQuickAssigneeForm() {
  Object.assign(quickAssigneeForm, createAssigneeFormModel())
}

function getQuickFilterCount(filterKey = '') {
  const summary = workOrderStore.summary || {
    total: 0,
    overdueCount: 0,
    pushFailedCount: 0,
    remindedCount: 0,
    unassignedCount: 0,
  }
  if (!filterKey) {
    return summary.total
  }
  if (filterKey === 'overdue') {
    return summary.overdueCount
  }
  if (filterKey === 'push_failed') {
    return summary.pushFailedCount
  }
  if (filterKey === 'reminded') {
    return summary.remindedCount
  }
  if (filterKey === 'unassigned') {
    return summary.unassignedCount
  }
  return 0
}

async function copyCurrentFilterLink() {
  try {
    await navigator.clipboard.writeText(currentFilterLink.value)
    ElMessage.success('当前筛选链接已复制')
  } catch (_error) {
    ElMessage.error('复制失败，请检查浏览器权限')
  }
}

function clearFilters() {
  router.replace({
    path: route.path,
    query: buildWorkOrderListRouteQuery(route.query, {
      quickFilter: '',
      status: '',
      elevatorId: '',
      assigneeId: '',
      dateField: '',
      startDate: '',
      endDate: '',
    }),
  })
}

function applyDatePreset(presetKey) {
  filterDateRange.value = buildWorkOrderDatePresetRange(presetKey)
}

function clearDateRange() {
  filterDateRange.value = []
}

function getWorkOrderTypeText(type) {
  const map = {
    trap: '困人工单',
    door_block: '挡门工单',
    door_cycle: '门异常工单',
  }
  return map[type] || localizeStatusCode(type, '工单') || '-'
}

function getDisplayElevatorName(workOrder = {}) {
  return formatEntityName(workOrder?.elevator_name || workOrder?.elevator_id, '电梯')
}

function formatTimestamp(value) {
  if (!value) {
    return ''
  }

  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) {
    return value
  }
  return parsed.toLocaleString('zh-CN', { hour12: false })
}

function getReminderCount(workOrder = {}) {
  const count = Number(workOrder.reminder_count || 0)
  return Number.isFinite(count) && count > 0 ? Math.floor(count) : 0
}

function getReminderSummary(workOrder = {}) {
  return buildWorkOrderReminderSummary(workOrder, formatTimestamp)
}

function getPushIssueText(workOrder = {}) {
  return getWorkOrderPushIssueText(workOrder)
}

function getAssigneeById(assigneeId = '') {
  return assigneeStore.assignees.find((item) => item.id === assigneeId) || null
}

function getAssigneeFromWorkOrder(workOrder = {}) {
  const matched = getAssigneeById(workOrder?.assignee_id || '')
  if (matched) {
    return matched
  }
  if (!workOrder?.assignee_id) {
    return null
  }
  return {
    id: workOrder.assignee_id,
    name: workOrder.assignee_name || '',
    wechat_openid: workOrder.wechat_openid || '',
  }
}

function getWorkOrderNotificationBlocker(workOrder = {}) {
  return deriveWeChatNotificationBlocker({
    status: wechatStatus.value,
    assignee: getAssigneeFromWorkOrder(workOrder),
  })
}

function formatAssigneeDispatchOption(assignee = {}) {
  const name = assignee.name || '未命名责任人'
  return assignee.wechat_openid ? `${name}（可接收）` : `${name}（缺接收标识）`
}

function getPushResultText(workOrder = {}) {
  const statusText = getMessageStatusText(workOrder?.message_status)
  const messageId = String(workOrder?.message_id || '').trim()
  if (messageId) {
    return `${statusText}，${formatMessageIdentifier(messageId)}`
  }
  return statusText || '-'
}

function getPushIssueAlertType(workOrder = {}) {
  return workOrder?.message_status === 'failed' ? 'error' : 'warning'
}

function getWorkOrderStatusTone(status) {
  const map = {
    pending: 'amber',
    notified: 'blue',
    acknowledged: 'blue',
    handling: 'green',
    resolved: 'green',
    closed: 'blue',
  }
  return map[status] || 'blue'
}

function getMessageStatusTone(status) {
  const map = {
    pending: 'amber',
    success: 'green',
    failed: 'red',
  }
  return map[status] || 'blue'
}

function getWorkOrderRiskScore(workOrder = {}) {
  let score = 0
  if (workOrder.is_overdue) {
    score += 100
  }
  if (workOrder.message_status === 'failed') {
    score += 60
  }
  if (!workOrder.assignee_id) {
    score += 40
  }
  score += Math.min(20, getReminderCount(workOrder) * 4)
  return score
}

function getWorkOrderRiskTone(workOrder = {}) {
  if (workOrder.is_overdue || workOrder.message_status === 'failed') {
    return 'red'
  }
  if (!workOrder.assignee_id || getReminderCount(workOrder) > 0) {
    return 'amber'
  }
  return 'blue'
}

function getWorkOrderRiskLabel(workOrder = {}) {
  if (workOrder.is_overdue) {
    return '已超时'
  }
  if (workOrder.message_status === 'failed') {
    return '推送异常'
  }
  if (!workOrder.assignee_id) {
    return '待分派'
  }
  if (getReminderCount(workOrder) > 0) {
    return '已催办'
  }
  return getWorkOrderStatusText(workOrder.status)
}

function formatTimelineTitle(item) {
  if (item.type === 'created') {
    return '自动建单'
  }
  if (item.type === 'assignment') {
    return `责任人变更为 ${localizeFreeText(item.to_assignee_name, '责任人')}`
  }
  if (item.type === 'dispatch') {
    return item.success ? '派单通知已发送' : '派单通知失败'
  }
  if (item.type === 'reminder') {
    return item.success ? '催办提醒已发送' : '催办提醒发送失败'
  }
  if (item.type === 'status') {
    return `状态流转：${getWorkOrderStatusText(item.from_status)} 至 ${getWorkOrderStatusText(item.to_status)}`
  }
  if (item.type === 'note') {
    return '新增处理备注'
  }
  return localizeStatusCode(item.type, '工单更新')
}

function formatTimelineMessage(item) {
  const statusText = getMessageStatusText(item.message_status)
  const issueText = getPushIssueText(item)
  return `${statusText || '-'}，${issueText || formatMessageIdentifier(item.message_id) || '-'}`
}

async function loadData() {
  const params = {}
  if (filterStatus.value) {
    params.status = filterStatus.value
  }
  if (filterAssigneeId.value) {
    params.assignee_id = filterAssigneeId.value
  }
  if (filterElevatorId.value) {
    params.elevator_id = filterElevatorId.value
  }
  if (route.query.alarm_id) {
    params.alarm_id = route.query.alarm_id
  }
  const normalizedDateRange = normalizeWorkOrderDateRange(filterDateRange.value)
  if (normalizedDateRange.length === 2) {
    params.date_field = normalizeWorkOrderDateField(filterDateField.value)
    params.start_date = normalizedDateRange[0]
    params.end_date = normalizedDateRange[1]
  }
  await workOrderStore.fetchWorkOrders(params)
}

async function loadWeChatStatus() {
  try {
    const { data } = await api.get('/wechat/status')
    wechatStatus.value = data
  } catch (_error) {
    wechatStatus.value = null
  }
}

async function showDetail(row) {
  detailVisible.value = true
  currentWorkOrder.value = row
  detailForm.assigneeId = row.assignee_id || ''
  detailForm.note = row.notes || ''
  const latest = await workOrderStore.getWorkOrder(row.id)
  if (latest) {
    currentWorkOrder.value = latest
    detailForm.assigneeId = latest.assignee_id || ''
    detailForm.note = latest.notes || ''
  }
}

function handleWorkOrderRowCommand(command, row = {}) {
  if (command === 'remind') {
    sendReminder(row)
    return
  }
  if (command === 'alarm') {
    goAlarm(row)
    return
  }
  if (command === 'lifecycle') {
    goLifecycleForWorkOrder(row)
    return
  }
  if (command === 'audit') {
    goAuditForWorkOrder(row)
    return
  }
  showDetail(row)
}

function goAlarm(row) {
  router.push({ path: '/alarms', query: { alarm_id: row.alarm_id } })
}

function goLifecycleForWorkOrder(row) {
  if (!row?.elevator_id) {
    ElMessage.warning(lifecycleJumpFailedMessage)
    return
  }
  router.push({ path: '/lifecycle', query: { elevator_id: row.elevator_id } })
}

function goAssigneeManagement() {
  detailVisible.value = false
  quickAssigneeVisible.value = false
  router.push({ path: '/assignees' })
}

function goWeChatSettings() {
  detailVisible.value = false
  quickAssigneeVisible.value = false
  router.push({ path: '/settings', query: { tab: 'wechat' } })
}

function openQuickAssigneeDialog() {
  resetQuickAssigneeForm()
  quickAssigneeVisible.value = true
}

async function submitQuickAssignee() {
  const payload = normalizeAssigneePayload(quickAssigneeForm)
  if (!payload.name) {
    ElMessage.warning('请先填写责任人姓名')
    return
  }

  quickAssigneeLoading.value = true
  try {
    const created = await assigneeStore.createAssignee(payload)
    if (!created?.id) {
      ElMessage.error('责任人创建失败')
      return
    }
    detailForm.assigneeId = created.id
    quickAssigneeVisible.value = false
    resetQuickAssigneeForm()
    ElMessage.success('责任人已创建，可以直接继续分派')
  } catch (_error) {
    ElMessage.error('责任人创建失败')
  } finally {
    quickAssigneeLoading.value = false
  }
}

function goAuditForWorkOrder(workOrder = currentWorkOrder.value) {
  if (!workOrder?.id) {
    ElMessage.warning(auditJumpFailedMessage)
    return
  }

  router.push({ path: '/audit', query: buildWorkOrderAuditRouteQuery(workOrder) })
}

async function withDetailAction(actionKey, runner) {
  if (!currentWorkOrder.value?.id || actionLoading.value) {
    return null
  }

  actionLoading.value = actionKey
  try {
    const result = await runner()
    if (result) {
      currentWorkOrder.value = result
      detailForm.assigneeId = result.assignee_id || ''
      detailForm.note = result.notes || ''
    }
    return result
  } finally {
    actionLoading.value = ''
  }
}

async function submitAssignment(notify) {
  if (!detailForm.assigneeId) {
    ElMessage.warning('请先选择责任人')
    return
  }

  if (notify && assignmentNotifyBlocker.value.blocked) {
    ElMessage.error(assignmentNotifyBlocker.value.message)
    return
  }

  const result = await withDetailAction(notify ? 'assign-notify' : 'assign-only', () => (
    workOrderStore.assignWorkOrder(currentWorkOrder.value.id, {
      assignee_id: detailForm.assigneeId,
      notify,
      note: detailForm.note.trim(),
      operator_name: currentOperatorName.value,
    })
  ))

  if (result) {
    if (notify && result.message_status !== 'success') {
      ElMessage.error(getPushIssueText(result) || '工单已分派，但通知发送失败')
    } else {
      ElMessage.success(notify ? '工单已分派并通知' : '责任人已更新')
    }
  } else {
    ElMessage.error('工单分派失败')
  }
}

async function submitNote() {
  if (!detailForm.note.trim()) {
    ElMessage.warning('请先填写处理备注')
    return
  }

  const result = await withDetailAction('note', () => (
    workOrderStore.addWorkOrderNote(currentWorkOrder.value.id, {
      note: detailForm.note.trim(),
      operator_name: currentOperatorName.value,
    })
  ))

  if (result) {
    ElMessage.success('处理备注已保存')
  } else {
    ElMessage.error('处理备注保存失败')
  }
}

async function advanceStatus(status) {
  const result = await withDetailAction(`status-${status}`, () => (
    workOrderStore.updateWorkOrderStatus(currentWorkOrder.value.id, {
      status,
      note: detailForm.note.trim(),
      operator_name: currentOperatorName.value,
    })
  ))

  if (result) {
    ElMessage.success(`工单已更新为${getWorkOrderStatusText(status)}`)
  } else {
    ElMessage.error('工单状态更新失败')
  }
}

async function sendReminder(row = currentWorkOrder.value) {
  const target = row || currentWorkOrder.value
  if (!target?.id) {
    return
  }

  const blocker = getWorkOrderNotificationBlocker(target)
  if (blocker.blocked) {
    ElMessage.error(blocker.message)
    return
  }

  const runner = () => workOrderStore.remindWorkOrder(target.id, {
    note: detailForm.note.trim(),
    operator_name: currentOperatorName.value,
  })

  const result = target.id === currentWorkOrder.value?.id
    ? await withDetailAction('remind', runner)
    : await runner()

  if (result) {
    if (target.id === currentWorkOrder.value?.id) {
      currentWorkOrder.value = result
      detailForm.note = result.notes || ''
    }
    const feedback = getWorkOrderReminderActionFeedback({
      ...result,
      is_overdue: target.is_overdue,
    })
    if (feedback.success) {
      ElMessage.success(feedback.message)
    } else {
      ElMessage.error(feedback.message)
    }
  } else {
    ElMessage.error(target.is_overdue ? '超时提醒发送失败' : '重新推送失败')
  }
}

watch(() => route.query.quick_filter, (value) => {
  const normalizedValue = normalizeWorkOrderQuickFilter(value)
  if (quickFilter.value !== normalizedValue) {
    quickFilter.value = normalizedValue
  }
})

watch(
  () => [route.query.alarm_id, route.query.elevator_id, route.query.status, route.query.assignee_id, route.query.date_field, route.query.start_date, route.query.end_date],
  ([, elevatorId, status, assigneeId, dateField, startDate, endDate]) => {
    const normalizedElevatorId = normalizeWorkOrderElevatorFilter(elevatorId)
    const normalizedStatus = normalizeWorkOrderStatusFilter(status)
    const normalizedAssigneeId = normalizeWorkOrderAssigneeFilter(assigneeId)
    const normalizedDateField = normalizeWorkOrderDateField(dateField)
    const normalizedDateRange = normalizeWorkOrderDateRange([startDate, endDate])

    if (filterElevatorId.value !== normalizedElevatorId) {
      filterElevatorId.value = normalizedElevatorId
    }

    if (filterStatus.value !== normalizedStatus) {
      filterStatus.value = normalizedStatus
    }

    if (filterAssigneeId.value !== normalizedAssigneeId) {
      filterAssigneeId.value = normalizedAssigneeId
    }

    if (filterDateField.value !== normalizedDateField) {
      filterDateField.value = normalizedDateField
    }

    if (
      filterDateRange.value[0] !== normalizedDateRange[0]
      || filterDateRange.value[1] !== normalizedDateRange[1]
    ) {
      filterDateRange.value = normalizedDateRange
    }

    loadData()
  },
  { immediate: true },
)

watch(quickFilter, (value) => {
  const currentValue = normalizeWorkOrderQuickFilter(route.query.quick_filter)
  const nextValue = normalizeWorkOrderQuickFilter(value)
  if (currentValue === nextValue) {
    return
  }

  router.replace({
    path: route.path,
    query: buildWorkOrderQuickFilterRouteQuery(route.query, nextValue),
  })
})

watch([filterStatus, filterElevatorId, filterAssigneeId, filterDateField, filterDateRange], ([status, elevatorId, assigneeId, dateField, dateRange]) => {
  const currentStatus = normalizeWorkOrderStatusFilter(route.query.status)
  const currentElevatorId = normalizeWorkOrderElevatorFilter(route.query.elevator_id)
  const currentAssigneeId = normalizeWorkOrderAssigneeFilter(route.query.assignee_id)
  const currentDateField = normalizeWorkOrderDateField(route.query.date_field)
  const currentDateRange = normalizeWorkOrderDateRange([route.query.start_date, route.query.end_date])
  const nextStatus = normalizeWorkOrderStatusFilter(status)
  const nextElevatorId = normalizeWorkOrderElevatorFilter(elevatorId)
  const nextAssigneeId = normalizeWorkOrderAssigneeFilter(assigneeId)
  const nextDateField = normalizeWorkOrderDateField(dateField)
  const nextDateRange = normalizeWorkOrderDateRange(dateRange)

  if (
    currentStatus === nextStatus
    && currentElevatorId === nextElevatorId
    && currentAssigneeId === nextAssigneeId
    && currentDateField === nextDateField
    && currentDateRange[0] === nextDateRange[0]
    && currentDateRange[1] === nextDateRange[1]
  ) {
    return
  }

  router.replace({
    path: route.path,
    query: buildWorkOrderListRouteQuery(route.query, {
      quickFilter: quickFilter.value,
      status: nextStatus,
      elevatorId: nextElevatorId,
      assigneeId: nextAssigneeId,
      dateField: nextDateField,
      startDate: nextDateRange[0],
      endDate: nextDateRange[1],
    }),
  })
})

function handleWeChatStatusUpdated() {
  void loadWeChatStatus()
}

onMounted(() => {
  assigneeStore.fetchAssignees()
  void loadWeChatStatus()
  window.addEventListener('wechat-status-updated', handleWeChatStatusUpdated)
})

onUnmounted(() => {
  window.removeEventListener('wechat-status-updated', handleWeChatStatusUpdated)
})
</script>

<style scoped>
.work-order-list {
  width: 100%;
  max-width: 100%;
  min-width: 0;
  overflow-x: hidden;
}

.work-order-command-board {
  display: grid;
  grid-template-columns: minmax(0, 1.14fr) minmax(244px, 0.84fr) minmax(244px, 0.8fr);
  align-items: start;
  gap: 8px;
  min-width: 0;
}

.work-order-command-board__summary,
.work-order-command-board__pipeline,
.work-order-command-board__queue {
  position: relative;
  min-width: 0;
  overflow: hidden;
  border: 1px solid #dfe7f2;
  border-radius: 7px;
  background: #ffffff;
  box-shadow: none;
}

.work-order-command-board__summary::before,
.work-order-command-board__pipeline::before,
.work-order-command-board__queue::before {
  position: absolute;
  top: 0;
  left: 0;
  width: 2px;
  height: 100%;
  background: #2f7df6;
  content: "";
}

.work-order-command-board__summary {
  display: grid;
  grid-template-columns: minmax(250px, 0.86fr) minmax(0, 1.14fr);
  align-items: start;
  gap: 10px;
  padding: 12px 12px 12px 16px;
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
.pipeline-item span {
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

.command-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr)) !important;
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
.pipeline-item.is-green i {
  background: #13a782;
}

.command-metric.is-amber::after,
.pipeline-item.is-amber i {
  background: #d9931b;
}

.command-metric.is-red::after,
.pipeline-item.is-red i {
  background: #df4b45;
}

.metric-inline-icon {
  display: none;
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

.work-order-command-board__pipeline,
.work-order-command-board__queue {
  padding: 12px 12px 12px 14px;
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

.pipeline-list,
.risk-queue {
  display: grid;
  gap: 8px;
}

.pipeline-item {
  min-width: 0;
  padding: 7px 9px;
  border: 1px solid #e2eaf4;
  border-radius: 5px;
  background: #f8fafc;
}

.pipeline-item div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-width: 0;
}

.pipeline-item span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.pipeline-item__icon {
  display: none;
}

.pipeline-item strong {
  color: #132945;
  font-size: 15px;
  font-variant-numeric: tabular-nums;
}

.pipeline-item em {
  display: block;
  height: 5px;
  margin-top: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: rgba(17, 42, 82, 0.08);
}

.pipeline-item i {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: #2f7df6;
  box-shadow: none;
}

.risk-queue-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  width: 100%;
  min-height: 32px;
  padding: 6px 9px;
  border: 1px solid #dfe7f2;
  border-radius: 5px;
  color: #10233f;
  background: #f8fafc;
  cursor: pointer;
  transition: border-color 160ms ease, background 160ms ease;
}

.risk-queue-item:hover {
  border-color: #9bbcf7;
  background: #eef5ff;
}

.risk-queue-item span,
.risk-queue-item strong {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.risk-queue-item span {
  font-weight: 700;
}

.risk-queue-item strong {
  flex: 0 0 auto;
  color: #2475ff;
  font-size: 12px;
}

.risk-queue-item.is-red strong {
  color: #e34d59;
}

.risk-queue-item.is-amber strong {
  color: #ef9b25;
}

.risk-queue-empty {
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
  flex: 1 1 auto;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: flex-end;
  min-width: 0;
}

.header-actions :deep(.el-select) {
  flex: 0 1 160px;
  min-width: 0;
}

.header-actions :deep(.el-button) {
  flex: 0 0 auto;
}

.read-fallback-alert,
.assignee-setup-alert,
.push-issue-alert {
  margin-bottom: 16px;
}

.read-state-message__actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
}

.quick-filter-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  padding: 8px 10px;
  border: 1px solid #e4ebf5;
  border-radius: 6px;
  background: #f8fafc;
}

.quick-filter-label {
  color: #52637a;
  font-size: 13px;
  font-weight: 600;
}

.quick-filter-group {
  display: flex;
  flex-wrap: wrap;
}

.quick-filter-count {
  margin-left: 6px;
  color: #909399;
  font-size: 12px;
}

.date-filter-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  padding: 8px 10px;
  border: 1px solid #e4ebf5;
  border-radius: 6px;
  background: #f8fafc;
}

.date-filter-label {
  color: #52637a;
  font-size: 13px;
  font-weight: 600;
}

.date-preset-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.filter-summary-bar {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 12px;
  padding: 8px 10px;
  border: 1px solid #dfe7f2;
  border-radius: 6px;
  background: #ffffff;
}

.filter-summary-content {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.filter-summary-label {
  color: #606266;
  font-size: 13px;
  font-weight: 600;
}

.filter-summary-tags,
.filter-summary-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.filter-summary-empty {
  color: #909399;
  font-size: 13px;
}

.work-order-table-card {
  max-width: 100%;
  overflow: hidden;
  border-color: #dfe7f2;
  border-radius: 7px;
  box-shadow: none;
}

.work-order-table-card :deep(.el-card__header) {
  padding: 12px 14px;
}

.work-order-table-card :deep(.el-card__body) {
  padding: 14px;
}

.work-order-table-card :deep(.el-table) {
  max-width: 100%;
}

.work-order-table-card :deep(.el-table__inner-wrapper) {
  overflow-x: auto;
}

.work-order-table :deep(.el-table__row) {
  transition: background 160ms ease, box-shadow 160ms ease;
}

.work-order-table :deep(.el-table__row:hover) {
  background: #f6faff;
  box-shadow: inset 2px 0 0 #2f7df6;
}

.work-order-table :deep(td.el-table__cell) {
  padding: 7px 0;
}

.order-identity {
  display: grid;
  grid-template-columns: 12px minmax(0, 1fr);
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.order-identity__mark {
  width: 10px;
  height: 36px;
  border-radius: 999px;
  background: #2f7df6;
  box-shadow: none;
}

.order-identity__mark.is-green {
  background: #13a782;
}

.order-identity__mark.is-amber {
  background: #d9931b;
}

.order-identity__mark.is-red {
  background: #df4b45;
}

.order-identity strong,
.order-identity small {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.order-identity strong {
  display: block;
  color: #16233f;
  font-weight: 800;
}

.order-identity small {
  display: block;
  margin-top: 4px;
  color: #7587a1;
  font-size: 12px;
}

.dispatch-cell,
.status-cell {
  display: grid;
  gap: 6px;
  justify-items: start;
  min-width: 0;
}

.status-cell small {
  min-width: 0;
  overflow: hidden;
  color: #7587a1;
  font-size: 12px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.status-cell small.is-overdue {
  color: #e34d59;
  font-weight: 800;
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

.detail-inline-alert {
  margin-bottom: 12px;
}

.timeout-cell {
  display: flex;
  align-items: center;
  min-height: 24px;
}

.followup-cell {
  display: grid;
  gap: 4px;
  min-height: 34px;
}

.note-cell,
.followup-summary {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.followup-inline {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  margin-bottom: 12px;
}

.followup-summary {
  color: #303133;
  line-height: 1.5;
}

.followup-issue {
  color: #e67e22;
  font-size: 12px;
  line-height: 1.5;
  word-break: break-word;
}

.detail-stack {
  display: grid;
  gap: 16px;
}

.detail-card {
  border: 1px solid #ebeef5;
  border-radius: 6px;
  padding: 16px;
  background: #fff;
}

.detail-card-title {
  margin-bottom: 12px;
  color: #303133;
  font-size: 14px;
  font-weight: 600;
}

.detail-grid {
  display: grid;
  gap: 12px;
}

.detail-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.timeline-title {
  color: #303133;
  font-weight: 600;
}

.timeline-note {
  margin-top: 4px;
  color: #606266;
}

.timeline-meta {
  margin-top: 4px;
  color: #909399;
  font-size: 13px;
}

@media (max-width: 960px) {
  .work-order-command-board,
  .work-order-command-board__summary {
    grid-template-columns: 1fr;
  }

  .command-hero {
    grid-template-columns: minmax(0, 1fr);
  }

  .command-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
  }

  .command-metric {
    min-height: 50px !important;
    height: auto !important;
  }

  .card-header {
    align-items: flex-start;
    flex-direction: column;
  }

  .filter-summary-bar {
    flex-direction: column;
  }

  .read-state-message__actions {
    justify-content: flex-start;
  }

  .assignee-setup-alert :deep(.el-button) {
    grid-column: auto !important;
    grid-row: auto !important;
    justify-self: start;
  }

  .header-actions,
  .detail-actions,
  .quick-filter-group,
  .date-preset-actions,
  .filter-summary-actions,
  .date-filter-field {
    width: 100%;
  }

  .header-actions {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .header-actions :deep(.el-select),
  .header-actions :deep(.el-button) {
    width: 100% !important;
  }

  .quick-filter-bar,
  .date-filter-bar {
    align-items: stretch;
  }

  .work-order-table-card :deep(.el-card__body) {
    padding: 12px;
  }
}

@media (max-width: 520px) {
  .work-order-list :deep(.admin-stat-strip) {
    width: 100%;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .work-order-list :deep(.admin-stat-card) {
    min-width: 0;
  }

  .header-actions {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
