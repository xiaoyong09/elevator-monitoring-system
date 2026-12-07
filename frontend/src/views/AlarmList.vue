<template>
  <div class="alarm-list">
    <AdminPageHeader title="告警记录">
      <template #actions>
        <el-button type="primary" @click="refreshData">
          <el-icon><Refresh /></el-icon>
          刷新
        </el-button>
      </template>
    </AdminPageHeader>

    <AdminStatStrip :items="alarmStatItems" />

    <section v-if="alarmPriorityQueue.length" class="admin-attention-strip" aria-label="优先告警">
      <span class="admin-attention-strip__label is-danger">优先告警（{{ alarmPriorityQueue.length }} 条）：</span>
      <div class="admin-attention-strip__list">
        <button
          v-for="item in alarmPriorityQueue"
          :key="item.id"
          type="button"
          class="admin-attention-strip__item"
          :class="`is-${getAlarmRiskTone(item)}`"
          @click="showDetail(item)"
        >
          <span>{{ getDisplayElevatorName(item) }}</span>
          <strong>{{ getAlarmRiskLabel(item) }}</strong>
        </button>
      </div>
    </section>

    <el-card class="alarm-table-card">
      <template #header>
        <div class="card-header">
          <div>
            <span>报警研判列表</span>
          </div>
          <div class="header-actions">
            <el-select
              v-model="trendDays"
              :disabled="filterDateRange.length === 2"
              placeholder="统计周期"
              style="width: 120px"
            >
              <el-option
                v-for="option in trendPeriodOptions"
                :key="option.value"
                :label="option.label"
                :value="option.value"
              />
            </el-select>
            <el-select
              v-model="filterStatus"
              clearable
              placeholder="筛选状态"
              style="width: 130px"
            >
              <el-option
                v-for="option in ALARM_STATUS_FILTER_OPTIONS"
                :key="option.value || 'all-status'"
                :label="option.label"
                :value="option.value"
              />
            </el-select>
            <el-select
              v-model="filterType"
              clearable
              placeholder="筛选类型"
              style="width: 130px"
            >
              <el-option
                v-for="option in ALARM_TYPE_FILTER_OPTIONS"
                :key="option.value || 'all-type'"
                :label="option.label"
                :value="option.value"
              />
            </el-select>
            <el-button type="primary" size="small" @click="refreshData">
              <el-icon><Refresh /></el-icon>
            </el-button>
          </div>
        </div>
      </template>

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
        />
        <div class="date-preset-actions">
          <el-button
            v-for="option in ALARM_DATE_PRESET_OPTIONS"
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

      <div class="trend-section" v-loading="alarmStore.trendLoading">
        <div class="trend-summary-grid">
          <div v-for="card in trendSummaryCards" :key="card.label" class="trend-summary-card" :class="card.tone">
            <div class="trend-summary-label">{{ card.label }}</div>
            <div class="trend-summary-value">{{ card.value }}</div>
          </div>
        </div>

        <div v-if="hasTrendActivity" class="trend-report-grid">
          <section class="trend-panel">
            <div class="panel-header">
              <div>
                <div class="panel-title">趋势分布</div>
                <div class="panel-subtitle">{{ trendPanelSubtitle }}</div>
              </div>
            </div>

            <div v-if="trendReport.summary.total > 0 && trendReport.series.length" class="trend-bars">
              <div v-for="item in trendReport.series" :key="item.date" class="trend-row">
                <div class="trend-date">{{ item.label }}</div>
                <div class="trend-bar-track">
                  <div
                    class="trend-bar-fill"
                    :style="{ width: getTrendBarWidth(item.total, trendReport.maxDailyTotal) }"
                  />
                </div>
                <div class="trend-total">{{ item.total }}</div>
                <div class="trend-meta">
                  <span class="trend-meta-item">待 {{ item.pending }}</span>
                  <span class="trend-meta-item">困 {{ item.byType.trap || 0 }}</span>
                  <span class="trend-meta-item">挡 {{ item.byType.door_block || 0 }}</span>
                </div>
              </div>
            </div>
            <el-empty v-else description="暂无趋势数据" />
          </section>

          <section class="trend-side">
            <div class="trend-panel">
              <div class="panel-title">类型分布</div>
              <div v-if="trendReport.typeRows.length" class="breakdown-list">
                <div v-for="item in trendReport.typeRows" :key="item.key" class="breakdown-row">
                  <span>{{ item.label }}</span>
                  <strong>{{ item.total }}</strong>
                </div>
              </div>
              <el-empty v-else description="暂无类型数据" />
            </div>

            <div class="trend-panel">
              <div class="panel-title">状态分布</div>
              <div v-if="trendReport.statusRows.length" class="breakdown-list">
                <div v-for="item in trendReport.statusRows" :key="item.key" class="breakdown-row">
                  <span>{{ item.label }}</span>
                  <strong>{{ item.total }}</strong>
                </div>
              </div>
              <el-empty v-else description="暂无状态数据" />
            </div>

            <div class="trend-panel">
              <div class="panel-title">高频电梯</div>
              <div v-if="trendReport.topElevators.length" class="breakdown-list">
                <div v-for="item in trendReport.topElevators.slice(0, 5)" :key="item.elevatorId" class="breakdown-row">
                  <span>{{ getDisplayElevatorName({ elevator_name: item.elevatorName }) }}</span>
                  <strong>{{ item.total }}</strong>
                </div>
              </div>
              <el-empty v-else description="暂无高频电梯" />
            </div>
          </section>
        </div>

        <div v-else class="trend-empty-insight">
          <div class="trend-empty-insight__mark">
            <span></span>
          </div>
          <div class="trend-empty-insight__copy">
            <strong>当前筛选范围暂无告警</strong>
          </div>
        </div>
      </div>

      <el-table
        :data="displayedAlarms"
        v-loading="alarmStore.loading"
        stripe
        class="alarm-table"
        empty-text="暂无告警记录"
        max-height="640"
      >
        <el-table-column label="事件" min-width="238">
          <template #default="{ row }">
            <div class="alarm-identity">
              <span class="alarm-identity__mark" :class="`is-${getAlarmStatusTone(row.status)}`"></span>
              <div>
                <strong>{{ getTypeText(row.alarm_type) }}</strong>
                <small>{{ getDisplayElevatorName(row) }}，{{ getDisplayAlarmDescription(row) }}</small>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="位置" min-width="150">
          <template #default="{ row }">
            <div class="alarm-location-cell">
              <strong>{{ formatLocationLabel(row.location) }}</strong>
              <small>{{ formatBusinessCode(row.id, '告警') }}</small>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="时间" min-width="158">
          <template #default="{ row }">
            <div class="alarm-time-cell">
              <strong>{{ formatTime(row.occurred_at) }}</strong>
              <small>持续 {{ formatDuration(row.duration_seconds) }}</small>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="132">
          <template #default="{ row }">
            <div class="alarm-state-cell">
              <StatusPill :tone="getAlarmStatusTone(row.status)">
                {{ getStatusText(row.status) }}
              </StatusPill>
              <StatusPill :tone="getAlarmTypeTone(row.alarm_type)">
                {{ getTypeText(row.alarm_type) }}
              </StatusPill>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="联动" min-width="154">
          <template #default="{ row }">
            <div class="alarm-evidence-cell">
              <StatusPill :tone="getEvidenceTone(row)">
                {{ getEvidenceStatus(row).label || '证据待确认' }}
              </StatusPill>
              <small>{{ getVoiceDeliveryStatus(row).summary || '语音联动待确认' }}</small>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="136" fixed="right">
          <template #default="{ row }">
            <div class="row-actions row-actions--compact">
              <el-button
                size="small"
                :type="getAlarmPrimaryAction(row).type"
                @click="handleAlarmPrimaryAction(row)"
              >
                {{ getAlarmPrimaryAction(row).label }}
              </el-button>
              <el-dropdown
                trigger="click"
                @command="(command) => handleAlarmRowCommand(command, row)"
              >
                <el-button size="small" class="row-more-button">
                  更多
                  <el-icon><MoreFilled /></el-icon>
                </el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item
                      v-if="row.status !== 'pending' && row.status !== 'handling'"
                      command="detail"
                    >
                      查看详情
                    </el-dropdown-item>
                    <el-dropdown-item
                      v-if="row.status === 'pending'"
                      command="handle"
                    >
                      开始处理
                    </el-dropdown-item>
                    <el-dropdown-item
                      v-if="row.status === 'handling'"
                      command="resolve"
                    >
                      标记解决
                    </el-dropdown-item>
                    <el-dropdown-item command="elevator">查看电梯</el-dropdown-item>
                    <el-dropdown-item command="lifecycle">生命周期</el-dropdown-item>
                    <el-dropdown-item command="audit">审计记录</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <el-pagination
        v-model:current-page="currentPage"
        :page-size="pageSize"
        :total="total"
        layout="total, prev, pager, next"
        style="margin-top: 20px; text-align: right"
      />
    </el-card>

    <el-dialog v-model="detailVisible" title="报警" width="600px">
      <el-descriptions :column="2" border v-if="currentAlarm">
        <el-descriptions-item label="电梯">{{ getDisplayElevatorName(currentAlarm) }}</el-descriptions-item>
        <el-descriptions-item label="类型">{{ getTypeText(currentAlarm.alarm_type) }}</el-descriptions-item>
        <el-descriptions-item label="位置">{{ formatLocationLabel(currentAlarm.location) }}</el-descriptions-item>
        <el-descriptions-item label="状态">
          <el-tag :type="getStatusTag(currentAlarm.status)">{{ getStatusText(currentAlarm.status) }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="事件发生时间">{{ formatTime(currentAlarm.occurred_at) }}</el-descriptions-item>
        <el-descriptions-item label="本次查询时间">{{ formatTime(alarmQueriedAt) }}</el-descriptions-item>
        <el-descriptions-item label="图片采集时间">{{ currentAlarm.extra_data?.event_sample?.captured_at ? formatTime(currentAlarm.extra_data.event_sample.captured_at) : '旧记录未保存采集时间' }}</el-descriptions-item>
        <el-descriptions-item label="事件图片对应关系">
          {{ currentAlarm.extra_data?.snapshot_capture?.paired ? '报警触发判定画面与状态配对' : '未验证同帧，请结合原录像复核' }}
        </el-descriptions-item>
        <el-descriptions-item label="触发时门态">
          {{ evidenceDoorState(currentAlarm) }}
        </el-descriptions-item>
        <el-descriptions-item label="触发时运行证据">
          {{ currentAlarm.extra_data?.trigger_evidence?.sample?.paired
            ? (currentAlarm.extra_data?.detection_snapshot?.stats?.motion?.running_evidence?.confirmed ? '确认运行' : '未确认运行') : '历史证据不足' }}
        </el-descriptions-item>
        <el-descriptions-item label="持续">{{ formatDuration(currentAlarm.duration_seconds) }}</el-descriptions-item>
        <el-descriptions-item label="处理人">{{ localizeFreeText(currentAlarm.handler, '值守人员') }}</el-descriptions-item>
        <el-descriptions-item label="处理时间">{{ formatTime(currentAlarm.resolved_at) }}</el-descriptions-item>
        <el-descriptions-item label="描述" :span="2">{{ getDisplayAlarmDescription(currentAlarm) }}</el-descriptions-item>
        <el-descriptions-item label="备注" :span="2">{{ localizeFreeText(currentAlarm.handle_note, '暂无备注') }}</el-descriptions-item>
        <el-descriptions-item label="语音" :span="2">
          <div class="alarm-voice-delivery">
            <el-tag :type="getVoiceDeliveryStatus(currentAlarm).tagType" size="small">
              {{ getVoiceDeliveryStatus(currentAlarm).summary }}
            </el-tag>
            <div v-if="getVoiceDeliveryStatus(currentAlarm).available" class="alarm-voice-delivery-grid">
              <div class="alarm-voice-delivery-item">
                <span class="alarm-voice-delivery-label">目标</span>
                <strong>{{ getVoiceDeliveryStatus(currentAlarm).deliveryTargetLabel }}</strong>
              </div>
              <div class="alarm-voice-delivery-item">
                <span class="alarm-voice-delivery-label">摄像机</span>
                <strong>{{ getVoiceDeliveryStatus(currentAlarm).cameraStatusLabel }}</strong>
              </div>
              <div class="alarm-voice-delivery-item">
                <span class="alarm-voice-delivery-label">对讲</span>
                <strong>{{ getVoiceDeliveryStatus(currentAlarm).backendLabel }}</strong>
              </div>
              <div class="alarm-voice-delivery-item">
                <span class="alarm-voice-delivery-label">回退</span>
                <strong>{{ getVoiceDeliveryStatus(currentAlarm).fallbackLabel || '未使用' }}</strong>
              </div>
            </div>
            <div v-if="getVoiceDeliveryStatus(currentAlarm).detail" class="alarm-voice-delivery-detail">
              {{ getVoiceDeliveryStatus(currentAlarm).detail }}
            </div>
          </div>
        </el-descriptions-item>
        <el-descriptions-item label="证据" :span="2">
          <div v-if="currentAlarm.images?.length || hasEventVideo(currentAlarm)" class="alarm-evidence">
            <img v-if="currentAlarm.images?.length" :src="buildAlarmImageUrl(currentAlarm.id)" alt="报警截图" class="alarm-evidence-image" />
            <video v-if="hasEventVideo(currentAlarm)" :src="buildAlarmEventVideoUrl(currentAlarm.id)" controls preload="metadata" class="alarm-evidence-video" />
            <div class="alarm-evidence-actions">
              <el-tag :type="getEventVideoStatus(currentAlarm).type">
                {{ getEventVideoStatus(currentAlarm).label }}
              </el-tag>
              <el-button
                v-if="getEventVideoStatus(currentAlarm).retryable"
                size="small"
                type="warning"
                plain
                :loading="retryingEventVideo"
                @click="retryEventVideo(currentAlarm)"
              >
                重试录像
              </el-button>
              <el-button
                size="small"
                type="success"
                plain
                :loading="downloadingEvidencePackage"
                @click="downloadAlarmEvidencePackage(currentAlarm)"
              >
                {{ evidencePackageButtonLabel }}
              </el-button>
              <el-button size="small" type="primary" @click="downloadAlarmImage(currentAlarm)">
                下载截图
              </el-button>
              <el-button size="small" @click="openAlarmImage(currentAlarm)">
                新窗口
              </el-button>
            </div>
          </div>
          <div v-else-if="getEvidenceStatus(currentAlarm).reason" class="alarm-evidence-failure">
            <el-tag :type="getEventVideoStatus(currentAlarm).type">
              {{ getEventVideoStatus(currentAlarm).label }}
            </el-tag>
            <el-button
              v-if="getEventVideoStatus(currentAlarm).retryable"
              size="small"
              type="warning"
              plain
              :loading="retryingEventVideo"
              @click="retryEventVideo(currentAlarm)"
            >
              重试录像
            </el-button>
            <div class="alarm-evidence-actions">
              <el-button
                size="small"
                type="success"
                plain
                :loading="downloadingEvidencePackage"
                @click="downloadAlarmEvidencePackage(currentAlarm)"
              >
                {{ evidencePackageButtonLabel }}
              </el-button>
            </div>
            截图失败：{{ localizeFreeText(getEvidenceStatus(currentAlarm).reason, '截图失败') }}
          </div>
          <div v-else class="alarm-evidence">
            <span>-</span>
            <el-tag :type="getEventVideoStatus(currentAlarm).type">
              {{ getEventVideoStatus(currentAlarm).label }}
            </el-tag>
            <el-button
              v-if="getEventVideoStatus(currentAlarm).retryable"
              size="small"
              type="warning"
              plain
              :loading="retryingEventVideo"
              @click="retryEventVideo(currentAlarm)"
            >
              重试录像
            </el-button>
            <div class="alarm-evidence-actions">
              <el-button
                size="small"
                type="success"
                plain
                :loading="downloadingEvidencePackage"
                @click="downloadAlarmEvidencePackage(currentAlarm)"
              >
                {{ evidencePackageButtonLabel }}
              </el-button>
            </div>
          </div>
        </el-descriptions-item>
        <el-descriptions-item label="工单" :span="2">
          <div v-if="relatedWorkOrder">
            <el-tag :type="getWorkOrderStatusTag(relatedWorkOrder.status)">
              {{ getWorkOrderStatusText(relatedWorkOrder.status) }}
            </el-tag>
            <el-tag :type="getMessageStatusTag(relatedWorkOrder.message_status)" class="work-order-tag">
              {{ getMessageStatusText(relatedWorkOrder.message_status) }}
            </el-tag>
            <span class="work-order-inline">{{ formatBusinessCode(relatedWorkOrder.id, '工单') }}</span>
            <el-button size="small" @click="openWorkOrder(relatedWorkOrder)">打开</el-button>
          </div>
          <span v-else>-</span>
        </el-descriptions-item>
        <el-descriptions-item :label="auditEntryLabel" :span="2">
          <el-button
            v-if="currentAlarm?.id"
            size="small"
            type="primary"
            plain
            @click="goAuditForAlarm(currentAlarm); detailVisible = false"
          >
            {{ viewAuditLabel }}
          </el-button>
          <span v-else>-</span>
        </el-descriptions-item>
      </el-descriptions>

      <template #footer>
        <el-button
          v-if="currentAlarm?.id"
          size="small"
          type="success"
          plain
          :loading="recordingFeedback"
          @click="recordAlarmFeedback(currentAlarm, true)"
        >
          确认有效
        </el-button>
        <el-button
          v-if="currentAlarm?.id"
          size="small"
          type="warning"
          plain
          :loading="recordingFeedback"
          @click="recordAlarmFeedback(currentAlarm, false)"
        >
          标记误报
        </el-button>
        <el-button @click="detailVisible = false">关闭</el-button>
        <el-button
          v-if="currentAlarm?.status === 'pending'"
          type="primary"
          @click="openActionDialog(currentAlarm, 'handle'); detailVisible = false"
        >
          开始处理
        </el-button>
        <el-button
          v-if="currentAlarm?.status === 'handling'"
          type="success"
          @click="openActionDialog(currentAlarm, 'resolve'); detailVisible = false"
        >
          标记解决
        </el-button>
        <el-button
          v-if="currentAlarm?.elevator_id"
          @click="goLifecycleForAlarm(currentAlarm); detailVisible = false"
        >
          生命周期
        </el-button>
        <el-button
          v-if="currentAlarm?.elevator_id"
          @click="viewElevator(currentAlarm); detailVisible = false"
        >
          电梯
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="actionVisible" :title="actionDialogTitle" width="460px">
      <el-alert
        title="先确认现场与留档。"
        type="info"
        :closable="false"
        style="margin-bottom: 16px;"
      />
      <el-form :model="actionForm" label-width="90px">
        <el-form-item label="处理人">
          <el-input v-model="actionForm.handler" placeholder="姓名或班次" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input
            v-model="actionForm.note"
            type="textarea"
            :rows="4"
            placeholder="处置记录"
          />
        </el-form-item>
      </el-form>

      <template #footer>
        <el-button @click="actionVisible = false">取消</el-button>
        <el-button :type="actionType === 'handle' ? 'primary' : 'success'" @click="submitAction" :loading="submittingAction">
          {{ actionSubmitLabel }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { MoreFilled, Refresh } from '@element-plus/icons-vue'
import {
  ElDatePicker,
  ElMessage,
  ElPagination,
  ElTable,
  ElTableColumn,
} from 'element-plus'

import AdminPageHeader from '../components/AdminPageHeader.vue'
import AdminStatStrip from '../components/AdminStatStrip.vue'
import StatusPill from '../components/StatusPill.vue'
import { useAlarmStore } from '../stores/alarm'
import { useWorkOrderStore } from '../stores/workOrder'
import { apiClient as api } from '../utils/api'
import {
  buildAlarmEvidencePackageFilename,
  buildAlarmEvidencePackageUrl,
  buildAlarmEventVideoUrl,
  buildAlarmImageUrl,
  getAlarmEvidenceStatus,
  getAlarmEventVideoStatus,
} from '../utils/alarmEvidence'
import { triggerBlobDownload } from '../utils/fileDownload'
import { getAlarmVoiceDeliveryStatus } from '../utils/voiceDelivery'
import {
  ALARM_DATE_PRESET_OPTIONS,
  ALARM_STATUS_FILTER_OPTIONS,
  ALARM_TYPE_FILTER_OPTIONS,
  buildAlarmDatePresetRange,
  buildAlarmListRouteQuery,
  normalizeAlarmListFilters,
  normalizeAlarmStatusFilter,
  normalizeAlarmTypeFilter,
  resolveAlarmDatePreset,
} from '../utils/alarmFilters'
import { buildAlarmAuditRouteQuery } from '../utils/auditLog'
import { getTrendBarWidth, normalizeAlarmTrendReport } from '../utils/alarmTrend'
import { metricIcons } from '../utils/metricIcons'
import {
  getMessageStatusTag,
  getMessageStatusText,
  getWorkOrderStatusTag,
  getWorkOrderStatusText,
} from '../utils/workOrderStatus'
import {
  formatBusinessCode,
  formatEntityName,
  formatLocationLabel,
  localizeFreeText,
  localizeStatusCode,
  sanitizeChineseFilenameSegment,
} from '../utils/chineseDisplay'

const route = useRoute()
const router = useRouter()
const alarmStore = useAlarmStore()
const workOrderStore = useWorkOrderStore()

const trendPeriodOptions = [
  { label: '近 7 天', value: 7 },
  { label: '近 14 天', value: 14 },
  { label: '近 30 天', value: 30 },
  { label: '近 90 天', value: 90 },
]

const dateFilterLabel = '时间筛选'
const clearDateRangeLabel = '清空时间'
const evidencePackageButtonLabel = '下载证据包'
const evidencePackageDownloadStartedMessage = '证据包已开始下载'
const evidencePackageDownloadFailedMessage = '证据包下载失败'
const EVIDENCE_PACKAGE_DOWNLOAD_TIMEOUT_MS = 15000
const auditEntryLabel = '审计记录'
const viewAuditLabel = '查看审计'
const auditJumpFailedMessage = '当前报警缺少编号，无法跳转'
const startHandleSuccessMessage = '已标记为处理中'
const resolveSuccessMessage = '报警已解决'
const actionFailedMessage = '报警状态更新失败'
const missingElevatorMessage = '当前报警缺少电梯编号，无法跳转'
const actionDialogTitle = computed(() => (
  actionType.value === 'handle' ? '开始处理报警' : '标记报警已解决'
))
const actionSubmitLabel = computed(() => (
  actionType.value === 'handle' ? '确认开始处理' : '确认标记解决'
))

const initialFilters = normalizeAlarmListFilters(route.query)

const filterElevatorId = ref(initialFilters.elevator_id)
const filterStatus = ref(initialFilters.status)
const filterType = ref(initialFilters.alarm_type)
const filterDateRange = ref(
  initialFilters.start_date && initialFilters.end_date
    ? [initialFilters.start_date, initialFilters.end_date]
    : [],
)
const trendDays = ref(7)
const currentPage = ref(1)
const pageSize = ref(20)
const detailVisible = ref(false)
const currentAlarm = ref(null)
const alarmQueriedAt = ref('')
function evidenceDoorState(alarm) {
  const door = alarm.extra_data?.trigger_evidence?.door
  if (!alarm.extra_data?.trigger_evidence?.sample?.paired) return '历史证据不足'
  return ({open:'开启',closed:'关闭',opening:'正在打开',closing:'正在关闭',unknown:'未知'})[door?.state] || '未知'
}
const relatedWorkOrder = ref(null)
const actionVisible = ref(false)
const actionType = ref('handle')
const actionAlarm = ref(null)
const submittingAction = ref(false)
const downloadingEvidencePackage = ref(false)
const retryingEventVideo = ref(false)
const recordingFeedback = ref(false)
const actionForm = reactive({
  handler: '',
  note: '',
})

const activeDatePreset = computed(() => resolveAlarmDatePreset(filterDateRange.value))
const trendReport = computed(() => normalizeAlarmTrendReport(alarmStore.trendReport))
const hasTrendActivity = computed(() => {
  const report = trendReport.value
  return (
    report.summary.total > 0 ||
    report.series.some((item) => item.total > 0) ||
    report.typeRows.length > 0 ||
    report.statusRows.length > 0 ||
    report.topElevators.length > 0
  )
})

const filteredAlarmRows = computed(() => {
  let alarms = Array.isArray(alarmStore.alarms) ? alarmStore.alarms : []
  if (filterStatus.value) {
    alarms = alarms.filter((alarm) => alarm.status === filterStatus.value)
  }
  if (filterType.value) {
    alarms = alarms.filter((alarm) => alarm.alarm_type === filterType.value)
  }
  return alarms
})

const displayedAlarms = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return filteredAlarmRows.value.slice(start, start + pageSize.value)
})

