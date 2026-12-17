<template>
  <div class="elevator-config">
    <AdminPageHeader :title="configCommandSummary.title || '单梯参数配置'">
      <template #actions>
        <el-button size="small" @click="$router.back()">返回</el-button>
      </template>
    </AdminPageHeader>

    <div
      v-if="loadError"
      class="read-state-message is-error config-load-error"
    >
      <strong>{{ loadError }}</strong>
      <p>请从“设备管理”重新进入该电梯的参数配置页，或确认设备未被删除后再保存参数。</p>
      <el-button size="small" type="primary" @click="$router.push('/elevators')">
        返回设备管理
      </el-button>
    </div>

    <el-card class="status-card">
      <template #header>
        <div class="card-header">
          <span>监控状态</span>
          <el-button size="small" @click="refreshDiagnostics" :loading="diagnosticsLoading" :disabled="Boolean(loadError)">
            刷新诊断
          </el-button>
        </div>
      </template>

      <MonitorHealthCard
        :model="monitorHealth"
        :diagnostics="currentDiagnostics"
        title="当前监控状态"
        @action="handleHealthAction"
      />
      <p class="form-tip">楼层区目前使用画面变化辅助，尚未接入数字OCR；固定结构光流不能独立证明电梯升降。</p>
      <el-button :loading="floorInspectLoading" @click="inspectFloorDisplay">检查楼层区原始清晰度</el-button>
      <el-dialog v-model="floorInspectVisible" title="楼层区原始采样" width="min(600px, 95vw)" append-to-body>
        <template v-if="floorInspection">
          <p>源画面 {{ floorInspection.source_width }}×{{ floorInspection.source_height }}；楼层区 {{ floorInspection.roi.width }}×{{ floorInspection.roi.height }} 像素。</p>
          <img :src="floorInspection.image" alt="未放大的楼层区原图" />
          <p>采集时间：{{ floorInspection.captured_at }} · 帧号：{{ floorInspection.frame_id }}</p>
          <p>图像放大无法恢复数字细节。先调整取流清晰度、机位和ROI；切换分辨率后须重新标定。此检查不代表OCR或运行负例已通过。</p>
        </template>
      </el-dialog>
    </el-card>

    <SmokingPanel :key="elevatorId" :elevator-id="elevatorId" />

    <el-card class="config-card">
      <template #header>
        <div class="card-header">
          <span>检测参数配置</span>
          <el-button type="primary" size="small" @click="saveConfig" :loading="saving" :disabled="Boolean(loadError)">
            保存配置
          </el-button>
        </div>
      </template>

      <el-form :model="config" label-width="140px" :disabled="Boolean(loadError)">
        <el-divider content-position="left">时间阈值</el-divider>

        <el-form-item label="困人报警阈值">
          <el-input-number
            v-model="config.suspect_threshold"
            :min="TRAP_SUSPECT_THRESHOLD_LIMITS.min"
            :max="TRAP_SUSPECT_THRESHOLD_LIMITS.max"
            :step="TRAP_SUSPECT_THRESHOLD_LIMITS.step"
          />
          <span class="form-tip">秒。门关稳、持续确认有人且未确认运行时累计；人员走动不清零。未确认运行不等于确认停止。</span>
        </el-form-item>

        <el-form-item label="提示语音时间">
          <el-input-number v-model="config.tip_notification_time" :min="10" :max="300" :step="5" />
          <span class="form-tip">秒。报警前先播放一次安抚提示</span>
        </el-form-item>

        <el-form-item label="挡门超时">
          <el-input-number v-model="config.door_block_time" :min="10" :max="300" :step="5" />
          <span class="form-tip">秒。门长时间未关闭时触发挡门提醒</span>
        </el-form-item>

        <el-form-item label="关门稳定时间">
          <el-input-number v-model="config.door_stable_time" :min="1" :max="10" :step="1" />
          <span class="form-tip">秒。关门后等待状态稳定的缓冲时间</span>
        </el-form-item>

        <el-form-item label="反复开关门窗口">
          <el-input-number v-model="config.door_cycle_window_seconds" :min="30" :max="600" :step="10" />
          <span class="form-tip">秒。统计该时间内重复开门次数</span>
        </el-form-item>

        <el-form-item label="反复开关门次数">
          <el-input-number v-model="config.door_cycle_count_threshold" :min="2" :max="20" :step="1" />
          <span class="form-tip">次。窗口内达到该次数后触发门异常报警</span>
        </el-form-item>

        <el-form-item label="反复开关门冷却">
          <el-input-number v-model="config.door_cycle_cooldown" :min="30" :max="1800" :step="30" />
          <span class="form-tip">秒。报警后冷却期内不重复生成同类报警</span>
        </el-form-item>

        <el-divider content-position="left">检测阈值</el-divider>

        <el-form-item label="门方差阈值">
          <el-input-number v-model="config.door_variance_threshold" :min="100" :max="2000" :step="50" />
          <span class="form-tip">门缝区域像素方差高于该值时，判定为开门</span>
        </el-form-item>

        <el-form-item label="光流阈值">
          <el-input-number v-model="config.flow_threshold" :min="0.1" :max="2" :step="0.1" :precision="1" />
          <span class="form-tip">区域运动候选阈值，需结合人员遮挡排除与持续复核；固定轿壁光流不能独立证明电梯升降。</span>
        </el-form-item>

        <el-form-item label="运动区最少活跃数">
          <el-input-number v-model="config.motion_region_min_active_count" :min="1" :max="8" :step="1" />
          <span class="form-tip">运动辅助复核所需的最少合格区域数；达到数量仍须结合其他运行证据和现场负例验证。</span>
        </el-form-item>

        <el-form-item label="人员短时确认">
          <el-input-number v-model="config.evidence_short_window_seconds" :min="0.5" :max="20" :step="0.5" />
          <span class="form-tip">秒。至少两次正向人员证据后进入复核。</span>
        </el-form-item>

        <el-form-item label="人员复核窗口">
          <el-input-number v-model="config.evidence_review_window_seconds" :min="1" :max="60" :step="1" />
          <span class="form-tip">秒。连续证据达到要求后才允许困人状态机开始计时。</span>
        </el-form-item>

        <el-form-item label="AI 结果有效期">
          <el-input-number v-model="config.ai_result_max_age_seconds" :min="0.5" :max="20" :step="0.5" />
          <span class="form-tip">秒。超过有效期的 AI 人员结果只用于诊断，不参与确认。</span>
        </el-form-item>

        <el-form-item label="楼显判停时间">
          <el-input-number
            v-model="config.floor_display_stable_stop_seconds"
            :min="0.5"
            :max="10"
            :step="0.5"
            :precision="1"
          />
          <span class="form-tip">秒。楼层区画面变化的稳定观察时间；数字未变化或区域不可读均不能独立证明电梯已停止。</span>
        </el-form-item>

        <el-form-item label="连续帧确认数">
          <el-input-number v-model="config.consecutive_frames" :min="1" :max="20" :step="1" />
          <span class="form-tip">连续 N 帧结果一致后再确认状态</span>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card class="recognition-card">
      <template #header>
        <div class="card-header">
          <span>识别优化与现场反馈</span>
          <div class="recognition-actions">
            <el-button size="small" @click="loadRecognitionTools" :loading="recognitionLoading">刷新</el-button>
            <el-button size="small" type="primary" @click="recommendRecognitionProfile" :loading="recommendingProfile">
              生成参数建议
            </el-button>
          </div>
        </div>
      </template>
      <div class="recognition-grid">
        <section>
          <div class="recognition-title-row">
            <span>人工反馈</span>
            <el-tag :type="feedbackQuality.sample_sufficient ? 'success' : 'warning'">
              {{ feedbackQuality.sample_sufficient ? '样本充足' : '样本待积累' }}
            </el-tag>
          </div>
          <div class="recognition-metrics">
            <div><span>已标注</span><strong>{{ feedbackQuality.labelled_count || 0 }}</strong></div>
            <div><span>误报</span><strong>{{ feedbackQuality.false_alarm_count || 0 }}</strong></div>
            <div><span>待审核</span><strong>{{ feedbackQuality.pending_count || 0 }}</strong></div>
            <div><span>误报率</span><strong>{{ formatFeedbackRate(feedbackQuality.false_positive_rate) }}</strong></div>
          </div>
        </section>
        <section>
          <div class="recognition-title-row">
            <span>参数建议</span>
            <el-tag :type="recognitionProfile.status === 'applied' ? 'success' : 'info'">
              {{ getRecognitionProfileStatus(recognitionProfile.status) }}
            </el-tag>
          </div>
          <p class="recognition-note">{{ getRecognitionProfileReason(recognitionProfile.reason) }}</p>
          <div v-if="recognitionProfile.recommended_config" class="recognition-config-summary">
            困人阈值 {{ recognitionProfile.recommended_config.suspect_threshold }} 秒，
            挡门超时 {{ recognitionProfile.recommended_config.door_block_time }} 秒，
            门循环次数 {{ recognitionProfile.recommended_config.door_cycle_count_threshold }} 次
          </div>
          <div class="recognition-actions">
            <el-button
              size="small"
              type="success"
              :disabled="!recognitionProfile.recommended_config"
              :loading="applyingProfile"
              @click="applyRecognitionProfile"
            >
              应用建议
            </el-button>
            <el-button
              size="small"
              type="warning"
              plain
              :disabled="!recognitionProfile.previous_config"
              :loading="rollingBackProfile"
              @click="rollbackRecognitionProfile"
            >
              回滚参数
            </el-button>
          </div>
          <p v-if="recognitionProfile.version" class="recognition-note">当前版本 {{ recognitionProfile.version }}</p>
        </section>
      </div>
    </el-card>

    <el-card class="roi-card">
      <template #header>
        <div class="card-header">
          <span>标定区域配置</span>
          <div class="roi-header-tools">
            <el-button
              size="small"
              type="success"
              plain
              :loading="autoDrawingRoi"
              @click="runAutoRoi"
            >
              AI 自动绘制 ROI
            </el-button>
            <el-button-group>
              <el-button size="small" @click="startDraw('door')" :type="drawingType === 'door' ? 'primary' : ''">
                绘制门缝区
              </el-button>
              <el-button size="small" @click="startDraw('mask')" :type="drawingType === 'mask' ? 'primary' : ''">
                绘制遮挡区
              </el-button>
              <el-button size="small" @click="startDraw('detection')" :type="drawingType === 'detection' ? 'primary' : ''">
                绘制检测区
              </el-button>
              <el-button size="small" @click="startDraw('doorway')" :type="drawingType === 'doorway' ? 'primary' : ''">
                绘制门槛区
              </el-button>
              <el-button size="small" @click="startDraw('floor_display')" :type="drawingType === 'floor_display' ? 'primary' : ''">
                绘制楼层显示区
              </el-button>
              <el-button size="small" @click="startDraw('motion')" :type="drawingType === 'motion' ? 'primary' : ''">
                绘制运动区
              </el-button>
            </el-button-group>
          </div>
        </div>
      </template>

      <div class="roi-container">
        <div class="roi-toolbar">
          <div class="roi-toolbar-left">
            <el-button size="small" @click="refreshSnapshot" :disabled="!canEditRoi">
              刷新画面
            </el-button>
            <label class="roi-toggle-item">
              <el-switch v-model="roiUseLiveStream" size="small" :disabled="!canEditRoi" />
              <span>{{ roiUseLiveStream ? '流畅实时流' : '高清静态抓拍' }}</span>
            </label>
            <label class="roi-toggle-item">
              <el-switch v-model="hideMasks" size="small" />
              <span>隐藏遮挡区</span>
            </label>
          </div>
          <div class="roi-toolbar-right">
            <el-tag v-if="roiFrameSize.width > 0" size="small" type="info" effect="plain">
              原生分辨率 {{ roiFrameSize.width }}×{{ roiFrameSize.height }}
            </el-tag>
            <el-tag v-if="isLowResStream" size="small" type="warning" effect="light">
              当前为低清子码流，建议设备管理改为主码流
            </el-tag>
          </div>
        </div>

        <div class="roi-workspace">
          <div class="roi-stage-column">
            <div class="video-wrapper">
              <template v-if="canEditRoi">
                <img :src="frameUrl" alt="视频画面" ref="videoImg" @load="onImageLoad" />
                <canvas
                  ref="roiCanvas"
                  class="roi-canvas"
                  @mousedown="handleMouseDown"
                  @mousemove="handleMouseMove"
                  @mouseup="handleMouseUp"
                  @mouseleave="handleMouseUp"
                />
              </template>
              <div v-else class="snapshot-frame-placeholder">
                <el-icon :size="52"><VideoPause /></el-icon>
                <strong>暂无可用画面/监控未产出首帧</strong>
                <span>前端已暂停抓拍请求，刷新诊断确认首帧可用后再绘制标定区域。</span>
              </div>
            </div>

            <div class="roi-instructions" v-if="drawingType">
              <el-alert :title="`正在绘制${getTypeName(drawingType)}`" type="info" :closable="false">
                <p>在视频画面上按住左键拖动完成框选，按 Esc 键可取消当前绘制。</p>
              </el-alert>
            </div>
            <p v-else-if="canEditRoi" class="roi-interaction-tip">
              提示：直接点击画面中的区域框即可选中、拖动平移或拖拉 8 个角点缩放；未选中区域可在右侧微调精确坐标。
            </p>
          </div>

          <div class="roi-inspector-column">
            <div class="roi-inspector-header">
              <h4>已配置的标定区域（{{ rois.length }}）</h4>
              <el-button
                v-if="rois.length > 0"
                size="small"
                type="danger"
                text
                @click="clearAllRois"
              >
                清空全部
              </el-button>
            </div>

            <div v-if="rois.length > 0" class="roi-card-list">
              <div
                v-for="(roi, index) in rois"
                :key="roi.id"
                :class="[
                  'roi-item-card',
                  {
                    'is-selected': selectedRoiId === roi.id,
                    'is-hovered': hoveredRoiId === roi.id,
                    'is-dimmed': hideMasks && roi.type === 'mask',
                  },
                ]"
                @click="selectRoi(roi.id)"
                @mouseenter="setHoveredRoi(roi.id)"
                @mouseleave="setHoveredRoi(null)"
              >
                <div class="roi-item-main">
                  <span class="roi-color-dot" :style="{ backgroundColor: getRoiColor(roi.type) }"></span>
                  <div class="roi-item-copy">
                    <strong>#{{ index + 1 }} {{ roi.name || getTypeName(roi.type) }}</strong>
                    <small>{{ getTypeName(roi.type) }} · ({{ Math.round(roi.x) }}, {{ Math.round(roi.y) }}) {{ Math.round(roi.width) }}×{{ Math.round(roi.height) }}</small>
                  </div>
                </div>
                <el-button size="small" text type="danger" @click.stop="removeRoi(roi.id)">
                  删除
                </el-button>
              </div>
            </div>
            <div v-else class="roi-empty-tip">
              暂未配置区域，可点击上方「AI 自动绘制 ROI」或手动选择区域类型并在画面中框选。
            </div>

            <div v-if="selectedRoi" class="roi-coord-editor">
              <div class="roi-coord-header">
                <span>坐标微调</span>
                <small>{{ selectedRoi.name || getTypeName(selectedRoi.type) }}</small>
              </div>
              <div class="roi-coord-grid">
                <label>
                  <span>X</span>
                  <el-input-number v-model="selectedRoi.x" :min="0" :max="4096" size="small" controls-position="right" @change="drawRois" />
                </label>
                <label>
                  <span>Y</span>
                  <el-input-number v-model="selectedRoi.y" :min="0" :max="4096" size="small" controls-position="right" @change="drawRois" />
                </label>
                <label>
                  <span>宽</span>
                  <el-input-number v-model="selectedRoi.width" :min="10" :max="4096" size="small" controls-position="right" @change="drawRois" />
                </label>
                <label>
                  <span>高</span>
                  <el-input-number v-model="selectedRoi.height" :min="10" :max="4096" size="small" controls-position="right" @change="drawRois" />
                </label>
              </div>
            </div>
          </div>
        </div>

        <el-alert
          v-if="!canEditRoi"
          title="当前抓拍不可用，请先启动监控并确认最新画面可用后再绘制标定区域"
          type="warning"
          :closable="false"
          class="roi-warning"
        />
      </div>
    </el-card>

    <el-card class="calibrate-card">
      <el-alert title="门口异物识别准备" type="info" :closable="false">
        请先保存门槛区，现场确认门已打开、门口无人员或物体，再采集空门口参考。参考会跨开关门保存；机位或分辨率改变后须重新采集。
      </el-alert>
      <label><input type="checkbox" v-model="doorwayEmptyConfirmed" /> 我已现场确认门口为空且门已打开</label>
      <el-button :disabled="!doorwayEmptyConfirmed || !canCalibrate" :loading="capturingDoorway" @click="captureDoorway">
        采集空门口参考
      </el-button>
      <template #header>
        <span>自动校准</span>
      </template>

      <div class="calibrate-content">
        <p>自动校准会采集实时视频并回填一组更适合现场环境的推荐参数。</p>
        <el-button type="warning" @click="startCalibration" :loading="calibrating" :disabled="!canCalibrate">
          开始自动校准
        </el-button>
        <p class="calibrate-tip">建议让电梯处于正常运行状态，持续采集约 10 秒。</p>
        <el-alert
          v-if="!canCalibrate"
          title="自动校准前需要先保证监控已启动且最新画面可用"
          type="warning"
          :closable="false"
          class="calibrate-warning"
        />
      </div>

      <el-alert
        v-if="calibrationSummary"
        title="最近一次自动校准结果"
        type="success"
        :closable="false"
        class="calibration-summary"
      >
        <p>完成时间：{{ formatCalibrationTimestamp(calibrationSummary.completedAt) || '-' }}</p>
        <p>采样帧数：{{ calibrationSummary.sampleCount }}/{{ calibrationSummary.sampleTarget }}</p>
        <p>采样时长：{{ calibrationSummary.durationSeconds }} 秒</p>
        <p>困人报警阈值：{{ formatCalibrationValue(calibrationSummary.config.suspect_threshold, ' 秒') }}</p>
        <p>提示语音时间：{{ formatCalibrationValue(calibrationSummary.config.tip_notification_time, ' 秒') }}</p>
        <p>挡门超时：{{ formatCalibrationValue(calibrationSummary.config.door_block_time, ' 秒') }}</p>
        <p>门方差阈值：{{ formatCalibrationValue(calibrationSummary.config.door_variance_threshold) }}</p>
        <p>光流阈值：{{ formatCalibrationValue(calibrationSummary.config.flow_threshold) }}</p>
        <p>楼显判停时间：{{ formatCalibrationValue(calibrationSummary.config.floor_display_stable_stop_seconds, ' 秒') }}</p>
        <p>连续帧确认数：{{ formatCalibrationValue(calibrationSummary.config.consecutive_frames) }}</p>
        <div v-if="calibrationSummary.changedFields.length" class="calibration-changes">
          <div
            v-for="field in calibrationSummary.changedFields"
            :key="field.key"
            class="calibration-change"
          >
            {{ field.label }}：{{ formatCalibrationValue(field.before, field.unit) }} 至 {{ formatCalibrationValue(field.after, field.unit) }}
          </div>
        </div>
      </el-alert>

      <el-alert
        v-if="doorBaselineSummary"
        :title="doorBaselineSummary.required ? '门状态基线待补测' : '门状态基线已确认'"
        :type="doorBaselineSummary.required ? 'warning' : 'success'"
        :closable="false"
        class="door-baseline-summary"
      >
        <p>当前状态：{{ doorBaselineSummary.statusLabel }}</p>
        <p v-if="doorBaselineSummary.verifiedAt">
          最近确认：{{ formatCalibrationTimestamp(doorBaselineSummary.verifiedAt) }}
        </p>
        <p v-if="doorBaselineSummary.pendingLabels.length">
          待补测项：{{ doorBaselineSummary.pendingLabels.join('、') }}
        </p>
        <p v-if="doorBaselineSummary.note">备注：{{ doorBaselineSummary.note }}</p>
        <div v-if="doorBaselineSummary.required" class="door-baseline-actions">
          <el-input
            v-model="doorBaselineNoteInput"
            placeholder="可选：记录本次门状态补测结论"
            maxlength="120"
            show-word-limit
          />
          <el-button
            type="primary"
            :loading="confirmingDoorBaseline"
            @click="confirmDoorBaseline"
          >
            标记已完成补测
          </el-button>
        </div>
      </el-alert>

      <el-alert
        v-if="calibrationError"
        :title="calibrationError.title"
        type="error"
        show-icon
        @close="calibrationError = null"
        class="diagnostics-alert"
      >
        <p>{{ calibrationError.message }}</p>
        <p v-if="calibrationError.diagnostics?.summary">
          诊断摘要：{{ localizeDiagnosticText(calibrationError.diagnostics.summary) }}
        </p>
        <p v-if="calibrationError.diagnostics?.lastError">
          最近错误：{{ localizeDiagnosticText(calibrationError.diagnostics.lastError) }}
        </p>
        <div v-if="calibrationError.diagnostics?.suggestedActions?.length" class="diagnostics-actions">
          <div
            v-for="(action, index) in calibrationError.diagnostics.suggestedActions"
            :key="`${index}-${action}`"
          >
            {{ index + 1 }}. {{ localizeDiagnosticText(action) }}
          </div>
        </div>
      </el-alert>
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  ElButtonGroup,
  ElInputNumber,
  ElMessage,
  ElPageHeader,
} from 'element-plus'
import { VideoPause } from '@element-plus/icons-vue'
import { useElevatorStore } from '../stores/elevator'
import { apiClient as api } from '../utils/api'
import { useRoiCanvas } from '../composables/useRoiCanvas'
import { extractMonitorErrorInfo, localizeDiagnosticText } from '../utils/monitorDiagnostics'
import {
  formatCalibrationTimestamp,
  formatCalibrationValue,
  normalizeCalibrationRecord,
} from '../utils/calibrationSummary'
import { requestElevatorCalibration } from '../utils/calibrationApi'
import { buildElevatorConfigUpdatePayload } from '../utils/elevatorConfigPayload'
import { buildElevatorLivePreviewUrl, buildElevatorSnapshotUrl } from '../utils/dashboardSnapshot'
import { localizeStatusCode } from '../utils/chineseDisplay'
import {
  DEFAULT_TRAP_SUSPECT_THRESHOLD,
  TRAP_SUSPECT_THRESHOLD_LIMITS,
} from '../utils/detectionConfigLimits'
import AdminPageHeader from '../components/AdminPageHeader.vue'
import MonitorHealthCard from '../components/MonitorHealthCard.vue'
import SmokingPanel from '../components/SmokingPanel.vue'

