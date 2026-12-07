<template>
  <div :class="['monitor-health-card', `monitor-health-card--${level}`, { compact: props.compact, loading: props.loading }]">
    <div class="monitor-health-card__header">
      <div class="monitor-health-card__headline">
        <div class="monitor-health-card__title-row">
          <span class="monitor-health-card__signal" aria-hidden="true"></span>
          <span class="monitor-health-card__title">{{ props.title }}</span>
          <el-tag size="small" :type="tagType">{{ levelLabel }}</el-tag>
        </div>
        <p class="monitor-health-card__summary">
          {{ healthSummary }}
        </p>
      </div>
      <slot name="header-extra" />
    </div>

    <div v-if="!props.compact" class="monitor-health-card__facts">
      <div
        v-for="item in factItems"
        :key="item.label"
        class="fact-item"
        :class="`is-${item.tone}`"
      >
        <span class="fact-label">{{ item.label }}</span>
        <span class="fact-value">{{ item.value }}</span>
        <small>{{ item.hint }}</small>
      </div>
    </div>

    <el-alert
      v-if="blockingReason"
      :title="`阻塞原因：${blockingReason}`"
      type="error"
      show-icon
      :closable="false"
      class="monitor-health-card__alert"
    />

    <div v-if="suggestedActions.length && !props.compact" class="monitor-health-card__guidance">
      <div class="guidance-title">建议动作</div>
      <div
        v-for="(action, index) in suggestedActions"
        :key="`${index}-${action}`"
        class="guidance-item"
      >
        <span>{{ index + 1 }}</span>
        <p>{{ action }}</p>
      </div>
    </div>

    <MonitorActionList
      :primary-action="primaryAction"
      :secondary-actions="secondaryActions"
      :compact="props.compact"
      @action="$emit('action', $event)"
    />
  </div>
</template>

<script setup>
import { computed } from 'vue'
import MonitorActionList from './MonitorActionList.vue'

const props = defineProps({
  title: {
    type: String,
    default: '监控健康状态',
  },
  model: {
    type: Object,
    default: null,
  },
  diagnostics: {
    type: Object,
    default: null,
  },
  compact: {
    type: Boolean,
    default: false,
  },
  loading: {
    type: Boolean,
    default: false,
  },
})

defineEmits(['action'])

const fallbackModel = {
  healthLevel: 'unknown',
  healthTitle: '状态待确认',
  healthSummary: '尚未获取现场诊断信息',
  blockingReason: '',
  primaryAction: { key: 'refresh-diagnostics', label: '刷新诊断' },
  secondaryActions: [],
  suggestedActions: [],
}

const resolvedModel = computed(() => props.model || fallbackModel)

const level = computed(() => resolvedModel.value.healthLevel || 'unknown')
const tagTypeMap = {
  healthy: 'success',
  attention: 'warning',
  critical: 'danger',
  unknown: 'info',
}
const levelLabelMap = {
  healthy: '正常',
  attention: '关注',
  critical: '故障',
  unknown: '未知',
}