const total = computed(() => filteredAlarmRows.value.length)

const trendPanelSubtitle = computed(() => {
  if (filterDateRange.value.length === 2) {
    return `${filterDateRange.value[0]} 至 ${filterDateRange.value[1]} 每日报警量与状态分布`
  }
  return `近 ${trendDays.value} 天每日报警量与状态分布`
})

const trendSummaryCards = computed(() => {
  const summary = trendReport.value.summary
  const hasDateRange = filterDateRange.value.length === 2
  const rangeLabel = hasDateRange
    ? `${filterDateRange.value[0]} 至 ${filterDateRange.value[1]}`
    : `近 ${trendDays.value} 天`

  return [
    {
      label: hasDateRange ? '时间范围报警' : `近 ${trendDays.value} 天报警`,
      value: summary.total,
      hint: summary.total > 0 ? `峰值 ${summary.peakDay.label}，${summary.peakDay.total} 条` : `${rangeLabel} 内暂无报警`,
      icon: metricIcons.overdue,
      tone: 'tone-danger',
    },
    {
      label: '待处理积压',
      value: summary.pending,
      hint: '当前筛选条件下仍待跟进',
      icon: metricIcons.pending,
      tone: 'tone-warning',
    },
    {
      label: '已解决/关闭',
      value: summary.resolvedOrClosed,
      hint: '已完成闭环的报警数量',
      icon: metricIcons.closedLoop,
      tone: 'tone-success',
    },
    {
      label: '日均报警',
      value: summary.averageDaily.toFixed(2),
      hint: '用于观察近期波动基线',
      icon: metricIcons.videoStream,
      tone: 'tone-neutral',
    },
  ]
})