const route = useRoute()
const elevatorStore = useElevatorStore()

const elevatorId = computed(() => route.params.id)

const saving = ref(false)
const floorInspectLoading = ref(false)
const floorInspectVisible = ref(false)
const floorInspection = ref(null)
async function inspectFloorDisplay() {
  floorInspectLoading.value = true
  try {
    const {data} = await api.get(`/elevators/${elevatorId.value}/floor-display-sample`,{timeout:5000})
    floorInspection.value = data
    floorInspectVisible.value = true
  } catch (e) { ElMessage.error(e.response?.data?.detail || '请先启动监控并配置楼层显示区域') }
  finally { floorInspectLoading.value = false }
}
const calibrating = ref(false)
const capturingDoorway = ref(false)
const doorwayEmptyConfirmed = ref(false)
async function captureDoorway() {
  capturingDoorway.value = true
  try {
    const { data } = await api.post(`/elevators/${elevatorId.value}/doorway-baseline`, { confirmed_empty: doorwayEmptyConfirmed.value }, { timeout: 15000 })
    ElMessage.success(data.message)
    doorwayEmptyConfirmed.value = false
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '采集失败，请检查门状态、画面和门槛区')
  } finally {
    capturingDoorway.value = false
  }
}
const diagnosticsLoading = ref(false)
const drawingType = ref(null)
const rois = ref([])
const selectedRoiId = ref(null)
const hoveredRoiId = ref(null)
const hideMasks = ref(false)
const roiUseLiveStream = ref(false)
const roiFrameSize = ref({ width: 0, height: 0 })
const hiddenTypes = computed(() => (hideMasks.value ? ['mask'] : []))
const selectedRoi = computed(() => rois.value.find((roi) => roi.id === selectedRoiId.value) || null)
const isLowResStream = computed(() => (
  roiFrameSize.value.width > 0
  && roiFrameSize.value.height > 0
  && roiFrameSize.value.width <= 640
  && roiFrameSize.value.height <= 360
))
const calibrationError = ref(null)
const calibrationSummary = ref(null)
const confirmingDoorBaseline = ref(false)
const doorBaselineNoteInput = ref('')
const recognitionLoading = ref(false)
const recommendingProfile = ref(false)
const applyingProfile = ref(false)
const rollingBackProfile = ref(false)
const recognitionProfile = ref({ status: 'idle', quality: {}, history: [] })
const feedbackQuality = ref({
  labelled_count: 0,
  false_alarm_count: 0,
  pending_count: 0,
  false_positive_rate: null,
  sample_sufficient: false,
})
const snapshotToken = ref(Date.now())
const loadError = ref('')
const currentDiagnostics = computed(() => elevatorStore.getMonitorDiagnostics(elevatorId.value))
const monitorHealth = computed(() => elevatorStore.getMonitorHealth(elevatorId.value, {
  defaultAction: 'start-monitor',
}))
const doorBaselineSummary = computed(() => calibrationSummary.value?.doorBaseline || null)
const canCalibrate = computed(() => Boolean(currentDiagnostics.value?.latestFrameAvailable))
const canEditRoi = computed(() => Boolean(currentDiagnostics.value?.latestFrameAvailable))
const frameUrl = computed(() => (
  roiUseLiveStream.value
    ? buildElevatorLivePreviewUrl(elevatorId.value, {
      token: snapshotToken.value,
      targetFps: 15,
      quality: 82,
    })
    : buildElevatorSnapshotUrl(elevatorId.value, {
      token: snapshotToken.value,
      quality: 88,
    })
))

