<template>
  <ScreenFrame
    class="dashboard-screen-frame"
    :data-screen-skin="screenSkin"
    :data-perf-lite="perfLiteMode ? 'true' : 'false'"
    title="电梯安全监控平台"
  >
    <template #left>
      <div class="screen-clock-card" :aria-label="`当前时间 ${currentFullDateLabel} ${currentTimeLabel}`">
        <div class="screen-clock-card__ring">
          <span>{{ currentDayNumber }}</span>
          <small>{{ currentMonthLabel }}</small>
        </div>
        <div class="screen-clock-card__body">
          <div class="screen-clock-card__top">
            <span>{{ currentWeekdayLabel }}</span>
            <strong>{{ currentTimeLabel }}</strong>
          </div>
          <div class="screen-clock-card__date">
            <span>{{ currentFullDateLabel }}</span>
            <em>第 {{ currentDayOfYear }} 天</em>
          </div>
          <div class="screen-clock-card__footer">
            <div class="screen-clock-card__status">
              <i></i>
              <span>{{ dashboardClockStatus }}</span>
            </div>
            <div class="screen-clock-card__shift">{{ dashboardClockShift }}</div>
          </div>
        </div>
      </div>
    </template>
    <template #actions>
      <div v-if="isBackendReconnecting" class="screen-backend-reconnect" role="status" aria-live="polite">
        <span></span>
        <strong>后端未就绪/不可用</strong>
        <em>{{ backendReconnectHint }}</em>
      </div>
      <button
        type="button"
        class="screen-skin-toggle"
        :aria-pressed="perfLiteMode"
        title="切换精简动效以降低显卡占用"
        @click="togglePerfLiteMode"
      >
        {{ perfLiteMode ? '精简动效' : '完整动效' }}
      </button>
      <button
        type="button"
        class="screen-skin-toggle"
        :aria-pressed="screenSkin === 'shaft'"
        :title="screenSkinToggleLabel"
        @click="toggleScreenSkin"
      >
        {{ screenSkinToggleLabel }}
      </button>
      <el-button size="small" plain @click="toggleScreenFullscreen">
        {{ isScreenFullscreen ? '退出全屏' : '全屏' }}
      </el-button>
      <el-button size="small" type="primary" @click="router.push('/elevators')">管理后台</el-button>
    </template>

    <div class="dashboard-screen">
      <aside class="screen-column screen-column--left">
        <div class="screen-tabs">
          <button
            v-for="tab in leftTabs"
            :key="tab.key"
            type="button"
            :class="{ active: leftMode === tab.key }"
            @click="leftMode = tab.key"
          >
            {{ tab.label }}
          </button>
        </div>

        <Transition name="screen-panel-swap" mode="out-in">
          <TechPanel v-if="leftMode === 'devices'" key="devices" title="设备目录" eyebrow="设备接入" class="device-directory-panel">
            <div class="device-directory-tools">
              <el-input v-model="deviceKeyword" class="device-search" size="small" placeholder="搜索设备、楼栋、单元或位置" clearable />
              <div class="device-filter-tabs" role="tablist" aria-label="设备状态筛选">
                <button
                  v-for="option in deviceStatusOptions"
                  :key="option.key"
                  type="button"
                  :class="{ active: deviceStatusFilter === option.key }"
                  role="tab"
                  :aria-selected="deviceStatusFilter === option.key"
                  @click="deviceStatusFilter = option.key"
                >
                  <span>{{ option.label }}</span>
                  <b>{{ option.count }}</b>
                </button>
              </div>
            </div>
            <div class="device-directory-summary">
              <span>{{ deviceDirectorySummary.label }}</span>
              <strong>{{ deviceDirectorySummary.value }}</strong>
            </div>
            <div v-if="deviceDirectoryGroups.length" class="device-tree">
              <section
                v-for="building in deviceDirectoryGroups"
                :key="building.key"
                class="device-tree__building"
              >
                <button
                  type="button"
                  class="device-tree__group"
                  :class="{ collapsed: !isDeviceGroupOpen(building.key) }"
                  :aria-expanded="isDeviceGroupOpen(building.key)"
                  @click="toggleDeviceGroup(building.key)"
                >
                  <span class="device-tree__chevron" aria-hidden="true"></span>
                  <strong>{{ building.label }}</strong>
                  <em>{{ building.onlineCount }}/{{ building.total }} 在线</em>
                  <b v-if="building.alarmCount">{{ building.alarmCount }} 告警</b>
                </button>
                <div v-if="isDeviceGroupOpen(building.key)" class="device-tree__units">
                  <div
                    v-for="unit in building.units"
                    :key="unit.key"
                    class="device-tree__unit"
                  >
                    <button
                      type="button"
                      class="device-tree__unit-head"
                      :class="{ collapsed: !isDeviceGroupOpen(unit.key) }"
                      :aria-expanded="isDeviceGroupOpen(unit.key)"
                      @click="toggleDeviceGroup(unit.key)"
                    >
                      <span class="device-tree__chevron" aria-hidden="true"></span>
                      <strong>{{ unit.label }}</strong>
                      <em>{{ unit.onlineCount }}/{{ unit.total }}</em>
                      <b v-if="unit.alarmCount">{{ unit.alarmCount }} 告警</b>
                    </button>
                    <div v-if="isDeviceGroupOpen(unit.key)" class="device-tree__rows">
                      <button
                        v-for="elevator in unit.devices"
                        :key="elevator.id"
                        type="button"
                        class="device-row"
                        :class="[
                          { active: featuredElevator?.id === elevator.id },
                          `is-${getDeviceVisualTone(elevator)}`,
                          `is-directory-${elevator.directoryStatus}`,
                        ]"
                        @click="focusElevator(elevator)"
                      >
                        <span class="device-row__art" aria-hidden="true">
                          <span class="device-row__dot"></span>
                        </span>
                        <span class="device-row__body">
                          <span class="device-row__top">
                            <strong class="device-row__name">{{ getDisplayElevatorName(elevator) }}</strong>
                            <b>{{ elevator.directoryStatusLabel }}</b>
                          </span>
                          <span class="device-row__meta">
                            <em>{{ getElevatorLocation(elevator) }}</em>
                            <i>{{ getDeviceAccessHint(elevator) }}</i>
                          </span>
                          <span class="device-row__signal" aria-hidden="true"></span>
                        </span>
                      </button>
                    </div>
                  </div>
                </div>
              </section>
            </div>
            <div v-else class="device-empty-state">
              <strong>暂无匹配设备</strong>
              <span>可切换状态或清空搜索条件</span>
            </div>
          </TechPanel>

          <TechPanel v-else-if="leftMode === 'analysis'" key="analysis" title="智能分析" eyebrow="算法研判" class="analysis-panel">
            <div class="analysis-summary">
              <span>当前设备</span>
              <strong>{{ featuredElevator ? getDisplayElevatorName(featuredElevator) : '未选择' }}</strong>
            </div>
            <div class="analysis-list">
              <button
                v-for="item in analysisCards"
                :key="item.key"
                type="button"
                class="analysis-card"
                :class="`is-${item.tone}`"
                :aria-label="item.ariaLabel"
                @click="item.action"
              >
                <span class="analysis-card__icon" :class="`is-${item.tone}`" aria-hidden="true">
                  <component :is="item.iconComponent" :size="18" :stroke-width="1.9" />
                </span>
                <div class="analysis-card__body">
                  <div class="analysis-card__head">
                    <strong>{{ item.name }}</strong>
                    <em>{{ item.status }}</em>
                  </div>
                  <div class="analysis-card__meta">
                    <span>{{ item.metricLabel }}</span>
                    <strong>{{ item.metricValue }}</strong>
                  </div>
                  <small>{{ item.actionLabel }}</small>
                </div>
              </button>
            </div>
          </TechPanel>

          <TechPanel v-else key="triggers" title="预警触发" eyebrow="预警规则" class="trigger-panel">
            <div class="trigger-radar" :class="`is-${triggerRadarState.tone}`">
              <span class="trigger-radar__core" aria-hidden="true">
                <i></i>
              </span>
              <div class="trigger-radar__body">
                <span>规则雷达</span>
                <strong>{{ triggerRadarState.label }}</strong>
                <em>{{ triggerRadarState.detail }}</em>
              </div>
            </div>
            <div class="trigger-list">
              <button
                v-for="item in triggerRows"
                :key="item.label"
                type="button"
                class="trigger-row"
                :class="`is-${item.tone}`"
                @click="item.action"
              >
                <span class="trigger-row__signal" aria-hidden="true"><i></i></span>
                <span class="trigger-row__body">
                  <span>{{ item.label }}</span>
                  <em>{{ item.hint }}</em>
                </span>
                <strong>{{ item.value }}</strong>
                <span class="trigger-row__bar" :style="{ '--level': item.level }" aria-hidden="true"></span>
              </button>
            </div>
          </TechPanel>
        </Transition>

        <div class="left-metrics">
          <MetricTile label="设备总数" :value="elevatorStore.elevators.length" hint="已接入电梯">
            <template #backdrop><TelemetryFx kind="metric-shield" /></template>
          </MetricTile>
          <MetricTile label="运行中" :value="elevatorStore.runningCount" tone="green" hint="实时拉流">
            <template #backdrop><TelemetryFx kind="metric-radar" /></template>
          </MetricTile>
          <MetricTile label="待处理" :value="alarmStore.pendingCount" tone="red" hint="告警">
            <template #backdrop><TelemetryFx kind="metric-ecg" /></template>
          </MetricTile>
        </div>
      </aside>

      <section class="screen-center">
        <div class="video-toolbar">
          <div>
            <strong>实时监控</strong>
            <span>{{ featuredElevator ? getDisplayElevatorName(featuredElevator) : '暂无主视频' }}</span>
          </div>
          <div class="time-slices" role="group" aria-label="分屏布局">
            <button
              v-for="slice in timeSlices"
              :key="slice.value"
              type="button"
              class="split-mode-button"
              :class="{ active: activeSlice === slice.value }"
              :aria-pressed="activeSlice === slice.value"
              :title="`切换到${slice.value}`"
              @click="activeSlice = slice.value"
            >
              <span
                class="split-mode-icon"
                :style="{ '--split-grid': slice.grid }"
                aria-hidden="true"
              >
                <i v-for="cell in slice.cells" :key="cell"></i>
              </span>
              <span class="split-mode-label">
                <strong>{{ slice.count }}</strong>
                <em>分屏</em>
              </span>
            </button>
          </div>
        </div>

        <div class="main-video">
          <div v-if="isMultiSplit" class="video-wall" :class="activeWallClass">
            <button
              v-for="slot in videoWallSlots"
              :key="slot.key"
              type="button"
              class="video-wall__tile"
              :class="{ 'is-empty': !slot.elevator, active: slot.elevator?.id === featuredElevator?.id }"
              @click="handleVideoSlotClick(slot)"
            >
              <template v-if="slot.elevator">
                <img
                  v-if="dashboardVisible && shouldShowSnapshot(slot.elevator.id)"
                  :src="getSnapshotUrl(slot.elevator.id, 640, 78)"
                  alt="分屏监控画面"
                  @load="handleSnapshotLoad(slot.elevator.id)"
                  @error="handleSnapshotError(slot.elevator.id)"
                />
                <div
                  v-else
                  class="video-wall-offline"
                  :class="`is-${slot.offlineView?.healthLevel || 'unknown'}`"
                >
                  <span>{{ slot.offlineView?.badgeLabel || '等待诊断' }}</span>
                  <strong>{{ slot.offlineView?.title || '现场联调离线态' }}</strong>
                  <small>{{ slot.offlineView?.compactStreamLabel || '等待取流状态' }}</small>
                  <em>{{ getPrimaryDifferenceHint(slot.offlineView) }}</em>
                </div>
                <span class="video-wall__caption">
                  <StatusPill
                    :tone="slot.elevator.is_online ? 'green' : 'amber'"
                    :label="slot.elevator.is_online ? '在线' : '离线'"
                  />
                  <strong>{{ getDisplayElevatorName(slot.elevator) }}</strong>
                </span>
              </template>
              <template v-else>
                <span class="video-wall__add">+</span>
                <strong>待接入通道 {{ slot.index + 1 }}</strong>
              </template>
            </button>
          </div>

          <template v-else-if="featuredElevator">
            <img
              v-if="dashboardVisible && shouldShowSnapshot(featuredElevator.id)"
              :src="getFeaturedVideoUrl(featuredElevator.id)"
              alt="主监控画面"
              @load="handleFeaturedVideoLoad(featuredElevator.id)"
              @error="handleFeaturedVideoError(featuredElevator.id)"
            />
            <div
              v-else
              class="video-offline-panel"
              :class="`is-${featuredOfflineView?.healthLevel || 'unknown'}`"
            >
              <div class="video-offline-panel__header">
                <div class="video-offline-panel__icon">
                  <el-icon :size="28"><VideoPause /></el-icon>
                </div>
                <div>
                  <span class="video-offline-panel__badge">
                    {{ featuredOfflineView?.badgeLabel || '等待诊断' }} · {{ getDisplayElevatorName(featuredElevator) }}
                  </span>
                  <strong>{{ featuredOfflineView?.title || '现场联调离线态' }}</strong>
                  <p>{{ featuredOfflineView?.summary || '等待取流诊断返回。' }}</p>
                </div>
              </div>

              <div class="offline-facts">
                <span
                  v-for="item in featuredOfflineView?.factItems || []"
                  :key="item.label"
                  :class="`is-${item.tone}`"
                >
                  <small>{{ item.label }}</small>
                  <strong>{{ item.value }}</strong>
                </span>
              </div>

              <div class="offline-workbench">
                <div class="offline-block offline-block--diagnostics">
                  <div class="offline-block__title">关键诊断</div>
                  <div class="offline-stream-grid">
                    <span
                      v-for="item in featuredOfflineView?.streamRows || []"
                      :key="item.label"
                      :class="`is-${item.tone}`"
                    >
                      <small>{{ item.label }}</small>
                      <strong>{{ item.value }}</strong>
                    </span>
                  </div>
                </div>

                <div class="offline-block offline-block--next">
                  <div class="offline-block__title">下一步</div>
                  <div class="offline-guidance">
                    <p
                      v-for="(item, index) in featuredOfflineView?.suggestedActions || []"
                      :key="`${index}-${item}`"
                    >
                      <b>{{ index + 1 }}</b>
                      <span>{{ item }}</span>
                    </p>
                  </div>
                  <div class="offline-action-row">
                    <button
                      v-for="action in featuredOfflineView?.actionItems || []"
                      :key="action.key"
                      type="button"
                      @click.stop="handleOfflineAction(action.key, featuredElevator)"
                    >
                      {{ action.label }}
                    </button>
                  </div>
                </div>
              </div>
            </div>
            <div v-if="shouldShowSnapshot(featuredElevator.id)" class="video-caption">
              <StatusPill :tone="featuredElevator.is_online ? 'green' : 'amber'" :label="featuredElevator.is_online ? '主视频在线' : '主视频离线'" />
              <span>{{ getElevatorLocation(featuredElevator) }}</span>
            </div>
          </template>
          <button v-else type="button" class="empty-video" @click="openElevatorList">
            <span class="empty-video__door empty-video__door--left" aria-hidden="true"></span>
            <span class="empty-video__door empty-video__door--right" aria-hidden="true"></span>
            <el-icon :size="52"><Plus /></el-icon>
            <span>添加电梯设备</span>
          </button>
        </div>

        <div class="screen-command-strip">
          <button
            v-for="item in commandItems"
            :key="item.key"
            type="button"
            @click="item.action"
          >
            <span>{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
          </button>
        </div>

        <section class="screen-visual-deck" aria-label="运行态势可视化">
          <button type="button" class="visual-card visual-card--alarm" @click="router.push('/alarms')">
            <TelemetryFx kind="card-alarm" />
            <span class="visual-card__scan"></span>
            <div class="visual-card__head">
              <span>告警热度</span>
              <strong>{{ screenVisualMetrics.alarmHeat.total7Days }} 次</strong>
            </div>
            <svg class="visual-sparkline" viewBox="0 0 240 76" preserveAspectRatio="none" aria-hidden="true">
              <polyline class="visual-sparkline__base" points="10,66 230,66" />
              <polyline class="visual-sparkline__line" :points="screenVisualMetrics.alarmHeat.sparklinePoints" />
              <polyline class="visual-sparkline__flow" :points="screenVisualMetrics.alarmHeat.sparklinePoints" />
              <circle
                v-for="(dot, index) in screenVisualMetrics.alarmHeat.sparklineDots"
                :key="`alarm-dot-${index}`"
                :cx="dot.x"
                :cy="dot.y"
                r="2.8"
              />
            </svg>
            <div class="visual-axis">
              <span
                v-for="item in screenVisualMetrics.alarmHeat.series"
                :key="item.date"
              >
                {{ item.label }}
              </span>
            </div>
            <div class="visual-card__foot">
              <span>今日 {{ screenVisualMetrics.alarmHeat.todayCount }}</span>
              <span>未闭合 {{ screenVisualMetrics.alarmHeat.pendingCount }}</span>
              <span>峰值 {{ screenVisualMetrics.alarmHeat.peakLabel }}</span>
            </div>
          </button>

          <button type="button" class="visual-card visual-card--loop" @click="router.push('/work-orders')">
            <TelemetryFx kind="card-loop" />
            <span class="visual-card__scan"></span>
            <div class="visual-card__head">
              <span>处置闭环</span>
              <strong>{{ screenVisualMetrics.workOrderLoop.closureRateLabel }}</strong>
            </div>
            <div
              class="visual-ring"
              :style="{ '--arc': `${screenVisualMetrics.workOrderLoop.closureArcDeg}deg` }"
            >
              <strong>{{ screenVisualMetrics.workOrderLoop.closureRateLabel }}</strong>
              <span>闭环率</span>
            </div>
            <div class="visual-mini-stats">
              <span>待闭环 <b>{{ screenVisualMetrics.workOrderLoop.open }}</b></span>
              <span>超时 <b>{{ screenVisualMetrics.workOrderLoop.overdue }}</b></span>
              <span>已闭合 <b>{{ screenVisualMetrics.workOrderLoop.closed }}</b></span>
            </div>
          </button>

          <button type="button" class="visual-card visual-card--access" @click="router.push('/elevators')">
            <TelemetryFx kind="card-access" />
            <span class="visual-card__scan"></span>
            <div class="visual-card__head">
              <span>设备接入</span>
              <strong>{{ screenVisualMetrics.deviceAccess.runningRatioLabel }}</strong>
            </div>
            <div
              class="visual-ring visual-ring--cyan"
              :style="{ '--arc': `${screenVisualMetrics.deviceAccess.runningArcDeg}deg` }"
            >
              <strong>{{ screenVisualMetrics.deviceAccess.runningRateLabel }}</strong>
              <span>在线率</span>
            </div>
            <div class="channel-slots">
              <i
                v-for="slot in screenVisualMetrics.deviceAccess.channelSlots"
                :key="slot.key"
                :class="`is-${slot.tone}`"
                :title="slot.label"
              ></i>
            </div>
            <div class="visual-card__foot">
              <span>离线 {{ screenVisualMetrics.deviceAccess.offline }}</span>
              <span>取流 {{ screenVisualMetrics.deviceAccess.connected }}/{{ screenVisualMetrics.deviceAccess.total }}</span>
              <span>差异 {{ screenVisualMetrics.deviceAccess.stateMismatch }}</span>
              <span v-if="screenVisualMetrics.deviceAccess.unsupportedStreams">不支持 {{ screenVisualMetrics.deviceAccess.unsupportedStreams }}</span>
            </div>
          </button>

          <button type="button" class="visual-card visual-card--flow" @click="router.push('/work-orders')">
            <TelemetryFx kind="card-flow" />
            <span class="visual-card__scan"></span>
            <div class="visual-card__head">
              <span>工单流转</span>
              <strong>{{ screenVisualMetrics.workOrderFlow.resolvedTotal }} 已闭合</strong>
            </div>
            <div class="flow-bars">
              <span
                v-for="item in screenVisualMetrics.workOrderFlow.series"
                :key="item.date"
              >
                <i
                  class="is-created"
                  :style="{ height: getVisualBarHeight(item.createdCount, screenVisualMetrics.workOrderFlow.maxDailyTotal) }"
                ></i>
                <i
                  class="is-resolved"
                  :style="{ height: getVisualBarHeight(item.resolvedCount, screenVisualMetrics.workOrderFlow.maxDailyTotal) }"
                ></i>
                <em>{{ item.label }}</em>
              </span>
            </div>
            <div class="visual-card__foot">
              <span>新建 {{ screenVisualMetrics.workOrderFlow.createdTotal }}</span>
              <span>催办 {{ screenVisualMetrics.workOrderFlow.remindedTotal }}</span>
            </div>
          </button>
        </section>

      </section>

      <aside class="screen-column screen-column--right">
        <TechPanel title="告警记录" eyebrow="告警中心">
          <div class="alarm-summary">
            <strong>今日告警 {{ alarmStore.todayCount }} 次</strong>
            <span>待处理 {{ alarmStore.pendingCount }} 次</span>
          </div>
          <div class="screen-alarm-list">
            <button
              v-for="alarm in recentAlarms"
              :key="alarm.id"
              type="button"
              :class="['screen-alarm-row', `is-${getAlarmVisualTone(alarm)}`]"
              @click="openAlarm(alarm)"
            >
              <span class="screen-alarm-row__art" aria-hidden="true">
                <span class="screen-alarm-row__icon">!</span>
              </span>
              <span class="screen-alarm-row__body">
                <span class="screen-alarm-row__meta">
                  <small>{{ getAlarmSourceLabel(alarm) }}</small>
                  <b>{{ getAlarmStatusText(alarm.status) }}</b>
                </span>
                <strong>{{ getAlarmTypeText(alarm.alarm_type) }}</strong>
                <span class="screen-alarm-row__foot">
                  <em>{{ formatTime(alarm.occurred_at) }}</em>
                  <i>{{ getAlarmActionHint(alarm) }}</i>
                </span>
                <span class="screen-alarm-row__signal" aria-hidden="true"></span>
              </span>
            </button>
            <button v-if="recentAlarms.length === 0" type="button" class="screen-empty-row" @click="router.push('/alarms')">
              暂无告警记录
            </button>
          </div>
        </TechPanel>

        <TechPanel title="工单态势" eyebrow="处置闭环">
          <div class="work-order-radar">
            <div>
              <strong>{{ workOrderSnapshot.openCount }}</strong>
              <span>当前待闭环</span>
            </div>
            <div>
              <strong>{{ workOrderSnapshot.closureRate }}</strong>
              <span>闭环率</span>
            </div>
          </div>
          <div class="trend-bars">
            <button
              v-for="item in workOrderTrendReport.series.slice(-5)"
              :key="item.date"
              type="button"
              @click="openWorkOrderTrendDay(item.date)"
            >
              <span>{{ item.label }}</span>
              <i :style="{ height: getTrendBarHeight(item.totalActivity, workOrderTrendReport.maxDailyTotal) }"></i>
            </button>
          </div>
        </TechPanel>
      </aside>
    </div>
  </ScreenFrame>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  Plus,
  VideoPause,
} from '@element-plus/icons-vue'
import {
  Frame,
  Radio,
  ScanEye,
} from '@lucide/vue'