const alarmCommandSummary = computed(() => {
  const totalCount = filteredAlarmRows.value.length
  const pending = filteredAlarmRows.value.filter((item) => item.status === 'pending').length
  const handling = filteredAlarmRows.value.filter((item) => item.status === 'handling').length
  const evidenceIssues = filteredAlarmRows.value.filter((item) => getEvidenceStatus(item).reason).length

  if (totalCount === 0) {
    return {
      title: '当前暂无告警',
      description: '告警趋势和高频电梯会随现场事件接入自动刷新。',
    }
  }

  if (pending > 0) {
    return {
      title: `${pending} 条告警待处理`,
      description: '优先处理困人、门异常和证据异常告警，避免处置链路滞后。',
    }
  }

  if (handling > 0 || evidenceIssues > 0) {
    return {
      title: '告警处置进行中',
      description: `当前有 ${handling} 条处理中、${evidenceIssues} 条证据异常，需要持续跟踪。`,
    }
  }

  return {
    title: '告警闭环稳定',
    description: '当前筛选范围内告警已进入解决或关闭状态，可继续观察趋势波动。',
  }
})

const alarmStatItems = computed(() => {
  const totalCount = filteredAlarmRows.value.length
  const pending = filteredAlarmRows.value.filter((item) => item.status === 'pending').length
  const handling = filteredAlarmRows.value.filter((item) => item.status === 'handling').length
  const closed = filteredAlarmRows.value.filter((item) => ['resolved', 'closed'].includes(item.status)).length

  return [
    { label: '告警总数', value: totalCount, hint: '当前筛选范围告警总量', tone: 'blue' },
    { label: '待处理', value: pending, hint: pending > 0 ? '需立即响应' : '无积压', tone: pending > 0 ? 'red' : 'blue' },
    { label: '处理中', value: handling, hint: handling > 0 ? '跟踪闭环' : '暂无', tone: handling > 0 ? 'amber' : 'blue' },
    { label: '已闭环', value: closed, hint: totalCount > 0 ? `闭环率 ${Math.round((closed / totalCount) * 100)}%` : '暂无', tone: closed > 0 ? 'green' : 'blue' },
  ]
})