const tagType = computed(() => tagTypeMap[level.value] || 'info')
const levelLabel = computed(() => levelLabelMap[level.value] || '未知')
const healthSummary = computed(() => resolvedModel.value.healthSummary || resolvedModel.value.healthTitle || '状态待确认')
const blockingReason = computed(() => resolvedModel.value.blockingReason || '')
const primaryAction = computed(() => resolvedModel.value.primaryAction || null)
const secondaryActions = computed(() => resolvedModel.value.secondaryActions || [])
const suggestedActions = computed(() => resolvedModel.value.suggestedActions || [])
const factItems = computed(() => [
  {
    label: '困人有效计时',
    value: `${Number(props.diagnostics?.safetyState?.trap_timer ?? 0).toFixed(1)} 秒`,
    hint: props.diagnostics?.safetyState?.timer_pause_reason
      ? `暂停：${reasonText(props.diagnostics.safetyState.timer_pause_reason)}`
      : `最近清零：${reasonText(props.diagnostics?.safetyState?.timer_reset_reason)}`,
    tone: 'blue',
  },
  {
    label: '轿厢运行复核',
    value: props.diagnostics?.runningEvidence?.confirmed ? '确认运行，计时暂停' : '未确认运行',
    hint: props.diagnostics?.runningReadiness?.blockers?.includes('floor_image_quality_insufficient') ? '楼层区原图过小或细节不足，先改善码流与标定'
      : props.diagnostics?.runningEvidence?.configured ? '当前为画面变化辅助，尚无数字OCR；需真实运行负例'
      : '未配置可靠运行证据，需人工复核长时间关门',
    tone: props.diagnostics?.runningEvidence?.configured ? 'blue' : 'amber',
  },
  {
    label: '固定区域诊断',
    value: props.diagnostics?.runningEvidence?.configured_region_count
      ? `${props.diagnostics.runningEvidence.eligible_region_count ?? 0}/${props.diagnostics.runningEvidence.configured_region_count} 合格`
      : '未配置运动ROI',
    hint: '仅作辅助；轿厢固定表面光流不能独立证明升降',
    tone: 'amber',
  },
  {
    label: '人员连续性',
    value: props.diagnostics?.personContinuity?.held ? '短时保持，计时暂停'
      : props.diagnostics?.personContinuity?.confirmed ? '已确认有人' : '等待确认',
    hint: '保持最长3秒；保持不作为新增检测人数',
    tone: 'blue',
  },
  {
    label: '空门口参考',
    value: props.diagnostics?.doorway?.baseline_verified ? '已采集' : '待采集',
    hint: '可见静止异物检测需先确认空门口',
    tone: props.diagnostics?.doorway?.baseline_verified ? 'green' : 'amber',
  },
  {
    label: '关门失败证据',
    value: `${props.diagnostics?.failedClosure?.failed_closure_count ?? 0} 次`,
    hint: '按失败重开序列判断，未识别异物种类',
    tone: 'blue',
  },
  {
    label: '监控实例',
    value: props.diagnostics?.monitorPresent ? '已创建' : '未创建',
    hint: props.diagnostics ? '实例状态' : '等待诊断',
    tone: props.diagnostics?.monitorPresent ? 'green' : 'amber',
  },
  {
    label: '视频连接',
    value: props.diagnostics?.isConnected ? '已连接' : '未连接',
    hint: props.diagnostics?.isConnected ? '取流正常' : '等待取流',
    tone: props.diagnostics?.isConnected ? 'green' : 'amber',
  },
  {
    label: '最新画面',
    value: props.diagnostics?.latestFrameAvailable ? '可用' : '不可用',
    hint: props.diagnostics?.latestFrameAvailable ? '可抓拍留档' : '待恢复',
    tone: props.diagnostics?.latestFrameAvailable ? 'green' : 'red',
  },
  {
    label: '帧率',
    value: props.diagnostics?.fps ?? 0,
    hint: props.diagnostics?.lastFrameAgeSeconds != null ? `延迟 ${props.diagnostics.lastFrameAgeSeconds} 秒` : '实时采样',
    tone: Number(props.diagnostics?.fps || 0) > 0 ? 'green' : 'blue',
  },
])

function reasonText(reason) {
  return ({ door_opened: '门可靠打开', people_left_confirmed: '持续确认无人',
    occupancy_evidence_lost: '人员证据失效', cabin_running_confirmed: '确认轿厢运行',
    stopped_reconfirmation_pending: '停止后重新确认', person_temporarily_held: '姿势变化短时保持',
    person_reconfirmation_pending: '重新确认人员，保留计时',
    occupancy_evidence_invalid: '人员证据不可用', door_opening: '门正在打开',
    alarm_evidence_unavailable: '报警后证据失效，保留原报警计时',
    door_closing: '门正在关闭', door_unknown: '门状态不明', door_evidence_invalid: '门证据不可用' })[reason] || reason || '无'
}
</script>