const videoImg = ref(null)
const roiCanvas = ref(null)

const config = reactive({
  suspect_threshold: DEFAULT_TRAP_SUSPECT_THRESHOLD,
  tip_notification_time: 20,
  door_block_time: 15,
  door_stable_time: 3,
  door_variance_threshold: 500,
  flow_threshold: 0.3,
  floor_display_stable_stop_seconds: 2,
  consecutive_frames: 5,
  door_cycle_window_seconds: 120,
  door_cycle_count_threshold: 3,
  door_cycle_cooldown: 120,
})

const clampPercent = (value) => Math.max(0, Math.min(100, Math.round(Number(value) || 0)))
const configCommandSummary = computed(() => {
  if (loadError.value) {
    return {
      title: '设备信息未加载',
      description: '当前链接中的设备编号不存在，请从设备管理重新进入参数配置页后再调整阈值。',
    }
  }

  if (!currentDiagnostics.value?.latestFrameAvailable) {
    return {
      title: '现场画面待确认',
      description: '先启动监控并刷新诊断，确认最新画面可用后再绘制区域或执行自动校准。',
    }
  }

  if (!rois.value.length) {
    return {
      title: '标定区域待配置',
      description: '建议先完成门缝区和人员检测区，遮挡区与楼层显示区可按现场补充。',
    }
  }

  if (doorBaselineSummary.value?.required) {
    return {
      title: '门状态基线待补测',
      description: '当前参数已可编辑，但门开闭基线还需要现场确认，避免误判门状态。',
    }
  }

  if (calibrationSummary.value) {
    return {
      title: '单梯参数已形成闭环',
      description: '监控画面、标定区域和最近校准结果均已回填，可继续按现场状态微调阈值。',
    }
  }

  return {
    title: '等待自动校准',
    description: '当前可先保存手工阈值，建议在画面稳定后执行自动校准获取现场推荐参数。',
  }
})
const configCommandMetrics = computed(() => [
  {
    label: '监控实例',
    value: currentDiagnostics.value?.monitorPresent ? '已创建' : '未创建',
    hint: currentDiagnostics.value?.isRunning ? '监控运行中' : '等待启动',
    tone: currentDiagnostics.value?.monitorPresent ? 'green' : 'amber',
  },
  {
    label: '视频连接',
    value: currentDiagnostics.value?.isConnected ? '已连接' : '未连接',
    hint: `帧率 ${currentDiagnostics.value?.fps ?? 0}`,
    tone: currentDiagnostics.value?.isConnected ? 'green' : 'amber',
  },
  {
    label: '最新画面',
    value: currentDiagnostics.value?.latestFrameAvailable ? '可用' : '不可用',
    hint: currentDiagnostics.value?.latestFrameAvailable ? '可绘制标定区域' : '请刷新诊断',
    tone: currentDiagnostics.value?.latestFrameAvailable ? 'green' : 'red',
  },
  {
    label: '标定区域',
    value: `${rois.value.length} 个`,
    hint: rois.value.length >= 2 ? '区域资料较完整' : '建议补充关键区域',
    tone: rois.value.length >= 2 ? 'green' : rois.value.length > 0 ? 'amber' : 'red',
  },
])
const configParameterItems = computed(() => [
  {
    label: '困人阈值',
    value: `${config.suspect_threshold}秒`,
    percent: clampPercent((config.suspect_threshold / 600) * 100),
    tone: config.suspect_threshold >= 60 ? 'green' : 'amber',
  },
  {
    label: '挡门超时',
    value: `${config.door_block_time}秒`,
    percent: clampPercent((config.door_block_time / 300) * 100),
    tone: config.door_block_time >= 10 ? 'green' : 'amber',
  },
  {
    label: '门方差',
    value: config.door_variance_threshold,
    percent: clampPercent((config.door_variance_threshold / 2000) * 100),
    tone: config.door_variance_threshold > 0 ? 'green' : 'amber',
  },
  {
    label: '光流阈值',
    value: config.flow_threshold,
    percent: clampPercent((config.flow_threshold / 2) * 100),
    tone: config.flow_threshold > 0 ? 'green' : 'amber',
  },
  {
    label: '楼显判停',
    value: `${config.floor_display_stable_stop_seconds}秒`,
    percent: clampPercent((config.floor_display_stable_stop_seconds / 10) * 100),
    tone: config.floor_display_stable_stop_seconds >= 2 ? 'green' : 'amber',
  },
])
const configReadinessItems = computed(() => [
  {
    label: '画面状态',
    value: currentDiagnostics.value?.latestFrameAvailable ? '可用' : '待确认',
    hint: currentDiagnostics.value?.latestFrameAvailable ? '可标定和校准' : '需要启动监控',
    tone: currentDiagnostics.value?.latestFrameAvailable ? 'green' : 'amber',
  },
  {
    label: '区域标定',
    value: rois.value.length ? `${rois.value.length} 个` : '待绘制',
    hint: rois.value.length ? '已写入区域列表' : '至少配置门缝检测区',
    tone: rois.value.length ? 'green' : 'amber',
  },
  {
    label: '自动校准',
    value: calibrationSummary.value ? '已执行' : '未执行',
    hint: calibrationSummary.value
      ? `${calibrationSummary.value.sampleCount}/${calibrationSummary.value.sampleTarget} 帧`
      : '等待现场采样',
    tone: calibrationSummary.value ? 'green' : 'blue',
  },
  {
    label: '门状态基线',
    value: doorBaselineSummary.value ? (doorBaselineSummary.value.required ? '待补测' : '已确认') : '待校准',
    hint: doorBaselineSummary.value?.statusLabel || '等待校准结果',
    tone: doorBaselineSummary.value ? (doorBaselineSummary.value.required ? 'amber' : 'green') : 'blue',
  },
])