const alarmCommandMetrics = computed(() => {
  const totalCount = filteredAlarmRows.value.length
  const pending = filteredAlarmRows.value.filter((item) => item.status === 'pending').length
  const handling = filteredAlarmRows.value.filter((item) => item.status === 'handling').length
  const closed = filteredAlarmRows.value.filter((item) => ['resolved', 'closed'].includes(item.status)).length
  const evidenceReady = filteredAlarmRows.value.filter((item) => getEvidenceStatus(item).hasImage).length
  const closureRate = totalCount > 0 ? Math.round((closed / totalCount) * 100) : 0

  return [
    {
      label: '待处理',
      value: pending,
      hint: pending > 0 ? '需立即响应' : '无积压',
      icon: metricIcons.pending,
      tone: pending > 0 ? 'red' : 'green',
    },
    {
      label: '处理中',
      value: handling,
      hint: handling > 0 ? '跟踪闭环' : '暂无',
      icon: metricIcons.overdue,
      tone: handling > 0 ? 'amber' : 'blue',
    },
    {
      label: '证据完整',
      value: `${evidenceReady}/${totalCount}`,
      hint: totalCount > 0 ? `闭环 ${closureRate}%` : '暂无',
      icon: metricIcons.closedLoop,
      tone: evidenceReady === totalCount && totalCount > 0 ? 'green' : 'amber',
    },
  ]
})