import MetricTile from '../components/MetricTile.vue'
import ScreenFrame from '../components/ScreenFrame.vue'
import StatusPill from '../components/StatusPill.vue'
import TechPanel from '../components/TechPanel.vue'
import TelemetryFx from '../components/TelemetryFx.vue'
import '../styles/screen-skin-shaft.css'
import '../styles/screen-skin-classic-motion.css'
import '../styles/screen-skin-shaft-motion.css'
import { useAlarmStore } from '../stores/alarm'
import { useElevatorStore } from '../stores/elevator'
import { useWorkOrderStore } from '../stores/workOrder'
import {
  buildDashboardSnapshotUrl,
  buildElevatorLivePreviewUrl,
  createSnapshotBackoffController,
} from '../utils/dashboardSnapshot'
import {
  buildDashboardVisualMetrics,
  getShanghaiDayStartMs,
} from '../utils/dashboardVisuals'
import {
  buildMonitorOfflineViewModel,
  formatAIVisionState,
  formatAIVisionStatus,
  formatAIVisionTargets,
  localizeDiagnosticText,
} from '../utils/monitorDiagnostics'
import { getOnboardingRoiChecklist } from '../utils/elevatorOnboarding'
import {
  DEVICE_DIRECTORY_FILTERS,
  buildDeviceDirectory,
} from '../utils/deviceDirectory'
import {
  formatEntityName,
  formatLocationLabel,
  localizeStatusCode,
} from '../utils/chineseDisplay'
import {
  buildWorkOrderDashboardSnapshot,
  buildWorkOrderDashboardTrendReport,
  buildWorkOrderListRouteQuery,
  buildWorkOrderTrendDayRouteQuery,
} from '../utils/workOrderFollowup'
import {
  createDashboardPoller,
  refreshDashboardLiveData,
  useDashboardBackendConnection,
} from '../utils/dashboardRefresh'

const router = useRouter()
const elevatorStore = useElevatorStore()
const alarmStore = useAlarmStore()
const workOrderStore = useWorkOrderStore()
const backendConnection = useDashboardBackendConnection()

const initialNowMs = Date.now()
const nowTick = ref(initialNowMs)
const visualMetricsDayTick = ref(getShanghaiDayStartMs(initialNowMs) ?? initialNowMs)
const snapshotTick = ref(Date.now())
const featuredLiveToken = ref(Date.now())
const featuredLiveFallback = ref(false)
const selectedElevatorId = ref('')
const leftMode = ref('devices')
const deviceKeyword = ref('')
const deviceStatusFilter = ref('all')
const collapsedDeviceGroups = ref({})
const activeSlice = ref('1分屏')
const isScreenFullscreen = ref(typeof document !== 'undefined' ? Boolean(document.fullscreenElement) : false)
const SCREEN_SKIN_STORAGE_KEY = 'elevator-monitor:screen-skin'

function readScreenSkin() {
  try {
    return localStorage.getItem(SCREEN_SKIN_STORAGE_KEY) === 'classic' ? 'classic' : 'shaft'
  } catch {
    return 'shaft'
  }
}

const PERF_LITE_STORAGE_KEY = 'dashboard_perf_lite'

function readPerfLitePreference() {
  try {
    const raw = localStorage.getItem(PERF_LITE_STORAGE_KEY)
    if (raw === 'false') {
      return false
    }
  } catch {
    /* ignore storage errors */
  }
  return true
}

const perfLiteMode = ref(readPerfLitePreference())

function togglePerfLiteMode() {
  perfLiteMode.value = !perfLiteMode.value
  try {
    localStorage.setItem(PERF_LITE_STORAGE_KEY, perfLiteMode.value ? 'true' : 'false')
  } catch {
    /* ignore storage errors */
  }
}

const screenSkin = ref(readScreenSkin())
const screenSkinToggleLabel = computed(() => (
  screenSkin.value === 'shaft' ? '切换：经典科技' : '切换：井道工业'
))

function toggleScreenSkin() {
  screenSkin.value = screenSkin.value === 'shaft' ? 'classic' : 'shaft'
  try {
    localStorage.setItem(SCREEN_SKIN_STORAGE_KEY, screenSkin.value)
  } catch {
    /* ignore storage errors */
  }
}
const snapshotBackoffTick = ref(0)
const snapshotBackoff = createSnapshotBackoffController({ cooldownMs: 30_000 })
const isBackendReconnecting = computed(() => backendConnection.reconnecting)
const backendReconnectHint = computed(() => (
  backendConnection.message || '后端服务还没有准备好，实时刷新已暂停'
))

const leftTabs = [
  { key: 'devices', label: '设备目录' },
  { key: 'analysis', label: '智能分析' },
  { key: 'triggers', label: '预警触发' },
]

function createSliceMode(count) {
  return {
    count,
    value: `${count}分屏`,
    grid: count >= 16 ? 4 : count >= 6 ? 3 : count >= 4 ? 2 : 1,
    cells: Array.from({ length: count }, (_, index) => index),
  }
}

const timeSlices = [1, 4, 6, 8, 9, 16].map(createSliceMode)
const weekdayFormatter = new Intl.DateTimeFormat('zh-CN', { weekday: 'long' })
const clockTimeFormatter = new Intl.DateTimeFormat('zh-CN', {
  hour12: false,
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
})

const currentDate = computed(() => new Date(nowTick.value))

const currentDayNumber = computed(() => String(currentDate.value.getDate()).padStart(2, '0'))

const currentMonthLabel = computed(() => `${String(currentDate.value.getMonth() + 1).padStart(2, '0')}月`)

const currentWeekdayLabel = computed(() => (
  weekdayFormatter.format(currentDate.value).replace('周', '星期')
))

const currentTimeLabel = computed(() => {
  return clockTimeFormatter.format(currentDate.value)
})