const refreshSnapshot = () => {
  snapshotToken.value = Date.now()
}

const getTypeName = (type) => {
  const map = {
    door: '门缝检测区',
    mask: '遮挡区',
    detection: '人员检测区',
    doorway: '门槛区',
    floor_display: '楼层显示区',
    motion: '运动区',
  }
  return map[type] || localizeStatusCode(type, '区域')
}

const getRoiColor = (type) => ({
  door: '#22c55e',
  mask: '#f59e0b',
  detection: '#a855f7',
  doorway: '#06b6d4',
  floor_display: '#38bdf8',
  motion: '#10b981',
}[type] || '#22c55e')

const normalizeLoadedRois = (items) => (
  (Array.isArray(items) ? items : []).map((roi, index) => ({
    ...roi,
    id: roi?.id || `roi_${index}_${Date.now()}`,
  }))
)

const selectRoi = (id) => {
  selectedRoiId.value = id
  drawRois()
}

const setHoveredRoi = (id) => {
  hoveredRoiId.value = id
  drawRois()
}

const clearAllRois = () => {
  rois.value = []
  selectedRoiId.value = null
  hoveredRoiId.value = null
  drawRois()
}

const {
  onImageLoad,
  drawRois,
  removeRoi,
  handleMouseDown,
  handleMouseMove,
  handleMouseUp,
  cancelDrawing,
} = useRoiCanvas({
  canvasRef: roiCanvas,
  imageRef: videoImg,
  roisRef: rois,
  drawingTypeRef: drawingType,
  getTypeName,
  selectedIdRef: selectedRoiId,
  hoveredIdRef: hoveredRoiId,
  hiddenTypesRef: hiddenTypes,
  onFrameSize: (size) => {
    roiFrameSize.value = size
  },
})