const alarmPriorityQueue = computed(() => (
  [...filteredAlarmRows.value]
    .filter((item) => (
      ['pending', 'handling'].includes(item.status)
      || ['trap', 'ebike', 'door_cycle'].includes(item.alarm_type)
      || getEvidenceStatus(item).reason
    ))
    .sort((left, right) => getAlarmRiskScore(right) - getAlarmRiskScore(left))
    .slice(0, 4)
))

const alarmTypeRadarItems = computed(() => {
  const rows = trendReport.value.typeRows.length
    ? trendReport.value.typeRows.slice(0, 5)
    : [
      { key: 'trap', label: '困人', total: 0 },
      { key: 'door_block', label: '挡门', total: 0 },
      { key: 'door_cycle', label: '门异常', total: 0 },
      { key: 'offline', label: '离线', total: 0 },
    ]
  const maxTotal = Math.max(1, ...rows.map((item) => Number(item.total || 0)))

  return rows.map((item) => ({
    label: item.label || getTypeText(item.key),
    value: Number(item.total || 0),
    percent: Math.round((Number(item.total || 0) / maxTotal) * 100),
  }))
})

function getTypeText(type) {
  const map = {
    trap: '困人报警',
    door_block: '挡门报警',
    door_cycle: '反复开关门',
    ebike: '电动车入梯',
    offline: '设备离线',
    other: '其他',
  }
  return map[type] || localizeStatusCode(type, '其他')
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

function getDisplayElevatorName(alarm = {}) {
  return formatEntityName(alarm?.elevator_name || alarm?.elevator_id, '电梯')
}

function getDisplayAlarmDescription(alarm = {}) {
  return localizeFreeText(alarm?.description, '现场告警记录')
}

function getStatusTag(status) {
  const map = {
    pending: 'danger',
    handling: 'warning',
    resolved: 'success',
    closed: 'info',
  }
  return map[status] || 'info'
}

function getAlarmStatusTone(status) {
  const map = {
    pending: 'red',
    handling: 'amber',
    resolved: 'green',
    closed: 'blue',
  }
  return map[status] || 'blue'
}

function getAlarmTypeTone(type) {
  const map = {
    trap: 'red',
    door_block: 'amber',
    door_cycle: 'red',
    ebike: 'red',
    offline: 'amber',
    other: 'blue',
  }
  return map[type] || 'blue'
}

function getEvidenceTone(alarm = {}) {
  const evidence = getEvidenceStatus(alarm)
  if (evidence.hasImage) {
    return 'green'
  }
  if (evidence.reason) {
    return 'red'
  }
  return 'amber'
}

function getAlarmRiskScore(alarm = {}) {
  let score = 0
  if (alarm.status === 'pending') {
    score += 100
  }
  if (alarm.status === 'handling') {
    score += 60
  }
  if (alarm.alarm_type === 'trap') {
    score += 50
  }
  if (alarm.alarm_type === 'ebike') {
    score += 40
  }
  if (alarm.alarm_type === 'door_cycle') {
    score += 34
  }
  if (getEvidenceStatus(alarm).reason) {
    score += 24
  }
  const duration = Number(alarm.duration_seconds || 0)
  if (Number.isFinite(duration) && duration >= 300) {
    score += 18
  }
  const occurredMs = new Date(alarm.occurred_at || 0).getTime()
  if (Number.isFinite(occurredMs)) {
    score += Math.min(12, Math.max(0, occurredMs / 1000000000000))
  }
  return score
}

function getAlarmRiskTone(alarm = {}) {
  if (alarm.status === 'pending' || alarm.alarm_type === 'trap' || alarm.alarm_type === 'ebike' || getEvidenceStatus(alarm).reason) {
    return 'red'
  }
  if (alarm.status === 'handling' || alarm.alarm_type === 'door_cycle') {
    return 'amber'
  }
  return 'blue'
}

function getAlarmRiskLabel(alarm = {}) {
  if (alarm.status === 'pending') {
    return '待处理'
  }
  if (alarm.alarm_type === 'trap') {
    return '困人优先'
  }
  if (getEvidenceStatus(alarm).reason) {
    return '证据异常'
  }
  if (alarm.status === 'handling') {
    return '处理中'
  }
  return getTypeText(alarm.alarm_type)
}

function formatTime(value) {
  if (!value) {
    return '-'
  }
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}

function formatDuration(seconds) {
  const duration = Number(seconds)
  if (!Number.isFinite(duration) || duration <= 0) {
    return '-'
  }

  const hours = Math.floor(duration / 3600)
  const minutes = Math.floor((duration % 3600) / 60)
  if (hours > 0) {
    return `${hours}小时${minutes}分钟`
  }
  return `${minutes}分钟`
}

function getEvidenceStatus(alarm) {
  return getAlarmEvidenceStatus(alarm)
}

function getVoiceDeliveryStatus(alarm) {
  return getAlarmVoiceDeliveryStatus(alarm)
}

function buildAlarmFetchParams() {
  const params = {}
  if (filterElevatorId.value) {
    params.elevator_id = filterElevatorId.value
  }
  if (filterStatus.value) {
    params.status = filterStatus.value
  }
  if (filterType.value) {
    params.alarm_type = filterType.value
  }
  if (filterDateRange.value.length === 2) {
    params.start_date = filterDateRange.value[0]
    params.end_date = filterDateRange.value[1]
  }
  return params
}

function buildTrendFetchParams() {
  const params = buildAlarmFetchParams()
  if (filterDateRange.value.length !== 2) {
    params.days = trendDays.value
  }
  return params
}

async function loadTrend() {
  await alarmStore.fetchTrend(buildTrendFetchParams())
}

async function loadAlarmList() {
  await alarmStore.fetchAlarms(buildAlarmFetchParams())
}

async function refreshData() {
  await Promise.all([
    loadAlarmList(),
    loadTrend(),
  ])
}

function applyDatePreset(presetKey) {
  const nextRange = buildAlarmDatePresetRange(presetKey)
  if (nextRange.length !== 2) {
    return
  }
  currentPage.value = 1
  filterDateRange.value = nextRange
}

function clearDateRange() {
  currentPage.value = 1
  filterDateRange.value = []
}

function showDetail(alarm) {
  currentAlarm.value = alarm
  alarmQueriedAt.value = new Date().toISOString()
  relatedWorkOrder.value = null
  void loadRelatedWorkOrder(alarm.id)
  detailVisible.value = true
}

function getAlarmPrimaryAction(alarm = {}) {
  if (alarm.status === 'pending') {
    return { label: '开始处理', type: 'primary' }
  }
  if (alarm.status === 'handling') {
    return { label: '标记解决', type: 'success' }
  }
  return { label: '详情', type: 'primary' }
}

function handleAlarmPrimaryAction(alarm = {}) {
  if (alarm.status === 'pending') {
    openActionDialog(alarm, 'handle')
    return
  }
  if (alarm.status === 'handling') {
    openActionDialog(alarm, 'resolve')
    return
  }
  showDetail(alarm)
}

function handleAlarmRowCommand(command, alarm = {}) {
  if (command === 'handle') {
    openActionDialog(alarm, 'handle')
    return
  }
  if (command === 'resolve') {
    openActionDialog(alarm, 'resolve')
    return
  }
  if (command === 'elevator') {
    viewElevator(alarm)
    return
  }
  if (command === 'lifecycle') {
    goLifecycleForAlarm(alarm)
    return
  }
  if (command === 'audit') {
    goAuditForAlarm(alarm)
    return
  }
  showDetail(alarm)
}

async function loadRelatedWorkOrder(alarmId) {
  const result = await workOrderStore.fetchWorkOrders({ alarm_id: alarmId })
  relatedWorkOrder.value = result?.[0] || null
}

function openActionDialog(alarm, action) {
  actionAlarm.value = alarm
  actionType.value = action
  actionForm.handler = alarm.handler || ''
  actionForm.note = alarm.handle_note || ''
  actionVisible.value = true
}

async function submitAction() {
  if (!actionAlarm.value) {
    return
  }

  submittingAction.value = true
  let success = false

  if (actionType.value === 'handle') {
    success = await alarmStore.startHandle(actionAlarm.value.id, actionForm.handler, actionForm.note)
    if (success) {
      ElMessage.success(startHandleSuccessMessage)
    }
  } else {
    success = await alarmStore.resolveAlarm(actionAlarm.value.id, actionForm.handler, actionForm.note)
    if (success) {
      ElMessage.success(resolveSuccessMessage)
    }
  }

  if (!success) {
    ElMessage.error(alarmStore.actionError || actionFailedMessage)
    submittingAction.value = false
    return
  }

  actionVisible.value = false
  submittingAction.value = false
  void refreshData()
}

function viewElevator(alarm) {
  if (!alarm?.elevator_id) {
    ElMessage.warning(missingElevatorMessage)
    return
  }
  router.push(`/elevators/${alarm.elevator_id}`)
}

function goLifecycleForAlarm(alarm) {
  if (!alarm?.elevator_id) {
    ElMessage.warning(missingElevatorMessage)
    return
  }
  router.push({ path: '/lifecycle', query: { elevator_id: alarm.elevator_id } })
}

function openAlarmImage(alarm) {
  if (!alarm?.images?.length) {
    return
  }
  window.open(buildAlarmImageUrl(alarm.id), '_blank')
}

function downloadAlarmImage(alarm) {
  if (!alarm?.images?.length) {
    return
  }
  const link = document.createElement('a')
  link.href = buildAlarmImageUrl(alarm.id)
  link.download = `${sanitizeChineseFilenameSegment(formatBusinessCode(alarm.id, '告警编号'), '报警截图')}.jpg`
  link.style.display = 'none'
  document.body?.appendChild?.(link)
  link.click()
  link.remove?.()
}

function hasEventVideo(alarm) {
  return Boolean(alarm?.extra_data?.event_video?.success && alarm?.extra_data?.event_video?.path)
}

function getEventVideoStatus(alarm) {
  return getAlarmEventVideoStatus(alarm)
}

async function retryEventVideo(alarm) {
  if (!alarm?.id || retryingEventVideo.value) {
    return
  }
  retryingEventVideo.value = true
  try {
    const { data } = await api.post(`/alarms/${encodeURIComponent(alarm.id)}/event-video/retry`)
    currentAlarm.value = data
    ElMessage.success('录像重试已提交，系统将自动刷新结果')
    void refreshData()
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || '录像重试提交失败')
  } finally {
    retryingEventVideo.value = false
  }
}