<style scoped>
.monitor-health-card {
  position: relative;
  display: grid;
  gap: 12px;
  min-width: 0;
  overflow: hidden;
  padding: 15px 15px 14px 18px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md);
  background:
    radial-gradient(circle at 92% 8%, var(--admin-accent-soft), transparent 28%),
    var(--admin-surface);
  box-shadow: var(--admin-shadow-sm);
}

.monitor-health-card::before {
  position: absolute;
  inset: 0 auto 0 0;
  width: 3px;
  background: linear-gradient(180deg, var(--admin-accent), var(--admin-blue), transparent);
  content: "";
}

.monitor-health-card--healthy {
  border-color: color-mix(in srgb, var(--admin-green) 36%, var(--admin-line));
}

.monitor-health-card--attention {
  border-color: color-mix(in srgb, var(--admin-amber) 42%, var(--admin-line));
}

.monitor-health-card--critical {
  border-color: color-mix(in srgb, var(--admin-red) 42%, var(--admin-line));
}

.monitor-health-card--unknown {
  border-color: var(--admin-line);
}

.monitor-health-card.compact {
  gap: 10px;
  padding: 14px;
}

.monitor-health-card.loading {
  opacity: 0.72;
}

.monitor-health-card__header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  min-width: 0;
}

.monitor-health-card__headline {
  min-width: 0;
}

.monitor-health-card__title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.monitor-health-card__signal {
  flex: 0 0 auto;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--admin-accent);
  box-shadow: 0 0 12px color-mix(in srgb, var(--admin-accent) 45%, transparent);
}

.monitor-health-card--healthy .monitor-health-card__signal {
  background: var(--admin-green);
}

.monitor-health-card--attention .monitor-health-card__signal {
  background: var(--admin-amber);
}

.monitor-health-card--critical .monitor-health-card__signal {
  background: var(--admin-red);
}

.monitor-health-card__title {
  overflow: hidden;
  min-width: 0;
  color: var(--admin-text);
  font-size: 14px;
  font-weight: 800;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.monitor-health-card__summary {
  margin-top: 6px;
  color: var(--admin-text-soft);
  font-size: 13px;
  line-height: 1.58;
}

.monitor-health-card__facts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 9px;
}

.fact-item {
  position: relative;
  min-width: 0;
  padding: 10px 12px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  background: var(--admin-surface-raised);
}

.fact-item::after {
  position: absolute;
  top: 11px;
  right: 11px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--admin-blue);
  box-shadow: 0 0 10px color-mix(in srgb, var(--admin-blue) 36%, transparent);
  content: "";
}

.fact-item.is-green::after {
  background: var(--admin-green);
}

.fact-item.is-amber::after {
  background: var(--admin-amber);
}

.fact-item.is-red::after {
  background: var(--admin-red);
}

.fact-label {
  display: block;
  color: var(--admin-accent);
  font-size: 12px;
  font-weight: 800;
}

.fact-value {
  display: block;
  margin-top: 7px;
  overflow: hidden;
  color: var(--admin-text);
  font-size: 18px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
  line-height: 1.08;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.fact-item small {
  display: block;
  margin-top: 6px;
  overflow: hidden;
  color: var(--admin-muted);
  font-size: 12px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.monitor-health-card__alert {
  margin: 0;
}

.monitor-health-card__guidance {
  display: grid;
  gap: 6px;
  padding: 12px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  background: var(--admin-surface-raised);
}

.guidance-title {
  color: var(--admin-text);
  font-size: 12px;
  font-weight: 800;
}

.guidance-item {
  display: grid;
  grid-template-columns: 22px minmax(0, 1fr);
  gap: 8px;
  align-items: start;
  color: var(--admin-text-soft);
  line-height: 1.5;
  font-size: 13px;
}

.guidance-item span {
  display: grid;
  width: 20px;
  height: 20px;
  border-radius: var(--radius-sm);
  color: var(--admin-accent-contrast);
  font-size: 12px;
  font-weight: 800;
  background: var(--admin-accent);
  place-items: center;
}

.guidance-item p {
  min-width: 0;
  margin: 0;
}

@media (max-width: 640px) {
  .monitor-health-card__facts {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