watch(hideMasks, () => {
  drawRois()
})

const autoDrawingRoi = ref(false)
const runAutoRoi = async () => {
  if (!elevatorId.value || autoDrawingRoi.value) {
    return
  }
  autoDrawingRoi.value = true
  try {
    const { data } = await api.post(`/ai/elevators/${elevatorId.value}/auto-roi`, {
      apply: true,
      use_llm_vision: true,
    })
    if (Array.isArray(data?.rois)) {
      rois.value = normalizeLoadedRois(data.rois)
      selectedRoiId.value = rois.value[0]?.id || null
      drawRois()
    }
    const sourceLabel = {
      vision_llm: '视觉大模型识别',
      opencv_seam_analysis: 'OpenCV 门缝识别',
      template_offline: '标准离线模板',
    }[data?.source] || data?.source || '自动识别'
    ElMessage.success(`AI 已自动绘制并保存 ${data?.rois?.length || 0} 个 ROI（${sourceLabel}）`)
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || 'AI 自动绘制 ROI 失败')
  } finally {
    autoDrawingRoi.value = false
  }
}

const loadConfig = async () => {
  loadError.value = ''
  const elevator = await elevatorStore.getElevator(elevatorId.value)
  if (!elevator) {
    loadError.value = elevatorStore.error || '当前电梯不存在，请从设备管理重新进入参数配置页'
    return
  }

  if (elevator.config) {
    Object.assign(config, elevator.config)
  }
  calibrationSummary.value = normalizeCalibrationRecord(elevator.last_calibration)
  rois.value = normalizeLoadedRois(elevator.rois)
  selectedRoiId.value = rois.value[0]?.id || null
  await loadRecognitionTools()
}