async function recordAlarmFeedback(alarm, expected) {
  if (!alarm?.id || recordingFeedback.value) {
    return
  }
  recordingFeedback.value = true
  try {
    await api.post(`/validation/feedback/alarms/${encodeURIComponent(alarm.id)}`, {
      expected,
      manifest_name: 'field-feedback',
    })
    ElMessage.success(expected ? '已纳入有效报警验证清单' : '已纳入误报验证清单')
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || '验证反馈保存失败')
  } finally {
    recordingFeedback.value = false
  }
}

function isDownloadableZipBlob(data, headers = {}) {
  const contentType = String(headers?.['content-type'] || data?.type || '').toLowerCase()
  return Boolean(
    data
      && typeof data.size === 'number'
      && data.size > 0
      && (!contentType || contentType.includes('zip') || contentType.includes('octet-stream'))
  )
}

async function downloadAlarmEvidencePackage(alarm) {
  if (!alarm?.id || downloadingEvidencePackage.value) {
    return
  }

  downloadingEvidencePackage.value = true

  try {
    const { data, headers } = await api.get(buildAlarmEvidencePackageUrl(alarm.id), {
      responseType: 'blob',
      timeout: EVIDENCE_PACKAGE_DOWNLOAD_TIMEOUT_MS,
    })
    if (!isDownloadableZipBlob(data, headers)) {
      throw new Error('invalid_evidence_package_response')
    }
    triggerBlobDownload({
      blob: data,
      filename: buildAlarmEvidencePackageFilename(alarm),
    })
    ElMessage.success(evidencePackageDownloadStartedMessage)
  } catch (error) {
    ElMessage.error(evidencePackageDownloadFailedMessage)
  } finally {
    downloadingEvidencePackage.value = false
  }
}

function openWorkOrder(workOrder) {
  router.push({ path: '/work-orders', query: { alarm_id: workOrder.alarm_id } })
}

function goAuditForAlarm(alarm = currentAlarm.value) {
  if (!alarm?.id) {
    ElMessage.warning(auditJumpFailedMessage)
    return
  }
  router.push({ path: '/audit', query: buildAlarmAuditRouteQuery(alarm.id) })
}