const currentFullDateLabel = computed(() => {
  const date = currentDate.value
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${date.getFullYear()}年${month}月${day}日`
})

const currentDayOfYear = computed(() => {
  const date = currentDate.value
  const firstDay = new Date(date.getFullYear(), 0, 1)
  return Math.floor((date - firstDay) / 86_400_000) + 1
})

const dashboardClockStatus = computed(() => {
  const total = elevatorStore.elevators.length
  if (alarmStore.pendingCount > 0) {
    return `待处理 ${alarmStore.pendingCount} 条告警`
  }
  if (elevatorStore.runningCount > 0) {
    return `监控运行 ${elevatorStore.runningCount} 台，共 ${total || 0} 台`
  }
  if (total > 0) {
    return `已接入 ${total} 台 · 监控未启动`
  }
  return '等待设备接入'
})

const dashboardClockShift = computed(() => {
  const hour = currentDate.value.getHours()
  if (hour >= 7 && hour < 19) {
    return '日间值守'
  }
  return '夜间值守'
})

const deviceDirectory = computed(() => buildDeviceDirectory({
  elevators: elevatorStore.elevators,
  alarms: alarmStore.alarms,
  keyword: deviceKeyword.value,
  statusFilter: deviceStatusFilter.value,
}))

const deviceDirectoryGroups = computed(() => deviceDirectory.value.groups)

const deviceStatusOptions = computed(() => DEVICE_DIRECTORY_FILTERS.map((option) => ({
  ...option,
  count: deviceDirectory.value.counts[option.key] ?? 0,
})))

const deviceDirectorySummary = computed(() => {
  const matched = deviceDirectory.value.matched
  const total = deviceDirectory.value.total
  const filter = deviceStatusOptions.value.find((item) => item.key === deviceStatusFilter.value)
  const filterLabel = filter?.key === 'all' ? '全部设备' : `${filter?.label || '设备'}设备`
  if (!total) {
    return { label: '目录状态', value: '等待接入' }
  }
  if (deviceKeyword.value.trim()) {
    return { label: `${filterLabel} · 搜索结果`, value: `${matched}/${total} 台` }
  }
  return { label: filterLabel, value: `${matched}/${total} 台` }
})

const featuredElevator = computed(() => {
  const selected = elevatorStore.elevators.find((item) => item.id === selectedElevatorId.value)
  if (selected) {
    return selected
  }
  return elevatorStore.elevators.find((item) => item.is_online) || elevatorStore.elevators[0] || null
})

const recentAlarms = computed(() => alarmStore.alarms.slice(0, 8))
const workOrderSnapshot = computed(() => buildWorkOrderDashboardSnapshot(workOrderStore.workOrders, snapshotTick.value))
const workOrderTrendReport = computed(() => buildWorkOrderDashboardTrendReport(workOrderStore.workOrders, snapshotTick.value))
const screenVisualMetrics = computed(() => buildDashboardVisualMetrics({
  elevators: elevatorStore.elevators,
  monitorDiagnosticsMap: elevatorStore.monitorDiagnosticsMap,
  alarms: alarmStore.alarms,
  workOrders: workOrderStore.workOrders,
  nowMs: visualMetricsDayTick.value,
}))
const activeSliceCount = computed(() => (
  timeSlices.find((slice) => slice.value === activeSlice.value)?.count ||
  Number(activeSlice.value.replace('分屏', '')) ||
  1
))
const isMultiSplit = computed(() => activeSliceCount.value > 1)
const activeWallClass = computed(() => `video-wall--${activeSliceCount.value}`)
const videoWallSlots = computed(() => {
  const count = Math.min(activeSliceCount.value, 16)
  const elevators = elevatorStore.elevators.slice(0, count)

  return Array.from({ length: count }, (_, index) => ({
    index,
    key: elevators[index]?.id || `empty-${index}`,
    elevator: elevators[index] || null,
    offlineView: elevators[index] ? getMonitorOfflineView(elevators[index]) : null,
  }))
})
const featuredOfflineView = computed(() => (
  featuredElevator.value ? getMonitorOfflineView(featuredElevator.value) : null
))
const featuredDiagnostics = computed(() => (
  featuredElevator.value ? elevatorStore.getMonitorDiagnostics(featuredElevator.value.id) : null
))
const analysisCards = computed(() => {
  const elevator = featuredElevator.value
  const diagnostics = featuredDiagnostics.value
  const elevatorName = elevator ? getDisplayElevatorName(elevator) : '未选择设备'

  return [
    buildPersonAnalysisCard({ elevator, diagnostics, elevatorName }),
    buildRoiAnalysisCard({ elevator, elevatorName }),
    buildStreamAnalysisCard({ elevator, diagnostics, elevatorName }),
  ]
})

function buildTriggerLevel(value) {
  const numeric = Number(value || 0)
  return `${Math.min(100, Math.max(8, 20 + numeric * 28))}%`
}

const triggerRadarState = computed(() => {
  const pressure = alarmStore.pendingCount + workOrderStore.summary.overdueCount + workOrderStore.summary.pushFailedCount
  if (pressure > 0) {
    return {
      label: '规则命中',
      detail: `${pressure} 项待确认`,
      tone: 'red',
    }
  }

  if (alarmStore.todayCount > 0) {
    return {
      label: '今日有告警',
      detail: `${alarmStore.todayCount} 次触发`,
      tone: 'amber',
    }
  }

  return {
    label: '静默值守',
    detail: '规则待命中',
    tone: 'blue',
  }
})

const triggerRows = computed(() => [
  {
    label: '待处理告警',
    value: alarmStore.pendingCount,
    hint: '告警队列',
    tone: alarmStore.pendingCount > 0 ? 'red' : 'blue',
    level: buildTriggerLevel(alarmStore.pendingCount),
    action: () => router.push('/alarms'),
  },
  {
    label: '今日告警',
    value: alarmStore.todayCount,
    hint: '今日触发',
    tone: alarmStore.todayCount > 0 ? 'amber' : 'blue',
    level: buildTriggerLevel(alarmStore.todayCount),
    action: () => router.push('/alarms'),
  },
  {
    label: '超时工单',
    value: workOrderStore.summary.overdueCount,
    hint: '闭环压力',
    tone: workOrderStore.summary.overdueCount > 0 ? 'red' : 'blue',
    level: buildTriggerLevel(workOrderStore.summary.overdueCount),
    action: () => router.push('/work-orders'),
  },
  {
    label: '推送失败',
    value: workOrderStore.summary.pushFailedCount,
    hint: '通知链路',
    tone: workOrderStore.summary.pushFailedCount > 0 ? 'red' : 'green',
    level: buildTriggerLevel(workOrderStore.summary.pushFailedCount),
    action: () => router.push('/work-orders'),
  },
])

const commandItems = computed(() => [
  {
    key: 'alarms',
    label: '告警中心',
    value: `${alarmStore.pendingCount} 待处理`,
    action: () => router.push('/alarms'),
  },
  {
    key: 'work-orders',
    label: '工单闭环',
    value: `${workOrderSnapshot.value.closureRate}`,
    action: () => router.push('/work-orders'),
  },
  {
    key: 'devices',
    label: '设备接入',
    value: `${elevatorStore.runningCount}/${elevatorStore.elevators.length}`,
    action: () => router.push('/elevators'),
  },
])

function getSnapshotUrl(elevatorId, maxWidth = 480, quality = 65) {
  return buildDashboardSnapshotUrl(elevatorId, {
    token: snapshotTick.value,
    maxWidth,
    quality,
  })
}

watch(
  () => featuredElevator.value?.id,
  () => {
    featuredLiveFallback.value = false
    featuredLiveToken.value = Date.now()
  },
)

function getFeaturedVideoUrl(elevatorId) {
  if (!featuredLiveFallback.value) {
    return buildElevatorLivePreviewUrl(elevatorId, {
      token: featuredLiveToken.value,
      targetFps: 20,
      maxWidth: 1280,
      quality: 82,
    })
  }
  return getSnapshotUrl(elevatorId, 1080, 82)
}

function handleFeaturedVideoLoad(elevatorId) {
  handleSnapshotLoad(elevatorId)
}

function handleFeaturedVideoError(elevatorId) {
  if (!featuredLiveFallback.value) {
    featuredLiveFallback.value = true
    return
  }
  handleSnapshotError(elevatorId)
}

function shouldShowSnapshot(elevatorId) {
  snapshotBackoffTick.value
  const diagnostics = elevatorStore.getMonitorDiagnostics(elevatorId)
  return Boolean(diagnostics?.latestFrameAvailable) && snapshotBackoff.shouldShowSnapshot(elevatorId)
}

function getMonitorOfflineView(elevator) {
  if (!elevator?.id) {
    return null
  }

  return buildMonitorOfflineViewModel({
    elevator,
    diagnostics: elevatorStore.getMonitorDiagnostics(elevator.id),
    health: elevatorStore.getMonitorHealth(elevator.id, {
      defaultAction: elevator.is_online ? 'refresh-diagnostics' : 'start-monitor',
    }),
  })
}

function getPrimaryDifferenceHint(viewModel) {
  return viewModel?.differenceHints?.[0] || '点击切换主画面查看联调建议。'
}

function buildPersonAnalysisCard({ elevator, diagnostics, elevatorName }) {
  const aiVision = diagnostics?.aiVision
  const hasUsableFrame = Boolean(diagnostics?.latestFrameAvailable)
  const baseCard = {
    key: 'person-detection',
    iconComponent: ScanEye,
    name: '困人检测',
    metricLabel: '识别结果',
    action: () => handleAnalysisAction('person-detection'),
  }

  if (!elevator) {
    return {
      ...baseCard,
      status: '未接入',
      metricValue: '先添加设备',
      actionLabel: '添加设备',
      tone: 'blue',
      ariaLabel: '添加电梯设备后启用困人检测',
    }
  }

  if (aiVision) {
    const status = formatAIVisionStatus(aiVision)
    const hasError = Boolean(aiVision.lastError || aiVision.status === 'error')
    return {
      ...baseCard,
      status,
      metricValue: formatAIVisionTargets(aiVision) || formatAIVisionState(aiVision),
      actionLabel: '刷新识别',
      tone: hasError ? 'red' : aiVision.enabled ? 'green' : 'amber',
      ariaLabel: `刷新 ${elevatorName} 的困人检测状态`,
    }
  }

  return {
    ...baseCard,
    status: diagnostics ? (hasUsableFrame ? '画面可研判' : '画面待恢复') : '待诊断',
    metricValue: diagnostics
      ? (hasUsableFrame ? '首帧可用' : localizeDiagnosticText(diagnostics.lastError) || '首帧不可用')
      : '暂无数据',
    actionLabel: elevator.is_online || diagnostics ? '刷新诊断' : '启动监控',
    tone: hasUsableFrame ? 'green' : diagnostics?.lastError ? 'red' : 'amber',
    ariaLabel: `${elevatorName} 困人检测，${elevator.is_online || diagnostics ? '刷新诊断' : '启动监控'}`,
  }
}

function buildRoiAnalysisCard({ elevator, elevatorName }) {
  const roiChecklist = getOnboardingRoiChecklist(elevator?.rois || [])
  const missingSummary = roiChecklist.ready ? '关键区域已标定' : `缺 ${roiChecklist.missingTypes.join('、')}`

  return {
    key: 'roi-recognition',
    iconComponent: Frame,
    name: '区域识别',
    status: elevator ? missingSummary : '未接入',
    metricLabel: '区域数量',
    metricValue: elevator
      ? `门 ${roiChecklist.counts.door} / 人 ${roiChecklist.counts.detection} / 楼显 ${roiChecklist.counts.floor_display}`
      : '待配置',
    actionLabel: elevator ? '去标定' : '添加设备',
    tone: !elevator ? 'blue' : roiChecklist.ready ? 'green' : 'amber',
    ariaLabel: elevator ? `打开 ${elevatorName} 的区域标定配置` : '添加电梯设备后配置区域识别',
    action: () => handleAnalysisAction('roi-recognition'),
  }
}

function buildStreamAnalysisCard({ elevator, diagnostics, elevatorName }) {
  const streamStatus = diagnostics
    ? localizeDiagnosticText(diagnostics.streamState) || (diagnostics.isConnected ? '已连接' : '未连接')
    : '等待诊断'
  const streamMetric = diagnostics
    ? (diagnostics.latestFrameAvailable ? '首帧可用' : localizeDiagnosticText(diagnostics.lastError) || '首帧不可用')
    : '暂无数据'
  return {
    key: 'stream-state',
    iconComponent: Radio,
    name: '流状态',
    status: elevator ? streamStatus : '未接入',
    metricLabel: '最新画面',
    metricValue: elevator ? streamMetric : '待接入',
    actionLabel: elevator ? '刷新取流' : '添加设备',
    tone: !elevator ? 'blue' : diagnostics?.latestFrameAvailable ? 'green' : diagnostics?.isConnected ? 'amber' : 'red',
    ariaLabel: elevator ? `刷新 ${elevatorName} 的视频流诊断` : '添加电梯设备后查看视频流状态',
    action: () => handleAnalysisAction('stream-state'),
  }
}

async function handleAnalysisAction(actionKey) {
  const elevator = featuredElevator.value
  if (!elevator?.id) {
    openElevatorList()
    return
  }

  if (actionKey === 'roi-recognition') {
    router.push(`/elevators/${elevator.id}/config`)
    return
  }

  if (actionKey === 'person-detection' && !elevator.is_online && !featuredDiagnostics.value) {
    await handleOfflineAction('start-monitor', elevator)
    return
  }

  await handleOfflineAction('refresh-diagnostics', elevator)
}

async function handleOfflineAction(actionKey, elevator) {
  const elevatorId = elevator?.id
  if (!elevatorId) {
    return
  }

  if (actionKey === 'start-monitor') {
    await elevatorStore.startMonitor(elevatorId)
    snapshotTick.value = Date.now()
    featuredLiveFallback.value = false
    featuredLiveToken.value = Date.now()
    return
  }

  if (actionKey === 'refresh-diagnostics') {
    await elevatorStore.fetchMonitorDiagnostics(elevatorId)
    snapshotTick.value = Date.now()
    featuredLiveFallback.value = false
    featuredLiveToken.value = Date.now()
    return
  }

  if (actionKey === 'view-config') {
    router.push(`/elevators/${elevatorId}/config`)
    return
  }

  router.push(`/elevators/${elevatorId}`)
}

function handleSnapshotError(elevatorId) {
  snapshotBackoff.recordSnapshotError(elevatorId)
  snapshotBackoffTick.value += 1
  if (isBackendReconnecting.value) {
    return
  }
  elevatorStore.fetchMonitorDiagnostics(elevatorId)
}

function handleSnapshotLoad(elevatorId) {
  snapshotBackoff.recordSnapshotLoad(elevatorId)
  snapshotBackoffTick.value += 1
}

function focusElevator(elevator) {
  selectedElevatorId.value = elevator?.id || ''
}

function isDeviceGroupOpen(groupKey) {
  if (deviceKeyword.value.trim()) {
    return true
  }
  return collapsedDeviceGroups.value[groupKey] !== true
}

function toggleDeviceGroup(groupKey) {
  if (deviceKeyword.value.trim()) {
    return
  }
  collapsedDeviceGroups.value = {
    ...collapsedDeviceGroups.value,
    [groupKey]: !collapsedDeviceGroups.value[groupKey],
  }
}

function openElevatorList() {
  router.push('/elevators')
}

function handleVideoSlotClick(slot = {}) {
  if (slot.elevator) {
    focusElevator(slot.elevator)
    return
  }
  openElevatorList()
}

function getDisplayElevatorName(elevator = {}) {
  return formatEntityName(elevator.name || elevator.id, '电梯')
}

function getElevatorLocation(elevator) {
  if (!elevator) {
    return ''
  }
  if (elevator.location) {
    return formatLocationLabel(elevator.location)
  }
  const locationParts = [
    formatLocationLabel(elevator.building, ''),
    formatLocationLabel(elevator.floor, ''),
  ].filter((item) => item && item !== '-')
  return locationParts.join('、') || '未填写位置'
}

function getDeviceVisualTone(elevator = {}) {
  const streamUrl = elevator.rtsp_url || elevator.rtspUrl
  if (elevator.directoryStatus === 'alarm') {
    return 'warning'
  }
  if (elevator.is_online || elevator.isOnline) {
    return 'online'
  }
  if (!streamUrl) {
    return 'warning'
  }
  return 'offline'
}

function getDeviceAccessHint(elevator = {}) {
  const streamUrl = elevator.rtsp_url || elevator.rtspUrl
  if (elevator.directoryStatus === 'alarm') {
    return '告警待处置'
  }
  if (!streamUrl) {
    return '待补视频流'
  }
  if (elevator.is_online || elevator.isOnline) {
    return '实时接入'
  }
  return '链路待恢复'
}

function getAlarmSourceLabel(alarm = {}) {
  return alarm.elevator_name
    ? formatEntityName(alarm.elevator_name, '电梯')
    : formatLocationLabel(alarm.location, '告警来源')
}

function getAlarmTypeText(type) {
  const map = {
    trap: '困人报警',
    door_block: '挡门报警',
    door_cycle: '频繁开关门',
    ebike: '电动车入梯',
    system: '系统报警',
  }
  return map[type] || localizeStatusCode(type, '未知报警') || '未知报警'
}

function getAlarmStatusText(status) {
  const map = {
    pending: '待处理',
    handling: '处理中',
    resolved: '已解决',
    closed: '已关闭',
  }
  return map[status] || '待核验'
}

function getAlarmVisualTone(alarm = {}) {
  if (alarm.status === 'pending' || alarm.alarm_type === 'trap' || alarm.alarm_type === 'ebike') {
    return 'critical'
  }
  if (alarm.status === 'handling' || alarm.alarm_type === 'door_cycle') {
    return 'warning'
  }
  return 'normal'
}

function getAlarmActionHint(alarm = {}) {
  if (alarm.status === 'pending') {
    return '优先响应'
  }
  if (alarm.status === 'handling') {
    return '跟进中'
  }
  if (alarm.alarm_type === 'trap') {
    return '重点复盘'
  }
  if (alarm.status === 'resolved') {
    return '已解决'
  }
  if (alarm.status === 'closed') {
    return '已关闭'
  }
  return '待核验'
}

function formatTime(time) {
  if (!time) {
    return '-'
  }
  return new Date(time).toLocaleString('zh-CN', { hour12: false })
}

function getTrendBarHeight(value, maxValue) {
  const numericValue = Number(value) || 0
  const numericMax = Math.max(1, Number(maxValue) || 1)
  return `${Math.max(10, Math.round((numericValue / numericMax) * 76))}px`
}

function getVisualBarHeight(value, maxValue) {
  const numericValue = Number(value) || 0
  const numericMax = Math.max(1, Number(maxValue) || 1)
  return `${Math.max(6, Math.round((numericValue / numericMax) * 32))}px`
}

function openAlarm(alarm) {
  router.push({ path: '/alarms', query: { alarm_id: alarm.id } })
}

function openWorkOrderFilter(filterKey) {
  router.push({
    path: '/work-orders',
    query: buildWorkOrderListRouteQuery({}, { quickFilter: filterKey }),
  })
}

function openWorkOrderTrendDay(date) {
  router.push({
    path: '/work-orders',
    query: buildWorkOrderTrendDayRouteQuery(date),
  })
}

function cycleSliceMode() {
  const currentIndex = timeSlices.findIndex((slice) => slice.value === activeSlice.value)
  const nextIndex = currentIndex === -1 ? 0 : (currentIndex + 1) % timeSlices.length
  activeSlice.value = timeSlices[nextIndex].value
}

async function preloadDiagnostics() {
  const elevatorIds = elevatorStore.elevators.map((elevator) => elevator.id).filter(Boolean)
  if (elevatorIds.length) {
    await elevatorStore.fetchMonitorDiagnosticsBatch(elevatorIds)
  }
}

async function refreshData() {
  await runPollingRefresh({
    fullRefresh: true,
    includeDiagnostics: true,
    forceProbe: true,
  })
}

function bumpSnapshotTick() {
  snapshotTick.value = Date.now()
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
let refreshTimer = null
let clockTimer = null

function updateDashboardClock(nowMs = Date.now()) {
  nowTick.value = nowMs
  const dayStartMs = getShanghaiDayStartMs(nowMs)
  if (dayStartMs !== null && dayStartMs !== visualMetricsDayTick.value) {
    visualMetricsDayTick.value = dayStartMs
  }
}

function isDashboardVisible() {
  return typeof document === 'undefined' || document.visibilityState === 'visible'
}

const dashboardVisible = ref(isDashboardVisible())

function stopDashboardTimers() {
  if (refreshTimer) {
    window.clearInterval(refreshTimer)
    refreshTimer = null
  }
  if (clockTimer) {
    window.clearInterval(clockTimer)
    clockTimer = null
  }
}

function startDashboardTimers() {
  if (!clockTimer) {
    clockTimer = window.setInterval(() => {
      updateDashboardClock()
    }, 1000)
  }

  if (!refreshTimer) {
    refreshTimer = window.setInterval(() => {
      if (isDashboardVisible()) {
        runPollingRefresh()
      }
    }, 15_000)
  }
}

async function resumeDashboardRefresh() {
  if (!isDashboardVisible()) {
    stopDashboardTimers()
    return
  }

  startDashboardTimers()
  updateDashboardClock()
  await refreshData()
}

function handleDashboardVisibilityChange() {
  dashboardVisible.value = isDashboardVisible()
  if (dashboardVisible.value) {
    featuredLiveToken.value = Date.now()
    void resumeDashboardRefresh()
    return
  }

  stopDashboardTimers()
}

function handleScreenFullscreenChange() {
  isScreenFullscreen.value = Boolean(document.fullscreenElement)
}

async function toggleScreenFullscreen() {
  if (!document.fullscreenElement) {
    await document.documentElement.requestFullscreen?.()
    return
  }

  await document.exitFullscreen?.()
}

onMounted(() => {
  document.addEventListener('visibilitychange', handleDashboardVisibilityChange)
  document.addEventListener('fullscreenchange', handleScreenFullscreenChange)
  window.addEventListener('pageshow', resumeDashboardRefresh)
  window.addEventListener('pagehide', stopDashboardTimers)
  void resumeDashboardRefresh()
})

function disposeDashboardScreen() {
  stopDashboardTimers()
  document.removeEventListener('visibilitychange', handleDashboardVisibilityChange)
  document.removeEventListener('fullscreenchange', handleScreenFullscreenChange)
  window.removeEventListener('pageshow', resumeDashboardRefresh)
  window.removeEventListener('pagehide', stopDashboardTimers)
}

onUnmounted(disposeDashboardScreen)

if (import.meta.hot) {
  import.meta.hot.dispose(disposeDashboardScreen)
}
</script>

<style scoped>
.dashboard-screen {
  display: grid;
  grid-template-columns: minmax(196px, 0.95fr) minmax(560px, 4.55fr) minmax(210px, 1.08fr);
  gap: 10px;
  height: 100%;
  min-height: 0;
  overflow: hidden;
}

.screen-backend-reconnect {
  display: flex;
  align-items: center;
  gap: 8px;
  max-width: min(42vw, 460px);
  min-height: 32px;
  padding: 0 10px;
  border: 1px solid rgba(255, 196, 93, 0.42);
  border-radius: 6px;
  color: #ffe7b1;
  background: rgba(255, 196, 93, 0.12);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.04);
}

.screen-backend-reconnect span {
  flex: 0 0 auto;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #ffc45d;
  box-shadow: 0 0 12px rgba(255, 196, 93, 0.72);
}

.screen-backend-reconnect strong,
.screen-backend-reconnect em {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  line-height: 1.2;
}

.screen-backend-reconnect strong {
  flex: 0 0 auto;
  font-size: 12px;
}

.screen-backend-reconnect em {
  min-width: 0;
  color: #f6d89a;
  font-size: 11px;
  font-style: normal;
}

.screen-clock-card {
  position: relative;
  isolation: isolate;
  display: grid;
  grid-template-columns: 58px minmax(0, 1fr);
  align-items: center;
  gap: 14px;
  width: min(350px, 100%);
  min-height: 58px;
  padding: 8px 12px;
  overflow: hidden;
  border: 1px solid rgba(82, 188, 255, 0.42);
  border-radius: 6px;
  color: #e9f7ff;
  background:
    linear-gradient(90deg, rgba(94, 225, 255, 0.12), transparent 18% 82%, rgba(73, 141, 255, 0.12)),
    linear-gradient(135deg, rgba(19, 67, 132, 0.82), rgba(8, 24, 64, 0.9) 58%, rgba(7, 41, 88, 0.82)),
    radial-gradient(circle at 10% 0%, rgba(54, 218, 255, 0.28), transparent 44%);
  box-shadow:
    inset 0 0 0 1px rgba(144, 216, 255, 0.08),
    inset 0 -14px 24px rgba(22, 107, 197, 0.12),
    0 0 14px rgba(29, 152, 255, 0.14);
}

.screen-clock-card::before {
  content: "";
  position: absolute;
  inset: -40% -20% auto;
  z-index: -1;
  height: 86px;
  background: conic-gradient(from 80deg, transparent, rgba(60, 221, 255, 0.26), transparent 38%);
  filter: blur(1px);
  opacity: 0.46;
  animation: clockSweep 5.6s linear infinite;
}

.screen-clock-card::after {
  content: "";
  position: absolute;
  left: 8px;
  right: 8px;
  bottom: 6px;
  height: 1px;
  background: linear-gradient(90deg, transparent, rgba(75, 218, 255, 0.7), transparent);
  box-shadow: 0 0 12px rgba(75, 218, 255, 0.72);
}

.screen-clock-card__ring {
  position: relative;
  display: grid;
  place-items: center;
  width: 54px;
  height: 54px;
  border: 1px solid rgba(112, 205, 255, 0.48);
  border-radius: 50%;
  background:
    radial-gradient(circle, rgba(21, 98, 180, 0.74) 0 42%, rgba(8, 27, 68, 0.92) 43% 100%),
    conic-gradient(from 180deg, #44e2ff, rgba(47, 113, 255, 0.15), #44e2ff);
  box-shadow:
    inset 0 0 16px rgba(59, 217, 255, 0.22),
    0 0 18px rgba(49, 180, 255, 0.26);
}

.screen-clock-card__ring::before,
.screen-clock-card__ring::after {
  content: "";
  position: absolute;
  border-radius: 50%;
  pointer-events: none;
}

.screen-clock-card__ring::before {
  inset: 4px;
  border: 1px solid rgba(143, 219, 255, 0.26);
  border-top-color: rgba(255, 204, 97, 0.86);
  animation: clockRingSpin 11s linear infinite;
}

.screen-clock-card__ring::after {
  inset: 11px;
  border: 1px dashed rgba(116, 204, 255, 0.28);
}

.screen-clock-card__ring span,
.screen-clock-card__ring small {
  position: relative;
  z-index: 1;
  display: block;
  font-variant-numeric: tabular-nums;
  line-height: 1;
}

.screen-clock-card__ring span {
  color: #ffffff;
  font-size: 22px;
  font-weight: 900;
  text-shadow: 0 0 12px rgba(83, 220, 255, 0.88);
}

.screen-clock-card__ring small {
  margin-top: 2px;
  color: #83dfff;
  font-size: 10px;
  font-weight: 700;
}

.screen-clock-card__body {
  min-width: 0;
}

.screen-clock-card__top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.screen-clock-card__top span {
  flex: 0 0 auto;
  color: #9cc9ff;
  font-size: 12px;
  font-weight: 700;
}

.screen-clock-card__top strong {
  min-width: 0;
  overflow: hidden;
  color: #ffffff;
  font-size: 18px;
  font-variant-numeric: tabular-nums;
  line-height: 1.1;
  text-align: right;
  text-shadow: 0 0 16px rgba(84, 216, 255, 0.68);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.screen-clock-card__date {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 5px;
  color: #6aa8df;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.screen-clock-card__date span,
.screen-clock-card__date em {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.screen-clock-card__date em {
  flex: 0 0 auto;
  padding: 1px 6px;
  border: 1px solid rgba(255, 205, 97, 0.22);
  border-radius: 999px;
  color: #ffd37c;
  background: rgba(255, 188, 66, 0.08);
  font-style: normal;
  font-weight: 700;
}

.screen-clock-card__footer {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  margin-top: 5px;
}

.screen-clock-card__status {
  display: inline-flex;
  flex: 1 1 auto;
  max-width: 100%;
  align-items: center;
  gap: 6px;
  padding: 2px 7px;
  overflow: hidden;
  border: 1px solid rgba(87, 209, 255, 0.24);
  border-radius: 999px;
  color: #cef1ff;
  background: rgba(8, 31, 75, 0.72);
  font-size: 11px;
}

.screen-clock-card__status i {
  flex: 0 0 auto;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #39f3b2;
  box-shadow: 0 0 10px rgba(57, 243, 178, 0.88);
  animation: clockStatusPulse 1.8s ease-in-out infinite;
}

.screen-clock-card__status span {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.screen-clock-card__shift {
  flex: 0 0 auto;
  padding: 2px 7px;
  border: 1px solid rgba(65, 135, 255, 0.26);
  border-radius: 999px;
  color: #a9c8ff;
  background: rgba(16, 48, 102, 0.72);
  font-size: 11px;
  font-weight: 700;
  white-space: nowrap;
}

.screen-column {
  display: grid;
  gap: 8px;
  align-content: start;
  min-width: 0;
  min-height: 0;
}

.screen-column--left,
.screen-column--right {
  height: 100%;
}

.screen-column--left {
  grid-template-rows: auto minmax(0, 1fr) auto;
}

.screen-column--right {
  grid-template-rows: minmax(0, 1.28fr) minmax(0, 0.82fr);
  align-content: stretch;
}

.screen-column--right :deep(.tech-panel) {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  min-height: 0;
}

.screen-column--right :deep(.tech-panel__body) {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  min-height: 0;
}

.analysis-panel :deep(.tech-panel__body) {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  min-height: 0;
}

.device-directory-panel :deep(.tech-panel__body) {
  display: grid;
  grid-template-rows: auto auto minmax(0, 1fr);
  gap: 8px;
  min-height: 0;
}

.screen-tabs {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 3px;
  padding: 4px;
  border: 1px solid rgba(82, 164, 255, 0.24);
  border-radius: 4px;
  background: rgba(11, 27, 64, 0.78);
}

.screen-tabs button {
  position: relative;
  overflow: hidden;
  min-height: 28px;
  border: 0;
  border-radius: 3px;
  color: #9eb8e8;
  background: rgba(255, 255, 255, 0.06);
  font-size: 12px;
  cursor: pointer;
  transition: color 160ms ease, background 160ms ease, box-shadow 160ms ease, transform 160ms ease;
}

.screen-tabs button::after {
  content: "";
  position: absolute;
  inset: 0;
  background: linear-gradient(110deg, transparent, rgba(255, 255, 255, 0.22), transparent);
  transform: translateX(-120%);
  transition: transform 360ms ease;
}

.screen-tabs button:hover {
  color: #ffffff;
  transform: translateY(-1px);
}

.screen-tabs button:hover::after {
  transform: translateX(120%);
}

.screen-tabs button.active {
  color: #fff;
  background: linear-gradient(90deg, #326dff, #189cff);
  box-shadow: 0 0 14px rgba(50, 109, 255, 0.38);
}

.device-list,
.device-tree,
.analysis-list,
.trigger-list,
.screen-alarm-list {
  display: grid;
  gap: 8px;
}

.screen-panel-swap-enter-active,
.screen-panel-swap-leave-active {
  transition: opacity 180ms ease, transform 180ms ease, filter 180ms ease;
}

.screen-panel-swap-enter-from,
.screen-panel-swap-leave-to {
  opacity: 0;
  filter: blur(4px);
  transform: translateY(8px);
}

.device-list {
  gap: 6px;
  margin-top: 10px;
  max-height: none;
  overflow-x: hidden;
  overflow-y: auto;
}

.device-tree {
  align-content: start;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
  padding-right: 2px;
}

.analysis-summary {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: center;
  gap: 6px;
  margin-bottom: 8px;
  padding: 6px 8px;
  border: 1px solid rgba(56, 214, 255, 0.14);
  border-radius: 4px;
  background: rgba(8, 28, 68, 0.5);
}

.analysis-list {
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
  padding-right: 2px;
}

.analysis-list::-webkit-scrollbar {
  width: 4px;
}

.analysis-list::-webkit-scrollbar-thumb {
  border-radius: 999px;
  background: rgba(86, 205, 255, 0.34);
}

.analysis-list::-webkit-scrollbar-track {
  background: rgba(5, 18, 46, 0.22);
}

.analysis-summary span {
  color: #86a7d8;
  font-size: 11px;
}

.analysis-summary strong {
  overflow: hidden;
  color: #f4fbff;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
}

.screen-alarm-list {
  min-height: 0;
  align-content: start;
  overflow-x: hidden;
  overflow-y: auto;
  padding-right: 2px;
}

.device-list::-webkit-scrollbar,
.device-tree::-webkit-scrollbar,
.screen-alarm-list::-webkit-scrollbar {
  width: 4px;
}

.device-list::-webkit-scrollbar-thumb,
.device-tree::-webkit-scrollbar-thumb,
.screen-alarm-list::-webkit-scrollbar-thumb {
  border-radius: 999px;
  background: rgba(86, 205, 255, 0.34);
}

.device-list::-webkit-scrollbar-track,
.device-tree::-webkit-scrollbar-track,
.screen-alarm-list::-webkit-scrollbar-track {
  background: rgba(5, 18, 46, 0.32);
}

.device-search {
  --device-search-glow: rgba(56, 214, 255, 0.18);
}

.device-search :deep(.el-input__wrapper) {
  min-height: 32px;
  border: 1px solid rgba(92, 181, 255, 0.28);
  border-radius: 6px;
  background:
    linear-gradient(90deg, rgba(56, 214, 255, 0.1), rgba(7, 24, 62, 0.78)),
    rgba(7, 24, 62, 0.78);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.04), 0 0 14px var(--device-search-glow);
}

.device-search :deep(.el-input__inner) {
  color: #eaf7ff;
}

.device-search :deep(.el-input__inner::placeholder) {
  color: #82a9d8;
}

.device-directory-tools {
  display: grid;
  gap: 6px;
  min-width: 0;
}

.device-filter-tabs {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 3px;
}

.device-filter-tabs button {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 3px;
  min-width: 0;
  min-height: 26px;
  padding: 4px 5px;
  overflow: hidden;
  border: 1px solid rgba(88, 171, 255, 0.16);
  border-radius: 4px;
  color: #9fbbeb;
  background: rgba(255, 255, 255, 0.045);
  font-size: 10px;
  line-height: 1.15;
  cursor: pointer;
  transition: border-color 160ms ease, color 160ms ease, background 160ms ease, box-shadow 160ms ease;
}

.device-filter-tabs button:hover,
.device-filter-tabs button.active {
  border-color: rgba(56, 214, 255, 0.5);
  color: #ffffff;
  background: rgba(50, 109, 255, 0.16);
  box-shadow: inset 0 0 0 1px rgba(56, 214, 255, 0.14);
}

.device-filter-tabs span {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.device-filter-tabs b {
  color: #f7fbff;
  font-size: 10px;
  font-variant-numeric: tabular-nums;
  line-height: 1;
}

.device-directory-summary {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  min-width: 0;
  padding: 5px 8px;
  border: 1px solid rgba(56, 214, 255, 0.14);
  border-radius: 4px;
  color: #8fb2ea;
  background:
    linear-gradient(90deg, rgba(55, 132, 255, 0.12), rgba(7, 24, 62, 0.36)),
    rgba(255, 255, 255, 0.035);
  font-size: 11px;
}

.device-directory-summary span {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.device-directory-summary strong {
  color: #e9f7ff;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.device-tree__building,
.device-tree__unit,
.device-tree__rows {
  display: grid;
  gap: 5px;
  min-width: 0;
}

.device-tree__building {
  position: relative;
}

.device-tree__units {
  display: grid;
  gap: 5px;
  min-width: 0;
  margin-left: 7px;
  padding-left: 7px;
  border-left: 1px solid rgba(79, 178, 255, 0.18);
}

.device-tree__rows {
  margin-left: 7px;
  padding-left: 7px;
  border-left: 1px dashed rgba(79, 178, 255, 0.16);
}

.device-tree__group,
.device-tree__unit-head {
  display: grid;
  grid-template-columns: 12px minmax(0, 1fr) auto auto;
  align-items: center;
  gap: 6px;
  min-width: 0;
  min-height: 28px;
  padding: 5px 7px;
  border: 1px solid rgba(82, 164, 255, 0.16);
  border-radius: 4px;
  color: #dff5ff;
  background: rgba(8, 31, 75, 0.62);
  text-align: left;
  cursor: pointer;
  transition: border-color 160ms ease, background 160ms ease, box-shadow 160ms ease;
}

.device-tree__unit-head {
  min-height: 25px;
  padding: 4px 7px;
  color: #bcd8ff;
  background: rgba(10, 36, 84, 0.48);
}

.device-tree__group:hover,
.device-tree__unit-head:hover {
  border-color: rgba(56, 214, 255, 0.42);
  background: rgba(40, 99, 190, 0.18);
  box-shadow: inset 2px 0 0 rgba(56, 214, 255, 0.54);
}

.device-tree__group strong,
.device-tree__unit-head strong,
.device-tree__group em,
.device-tree__unit-head em,
.device-tree__group b,
.device-tree__unit-head b {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.device-tree__group strong,
.device-tree__unit-head strong {
  font-size: 12px;
}

.device-tree__unit-head strong {
  font-size: 11px;
}

.device-tree__group em,
.device-tree__unit-head em {
  color: #8fb2ea;
  font-size: 10px;
  font-style: normal;
  font-variant-numeric: tabular-nums;
}

.device-tree__group b,
.device-tree__unit-head b {
  padding: 1px 5px;
  border: 1px solid rgba(255, 99, 130, 0.3);
  border-radius: 999px;
  color: #ffdbe4;
  background: rgba(255, 99, 130, 0.12);
  font-size: 10px;
  line-height: 1.2;
}

.device-tree__chevron {
  position: relative;
  width: 10px;
  height: 10px;
}

.device-tree__chevron::before {
  content: "";
  position: absolute;
  top: 2px;
  left: 3px;
  width: 5px;
  height: 5px;
  border-right: 1px solid #74d9ff;
  border-bottom: 1px solid #74d9ff;
  transform: rotate(45deg);
  transition: transform 160ms ease;
}

.device-tree__group.collapsed .device-tree__chevron::before,
.device-tree__unit-head.collapsed .device-tree__chevron::before {
  transform: rotate(-45deg);
}

.device-empty-state {
  display: grid;
  align-content: center;
  justify-items: center;
  gap: 5px;
  min-height: 140px;
  border: 1px dashed rgba(90, 174, 255, 0.24);
  border-radius: 4px;
  color: #88a9d9;
  background: rgba(7, 24, 62, 0.32);
  text-align: center;
}

.device-empty-state strong {
  color: #eff9ff;
  font-size: 13px;
}

.device-empty-state span {
  font-size: 11px;
}

.device-row {
  --device-sheet: url('/assets/generated-device/device-directory-ui-sheet.png');
  --device-accent: #ffd166;
  --device-accent-soft: rgba(255, 209, 102, 0.13);
  --device-glow: rgba(255, 209, 102, 0.22);
  position: relative;
  isolation: isolate;
  box-sizing: border-box;
  overflow: hidden;
  display: grid;
  grid-template-columns: 38px minmax(0, 1fr);
  align-items: center;
  gap: 8px;
  width: 100%;
  min-height: 64px;
  padding: 7px;
  border: 1px solid rgba(99, 180, 255, 0.2);
  border-radius: 6px;
  color: #e7f3ff;
  background:
    linear-gradient(135deg, rgba(47, 121, 255, 0.22), rgba(8, 27, 70, 0.84) 46%, rgba(6, 20, 54, 0.92)),
    rgba(255, 255, 255, 0.045);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.035);
  text-align: left;
  cursor: pointer;
  transition: border-color 160ms ease, background 160ms ease, box-shadow 160ms ease, transform 160ms ease;
}

.device-tree__rows .device-row {
  min-height: 58px;
  padding: 6px;
}

.device-row.is-online {
  --device-accent: #47f7cf;
  --device-accent-soft: rgba(71, 247, 207, 0.13);
  --device-glow: rgba(71, 247, 207, 0.24);
}

.device-row.is-warning {
  --device-accent: #ffd166;
  --device-accent-soft: rgba(255, 209, 102, 0.15);
  --device-glow: rgba(255, 209, 102, 0.24);
}

.device-row.is-directory-alarm {
  --device-accent: #ff6b8a;
  --device-accent-soft: rgba(255, 107, 138, 0.17);
  --device-glow: rgba(255, 107, 138, 0.28);
}

.device-row.is-directory-offline {
  --device-accent: #ffb15a;
  --device-accent-soft: rgba(255, 177, 90, 0.14);
  --device-glow: rgba(255, 177, 90, 0.24);
}

.device-row.is-directory-missing {
  --device-accent: #ffd166;
  --device-accent-soft: rgba(255, 209, 102, 0.15);
  --device-glow: rgba(255, 209, 102, 0.24);
}

.device-row::before,
.device-row::after {
  content: "";
  position: absolute;
  inset: 0;
  z-index: -1;
  pointer-events: none;
}

.device-row::before {
  background-image: var(--device-sheet);
  background-size: 200% 200%;
  background-position: 100% 100%;
  mix-blend-mode: screen;
  opacity: 0.24;
}

.device-row::after {
  left: auto;
  width: 62%;
  background:
    linear-gradient(90deg, transparent, var(--device-accent-soft)),
    var(--device-sheet);
  background-size: 100% 100%, 200% 200%;
  background-position: center, 100% 0;
  opacity: 0.2;
  -webkit-mask-image: linear-gradient(90deg, transparent, #000 38%);
  mask-image: linear-gradient(90deg, transparent, #000 38%);
}

.device-row.active {
  border-color: rgba(56, 214, 255, 0.72);
  box-shadow: inset 3px 0 0 rgba(56, 214, 255, 0.86), inset 0 0 0 1px rgba(255, 255, 255, 0.06), 0 0 20px rgba(56, 214, 255, 0.18);
}

.device-row:hover {
  border-color: rgba(56, 214, 255, 0.54);
  box-shadow: inset 3px 0 0 rgba(56, 214, 255, 0.76), 0 0 18px var(--device-glow);
  transform: translateX(2px);
}

.device-row__art {
  position: relative;
  z-index: 1;
  display: grid;
  place-items: center;
  width: 34px;
  height: 38px;
  overflow: hidden;
  border: 1px solid rgba(94, 198, 255, 0.28);
  border-radius: 8px;
  background-image: var(--device-sheet);
  background-size: 212% 212%;
  background-position: 0 0;
  box-shadow: inset 0 0 14px rgba(69, 186, 255, 0.18), 0 0 14px var(--device-glow);
}

.device-row__dot {
  width: 11px;
  height: 11px;
  border-radius: 50%;
  background: var(--device-accent);
  box-shadow: 0 0 12px var(--device-accent);
}

.device-row__body {
  position: relative;
  z-index: 1;
  display: grid;
  gap: 3px;
  min-width: 0;
}

.device-row__top,
.device-row__meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.device-row__name,
.device-row__meta em,
.device-row__meta i {
  display: block;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.device-row__name {
  color: #f3fbff;
  font-size: 14px;
  line-height: 1.12;
}

.device-row__top b {
  flex: 0 0 auto;
  padding: 2px 7px;
  border: 1px solid color-mix(in srgb, var(--device-accent) 44%, transparent);
  border-radius: 999px;
  color: #fff8dc;
  background: color-mix(in srgb, var(--device-accent) 18%, transparent);
  font-size: 11px;
  line-height: 1.2;
}

.device-row.is-online .device-row__top b {
  color: #d9fff6;
}

.device-row__meta em,
.device-row__meta i {
  color: #8fb2ea;
  font-size: 10px;
  font-style: normal;
}

.device-row__meta i {
  flex: 0 0 auto;
  color: var(--device-accent);
  font-weight: 800;
}

.device-row__signal {
  position: relative;
  display: block;
  height: 6px;
  overflow: hidden;
  border: 1px solid rgba(95, 196, 255, 0.1);
  border-radius: 999px;
  background:
    linear-gradient(90deg, rgba(5, 18, 48, 0.4), var(--device-accent-soft), rgba(5, 18, 48, 0.4)),
    var(--device-sheet);
  background-size: 100% 100%, 200% 200%;
  background-position: center, 0 100%;
  opacity: 0.88;
}

.device-row__signal::after {
  content: "";
  position: absolute;
  inset: -1px;
  background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.6), transparent);
  transform: translateX(-115%);
  animation: alarmSignalSweep 3.8s ease-in-out infinite;
}

.analysis-card {
  position: relative;
  box-sizing: border-box;
  width: 100%;
  min-height: 72px;
  display: grid;
  grid-template-columns: 36px minmax(0, 1fr);
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border: 1px solid rgba(89, 170, 255, 0.14);
  border-radius: 4px;
  color: inherit;
  background: rgba(255, 255, 255, 0.045);
  text-align: left;
  cursor: pointer;
  transition: border-color 160ms ease, background 160ms ease, box-shadow 160ms ease, transform 160ms ease;
}

.analysis-card:hover {
  border-color: rgba(56, 214, 255, 0.36);
  background: rgba(50, 109, 255, 0.12);
  box-shadow: inset 3px 0 0 rgba(56, 214, 255, 0.72);
  transform: translateX(2px);
}

.analysis-card__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border: 1px solid rgba(56, 214, 255, 0.28);
  border-radius: 9px;
  color: #5eead4;
  background: linear-gradient(155deg, rgba(56, 214, 255, 0.16), rgba(17, 74, 136, 0.24));
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.14), 0 0 14px rgba(56, 214, 255, 0.14);
  transition: transform 180ms ease, border-color 180ms ease, background 180ms ease, color 180ms ease;
}

.analysis-card__icon.is-blue {
  border-color: rgba(90, 167, 249, 0.34);
  color: #67e8f9;
  background: linear-gradient(155deg, rgba(56, 189, 248, 0.18), rgba(30, 64, 175, 0.26));
}

.analysis-card__icon.is-green {
  border-color: rgba(49, 211, 142, 0.36);
  color: #4ade80;
  background: linear-gradient(155deg, rgba(49, 211, 142, 0.18), rgba(6, 78, 59, 0.28));
}

.analysis-card__icon.is-amber {
  border-color: rgba(255, 185, 88, 0.38);
  color: #fbbf24;
  background: linear-gradient(155deg, rgba(255, 185, 88, 0.18), rgba(120, 53, 15, 0.28));
}

.analysis-card__icon.is-red {
  border-color: rgba(255, 83, 125, 0.38);
  color: #fb7185;
  background: linear-gradient(155deg, rgba(255, 83, 125, 0.18), rgba(136, 19, 55, 0.28));
}

.analysis-card:hover .analysis-card__icon {
  transform: scale(1.04);
}

.analysis-card__body {
  min-width: 0;
  display: grid;
  gap: 4px;
}

.analysis-card__head {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.analysis-card__head strong {
  white-space: nowrap;
  color: #f4fbff;
  font-size: 13px;
}

.analysis-card__head em {
  min-width: 0;
  overflow: hidden;
  padding: 2px 6px;
  border-radius: 3px;
  color: #c8eeff;
  background: rgba(56, 214, 255, 0.12);
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 11px;
  font-style: normal;
}

.analysis-card__meta span {
  overflow: hidden;
  color: #8aa8d9;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.analysis-card__meta {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.analysis-card__meta strong {
  max-width: 82px;
  overflow: hidden;
  color: #ffffff;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.analysis-card small {
  width: fit-content;
  max-width: 100%;
  overflow: hidden;
  padding: 2px 7px;
  border: 1px solid rgba(56, 214, 255, 0.22);
  border-radius: 3px;
  color: #dff8ff;
  background: rgba(17, 74, 136, 0.38);
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 11px;
}

.analysis-card.is-green {
  border-color: rgba(49, 211, 142, 0.26);
}

.analysis-card.is-amber {
  border-color: rgba(255, 185, 88, 0.32);
}

.analysis-card.is-red {
  border-color: rgba(255, 83, 125, 0.32);
}

.trigger-panel {
  position: relative;
  overflow: hidden;
  isolation: isolate;
  background:
    linear-gradient(180deg, rgba(11, 42, 96, 0.74), rgba(6, 20, 56, 0.92)),
    rgba(8, 29, 70, 0.82);
}

.trigger-panel::before {
  content: "";
  position: absolute;
  inset: 0;
  z-index: -2;
  pointer-events: none;
  background:
    linear-gradient(180deg, rgba(6, 17, 47, 0.04), rgba(6, 17, 47, 0.66)),
    url("/assets/generated-visuals/screen-trigger-panel-hud.png") center top / cover no-repeat;
  opacity: 0.42;
}

.trigger-panel::after {
  content: "";
  position: absolute;
  inset: 0;
  z-index: -1;
  pointer-events: none;
  background:
    radial-gradient(circle at 50% 18%, rgba(255, 67, 95, 0.18), transparent 24%),
    radial-gradient(circle at 82% 82%, rgba(47, 186, 255, 0.14), transparent 28%),
    linear-gradient(180deg, transparent, rgba(4, 15, 42, 0.5));
}

.trigger-panel :deep(.tech-panel__body) {
  position: relative;
  display: grid;
  gap: 10px;
}

.trigger-radar {
  position: relative;
  display: grid;
  grid-template-columns: 48px minmax(0, 1fr);
  align-items: center;
  gap: 9px;
  min-height: 68px;
  padding: 8px 9px;
  overflow: hidden;
  border: 1px solid rgba(88, 186, 255, 0.18);
  border-radius: 5px;
  background:
    linear-gradient(135deg, rgba(14, 47, 104, 0.76), rgba(8, 23, 61, 0.82)),
    rgba(5, 20, 54, 0.7);
  box-shadow: inset 0 0 28px rgba(69, 170, 255, 0.08), 0 8px 18px rgba(2, 12, 38, 0.26);
}

.trigger-radar::before {
  content: "";
  position: absolute;
  inset: 5px;
  border: 1px solid rgba(95, 197, 255, 0.1);
  border-radius: 4px;
  pointer-events: none;
}

.trigger-radar__core {
  position: relative;
  display: grid;
  place-items: center;
  width: 48px;
  height: 48px;
  border: 1px solid rgba(86, 205, 255, 0.28);
  border-radius: 50%;
  background:
    repeating-radial-gradient(circle, rgba(88, 205, 255, 0.18) 0 1px, transparent 1px 8px),
    radial-gradient(circle, rgba(255, 74, 108, 0.3), rgba(25, 102, 212, 0.12) 56%, transparent 62%);
  box-shadow: inset 0 0 16px rgba(86, 205, 255, 0.14), 0 0 22px rgba(255, 75, 106, 0.16);
}

.trigger-radar__core::before,
.trigger-radar__core::after {
  content: "";
  position: absolute;
  inset: 6px;
  border-radius: 50%;
  border: 1px solid rgba(255, 87, 122, 0.26);
}

.trigger-radar__core::after {
  inset: 13px;
  border-color: rgba(86, 205, 255, 0.28);
}

.trigger-radar__core i {
  position: relative;
  z-index: 1;
  width: 12px;
  height: 22px;
  border-radius: 999px 999px 3px 3px;
  background: #ff4b65;
  box-shadow: 0 0 14px rgba(255, 75, 101, 0.88);
}

.trigger-radar__core i::after {
  content: "";
  position: absolute;
  left: 50%;
  bottom: -6px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: inherit;
  transform: translateX(-50%);
}

.trigger-radar__body {
  position: relative;
  z-index: 1;
  display: grid;
  gap: 2px;
  min-width: 0;
}

.trigger-radar__body span,
.trigger-radar__body em {
  min-width: 0;
  overflow: hidden;
  color: #8fb8ef;
  font-size: 11px;
  font-style: normal;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.trigger-radar__body strong {
  min-width: 0;
  overflow: hidden;
  color: #fff;
  font-size: 17px;
  line-height: 1.1;
  text-overflow: ellipsis;
  text-shadow: 0 0 14px rgba(255, 85, 117, 0.34);
  white-space: nowrap;
}

.trigger-radar.is-blue .trigger-radar__core i {
  background: #36d6ff;
  box-shadow: 0 0 14px rgba(54, 214, 255, 0.82);
}

.trigger-radar.is-amber .trigger-radar__core i {
  background: #ffd15c;
  box-shadow: 0 0 14px rgba(255, 209, 92, 0.82);
}

.trigger-list {
  gap: 7px;
}

.trigger-row {
  position: relative;
  display: grid;
  grid-template-columns: 13px minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  min-height: 54px;
  padding: 8px 9px 9px;
  overflow: hidden;
  border: 1px solid rgba(99, 180, 255, 0.14);
  border-radius: 5px;
  color: #b6cef5;
  background:
    linear-gradient(90deg, rgba(31, 84, 151, 0.3), rgba(8, 27, 68, 0.56)),
    rgba(5, 20, 54, 0.64);
  cursor: pointer;
  text-align: left;
  transition: border-color 160ms ease, background 160ms ease, box-shadow 160ms ease, transform 160ms ease;
}

.trigger-row::before {
  content: "";
  position: absolute;
  inset: 0;
  background: linear-gradient(90deg, rgba(255, 85, 117, 0.12), transparent 45%, rgba(55, 201, 255, 0.08));
  opacity: 0;
  transition: opacity 160ms ease;
}

.trigger-row:hover {
  border-color: rgba(94, 208, 255, 0.38);
  background:
    linear-gradient(90deg, rgba(37, 104, 182, 0.38), rgba(10, 32, 78, 0.66)),
    rgba(5, 20, 54, 0.72);
  box-shadow: inset 2px 0 0 rgba(86, 205, 255, 0.54), 0 0 16px rgba(40, 147, 255, 0.12);
  transform: translateY(-1px);
}

.trigger-row:hover::before {
  opacity: 1;
}

.trigger-row__signal {
  position: relative;
  z-index: 1;
  display: grid;
  place-items: center;
  width: 13px;
  height: 28px;
}

.trigger-row__signal::before {
  content: "";
  width: 1px;
  height: 28px;
  background: linear-gradient(180deg, transparent, rgba(94, 208, 255, 0.4), transparent);
}

.trigger-row__signal i {
  position: absolute;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #47d7ff;
  box-shadow: 0 0 12px rgba(71, 215, 255, 0.7);
}

.trigger-row__body {
  position: relative;
  z-index: 1;
  display: grid;
  gap: 3px;
  min-width: 0;
}

.trigger-row__body span,
.trigger-row__body em {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.trigger-row__body span {
  color: #d9ecff;
  font-size: 12px;
  font-weight: 700;
}

.trigger-row__body em {
  color: #7f9fd1;
  font-size: 10px;
  font-style: normal;
}

.trigger-row strong {
  position: relative;
  z-index: 1;
  color: #fff;
  font-size: 19px;
  line-height: 1;
  font-variant-numeric: tabular-nums;
  text-shadow: 0 0 12px rgba(99, 198, 255, 0.38);
}

.trigger-row__bar {
  position: absolute;
  left: 30px;
  right: 9px;
  bottom: 5px;
  height: 2px;
  overflow: hidden;
  border-radius: 999px;
  background: rgba(76, 151, 255, 0.12);
}

.trigger-row__bar::before {
  content: "";
  display: block;
  width: var(--level);
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, rgba(78, 217, 255, 0.2), rgba(78, 217, 255, 0.82));
  box-shadow: 0 0 10px rgba(78, 217, 255, 0.38);
}

.trigger-row.is-red {
  border-color: rgba(255, 88, 124, 0.24);
}

.trigger-row.is-red .trigger-row__signal i,
.trigger-row.is-red .trigger-row__bar::before {
  background: linear-gradient(90deg, rgba(255, 71, 104, 0.34), rgba(255, 71, 104, 0.92));
  box-shadow: 0 0 12px rgba(255, 71, 104, 0.62);
}

.trigger-row.is-amber .trigger-row__signal i,
.trigger-row.is-amber .trigger-row__bar::before {
  background: linear-gradient(90deg, rgba(255, 207, 88, 0.34), rgba(255, 207, 88, 0.92));
  box-shadow: 0 0 12px rgba(255, 207, 88, 0.56);
}

.trigger-row.is-green .trigger-row__signal i,
.trigger-row.is-green .trigger-row__bar::before {
  background: linear-gradient(90deg, rgba(51, 236, 177, 0.28), rgba(51, 236, 177, 0.86));
  box-shadow: 0 0 12px rgba(51, 236, 177, 0.46);
}

.left-metrics {
  display: grid;
  gap: 9px;
}

.left-metrics {
  grid-template-columns: 1fr;
}

.left-metrics :deep(.metric-tile) {
  position: relative;
  overflow: hidden;
  --metric-accent: #37c8ff;
  --metric-accent-soft: rgba(55, 200, 255, 0.18);
  --fx-color: var(--metric-accent);
  isolation: isolate;
  grid-template-columns: minmax(0, 1fr) auto;
  grid-template-areas:
    "label value"
    "hint value";
  align-items: center;
  gap: 4px 10px;
  min-height: 64px;
  padding: 9px 12px;
  border-color: color-mix(in srgb, var(--metric-accent) 42%, transparent);
  border-radius: 6px;
  background:
    linear-gradient(90deg, rgba(6, 18, 48, 0.92), rgba(8, 27, 70, 0.78)),
    rgba(14, 33, 77, 0.82);
  box-shadow:
    inset 0 0 0 1px rgba(170, 220, 255, 0.04),
    inset 0 0 26px var(--metric-accent-soft),
    0 10px 24px rgba(0, 0, 0, 0.18);
}

.left-metrics :deep(.metric-tile--green) {
  --metric-accent: #16e3c6;
  --metric-accent-soft: rgba(22, 227, 198, 0.16);
}

.left-metrics :deep(.metric-tile--red) {
  --metric-accent: #ff5d78;
  --metric-accent-soft: rgba(255, 93, 120, 0.18);
}

.left-metrics :deep(.metric-tile)::before {
  content: "";
  position: absolute;
  inset: -1px;
  z-index: 0;
  pointer-events: none;
  background: radial-gradient(circle at 86% 50%, var(--metric-accent-soft), transparent 46%);
  opacity: 0.72;
}

.left-metrics :deep(.metric-tile)::after {
  content: "";
  position: absolute;
  inset: auto 14px 7px 40%;
  height: 2px;
  pointer-events: none;
  background: linear-gradient(90deg, transparent, var(--metric-accent), transparent);
  border-radius: 999px;
  opacity: 0.78;
  transform: scaleX(0.58);
  transform-origin: right center;
  transition: transform 420ms ease, opacity 420ms ease;
  animation: metricTileSignal 3.2s ease-in-out infinite;
}

.left-metrics :deep(.metric-tile:hover)::after {
  opacity: 1;
  transform: scaleX(1);
}

.left-metrics :deep(.metric-tile__label) {
  grid-area: label;
  position: relative;
  z-index: 2;
  color: #a9c9ff;
  letter-spacing: 0;
}

.left-metrics :deep(.metric-tile__value) {
  grid-area: value;
  position: relative;
  z-index: 2;
  min-width: 34px;
  color: #eef7ff;
  font-size: 26px;
  font-weight: 800;
  text-align: right;
  text-shadow: 0 0 14px color-mix(in srgb, var(--metric-accent) 78%, transparent);
}

.left-metrics :deep(.metric-tile__hint) {
  grid-area: hint;
  position: relative;
  z-index: 2;
  color: #8fb5e8;
  font-size: 12px;
}

.left-metrics :deep(.metric-tile--green .metric-tile__value),
.left-metrics :deep(.metric-tile--red .metric-tile__value) {
  color: var(--metric-accent);
}

.screen-center {
  display: grid;
  grid-template-rows: auto minmax(300px, 1fr) auto minmax(124px, 0.36fr);
  align-content: stretch;
  gap: 10px;
  min-width: 0;
  min-height: 0;
  height: 100%;
}

.video-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  min-height: 34px;
  padding: 0 8px;
  border: 1px solid rgba(89, 170, 255, 0.32);
  background: rgba(17, 41, 91, 0.72);
}

.video-toolbar strong {
  color: #f5fbff;
  margin-right: 14px;
}

.video-toolbar span {
  color: #8fb2ea;
  font-size: 12px;
}

.time-slices {
  display: grid;
  grid-template-columns: repeat(6, 52px);
  gap: 2px;
  padding: 3px;
  min-height: 34px;
  border: 1px solid rgba(76, 163, 255, 0.34);
  border-radius: 4px;
  background:
    linear-gradient(180deg, rgba(15, 52, 112, 0.86), rgba(7, 22, 58, 0.9)),
    rgba(6, 20, 54, 0.78);
  box-shadow: inset 0 0 0 1px rgba(122, 199, 255, 0.08), 0 8px 18px rgba(0, 16, 46, 0.28);
  justify-content: flex-end;
  white-space: nowrap;
}

.split-mode-button {
  position: relative;
  display: grid;
  grid-template-columns: 14px minmax(0, 1fr);
  align-items: center;
  gap: 4px;
  width: 52px;
  min-width: 0;
  height: 28px;
  padding: 0 5px;
  overflow: hidden;
  border: 1px solid transparent;
  border-radius: 3px;
  color: #93b7e9;
  background: rgba(255, 255, 255, 0.035);
  cursor: pointer;
  transition: color 160ms ease, background 160ms ease, border-color 160ms ease, box-shadow 160ms ease, transform 160ms ease;
}

.split-mode-button::before {
  content: "";
  position: absolute;
  inset: 0;
  background: linear-gradient(120deg, transparent 18%, rgba(255, 255, 255, 0.16), transparent 82%);
  opacity: 0;
  transform: translateX(-72%);
  transition: opacity 160ms ease, transform 360ms ease;
}

.split-mode-button:hover {
  color: #e8f7ff;
  border-color: rgba(89, 188, 255, 0.34);
  background: rgba(40, 104, 180, 0.28);
  transform: translateY(-1px);
}

.split-mode-button:hover::before {
  opacity: 1;
  transform: translateX(72%);
}

.split-mode-button:focus-visible {
  outline: 1px solid rgba(103, 210, 255, 0.92);
  outline-offset: 2px;
}

.split-mode-button.active {
  color: #ffffff;
  border-color: rgba(96, 209, 255, 0.7);
  background:
    linear-gradient(180deg, rgba(32, 183, 255, 0.82), rgba(22, 86, 232, 0.9)),
    #185be6;
  box-shadow: inset 0 0 0 1px rgba(220, 250, 255, 0.26), 0 0 16px rgba(37, 158, 255, 0.44);
}

.split-mode-icon {
  display: grid;
  grid-template-columns: repeat(var(--split-grid), minmax(0, 1fr));
  grid-auto-rows: 1fr;
  gap: 1px;
  width: 14px;
  height: 14px;
  padding: 1px;
  border: 1px solid rgba(101, 183, 255, 0.3);
  border-radius: 2px;
  background: rgba(3, 14, 38, 0.6);
  box-shadow: inset 0 0 8px rgba(74, 170, 255, 0.12);
}

.split-mode-icon i {
  display: block;
  min-width: 0;
  min-height: 0;
  border-radius: 1px;
  background: rgba(126, 199, 255, 0.62);
}

.split-mode-button.active .split-mode-icon {
  border-color: rgba(226, 250, 255, 0.66);
  background: rgba(0, 31, 82, 0.42);
}

.split-mode-button.active .split-mode-icon i {
  background: #e8fbff;
}

.split-mode-label {
  position: relative;
  z-index: 1;
  display: grid;
  grid-template-columns: auto;
  justify-items: start;
  line-height: 1;
}

.split-mode-label strong {
  color: currentColor;
  font-size: 13px;
  font-weight: 800;
}

.split-mode-label em {
  margin-top: 1px;
  color: currentColor;
  font-size: 9px;
  font-style: normal;
  opacity: 0.82;
}

.main-video {
  position: relative;
  display: grid;
  place-items: center;
  min-height: 0;
  height: 100%;
  overflow: hidden;
  contain: layout paint;
  border: 1px solid rgba(74, 162, 255, 0.76);
  background: #000;
  box-shadow: inset 0 0 0 1px rgba(145, 210, 255, 0.08), 0 0 24px rgba(32, 107, 238, 0.2);
}

.main-video::before,
.main-video::after {
  content: none;
}

.main-video img {
  width: 100%;
  height: 100%;
  min-height: 0;
  object-fit: contain;
  background: #030713;
}

.video-wall {
  position: relative;
  z-index: 1;
  display: grid;
  width: 100%;
  height: 100%;
  min-height: 0;
  gap: 6px;
  padding: 6px;
}

.video-wall--4 {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.video-wall--6,
.video-wall--8,
.video-wall--9 {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.video-wall--16 {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}

.video-wall__tile {
  position: relative;
  overflow: hidden;
  contain: layout paint;
  min-height: 0;
  border: 1px solid rgba(74, 162, 255, 0.42);
  border-radius: 3px;
  color: #dcecff;
  background:
    radial-gradient(circle at 50% 42%, rgba(56, 214, 255, 0.13), transparent 30%),
    #030713;
  cursor: pointer;
  transition: border-color 160ms ease, box-shadow 160ms ease, transform 160ms ease;
}

.video-wall__tile:hover,
.video-wall__tile.active {
  border-color: rgba(56, 214, 255, 0.82);
  box-shadow: inset 0 0 0 1px rgba(56, 214, 255, 0.24), 0 0 18px rgba(56, 214, 255, 0.22);
}

.video-wall__tile:hover {
  transform: translateY(-1px);
}

.video-wall__tile img {
  display: block;
  width: 100%;
  height: 100%;
  min-height: 0;
  object-fit: contain;
  background: #030713;
}

.video-wall__blank,
.video-wall-offline {
  display: block;
  width: 100%;
  height: 100%;
  min-height: 0;
  object-fit: cover;
}

.video-wall__blank {
  display: grid;
  place-items: center;
  color: #6f8fbd;
}

.video-wall-offline {
  position: relative;
  display: grid;
  align-content: center;
  justify-items: start;
  gap: 5px;
  padding: 14px 12px 38px;
  color: #dcecff;
  text-align: left;
  background:
    radial-gradient(circle at 18% 18%, rgba(56, 214, 255, 0.17), transparent 34%),
    linear-gradient(135deg, rgba(6, 20, 52, 0.92), rgba(9, 31, 72, 0.82));
}

.video-wall-offline::before {
  content: "";
  position: absolute;
  inset: 8px;
  border: 1px solid rgba(110, 190, 255, 0.16);
  pointer-events: none;
}

.video-wall-offline span {
  position: relative;
  z-index: 1;
  padding: 2px 6px;
  border: 1px solid rgba(96, 172, 255, 0.22);
  border-radius: 999px;
  color: #9edaff;
  background: rgba(4, 16, 48, 0.58);
  font-size: 10px;
}

.video-wall-offline strong,
.video-wall-offline small,
.video-wall-offline em {
  position: relative;
  z-index: 1;
  min-width: 0;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
}

.video-wall-offline strong {
  color: #f5fbff;
  font-size: 13px;
  white-space: nowrap;
}

.video-wall-offline small {
  color: #8fb2ea;
  font-size: 11px;
  white-space: nowrap;
}

.video-wall-offline em {
  display: -webkit-box;
  color: #6f8fbd;
  font-size: 10px;
  font-style: normal;
  line-height: 1.35;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.video-wall-offline.is-critical span {
  color: #ffd6dc;
  border-color: rgba(255, 93, 113, 0.34);
  background: rgba(255, 93, 113, 0.12);
}

.video-wall-offline.is-attention span {
  color: #ffe6af;
  border-color: rgba(255, 209, 102, 0.34);
  background: rgba(255, 209, 102, 0.1);
}

.video-wall__caption {
  position: absolute;
  left: 8px;
  right: 8px;
  bottom: 8px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.video-wall__caption strong {
  overflow: hidden;
  color: #fff;
  font-size: 12px;
  white-space: nowrap;
  text-overflow: ellipsis;
  text-shadow: 0 1px 8px #000;
}

.video-wall__tile.is-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border-style: dashed;
  color: #6f8fbd;
  text-align: center;
}

.video-wall__tile.is-empty strong {
  max-width: 100%;
  overflow: hidden;
  color: #8fbaff;
  font-size: 13px;
  line-height: 1.2;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.video-wall__add {
  display: grid;
  flex: 0 0 38px;
  place-items: center;
  width: 38px;
  height: 38px;
  border: 1px solid rgba(125, 196, 255, 0.34);
  border-radius: 50%;
  color: #8fbaff;
  font-size: 28px;
  font-weight: 700;
  line-height: 1;
}

.video-placeholder,
.empty-video {
  display: grid;
  place-items: center;
  gap: 10px;
  color: #8ba8d8;
}

.video-offline-panel {
  position: relative;
  z-index: 3;
  display: grid;
  gap: 10px;
  width: min(94%, 760px);
  max-height: calc(100% - 22px);
  padding: 14px 18px;
  overflow: hidden;
  border: 1px solid rgba(96, 172, 255, 0.28);
  border-radius: 4px;
  color: #dcecff;
  background:
    radial-gradient(circle at 90% 12%, rgba(255, 209, 102, 0.12), transparent 28%),
    radial-gradient(circle at 12% 18%, rgba(56, 214, 255, 0.18), transparent 34%),
    linear-gradient(135deg, rgba(5, 18, 48, 0.94), rgba(9, 31, 72, 0.9));
  box-shadow: inset 0 0 0 1px rgba(149, 216, 255, 0.06), 0 16px 40px rgba(0, 0, 0, 0.26);
}

.video-offline-panel::before {
  content: "";
  position: absolute;
  inset: 0;
  border: 1px solid transparent;
  background:
    linear-gradient(90deg, #38d6ff, transparent 26%) top left / 38% 1px no-repeat,
    linear-gradient(180deg, #38d6ff, transparent 26%) top left / 1px 38% no-repeat,
    linear-gradient(270deg, rgba(255, 209, 102, 0.72), transparent 26%) bottom right / 38% 1px no-repeat,
    linear-gradient(0deg, rgba(255, 209, 102, 0.72), transparent 26%) bottom right / 1px 38% no-repeat;
  opacity: 0.8;
  pointer-events: none;
}

.video-offline-panel.is-critical {
  border-color: rgba(255, 93, 113, 0.46);
}

.video-offline-panel__header,
.offline-facts,
.offline-workbench {
  position: relative;
  z-index: 1;
}

.video-offline-panel__header {
  display: grid;
  grid-template-columns: 46px minmax(0, 1fr);
  align-items: start;
  gap: 14px;
}

.video-offline-panel__icon {
  display: grid;
  place-items: center;
  width: 42px;
  height: 42px;
  border: 1px solid rgba(96, 172, 255, 0.24);
  border-radius: 6px;
  color: #88dfff;
  background: rgba(4, 16, 48, 0.72);
  box-shadow: 0 0 18px rgba(56, 214, 255, 0.14);
}

.video-offline-panel__badge {
  display: inline-flex;
  max-width: 100%;
  padding: 3px 8px;
  overflow: hidden;
  border: 1px solid rgba(96, 172, 255, 0.24);
  border-radius: 999px;
  color: #9edaff;
  background: rgba(4, 16, 48, 0.62);
  font-size: 11px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.video-offline-panel__header strong {
  display: block;
  margin-top: 7px;
  overflow: hidden;
  color: #f7fbff;
  font-size: 21px;
  line-height: 1.1;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.video-offline-panel__header p {
  display: -webkit-box;
  margin: 6px 0 0;
  overflow: hidden;
  color: #91addd;
  font-size: 12px;
  line-height: 1.5;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.offline-facts {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.offline-facts span,
.offline-stream-grid span {
  position: relative;
  min-width: 0;
  padding: 7px 10px;
  border: 1px solid rgba(96, 172, 255, 0.18);
  border-radius: 4px;
  background: rgba(255, 255, 255, 0.045);
}

.offline-facts span::after,
.offline-stream-grid span::after {
  content: "";
  position: absolute;
  top: 8px;
  right: 8px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #58acff;
  box-shadow: 0 0 10px rgba(88, 172, 255, 0.42);
}

.offline-facts .is-green::after,
.offline-stream-grid .is-green::after {
  background: #47f7cf;
}

.offline-facts .is-amber::after,
.offline-stream-grid .is-amber::after {
  background: #ffd166;
}

.offline-facts .is-red::after,
.offline-stream-grid .is-red::after {
  background: #ff5d71;
}

.offline-facts small,
.offline-facts strong,
.offline-stream-grid small,
.offline-stream-grid strong {
  display: block;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.offline-facts small,
.offline-stream-grid small {
  padding-right: 12px;
  color: #86a9dc;
  font-size: 10px;
}

.offline-facts strong,
.offline-stream-grid strong {
  margin-top: 5px;
  color: #f7fbff;
  font-size: 13px;
}

.offline-workbench {
  display: grid;
  grid-template-columns: minmax(0, 0.95fr) minmax(0, 1.05fr);
  gap: 8px;
  min-height: 0;
}

.offline-block {
  display: grid;
  align-content: start;
  gap: 8px;
  min-width: 0;
  min-height: 0;
  padding: 10px 12px;
  border: 1px solid rgba(96, 172, 255, 0.16);
  border-radius: 4px;
  background: rgba(4, 16, 48, 0.48);
}

.offline-block--next {
  grid-template-rows: auto minmax(0, 1fr) auto;
}

.offline-block__title {
  color: #b9d8ff;
  font-size: 12px;
  font-weight: 800;
}

.offline-stream-grid {
  display: grid;
  gap: 7px;
}

.offline-stream-grid span {
  display: grid;
  grid-template-columns: 72px minmax(0, 1fr);
  align-items: center;
  min-height: 34px;
}

.offline-stream-grid strong {
  overflow: visible;
  white-space: normal;
  text-overflow: clip;
  line-height: 1.35;
  overflow-wrap: anywhere;
}

.offline-guidance {
  display: grid;
  gap: 7px;
}

.offline-guidance p {
  display: grid;
  grid-template-columns: 20px minmax(0, 1fr);
  align-items: start;
  gap: 7px;
  margin: 0;
  color: #b6cff8;
  font-size: 12px;
  line-height: 1.45;
}

.offline-guidance b {
  display: grid;
  width: 18px;
  height: 18px;
  border-radius: 4px;
  color: #041331;
  background: #42e6ff;
  font-size: 11px;
  place-items: center;
}

.offline-guidance span {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.offline-action-row {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  padding-top: 1px;
}

.offline-action-row button {
  min-height: 30px;
  padding: 0 11px;
  border: 1px solid rgba(66, 230, 255, 0.34);
  border-radius: 4px;
  color: #dbf8ff;
  background: rgba(66, 230, 255, 0.1);
  font-size: 12px;
  cursor: pointer;
  transition: border-color 160ms ease, background 160ms ease, transform 160ms ease;
}

.offline-action-row button:hover {
  border-color: rgba(66, 230, 255, 0.72);
  background: rgba(66, 230, 255, 0.18);
  transform: translateY(-1px);
}

.empty-video {
  border: 0;
  background: transparent;
  cursor: pointer;
}

.video-caption {
  position: absolute;
  left: 10px;
  right: 10px;
  bottom: 10px;
  display: flex;
  justify-content: space-between;
  gap: 10px;
  color: #dcecff;
  font-size: 12px;
}

.alarm-summary {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
  color: #9eb8e8;
  font-size: 12px;
}

.alarm-summary strong {
  color: #fff;
}

.screen-alarm-row {
  --alarm-sheet: url('/assets/generated-alert/alarm-emergency-ui-sheet.png');
  --alarm-accent: #ff5d71;
  --alarm-accent-soft: rgba(255, 93, 113, 0.16);
  --alarm-glow: rgba(255, 93, 113, 0.34);
  position: relative;
  isolation: isolate;
  display: grid;
  grid-template-columns: 46px minmax(0, 1fr);
  align-items: center;
  gap: 8px;
  width: 100%;
  min-height: 78px;
  padding: 8px;
  overflow: hidden;
  border: 1px solid rgba(255, 93, 113, 0.46);
  border-radius: 6px;
  color: #eaf4ff;
  background:
    linear-gradient(135deg, rgba(255, 93, 113, 0.2), rgba(10, 29, 73, 0.86) 42%, rgba(7, 20, 53, 0.94)),
    rgba(255, 93, 113, 0.08);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.04), 0 0 18px rgba(255, 93, 113, 0.12);
  text-align: left;
  cursor: pointer;
  transition: border-color 160ms ease, box-shadow 160ms ease, transform 160ms ease;
}

.screen-alarm-row.is-warning {
  --alarm-accent: #ffd166;
  --alarm-accent-soft: rgba(255, 209, 102, 0.16);
  --alarm-glow: rgba(255, 209, 102, 0.28);
  border-color: rgba(255, 209, 102, 0.34);
}

.screen-alarm-row.is-normal {
  --alarm-accent: #58acff;
  --alarm-accent-soft: rgba(88, 172, 255, 0.14);
  --alarm-glow: rgba(88, 172, 255, 0.22);
  border-color: rgba(88, 172, 255, 0.26);
}

.screen-alarm-row::before,
.screen-alarm-row::after {
  content: "";
  position: absolute;
  inset: 0;
  z-index: -1;
  pointer-events: none;
}

.screen-alarm-row::before {
  background-image: var(--alarm-sheet);
  background-size: 200% 200%;
  background-position: 100% 100%;
  mix-blend-mode: screen;
  opacity: 0.3;
}

.screen-alarm-row::after {
  left: auto;
  width: 58%;
  background:
    linear-gradient(90deg, transparent, var(--alarm-accent-soft)),
    var(--alarm-sheet);
  background-size: 100% 100%, 200% 200%;
  background-position: center, 100% 0;
  opacity: 0.22;
  -webkit-mask-image: linear-gradient(90deg, transparent, #000 42%);
  mask-image: linear-gradient(90deg, transparent, #000 42%);
}

.screen-alarm-row:hover {
  border-color: color-mix(in srgb, var(--alarm-accent) 72%, #ffffff 10%);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.07), 0 0 22px var(--alarm-glow);
  transform: translateY(-1px);
}

.screen-alarm-row__art {
  position: relative;
  z-index: 1;
  display: grid;
  place-items: center;
  width: 42px;
  height: 48px;
  overflow: hidden;
  border: 1px solid rgba(255, 93, 113, 0.28);
  border-radius: 8px;
  background-image: var(--alarm-sheet);
  background-size: 210% 210%;
  background-position: 0 0;
  box-shadow: inset 0 0 16px rgba(255, 93, 113, 0.18), 0 0 15px var(--alarm-glow);
}

.screen-alarm-row.is-critical .screen-alarm-row__art {
  animation: alarmBadgePulse 2.8s ease-in-out infinite;
}

.screen-alarm-row__icon {
  display: grid;
  place-items: center;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  color: #fff;
  background: rgba(255, 93, 113, 0.58);
  font-weight: 900;
  line-height: 1;
  text-shadow: 0 0 10px rgba(255, 255, 255, 0.7);
}

.screen-alarm-row__body {
  position: relative;
  z-index: 1;
  display: grid;
  gap: 4px;
  min-width: 0;
}

.screen-alarm-row__meta,
.screen-alarm-row__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.screen-alarm-row strong,
.screen-alarm-row__meta small,
.screen-alarm-row__foot em,
.screen-alarm-row__foot i {
  display: block;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.screen-alarm-row strong {
  color: #fff;
  font-size: 15px;
  line-height: 1.12;
  letter-spacing: 0;
}

.screen-alarm-row__meta small {
  color: #9eb8e8;
  font-size: 10px;
}

.screen-alarm-row__meta b {
  flex: 0 0 auto;
  padding: 2px 6px;
  border: 1px solid color-mix(in srgb, var(--alarm-accent) 46%, transparent);
  border-radius: 999px;
  color: #ffeef4;
  background: color-mix(in srgb, var(--alarm-accent) 18%, transparent);
  font-size: 10px;
  line-height: 1.2;
}

.screen-alarm-row__foot em,
.screen-alarm-row__foot i {
  color: #8fb2ea;
  font-size: 10px;
  font-style: normal;
}

.screen-alarm-row__foot i {
  flex: 0 0 auto;
  color: var(--alarm-accent);
  font-weight: 800;
}

.screen-alarm-row__signal {
  position: relative;
  display: block;
  height: 9px;
  overflow: hidden;
  border: 1px solid rgba(255, 93, 113, 0.12);
  border-radius: 999px;
  background:
    linear-gradient(90deg, rgba(5, 18, 48, 0.36), rgba(255, 93, 113, 0.08), rgba(5, 18, 48, 0.36)),
    var(--alarm-sheet);
  background-size: 100% 100%, 200% 200%;
  background-position: center, 0 100%;
  opacity: 0.86;
}

.screen-alarm-row__signal::after {
  content: "";
  position: absolute;
  inset: -1px;
  background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.74), transparent);
  transform: translateX(-115%);
  animation: alarmSignalSweep 3.2s ease-in-out infinite;
}

.screen-empty-row {
  display: block;
  width: 100%;
  padding: 9px;
  border: 1px solid rgba(99, 180, 255, 0.14);
  border-radius: 4px;
  color: #8aa8d9;
  background: rgba(255, 255, 255, 0.04);
  text-align: left;
  cursor: pointer;
}

.work-order-radar {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.work-order-radar div {
  display: grid;
  place-items: center;
  min-height: 72px;
  border: 1px solid rgba(99, 180, 255, 0.16);
  border-radius: 4px;
  background: rgba(255, 255, 255, 0.05);
}

.work-order-radar strong {
  color: #fff;
  font-size: 26px;
}

.work-order-radar span {
  color: #8aa8d9;
  font-size: 12px;
}

.trend-bars {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  align-items: end;
  gap: 8px;
  min-height: 104px;
  margin-top: 8px;
}

.trend-bars button {
  display: grid;
  align-items: end;
  justify-items: center;
  gap: 6px;
  min-height: 94px;
  border: 0;
  color: #8aa8d9;
  background: transparent;
  font-size: 11px;
  cursor: pointer;
}

.trend-bars i {
  display: block;
  width: 16px;
  border-radius: 999px 999px 0 0;
  background: linear-gradient(180deg, #39d4ff, #326dff);
  box-shadow: 0 0 12px rgba(57, 212, 255, 0.44);
  transform-origin: bottom;
  animation: barPulse 2.8s ease-in-out infinite;
}

.screen-command-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}

.screen-command-strip button {
  position: relative;
  overflow: hidden;
  display: flex;
  min-height: 32px;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 0 10px;
  border: 1px solid rgba(96, 172, 255, 0.24);
  border-radius: 4px;
  color: #9eb8e8;
  background: linear-gradient(180deg, rgba(23, 50, 110, 0.76), rgba(12, 29, 73, 0.82));
  cursor: pointer;
  transition: border-color 160ms ease, color 160ms ease, transform 160ms ease, box-shadow 160ms ease;
}

.screen-command-strip button::before {
  content: "";
  position: absolute;
  inset: 0;
  background: linear-gradient(110deg, transparent, rgba(56, 214, 255, 0.13), transparent);
  transform: translateX(-100%);
  transition: transform 420ms ease;
}

.screen-command-strip button:hover {
  color: #ffffff;
  border-color: rgba(56, 214, 255, 0.58);
  box-shadow: 0 0 18px rgba(56, 214, 255, 0.15);
  transform: translateY(-1px);
}

.screen-command-strip button:hover::before {
  transform: translateX(100%);
}

.screen-command-strip span,
.screen-command-strip strong {
  position: relative;
  z-index: 1;
  min-width: 0;
  overflow: visible;
  white-space: normal;
  overflow-wrap: anywhere;
  line-height: 1.15;
}

.screen-command-strip span {
  font-size: 12px;
}

.screen-command-strip strong {
  color: #f4fbff;
  font-size: 13px;
}

.screen-visual-deck {
  display: grid;
  grid-template-columns: minmax(0, 1.25fr) minmax(0, 0.86fr) minmax(0, 0.86fr) minmax(0, 1.05fr);
  gap: 8px;
  min-width: 0;
  min-height: 0;
}

.visual-card {
  --visual-accent: #38d6ff;
  --visual-accent-soft: rgba(56, 214, 255, 0.18);
  --fx-color: var(--visual-accent);
  position: relative;
  overflow: hidden;
  contain: paint;
  isolation: isolate;
  display: grid;
  min-width: 0;
  min-height: 118px;
  gap: 4px;
  padding: 8px 10px;
  border: 1px solid color-mix(in srgb, var(--visual-accent) 34%, transparent);
  border-radius: 6px;
  color: #dcecff;
  background:
    radial-gradient(circle at 24% 8%, var(--visual-accent-soft), transparent 34%),
    linear-gradient(180deg, rgba(18, 45, 101, 0.82), rgba(6, 18, 50, 0.94));
  text-align: left;
  cursor: pointer;
  box-shadow:
    inset 0 0 0 1px rgba(149, 216, 255, 0.06),
    inset 0 -18px 32px rgba(3, 11, 34, 0.28),
    0 10px 24px rgba(0, 0, 0, 0.16);
  transition: border-color 160ms ease, box-shadow 160ms ease, transform 160ms ease;
}

.visual-card--alarm {
  --visual-accent: #44e1ff;
  --visual-accent-soft: rgba(68, 225, 255, 0.16);
}

.visual-card--loop {
  --visual-accent: #25f0d2;
  --visual-accent-soft: rgba(37, 240, 210, 0.15);
}

.visual-card--access {
  --visual-accent: #ffc45d;
  --visual-accent-soft: rgba(255, 196, 93, 0.15);
}

.visual-card--flow {
  --visual-accent: #41efb8;
  --visual-accent-soft: rgba(65, 239, 184, 0.14);
}

.visual-card--loop {
  grid-template-columns: 58px minmax(0, 1fr);
  grid-template-areas:
    "head head"
    "ring stats";
  align-content: center;
}

.visual-card--loop .visual-card__head {
  grid-area: head;
}

.visual-card--loop .visual-ring {
  grid-area: ring;
  justify-self: center;
  margin: 0;
}

.visual-card--loop .visual-mini-stats {
  grid-area: stats;
  align-self: center;
}

.visual-card--access {
  grid-template-columns: 56px minmax(0, 1fr);
  grid-template-areas:
    "head head"
    "ring slots"
    "foot foot";
}

.visual-card--access .visual-card__head {
  grid-area: head;
}

.visual-card--access .visual-ring {
  grid-area: ring;
  align-self: center;
  justify-self: center;
  margin: 0;
}

.visual-card--access .channel-slots {
  grid-area: slots;
  align-self: center;
}

.visual-card--access .visual-card__foot {
  grid-area: foot;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 4px;
}

.visual-card::before {
  content: "";
  position: absolute;
  inset: 0;
  z-index: 2;
  pointer-events: none;
  border: 1px solid transparent;
  background:
    linear-gradient(90deg, var(--visual-accent), transparent 28%) top left / 44% 1px no-repeat,
    linear-gradient(180deg, var(--visual-accent), transparent 28%) top left / 1px 46% no-repeat,
    linear-gradient(270deg, color-mix(in srgb, var(--visual-accent) 76%, transparent), transparent 28%) bottom right / 46% 1px no-repeat,
    linear-gradient(0deg, color-mix(in srgb, var(--visual-accent) 76%, transparent), transparent 28%) bottom right / 1px 46% no-repeat;
  opacity: 0.58;
}

.visual-card::after {
  content: "";
  position: absolute;
  inset: -1px;
  z-index: 0;
  pointer-events: none;
  background: radial-gradient(circle at 82% 62%, var(--visual-accent-soft), transparent 58%);
  opacity: 0.56;
}

.visual-card:hover {
  border-color: color-mix(in srgb, var(--visual-accent) 72%, transparent);
  box-shadow:
    inset 0 0 0 1px color-mix(in srgb, var(--visual-accent) 18%, transparent),
    0 0 20px color-mix(in srgb, var(--visual-accent) 18%, transparent);
  transform: translateY(-1px);
}

.visual-card__scan {
  position: absolute;
  inset: 0;
  z-index: 1;
  pointer-events: none;
  background: linear-gradient(110deg, transparent, color-mix(in srgb, var(--visual-accent) 8%, transparent), transparent);
  transform: translateX(-110%);
  animation: visualDeckScan 8s linear infinite;
}

.visual-card__head,
.visual-card__foot,
.visual-axis,
.visual-mini-stats,
.channel-slots,
.flow-bars,
.visual-ring,
.visual-sparkline {
  position: relative;
  z-index: 3;
  min-width: 0;
}

.visual-card__head,
.visual-card__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.visual-card__head span,
.visual-card__head strong,
.visual-card__foot span,
.visual-mini-stats span,
.visual-mini-stats b {
  min-width: 0;
  overflow: visible;
  white-space: normal;
  overflow-wrap: anywhere;
  line-height: 1.16;
}

.visual-card__head span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: #a8c7f5;
  font-size: 11px;
  text-shadow: 0 0 8px rgba(56, 214, 255, 0.16);
}

.visual-card__head span::before {
  content: "";
  flex: 0 0 auto;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--visual-accent);
  box-shadow: 0 0 10px var(--visual-accent);
}

.visual-card__head strong {
  padding: 3px 7px;
  border: 1px solid color-mix(in srgb, var(--visual-accent) 24%, transparent);
  border-radius: 999px;
  color: #f7fbff;
  background: rgba(3, 13, 39, 0.46);
  font-size: 14px;
  text-align: right;
  text-shadow: 0 0 12px color-mix(in srgb, var(--visual-accent) 58%, transparent);
}

.visual-card__foot {
  flex-wrap: wrap;
}

.visual-card__foot span,
.visual-mini-stats span {
  color: #86a9dc;
  font-size: 11px;
}

.visual-card__foot span {
  padding: 3px 7px;
  border: 1px solid color-mix(in srgb, var(--visual-accent) 20%, transparent);
  border-radius: 999px;
  background: rgba(3, 14, 42, 0.58);
  box-shadow: inset 0 0 12px color-mix(in srgb, var(--visual-accent) 7%, transparent);
}

.visual-sparkline {
  width: 100%;
  height: 38px;
  overflow: visible;
  margin-top: 1px;
}

.visual-sparkline__base {
  fill: none;
  stroke: rgba(123, 190, 255, 0.18);
  stroke-width: 1;
}

.visual-sparkline__line {
  fill: none;
  stroke: #44e1ff;
  stroke-width: 2.6;
  stroke-linecap: round;
  stroke-linejoin: round;
  filter: drop-shadow(0 0 6px rgba(68, 225, 255, 0.56));
}

.visual-sparkline__flow {
  fill: none;
  stroke: #e8fcff;
  stroke-width: 2.8;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 34 240;
  stroke-dashoffset: 274;
  filter: drop-shadow(0 0 8px #44e1ff);
  animation: sparklineFlow 2.6s linear infinite;
}

.visual-sparkline circle {
  fill: #f7fbff;
  stroke: #44e1ff;
  stroke-width: 1.4;
  filter: drop-shadow(0 0 5px rgba(68, 225, 255, 0.8));
}

.visual-axis {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 3px;
}

.visual-axis span {
  overflow: hidden;
  color: #6f8fbd;
  font-size: 10px;
  text-align: center;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.visual-ring {
  --arc: 0deg;
  display: grid;
  place-items: center;
  width: 54px;
  height: 54px;
  margin: 0 auto;
  border-radius: 50%;
  border: 1px solid color-mix(in srgb, var(--visual-accent) 32%, transparent);
  background:
    radial-gradient(circle, rgba(5, 18, 48, 0.98) 0 49%, transparent 51%),
    conic-gradient(var(--visual-accent) 0deg var(--arc), rgba(102, 177, 255, 0.14) var(--arc) 360deg);
  box-shadow:
    inset 0 0 20px rgba(56, 214, 255, 0.12),
    0 0 20px color-mix(in srgb, var(--visual-accent) 18%, transparent);
}

.visual-ring::before,
.visual-ring::after {
  content: "";
  position: absolute;
  inset: 8px;
  border-radius: inherit;
  pointer-events: none;
}

.visual-ring::before {
  border: 1px dashed color-mix(in srgb, var(--visual-accent) 34%, transparent);
  animation: visualRingSpin 8s linear infinite;
}

.visual-ring::after {
  inset: 18px;
  background: radial-gradient(circle, color-mix(in srgb, var(--visual-accent) 20%, transparent), transparent 62%);
}

.visual-ring--cyan {
  background:
    radial-gradient(circle, rgba(5, 18, 48, 0.98) 0 49%, transparent 51%),
    conic-gradient(#42e6ff 0deg var(--arc), rgba(102, 177, 255, 0.14) var(--arc) 360deg);
  box-shadow: inset 0 0 20px rgba(56, 214, 255, 0.12), 0 0 18px rgba(66, 230, 255, 0.16);
}

.visual-ring strong,
.visual-ring span {
  display: block;
  grid-area: 1 / 1;
  text-align: center;
}

.visual-ring strong {
  margin-top: -8px;
  color: #ffffff;
  font-size: 17px;
  line-height: 1;
  text-shadow: 0 0 12px color-mix(in srgb, var(--visual-accent) 72%, transparent);
}

.visual-ring span {
  margin-top: 18px;
  color: #87aadc;
  font-size: 10px;
}

.visual-mini-stats {
  display: grid;
  gap: 4px;
}

.visual-mini-stats span {
  display: flex;
  justify-content: space-between;
  gap: 8px;
}

.visual-mini-stats b {
  color: #f7fbff;
  font-size: 12px;
}

.channel-slots {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 5px;
  padding: 1px 0;
}

.channel-slots i {
  display: block;
  height: 9px;
  border-radius: 999px;
  background: rgba(88, 172, 255, 0.22);
  box-shadow: inset 0 0 0 1px rgba(180, 224, 255, 0.08);
  animation: slotScanWave 2.8s ease-in-out infinite;
}

.channel-slots i:nth-child(2) {
  animation-delay: 0.25s;
}

.channel-slots i:nth-child(3) {
  animation-delay: 0.5s;
}

.channel-slots i:nth-child(4) {
  animation-delay: 0.75s;
}

.channel-slots i:nth-child(5) {
  animation-delay: 1s;
}

.channel-slots i:nth-child(6) {
  animation-delay: 1.25s;
}

.channel-slots i:nth-child(7) {
  animation-delay: 1.5s;
}

.channel-slots i:nth-child(8) {
  animation-delay: 1.75s;
}

.channel-slots i.is-green {
  background: linear-gradient(90deg, #20c997, #47f7cf);
  box-shadow: 0 0 9px rgba(71, 247, 207, 0.44);
}

.channel-slots i.is-amber {
  background: linear-gradient(90deg, #ff9f43, #ffd166);
  box-shadow: 0 0 9px rgba(255, 209, 102, 0.38);
}

.channel-slots i.is-red {
  background: linear-gradient(90deg, #ff5d71, #f59e0b);
  box-shadow: 0 0 9px rgba(255, 93, 113, 0.4);
}

.channel-slots i.is-blue {
  background: rgba(88, 172, 255, 0.22);
}

.flow-bars {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  align-items: end;
  gap: 5px;
  min-height: 44px;
  padding-top: 2px;
}

.flow-bars span {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-items: end;
  justify-items: center;
  gap: 2px;
  min-width: 0;
  min-height: 46px;
}

.flow-bars i {
  display: block;
  width: 9px;
  min-height: 4px;
  border-radius: 999px 999px 0 0;
  transform-origin: bottom;
  animation: barPulse 2.8s ease-in-out infinite;
}

.flow-bars i.is-created {
  background: linear-gradient(180deg, #42e6ff, #2374ff);
  box-shadow: 0 0 10px rgba(66, 230, 255, 0.38);
}

.flow-bars i.is-resolved {
  background: linear-gradient(180deg, #4ff0b3, #13b985);
  box-shadow: 0 0 10px rgba(79, 240, 179, 0.34);
}

.flow-bars span:nth-child(2) i {
  animation-delay: 0.2s;
}

.flow-bars span:nth-child(3) i {
  animation-delay: 0.4s;
}

.flow-bars span:nth-child(4) i {
  animation-delay: 0.6s;
}

.flow-bars span:nth-child(5) i {
  animation-delay: 0.8s;
}

.flow-bars span:nth-child(6) i {
  animation-delay: 1s;
}

.flow-bars span:nth-child(7) i {
  animation-delay: 1.2s;
}

.flow-bars em {
  grid-column: 1 / -1;
  overflow: hidden;
  width: 100%;
  color: #6f8fbd;
  font-size: 10px;
  font-style: normal;
  text-align: center;
  white-space: nowrap;
  text-overflow: ellipsis;
}

@keyframes videoScan {
  from {
    transform: translateY(-58%);
  }

  to {
    transform: translateY(138%);
  }
}

@keyframes barPulse {
  0%,
  100% {
    filter: brightness(1);
    transform: scaleY(1);
  }

  50% {
    filter: brightness(1.45);
    transform: scaleY(1.12);
  }
}

@keyframes sparklineFlow {
  from {
    stroke-dashoffset: 274;
  }

  to {
    stroke-dashoffset: 0;
  }
}

@keyframes slotScanWave {
  0%,
  100% {
    opacity: 0.68;
    filter: brightness(1);
  }

  45% {
    opacity: 1;
    filter: brightness(1.38);
  }
}

@keyframes visualDeckScan {
  0% {
    transform: translateX(-110%);
  }

  42%,
  100% {
    transform: translateX(110%);
  }
}

@keyframes visualRingSpin {
  to {
    transform: rotate(360deg);
  }
}

@keyframes metricTileSignal {
  0%,
  100% {
    opacity: 0.52;
    transform: scaleX(0.5);
  }

  46% {
    opacity: 1;
    transform: scaleX(1);
  }
}

@keyframes alarmBadgePulse {
  0%,
  100% {
    box-shadow: inset 0 0 16px rgba(255, 93, 113, 0.18), 0 0 15px rgba(255, 93, 113, 0.34);
  }

  50% {
    box-shadow: inset 0 0 18px rgba(255, 93, 113, 0.3), 0 0 26px rgba(255, 93, 113, 0.52);
  }
}

@keyframes alarmSignalSweep {
  0%,
  42% {
    transform: translateX(-115%);
  }

  72%,
  100% {
    transform: translateX(115%);
  }
}

@keyframes clockSweep {
  from {
    transform: translateX(-18%) rotate(0deg);
  }

  to {
    transform: translateX(-18%) rotate(360deg);
  }
}

@keyframes clockRingSpin {
  from {
    transform: rotate(0deg);
  }

  to {
    transform: rotate(360deg);
  }
}

@keyframes clockStatusPulse {
  0%,
  100% {
    opacity: 0.64;
    transform: scale(0.86);
  }

  50% {
    opacity: 1;
    transform: scale(1.14);
  }
}

@media (max-width: 1180px) {
  .dashboard-screen {
    grid-template-columns: 1fr;
    height: auto;
    min-height: calc(100vh - 78px);
    overflow: visible;
  }

  .screen-center {
    grid-template-rows: auto minmax(320px, 56vh) auto auto;
  }

  .screen-visual-deck {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .video-offline-panel {
    width: calc(100% - 18px);
  }
}

@media (max-width: 720px) {
  .dashboard-screen-frame :deep(.screen-frame__left) {
    display: none;
  }

  .dashboard-screen-frame :deep(.screen-frame__top) {
    gap: 8px;
  }

  .dashboard-screen-frame :deep(.screen-frame__top::before),
  .dashboard-screen-frame :deep(.screen-frame__top::after),
  .dashboard-screen-frame :deep(.screen-frame__line) {
    display: none;
  }

  .dashboard-screen-frame :deep(.screen-frame__title) {
    padding: 0 4px;
  }

  .dashboard-screen-frame :deep(.screen-frame__title h1) {
    font-size: 20px;
    line-height: 1.15;
    text-shadow: 0 0 12px rgba(84, 216, 255, 0.42);
  }

  .dashboard-screen-frame :deep(.screen-frame__right) {
    flex-wrap: wrap;
    gap: 6px;
  }

  .dashboard-screen {
    gap: 8px;
  }

  .screen-center {
    order: 1;
  }

  .screen-column--left {
    order: 2;
  }

  .screen-column--right {
    order: 3;
  }

  .screen-clock-card {
    width: min(100%, 280px);
    margin-inline: auto;
  }

  .screen-tabs {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .left-metrics {
    grid-template-columns: 1fr 1fr;
  }

  .screen-visual-deck {
    grid-template-columns: 1fr;
  }

  .offline-workbench {
    grid-template-columns: 1fr;
  }

  .offline-facts {
    grid-template-columns: 1fr 1fr;
  }

  .visual-card {
    min-height: 132px;
  }

  .video-toolbar,
  .video-caption {
    align-items: flex-start;
    flex-direction: column;
  }

  .video-wall--4,
  .video-wall--6,
  .video-wall--8,
  .video-wall--9,
  .video-wall--16,
  .screen-command-strip {
    grid-template-columns: 1fr 1fr;
  }

  .screen-command-strip button {
    min-height: 38px;
    padding: 0 9px;
  }
}

.empty-video__door {
  display: none;
}

.screen-skin-toggle {
  display: inline-flex;
  align-items: center;
  min-height: 24px;
  padding: 0 10px;
  border: 1px solid rgba(87, 209, 255, 0.32);
  border-radius: 4px;
  color: #cef1ff;
  background: rgba(8, 31, 75, 0.72);
  font-family: var(--admin-font-sans, inherit);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  transition: border-color 160ms ease, background 160ms ease, color 160ms ease;
}

.screen-skin-toggle:hover {
  border-color: rgba(87, 209, 255, 0.68);
  color: #ffffff;
  background: rgba(20, 62, 134, 0.86);
}

@media (max-width: 420px) {
  .time-slices {
    grid-template-columns: repeat(3, 52px);
    justify-content: start;
  }

  .video-offline-panel {
    max-height: none;
    overflow: visible;
  }

  .video-offline-panel__header,
  .offline-facts,
  .offline-workbench {
    grid-template-columns: 1fr;
  }

  .offline-stream-grid span {
    grid-template-columns: 1fr;
  }

  .screen-clock-card {
    grid-template-columns: 1fr;
    justify-items: center;
    text-align: center;
  }

  .screen-clock-card__body {
    width: 100%;
  }

  .screen-clock-card__top {
    justify-content: center;
    flex-wrap: wrap;
  }

  .screen-clock-card__date {
    justify-content: center;
    flex-wrap: wrap;
    text-align: center;
  }

  .screen-clock-card__footer {
    justify-content: center;
    flex-wrap: wrap;
  }
}

:global(.dashboard-screen-frame[data-perf-lite='true']::before),
:global(.dashboard-screen-frame[data-perf-lite='true']::after),
:global(.dashboard-screen-frame[data-perf-lite='true'] *),
:global(.dashboard-screen-frame[data-perf-lite='true'] *::before),
:global(.dashboard-screen-frame[data-perf-lite='true'] *::after) {
  animation: none !important;
  will-change: auto !important;
  backdrop-filter: none !important;
  mix-blend-mode: normal !important;
}

:global(.dashboard-screen-frame[data-perf-lite='true'] .screen-clock-card__ring::after),
:global(.dashboard-screen-frame[data-perf-lite='true'] .screen-frame__title h1) {
  filter: none !important;
}
</style>