const loadRecognitionTools = async () => {
  if (!elevatorId.value) {
    return
  }
  recognitionLoading.value = true
  try {
    const [profileResponse, feedbackResponse] = await Promise.all([
      api.get(`/elevators/${elevatorId.value}/recognition-profile`),
      api.get(`/validation/feedback/quality/${elevatorId.value}`),
    ])
    recognitionProfile.value = profileResponse.data || { status: 'idle', quality: {}, history: [] }
    feedbackQuality.value = feedbackResponse.data || feedbackQuality.value
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || '识别优化数据读取失败')
  } finally {
    recognitionLoading.value = false
  }
}

const getRecognitionProfileStatus = (status) => ({
  idle: '未生成建议',
  recommended: '建议待审核',
  applied: '建议已应用',
  rolled_back: '已回滚',
  insufficient_samples: '样本不足',
})[String(status || '').toLowerCase()] || '状态未知'

const getRecognitionProfileReason = (reason) => ({
  needs_more_labelled_samples: '需要更多已审核报警样本后才能生成稳健建议。',
  trap_false_positive_rate: '基于困人误报样本生成，应用前请复核现场影响。',
  door_block_false_positive_rate: '基于挡门误报样本生成，应用前请复核现场影响。',
})[String(reason || '')] || '参数建议仅在人工审核后应用，可随时回滚。'

const formatFeedbackRate = (value) => (Number.isFinite(Number(value)) ? `${Math.round(Number(value) * 100)}%` : '-')

const recommendRecognitionProfile = async () => {
  if (recommendingProfile.value) {
    return
  }
  recommendingProfile.value = true
  try {
    const { data } = await api.post(`/elevators/${elevatorId.value}/recognition-profile/recommend`)
    recognitionProfile.value = data || recognitionProfile.value
    await loadRecognitionTools()
    ElMessage.success('参数建议已更新')
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || '参数建议生成失败')
  } finally {
    recommendingProfile.value = false
  }
}

const applyRecognitionProfile = async () => {
  if (applyingProfile.value) {
    return
  }
  applyingProfile.value = true
  try {
    const { data } = await api.post(`/elevators/${elevatorId.value}/recognition-profile/apply`)
    recognitionProfile.value = data?.profile || recognitionProfile.value
    if (data?.config) {
      Object.assign(config, data.config)
    }
    ElMessage.success('参数建议已应用')
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || '参数应用失败')
  } finally {
    applyingProfile.value = false
  }
}

const rollbackRecognitionProfile = async () => {
  if (rollingBackProfile.value) {
    return
  }
  rollingBackProfile.value = true
  try {
    const { data } = await api.post(`/elevators/${elevatorId.value}/recognition-profile/rollback`)
    recognitionProfile.value = data?.profile || recognitionProfile.value
    if (data?.config) {
      Object.assign(config, data.config)
    }
    ElMessage.success('参数已回滚')
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || '参数回滚失败')
  } finally {
    rollingBackProfile.value = false
  }
}

const refreshDiagnostics = async () => {
  if (loadError.value) {
    ElMessage.warning(loadError.value)
    return
  }

  diagnosticsLoading.value = true
  await elevatorStore.fetchMonitorDiagnostics(elevatorId.value)
  diagnosticsLoading.value = false
  refreshSnapshot()
}

const handleHealthAction = async (actionKey) => {
  if (actionKey === 'start-monitor') {
    const success = await elevatorStore.startMonitor(elevatorId.value)
    if (success) {
      ElMessage.success('监控启动请求已完成')
      refreshSnapshot()
    } else {
      ElMessage.error(elevatorStore.getMonitorError(elevatorId.value)?.message || '启动失败')
    }
    await refreshDiagnostics()
    return
  }

  if (actionKey === 'refresh-diagnostics') {
    await refreshDiagnostics()
    ElMessage.success('诊断信息已刷新')
  }
}

const saveConfig = async () => {
  if (saving.value) {
    return
  }

  if (loadError.value) {
    ElMessage.error(loadError.value)
    return
  }

  saving.value = true
  try {
    const payload = buildElevatorConfigUpdatePayload({
      config,
      rois: rois.value,
    })
    const result = await elevatorStore.updateElevator(elevatorId.value, payload)
    const nextConfig = result?.config
    const nextRois = Array.isArray(result?.rois) ? result.rois : payload.rois
    if (!result) {
      ElMessage.error(elevatorStore.error || '配置保存失败，请稍后重试')
      return
    }
    if (nextConfig) {
      Object.assign(config, nextConfig)
    }
    rois.value = normalizeLoadedRois(nextRois)
    drawRois()
    calibrationSummary.value = normalizeCalibrationRecord(result.last_calibration)
    ElMessage.success('配置已保存')
  } finally {
    saving.value = false
  }
}