watch(
  () => [route.query.elevator_id, route.query.status, route.query.alarm_type, route.query.start_date, route.query.end_date],
  ([elevatorId, status, alarmType, startDate, endDate]) => {
    const normalized = normalizeAlarmListFilters({
      elevator_id: elevatorId,
      status,
      alarm_type: alarmType,
      start_date: startDate,
      end_date: endDate,
    })
    const normalizedDateRange = normalized.start_date && normalized.end_date
      ? [normalized.start_date, normalized.end_date]
      : []

    if (filterElevatorId.value !== normalized.elevator_id) {
      filterElevatorId.value = normalized.elevator_id
    }
    if (filterStatus.value !== normalized.status) {
      filterStatus.value = normalized.status
    }
    if (filterType.value !== normalized.alarm_type) {
      filterType.value = normalized.alarm_type
    }
    if (
      filterDateRange.value[0] !== normalizedDateRange[0]
      || filterDateRange.value[1] !== normalizedDateRange[1]
    ) {
      filterDateRange.value = normalizedDateRange
    }

    currentPage.value = 1
    void refreshData()
  },
  { immediate: true },
)

watch([filterElevatorId, filterStatus, filterType, filterDateRange], ([elevatorId, status, alarmType, dateRange]) => {
  const currentElevatorId = String(route.query.elevator_id || '').trim()
  const currentStatus = normalizeAlarmStatusFilter(route.query.status)
  const currentType = normalizeAlarmTypeFilter(route.query.alarm_type)
  const currentFilters = normalizeAlarmListFilters({
    start_date: route.query.start_date,
    end_date: route.query.end_date,
  })
  const nextStatus = normalizeAlarmStatusFilter(status)
  const nextElevatorId = String(elevatorId || '').trim()
  const nextType = normalizeAlarmTypeFilter(alarmType)
  const nextFilters = normalizeAlarmListFilters({
    start_date: dateRange?.[0],
    end_date: dateRange?.[1],
  })

  if (
    currentElevatorId === nextElevatorId
    && currentStatus === nextStatus
    && currentType === nextType
    && currentFilters.start_date === nextFilters.start_date
    && currentFilters.end_date === nextFilters.end_date
  ) {
    return
  }

  currentPage.value = 1
  router.replace({
    path: route.path,
    query: buildAlarmListRouteQuery(route.query, {
      status: nextStatus,
      alarmType: nextType,
      elevatorId: nextElevatorId,
      startDate: nextFilters.start_date,
      endDate: nextFilters.end_date,
    }),
  })
})

watch(trendDays, () => {
  if (filterDateRange.value.length === 2) {
    return
  }
  void loadTrend()
})
</script>

<style scoped>
.alarm-list {
  display: grid;
  gap: 12px;
  padding: 0;
}

.alarm-command-board {
  display: grid;
  grid-template-columns: minmax(0, 1.16fr) minmax(244px, 0.82fr) minmax(244px, 0.84fr);
  align-items: start;
  gap: 8px;
  min-width: 0;
}

.alarm-command-board__summary,
.alarm-command-board__queue,
.alarm-command-board__radar {
  position: relative;
  box-sizing: border-box;
  min-width: 0;
  overflow: hidden;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md);
  background: var(--admin-surface);
  box-shadow: var(--admin-shadow-sm);
}

.alarm-command-board__summary::before,
.alarm-command-board__queue::before,
.alarm-command-board__radar::before {
  position: absolute;
  top: 0;
  left: 0;
  width: 2px;
  height: 100%;
  background: var(--admin-accent);
  content: "";
}

.alarm-command-board__summary {
  display: grid;
  grid-template-columns: minmax(250px, 0.86fr) minmax(0, 1.14fr);
  align-items: start;
  gap: 10px;
  padding: 12px 12px 12px 16px;
}

.alarm-command-hero {
  display: grid;
  align-content: center;
  min-width: 0;
}

.alarm-command-copy {
  display: grid;
  gap: 4px;
  min-width: 0;
}

.alarm-command-copy span,
.alarm-board-title-row span,
.alarm-command-metric span,
.alarm-type-radar__item span {
  display: block;
  color: var(--admin-accent);
  font-size: 12px;
  font-weight: 700;
}

.alarm-command-copy strong {
  display: block;
  overflow: hidden;
  color: var(--admin-text);
  font-size: 19px;
  line-height: 1.18;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.alarm-command-copy p {
  display: -webkit-box;
  margin: 2px 0 0;
  overflow: hidden;
  color: var(--admin-muted);
  font-size: 12px;
  line-height: 1.5;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.alarm-command-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr)) !important;
  align-content: start !important;
  align-items: start !important;
  gap: 6px !important;
  min-width: 0;
}

.alarm-command-metric {
  position: relative;
  display: grid;
  grid-template-rows: auto auto;
  gap: 4px;
  min-width: 0;
  min-height: 50px !important;
  height: auto !important;
  overflow: hidden;
  padding: 7px 28px 7px 9px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  background: var(--admin-surface-raised);
}

.alarm-command-metric::after {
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

.alarm-command-metric.is-green::after {
  background: var(--admin-green);
}

.alarm-command-metric.is-amber::after {
  background: var(--admin-amber);
}

.alarm-command-metric.is-red::after {
  background: var(--admin-red);
}

.metric-inline-icon {
  display: none;
}

.alarm-command-metric strong {
  display: block;
  color: var(--admin-text);
  font-size: 17px;
  font-variant-numeric: tabular-nums;
  line-height: 1.12;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.alarm-command-metric small {
  display: block;
  min-width: 0;
  overflow: hidden;
  color: var(--admin-muted);
  font-size: 12px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.alarm-command-board__queue,
.alarm-command-board__radar {
  display: flex;
  flex-direction: column;
  padding: 12px 12px 12px 14px;
}

.alarm-board-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.alarm-board-title-row strong {
  color: var(--admin-text);
  font-size: 13px;
}

.alarm-priority-list,
.alarm-type-radar {
  display: grid;
  gap: 8px;
}

.alarm-priority-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  width: 100%;
  min-height: 32px;
  padding: 6px 9px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  color: var(--admin-text);
  background: var(--admin-surface-raised);
  cursor: pointer;
  transition: border-color 160ms ease, background 160ms ease;
}

.alarm-priority-item:hover {
  border-color: var(--admin-accent);
  background: var(--admin-accent-soft);
}

.alarm-priority-item span,
.alarm-priority-item strong {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.alarm-priority-item span {
  font-weight: 700;
}

.alarm-priority-item strong {
  flex: 0 0 auto;
  color: var(--admin-accent);
  font-size: 12px;
}

.alarm-priority-item.is-red strong {
  color: var(--admin-red);
}

.alarm-priority-item.is-amber strong {
  color: var(--admin-amber);
}

.alarm-priority-empty {
  display: grid;
  min-height: 54px;
  place-items: center;
  color: var(--admin-muted);
  font-size: 13px;
  text-align: center;
}

.alarm-type-radar__item {
  display: grid;
  grid-template-columns: 64px minmax(0, 1fr) 34px;
  align-items: center;
  gap: 9px;
  min-width: 0;
  padding: 6px 9px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  background: var(--admin-surface-raised);
}

.alarm-type-radar__item em {
  display: block;
  height: 6px;
  overflow: hidden;
  border-radius: 999px;
  background: color-mix(in srgb, var(--admin-muted) 18%, transparent);
}

.alarm-type-radar__item i {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--admin-accent);
  box-shadow: none;
}

.alarm-type-radar__item strong {
  color: var(--admin-text);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  text-align: right;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
}

.card-header small {
  display: block;
  margin-top: 4px;
  color: var(--admin-muted);
  font-size: 12px;
  font-weight: 400;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.date-filter-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base);
  background: var(--admin-surface-raised);
}

.date-filter-label {
  color: var(--admin-text-soft);
  font-size: 13px;
  font-weight: 600;
}

.date-preset-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.trend-section {
  margin-bottom: 16px;
}

.trend-summary-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  margin-bottom: 12px;
}