const startDraw = (type) => {
  if (!canEditRoi.value) {
    ElMessage.warning('当前画面不可用，请先启动监控并刷新诊断')
    return
  }

  drawingType.value = drawingType.value === type ? null : type
}

const startCalibration = async () => {
  if (!canCalibrate.value) {
    ElMessage.warning('自动校准前需要先保证监控已启动且最新画面可用')
    return
  }

  calibrating.value = true
  calibrationError.value = null
  ElMessage.info('开始自动校准，请等待...')

  try {
    const { data } = await requestElevatorCalibration(elevatorId.value)

    if (data?.config) {
      Object.assign(config, data.config)
      calibrationSummary.value = normalizeCalibrationRecord(data.last_calibration)
      refreshSnapshot()
      ElMessage.success('校准完成')
    }
  } catch (e) {
    calibrationError.value = extractMonitorErrorInfo(e, '自动校准失败')
    ElMessage.error(calibrationError.value.message)
  } finally {
    calibrating.value = false
  }
}

const confirmDoorBaseline = async () => {
  if (!doorBaselineSummary.value?.required || confirmingDoorBaseline.value) {
    return
  }

  confirmingDoorBaseline.value = true
  try {
    const note = doorBaselineNoteInput.value.trim() || '现场补测通过'
    await api.post(`/elevators/${elevatorId.value}/door-baseline/confirm`, { note })
    await loadConfig()
    ElMessage.success('门状态补测已记录')
    doorBaselineNoteInput.value = ''
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '门状态补测确认失败')
  } finally {
    confirmingDoorBaseline.value = false
  }
}

const handleKeyDown = (event) => {
  if (event.key === 'Escape') {
    cancelDrawing()
  }
}

const handleVisibilityChange = () => {
  if (document.visibilityState !== 'visible') {
    return
  }

  loadConfig()
  refreshDiagnostics()
}

onMounted(() => {
  loadConfig()
  refreshDiagnostics()
  refreshSnapshot()
  document.addEventListener('keydown', handleKeyDown)
  document.addEventListener('visibilitychange', handleVisibilityChange)
})

onUnmounted(() => {
  document.removeEventListener('keydown', handleKeyDown)
  document.removeEventListener('visibilitychange', handleVisibilityChange)
})
</script>

<style scoped>
.elevator-config {
  display: grid;
  gap: 12px;
  padding: 0;
}

.recognition-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.recognition-grid section {
  min-width: 0;
  padding: 12px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base);
  background: var(--admin-surface-raised);
}

.recognition-title-row,
.recognition-actions,
.roi-header-tools {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.recognition-title-row > span {
  color: var(--admin-text);
  font-weight: 700;
}

.recognition-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  margin-top: 12px;
}

.recognition-metrics div {
  min-width: 0;
}

.recognition-metrics span,
.recognition-note {
  display: block;
  color: var(--admin-muted);
  font-size: 12px;
  line-height: 1.5;
}

.recognition-metrics strong {
  display: block;
  margin-top: 3px;
  color: var(--admin-text);
  font-size: 18px;
  font-variant-numeric: tabular-nums;
}

.recognition-config-summary {
  margin: 10px 0;
  color: var(--admin-text-soft);
  font-size: 13px;
  line-height: 1.6;
}

@media (max-width: 760px) {
  .recognition-grid {
    grid-template-columns: 1fr;
  }

  .recognition-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.config-page-header {
  padding: 10px 14px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base);
  background: var(--admin-surface);
}

.config-command-board {
  display: grid;
  grid-template-columns: minmax(0, 1.12fr) minmax(244px, 0.8fr) minmax(244px, 0.84fr);
  align-items: start;
  gap: 8px;
  min-width: 0;
}

.config-command-board__summary,
.config-command-board__parameters,
.config-command-board__checks {
  position: relative;
  min-width: 0;
  overflow: hidden;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md);
  background: var(--admin-surface);
  box-shadow: var(--admin-shadow-sm);
}

.config-command-board__summary::before,
.config-command-board__parameters::before,
.config-command-board__checks::before {
  position: absolute;
  top: 0;
  left: 0;
  width: 3px;
  height: 100%;
  background: var(--admin-accent);
  content: "";
}

.config-command-board__summary {
  display: grid;
  grid-template-columns: minmax(140px, 0.58fr) minmax(0, 1.42fr);
  align-items: center;
  gap: 10px;
  padding: 10px 12px 10px 14px;
}

.config-command-board__parameters,
.config-command-board__checks {
  padding: 10px 12px 10px 14px;
}

.command-copy {
  min-width: 0;
}

.command-copy span,
.board-title-row span,
.command-metric span,
.parameter-item span,
.readiness-item span {
  display: block;
  color: var(--admin-accent);
  font-size: 12px;
  font-weight: 800;
}

.command-copy strong {
  display: block;
  margin-top: 3px;
  color: var(--admin-text);
  font-size: 16px;
  line-height: 1.2;
}

.command-metrics {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
  align-content: start;
  align-items: start;
  gap: 8px !important;
  min-width: 0;
}

.command-metric {
  position: relative;
  display: grid;
  grid-template-rows: auto 1fr auto;
  gap: 5px;
  min-width: 0;
  min-height: 48px !important;
  overflow: hidden;
  padding: 7px 10px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  background: var(--admin-surface-raised);
}

.readiness-item,
.parameter-item {
  position: relative;
  min-width: 0;
  padding: 7px 9px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  background: var(--admin-surface-raised);
}

.command-metric::after,
.readiness-item::after {
  position: absolute;
  top: 11px;
  right: 11px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--admin-blue);
  box-shadow: none;
  content: "";
}

.command-metric.is-green::after,
.readiness-item.is-green::after,
.parameter-item.is-green i {
  background: var(--admin-green);
}

.command-metric.is-amber::after,
.readiness-item.is-amber::after,
.parameter-item.is-amber i {
  background: var(--admin-amber);
}

.command-metric.is-red::after,
.readiness-item.is-red::after,
.parameter-item.is-red i {
  background: var(--admin-red);
}

.command-metric strong,
.readiness-item strong {
  display: block;
  overflow: hidden;
  color: var(--admin-text);
  font-size: 17px;
  font-variant-numeric: tabular-nums;
  line-height: 1.05;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.command-metric small,
.readiness-item small {
  display: block;
  min-width: 0;
  overflow: hidden;
  color: var(--admin-muted);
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
  color: var(--admin-text);
  font-size: 13px;
}

.parameter-list,
.readiness-list {
  display: grid;
  gap: 8px;
}

.parameter-list {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.readiness-list {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.parameter-item div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-width: 0;
}

.parameter-item strong {
  color: var(--admin-text);
  font-size: 15px;
  font-variant-numeric: tabular-nums;
}

.parameter-item em {
  display: block;
  height: 5px;
  margin-top: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: color-mix(in srgb, var(--admin-muted) 18%, transparent);
}

.parameter-item i {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, var(--admin-blue), var(--admin-accent));
  box-shadow: none;
}

.status-card,
.config-card,
.roi-card,
.calibrate-card {
  margin-bottom: 0;
  overflow: hidden;
  border-color: var(--admin-line);
  border-radius: var(--radius-md);
  box-shadow: var(--admin-shadow-sm);
}

.status-card :deep(.el-card__body),
.config-card :deep(.el-card__body),
.roi-card :deep(.el-card__body),
.calibrate-card :deep(.el-card__body) {
  padding-top: 14px;
}

.config-load-error {
  margin: 0;
}

.config-load-error p {
  margin: 0;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 14px;
}

.card-header span {
  color: var(--admin-text);
  font-size: 16px;
  font-weight: 700;
}

.config-card :deep(.el-form) {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 18px;
}

.config-card :deep(.el-divider) {
  grid-column: 1 / -1;
}

.config-card :deep(.el-form-item) {
  min-height: 46px;
  margin-bottom: 0;
  padding: 10px 0;
  border: 0;
  border-bottom: 1px solid var(--admin-line-soft);
  border-radius: 0;
  background: transparent;
}

.config-card :deep(.el-form-item__label) {
  color: var(--admin-text-soft);
  font-weight: 700;
}

.form-tip {
  margin-left: 15px;
  color: var(--admin-muted);
  font-size: 12px;
}

.roi-container {
  position: relative;
}

.roi-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.roi-toolbar-left,
.roi-toolbar-right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.roi-toggle-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--admin-text-soft);
  font-size: 12px;
  cursor: pointer;
}

.roi-workspace {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(280px, 0.75fr);
  gap: 14px;
  align-items: start;
}

.roi-stage-column {
  min-width: 0;
}

.video-wrapper {
  position: relative;
  width: 100%;
  overflow: hidden;
  border: 1px solid #b8c9e0;
  border-radius: 8px;
  background: #07101f;
  display: block;
  box-shadow: none;
}

.video-wrapper img {
  display: block;
  width: 100%;
  height: auto;
  max-width: none;
}

.roi-interaction-tip {
  margin: 8px 0 0;
  color: var(--admin-muted);
  font-size: 12px;
}

.roi-inspector-column {
  display: grid;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base);
  background: var(--admin-surface-raised);
}

.roi-inspector-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.roi-inspector-header h4 {
  margin: 0;
  font-size: 14px;
  color: var(--admin-text);
}

.roi-card-list {
  display: grid;
  gap: 6px;
  max-height: 360px;
  overflow-y: auto;
}

.roi-item-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  background: var(--admin-surface);
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.roi-item-card.is-hovered,
.roi-item-card:hover {
  border-color: var(--admin-blue);
}

.roi-item-card.is-selected {
  border-color: var(--admin-accent);
  background: color-mix(in srgb, var(--admin-accent) 10%, var(--admin-surface));
}

.roi-item-card.is-dimmed {
  opacity: 0.55;
}

.roi-item-main {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.roi-color-dot {
  width: 10px;
  height: 10px;
  flex-shrink: 0;
  border-radius: 50%;
}

.roi-item-copy {
  min-width: 0;
}

.roi-item-copy strong,
.roi-item-copy small {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.roi-item-copy strong {
  color: var(--admin-text);
  font-size: 13px;
}

.roi-item-copy small {
  color: var(--admin-muted);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.roi-empty-tip {
  padding: 16px 8px;
  color: var(--admin-muted);
  font-size: 12px;
  line-height: 1.5;
  text-align: center;
}

.roi-coord-editor {
  padding-top: 10px;
  border-top: 1px solid var(--admin-line-soft);
}

.roi-coord-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
  font-size: 12px;
  color: var(--admin-text);
  font-weight: 700;
}

.roi-coord-header small {
  color: var(--admin-muted);
  font-weight: 400;
}

.roi-coord-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.roi-coord-grid label {
  display: grid;
  gap: 4px;
  font-size: 11px;
  color: var(--admin-muted);
}

.roi-coord-grid :deep(.el-input-number) {
  width: 100%;
}

.snapshot-frame-placeholder {
  width: min(720px, calc(100vw - 32px));
  min-height: 360px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 24px;
  color: #d7e5f7;
  text-align: center;
}

.snapshot-frame-placeholder strong {
  color: #ffffff;
  font-size: 16px;
  line-height: 1.35;
}

.snapshot-frame-placeholder span {
  max-width: 420px;
  color: #a8bfdc;
  font-size: 13px;
  line-height: 1.6;
}

.roi-canvas {
  position: absolute;
  top: 0;
  left: 0;
  cursor: crosshair;
}

.roi-list {
  margin-top: 15px;
  padding: 10px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base);
  background: var(--admin-surface-raised);
}

.roi-list h4 {
  margin: 0 0 10px;
  font-size: 14px;
  color: var(--admin-text);
}

.roi-tag {
  margin-right: 10px;
  margin-bottom: 10px;
}

.roi-instructions {
  margin-top: 15px;
}

.roi-warning {
  margin-top: 15px;
}

.calibrate-content {
  display: grid;
  justify-items: start;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base);
  background: var(--admin-surface-raised);
}

.calibrate-tip {
  margin: 0;
  color: var(--admin-muted);
  font-size: 12px;
}

.calibrate-warning {
  margin-top: 16px;
}

.calibration-summary {
  margin-bottom: 16px;
}

.door-baseline-summary {
  margin-bottom: 16px;
}

.door-baseline-actions {
  margin-top: 12px;
  display: grid;
  gap: 10px;
}

.calibration-changes {
  margin-top: 10px;
  display: grid;
  gap: 4px;
}

.calibration-change {
  color: var(--admin-text-soft);
}

.diagnostics-alert {
  margin-top: 16px;
}

.diagnostics-actions {
  margin-top: 8px;
  display: grid;
  gap: 4px;
}

@media (max-width: 1080px) {
  .config-command-board,
  .config-command-board__summary,
  .roi-workspace,
  .config-card :deep(.el-form) {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 640px) {
  .command-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
  }

  .parameter-list {
    grid-template-columns: minmax(0, 1fr);
  }

  .readiness-list {
    grid-template-columns: minmax(0, 1fr);
  }

  .card-header {
    align-items: flex-start;
    flex-direction: column;
  }

  .form-tip {
    display: block;
    margin: 8px 0 0;
  }
}
</style>