.trend-summary-card {
  position: relative;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base);
  padding: 10px 12px;
  overflow: hidden;
  background: var(--admin-surface-raised);
}

.trend-summary-label {
  color: var(--admin-muted);
  font-size: 12px;
}

.trend-summary-value {
  margin-top: 5px;
  color: var(--admin-text);
  font-size: 22px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.trend-summary-hint {
  display: none;
}

.trend-summary-card.tone-danger {
  border-color: color-mix(in srgb, var(--admin-red) 42%, var(--admin-line));
}

.trend-summary-card.tone-warning {
  border-color: color-mix(in srgb, var(--admin-amber) 42%, var(--admin-line));
}

.trend-summary-card.tone-success {
  border-color: color-mix(in srgb, var(--admin-green) 42%, var(--admin-line));
}

.trend-summary-card.tone-neutral {
  border-color: var(--admin-line);
}

.trend-report-grid {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(280px, 1fr);
  gap: 12px;
}

.trend-side {
  display: grid;
  gap: 12px;
}

.trend-panel {
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md);
  padding: 14px;
  background: var(--admin-surface-raised);
}

.trend-empty-insight {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-items: center;
  min-height: 38px;
  padding: 8px 12px;
  overflow: hidden;
  border: 1px dashed var(--admin-line-strong);
  border-radius: var(--radius-base);
  background: var(--admin-surface);
}

.trend-empty-insight::before {
  content: none;
}

.trend-empty-insight__mark {
  display: none;
}

.trend-empty-insight__copy strong {
  color: var(--admin-text-soft);
  font-size: 13px;
  font-weight: 700;
}

.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 12px;
}

.panel-title {
  color: var(--admin-text);
  font-size: 14px;
  font-weight: 600;
}

.panel-subtitle {
  margin-top: 4px;
  color: var(--admin-muted);
  font-size: 12px;
}

.trend-bars {
  display: grid;
  gap: 10px;
}

.trend-row {
  display: grid;
  grid-template-columns: 56px minmax(0, 1fr) 36px 148px;
  align-items: center;
  gap: 10px;
}

.trend-date,
.trend-total {
  color: var(--admin-text-soft);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.trend-total {
  text-align: right;
}

.trend-bar-track {
  position: relative;
  height: 10px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--admin-muted) 18%, transparent);
  overflow: hidden;
}

.trend-bar-fill {
  height: 100%;
  min-width: 0;
  border-radius: 999px;
  background: var(--admin-accent);
}

.trend-meta {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  color: var(--admin-muted);
  font-size: 12px;
}

.breakdown-list {
  display: grid;
  gap: 10px;
}

.breakdown-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  color: var(--admin-text-soft);
  font-size: 13px;
  line-height: 1.5;
}

.alarm-table-card :deep(.el-card__body) {
  padding: 14px;
}

.alarm-table-card {
  border-color: var(--admin-line);
  border-radius: var(--radius-md);
  box-shadow: var(--admin-shadow-sm);
}

.alarm-table-card :deep(.el-card__header) {
  padding: 12px 14px;
}

.alarm-table :deep(.el-table__row) {
  transition: background 160ms ease, box-shadow 160ms ease;
}

.alarm-table :deep(.el-table__row:hover) {
  box-shadow: inset 2px 0 0 var(--admin-accent);
}

.alarm-table :deep(td.el-table__cell) {
  padding: 7px 0;
}

.alarm-identity {
  display: grid;
  grid-template-columns: 12px minmax(0, 1fr);
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.alarm-identity__mark {
  width: 10px;
  height: 38px;
  border-radius: 999px;
  background: var(--admin-blue);
  box-shadow: none;
}

.alarm-identity__mark.is-green {
  background: var(--admin-green);
}

.alarm-identity__mark.is-amber {
  background: var(--admin-amber);
}

.alarm-identity__mark.is-red {
  background: var(--admin-red);
}

.alarm-identity strong,
.alarm-identity small,
.alarm-location-cell strong,
.alarm-location-cell small,
.alarm-time-cell strong,
.alarm-time-cell small,
.alarm-evidence-cell small {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.alarm-identity strong,
.alarm-location-cell strong,
.alarm-time-cell strong {
  display: block;
  color: var(--admin-text);
  font-weight: 800;
}

.alarm-identity small,
.alarm-location-cell small,
.alarm-time-cell small,
.alarm-evidence-cell small {
  display: block;
  margin-top: 4px;
  color: var(--admin-muted);
  font-size: 12px;
}

.alarm-location-cell,
.alarm-time-cell,
.alarm-state-cell,
.alarm-evidence-cell {
  display: grid;
  gap: 5px;
  justify-items: start;
  min-width: 0;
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

.alarm-evidence {
  display: grid;
  gap: 10px;
}

.alarm-voice-delivery {
  display: grid;
  gap: 10px;
}

.alarm-voice-delivery-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 16px;
}

.alarm-voice-delivery-item {
  display: grid;
  gap: 4px;
}

.alarm-voice-delivery-label {
  color: var(--admin-muted);
  font-size: 12px;
}

.alarm-voice-delivery-detail {
  color: var(--admin-text-soft);
  font-size: 13px;
  line-height: 1.5;
}

.alarm-evidence-image {
  max-width: 100%;
  max-height: 260px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base);
}

.alarm-evidence-video {
  width: min(100%, 560px);
  max-height: 320px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base);
}

.alarm-evidence-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.alarm-evidence-failure {
  color: var(--admin-red);
}

.work-order-inline {
  margin: 0 10px;
  color: var(--admin-text-soft);
}

.work-order-tag {
  margin-left: 8px;
}

@media (max-width: 1500px) {
  .alarm-command-board__summary {
    grid-template-columns: 1fr;
    align-items: start;
  }

  .alarm-command-hero {
    grid-template-columns: minmax(0, 1fr);
  }

  .alarm-command-metrics {
    align-content: start !important;
  }
}

@media (max-width: 1280px) {
  .alarm-command-board {
    grid-template-columns: 1fr;
  }

  .alarm-command-board__summary {
    grid-template-columns: 1fr;
  }

  .trend-summary-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .trend-report-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 768px) {
  .alarm-command-hero {
    grid-template-columns: minmax(0, 1fr);
  }

  .alarm-command-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
  }

  .alarm-command-metric {
    min-height: 50px !important;
  }

  .card-header {
    align-items: flex-start;
    flex-direction: column;
  }

  .trend-summary-grid {
    grid-template-columns: 1fr;
  }

  .trend-row {
    grid-template-columns: 52px minmax(0, 1fr) 32px;
  }

  .trend-meta {
    grid-column: 1 / -1;
    justify-content: flex-start;
    padding-left: 62px;
  }

  .alarm-voice-delivery-grid {
    grid-template-columns: 1fr;
  }
}
</style>
