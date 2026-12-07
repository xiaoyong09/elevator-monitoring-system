<template>
  <div class="elevator-onboarding">
    <AdminPageHeader
      eyebrow="设备接入"
      title="设备接入向导"
    >
      <template #actions>
        <el-button size="small" @click="router.back()">返回</el-button>
        <el-button size="small" type="primary" @click="router.push('/elevators')">设备列表</el-button>
      </template>
    </AdminPageHeader>

    <section class="onboarding-command-board">
      <div class="onboarding-command-board__summary">
        <span>接入态势</span>
        <strong>{{ onboardingCommandSummary.title }}</strong>
      </div>

      <div class="onboarding-command-board__metrics">
        <div
          v-for="item in onboardingCommandMetrics"
          :key="item.label"
          class="onboarding-command-metric"
          :class="`is-${item.tone}`"
        >
          <span>{{ item.label }}</span>
          <strong>{{ item.value }}</strong>
        </div>
      </div>

      <div class="onboarding-step-radar">
        <button
          v-for="item in onboardingStepTiles"
          :key="item.index"
          type="button"
          class="onboarding-step-tile"
          :class="[`is-${item.tone}`, { active: item.active }]"
          :disabled="!item.clickable"
          @click="jumpToStep(item.index)"
        >
          <span>{{ item.order }}</span>
          <strong>{{ item.title }}</strong>
          <small>{{ item.status }}</small>
        </button>
      </div>
    </section>

    <el-card class="wizard-card">
      <template #header>
        <div class="wizard-header">
          <div>
            <div class="wizard-title">新增电梯向导</div>
            <div class="wizard-subtitle">按现场顺序完成接入检查。</div>
          </div>
          <div class="wizard-header-actions">
            <el-tag v-if="elevatorId" type="info">编号 {{ elevatorId }}</el-tag>
            <el-tag :type="readinessSummary.ready ? 'success' : 'warning'">
              {{ readinessSummary.ready ? '可投入联调' : '仍有待补项' }}
            </el-tag>
          </div>
        </div>
      </template>

      <el-steps :active="currentStep" finish-status="success" align-center class="wizard-steps">
        <el-step title="基础信息" />
        <el-step title="视频连通" />
        <el-step title="首帧抓拍" />
        <el-step title="区域标定" />
        <el-step title="自动校准" />
        <el-step title="消息预检" />
        <el-step title="完成" />
      </el-steps>

      <div class="wizard-body">
        <section v-if="currentStep === 0" class="wizard-section">
          <div class="section-heading">
            <h3>基础信息</h3>
            <p>录入设备、视频流和责任人。</p>
          </div>

          <el-form :model="basicForm" label-width="110px" class="wizard-form">
            <el-row :gutter="16">
              <el-col :span="12">
                <el-form-item label="名称" required>
                  <el-input v-model="basicForm.name" placeholder="如 一号楼一号梯" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="视频流" required>
                  <el-input v-model="basicForm.rtsp_url" placeholder="现场视频流地址" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="位置">
                  <el-input v-model="basicForm.location" placeholder="如 大堂北侧" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="楼栋">
                  <el-input v-model="basicForm.building" placeholder="如 一号楼" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="楼层">
                  <el-input v-model="basicForm.floor" placeholder="如 1 层" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="摄像头地址">
                  <el-input v-model="basicForm.camera_ip" placeholder="摄像头网络地址" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="端口">
                  <el-input-number v-model="basicForm.camera_port" :min="1" :max="65535" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="责任人">
                  <el-select v-model="basicForm.assignee_id" clearable filterable placeholder="可选" style="width: 100%">
                    <el-option
                      v-for="assignee in assigneeStore.assignees"
                      :key="assignee.id"
                      :label="formatAssigneeOption(assignee)"
                      :value="assignee.id"
                    />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="厂商">
                  <el-select v-model="basicForm.camera_vendor" clearable placeholder="可选" style="width: 100%">
                    <el-option label="海康威视" value="hikvision" />
                    <el-option label="大华" value="dahua" />
                    <el-option label="萤石" value="ezviz" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="型号">
                  <el-input v-model="basicForm.camera_model" placeholder="如现场设备型号" />
                </el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="支持语音">
                  <el-switch v-model="basicForm.has_audio" />
                </el-form-item>
              </el-col>
            </el-row>
          </el-form>

          <el-alert
            v-if="messagePreflightBlocker.blocked && (messagePreflightBlocker.code !== 'missing_assignee' || basicForm.assignee_id)"
            :title="messagePreflightBlocker.title"
            type="error"
            :closable="false"
            class="wizard-alert"
          >
            <p>{{ messagePreflightBlocker.message }}</p>
            <el-button
              v-if="messagePreflightBlocker.actionTarget === 'settings-wechat'"
              link
              type="primary"
              @click="goWeChatSettings"
            >
              {{ messagePreflightBlocker.actionLabel }}
            </el-button>
            <el-button
              v-else
              link
              type="primary"
              @click="goAssigneeManagement"
            >
              {{ messagePreflightBlocker.actionLabel }}
            </el-button>
          </el-alert>
        </section>

        <section v-else-if="currentStep === 1" class="wizard-section">
          <div class="section-heading">
            <h3>视频连通性检查</h3>
            <p>这里直接复用现有监控诊断能力，先判断流地址能不能启动、有没有读到可用连接。</p>
          </div>

          <div class="section-actions">
            <el-button type="primary" :loading="connectivityLoading" @click="runConnectivityCheck">
              {{ currentDiagnostics?.isRunning ? '重新诊断' : '启动并诊断' }}
            </el-button>
            <el-button :disabled="!elevatorId" @click="refreshDiagnostics">刷新诊断</el-button>
          </div>

          <el-alert
            v-if="monitorError"
            :title="monitorError.title"
            type="error"
            show-icon
            :closable="false"
            class="wizard-alert"
          >
            <p>{{ monitorError.message }}</p>
          </el-alert>

          <el-alert
            v-if="vendorCandidate.canApply"
            :title="`诊断建议将厂商识别为 ${vendorCandidate.suggestedLabel}`"
            type="info"
            :closable="false"
            class="wizard-alert"
          >
            <p>当前基础信息中还没有采用这个厂商提示，采纳后会直接回写到电梯档案里。</p>
            <el-button size="small" type="primary" @click="applyVendorHint">采用厂商提示</el-button>
          </el-alert>

          <MonitorHealthCard
            :model="monitorHealth"
            :diagnostics="currentDiagnostics"
            :loading="connectivityLoading"
            title="现场诊断"
            @action="handleMonitorAction"
          />

          <el-descriptions v-if="currentDiagnostics" :column="2" border class="diagnostics-summary">
            <el-descriptions-item label="连接摘要">{{ localizeDiagnosticText(currentDiagnostics.summary) || '-' }}</el-descriptions-item>
            <el-descriptions-item label="流协议">{{ localizeDiagnosticText(currentDiagnostics.streamUrlScheme) || '-' }}</el-descriptions-item>
            <el-descriptions-item label="厂商提示">{{ getVendorLabel(currentDiagnostics.streamVendorHint) }}</el-descriptions-item>
            <el-descriptions-item label="运行状态">{{ currentDiagnostics.isRunning ? '已启动' : '未启动' }}</el-descriptions-item>
            <el-descriptions-item label="首帧状态">{{ currentDiagnostics.firstFrameReceived ? '已收到' : '未收到' }}</el-descriptions-item>
            <el-descriptions-item label="最近错误">{{ localizeDiagnosticText(currentDiagnostics.lastError) || '-' }}</el-descriptions-item>
          </el-descriptions>

          <el-alert
            v-if="currentDiagnostics?.suggestedActions?.length"
            title="建议动作"
            type="warning"
            :closable="false"
            class="wizard-alert"
          >
            <ol class="tip-list">
              <li v-for="(item, index) in currentDiagnostics.suggestedActions" :key="`${index}-${item}`">{{ localizeDiagnosticText(item) }}</li>
            </ol>
          </el-alert>
        </section>

        <section v-else-if="currentStep === 2" class="wizard-section">
          <div class="section-heading">
            <h3>首帧抓拍</h3>
            <p>在做区域标定前，先确认我们拿到的是对的画面，而且现场看得到最新一帧。</p>
          </div>

          <div class="section-actions">
            <el-button type="primary" :disabled="!elevatorId" @click="refreshSnapshot">刷新画面</el-button>
            <el-button :disabled="!elevatorId" @click="refreshDiagnostics">同步诊断</el-button>
          </div>

          <el-alert
            v-if="!hasUsableFrame"
            title="当前还没有可用首帧"
            type="warning"
            :closable="false"
            class="wizard-alert"
          >
            <p>先回到视频连通检查确认监控已启动，再刷新画面。</p>
          </el-alert>

          <div class="snapshot-panel">
            <img
              v-if="elevatorId"
              ref="wizardImage"
              :src="snapshotUrl"
              alt="首帧抓拍"
              class="snapshot-image"
              @load="handleSnapshotLoad"
              @error="handleSnapshotError"
            />
            <el-empty v-else description="请先保存基础信息" />
          </div>

          <div class="snapshot-meta">
            <span>当前厂商：{{ getVendorLabel(basicForm.camera_vendor) }}</span>
            <span>首帧状态：{{ hasUsableFrame ? '可用' : '不可用' }}</span>
            <span>帧率：{{ currentDiagnostics?.fps ?? 0 }}</span>
          </div>
        </section>

        <section v-else-if="currentStep === 3" class="wizard-section">
          <div class="section-heading">
            <h3>区域标定</h3>
            <p>最少需要完成门区和检测区，遮挡区和楼层显示区可按现场补充。</p>
          </div>

          <el-alert
            v-if="!roiChecklist.ready"
            :title="`仍缺少 ${roiChecklist.missingTypes.join('、')} 区域`"
            type="warning"
            :closable="false"
            class="wizard-alert"
          />

          <div class="roi-toolbar">
            <el-button-group>
              <el-button :type="drawingType === 'door' ? 'primary' : ''" @click="toggleDrawing('door')">门区</el-button>
              <el-button :type="drawingType === 'mask' ? 'primary' : ''" @click="toggleDrawing('mask')">遮挡区</el-button>
              <el-button :type="drawingType === 'detection' ? 'primary' : ''" @click="toggleDrawing('detection')">检测区</el-button>
              <el-button :type="drawingType === 'doorway' ? 'primary' : ''" @click="toggleDrawing('doorway')">门槛区</el-button>
              <el-button :type="drawingType === 'floor_display' ? 'primary' : ''" @click="toggleDrawing('floor_display')">楼层显示区</el-button>
              <el-button :type="drawingType === 'motion' ? 'primary' : ''" @click="toggleDrawing('motion')">运动区</el-button>
            </el-button-group>
            <div class="section-actions">
              <el-button :disabled="!elevatorId" @click="refreshSnapshot">刷新底图</el-button>
              <el-button type="primary" :loading="savingRoi" :disabled="!elevatorId" @click="saveRois">保存标定区域</el-button>
            </div>
          </div>

          <div class="roi-stage">
            <div class="roi-canvas-shell">
              <img
                v-if="elevatorId"
                ref="wizardImage"
                :src="snapshotUrl"
                alt="区域标定画面"
                class="snapshot-image"
                @load="handleSnapshotLoad"
                @error="handleSnapshotError"
              />
              <canvas
                ref="roiCanvas"
                class="roi-canvas"
                @mousedown="handleMouseDown"
                @mousemove="handleMouseMove"
                @mouseup="handleMouseUp"
                @mouseleave="handleMouseUp"
              />
            </div>

            <div class="roi-side">
              <div class="roi-summary">
                <div class="roi-count-item">
                  <span>门区</span>
                  <el-tag :type="roiChecklist.counts.door ? 'success' : 'warning'">{{ roiChecklist.counts.door }}</el-tag>
                </div>
                <div class="roi-count-item">
                  <span>检测区</span>
                  <el-tag :type="roiChecklist.counts.detection ? 'success' : 'warning'">{{ roiChecklist.counts.detection }}</el-tag>
                </div>
                <div class="roi-count-item">
                  <span>遮挡区</span>
                  <el-tag type="info">{{ roiChecklist.counts.mask || 0 }}</el-tag>
                </div>
                <div class="roi-count-item">
                  <span>楼层显示区</span>
                  <el-tag type="primary">{{ roiChecklist.counts.floor_display || 0 }}</el-tag>
                </div>
              </div>

              <div class="roi-tag-list">
                <el-tag
                  v-for="roi in rois"
                  :key="roi.id"
                  closable
                  :type="getRoiTagType(roi.type)"
                  @close="removeRoi(roi.id)"
                >
                  {{ getRoiName(roi.type) }}
                </el-tag>
              </div>

              <el-alert
                v-if="drawingType"
                :title="`正在绘制 ${getRoiName(drawingType)}`"
                type="info"
                :closable="false"
              >
                <p>在画面上拖拽完成框选，按键盘退出键可以取消当前绘制。</p>
              </el-alert>
            </div>
          </div>
        </section>

        <section v-else-if="currentStep === 4" class="wizard-section">
          <div class="section-heading">
            <h3>自动校准</h3>
            <p>建议让电梯保持正常运行十秒左右，再执行自动校准。</p>
          </div>

          <div class="section-actions">
            <el-button type="primary" :loading="calibrating" :disabled="!hasUsableFrame" @click="startCalibration">
              开始自动校准
            </el-button>
            <el-button :disabled="!elevatorId" @click="refreshDiagnostics">刷新诊断</el-button>
          </div>

          <el-alert
            v-if="calibrationError"
            :title="calibrationError.title"
            type="error"
            show-icon
            :closable="false"
            class="wizard-alert"
          >
            <p>{{ calibrationError.message }}</p>
          </el-alert>

          <el-empty v-if="!calibrationSummary" description="尚未执行自动校准" />

          <template v-else>
            <el-descriptions :column="2" border class="calibration-summary">
              <el-descriptions-item label="完成时间">{{ formatCalibrationTimestamp(calibrationSummary.completedAt) || '-' }}</el-descriptions-item>
              <el-descriptions-item label="采样帧数">{{ calibrationSummary.sampleCount }}/{{ calibrationSummary.sampleTarget }}</el-descriptions-item>
              <el-descriptions-item label="困人阈值">{{ formatCalibrationValue(calibrationSummary.config.suspect_threshold, ' 秒') }}</el-descriptions-item>
              <el-descriptions-item label="语音提示">{{ formatCalibrationValue(calibrationSummary.config.tip_notification_time, ' 秒') }}</el-descriptions-item>
              <el-descriptions-item label="挡门超时">{{ formatCalibrationValue(calibrationSummary.config.door_block_time, ' 秒') }}</el-descriptions-item>
              <el-descriptions-item label="门方差阈值">{{ formatCalibrationValue(calibrationSummary.config.door_variance_threshold) }}</el-descriptions-item>
            </el-descriptions>

            <el-alert
              v-if="doorBaselineSummary?.required"
              title="门状态基线仍待确认"
              type="warning"
              :closable="false"
              class="wizard-alert"
            >
              <p v-if="doorBaselineSummary.pendingLabels.length">
                待补项：{{ doorBaselineSummary.pendingLabels.join('、') }}
              </p>
              <div class="baseline-actions">
                <el-input
                  v-model="doorBaselineNote"
                  maxlength="120"
                  show-word-limit
                  placeholder="可选：记录现场补测说明"
                />
                <el-button type="primary" :loading="confirmingDoorBaseline" @click="confirmDoorBaseline">
                  标记补测完成
                </el-button>
              </div>
            </el-alert>

            <div v-if="calibrationSummary.changedFields.length" class="change-list">
              <div v-for="field in calibrationSummary.changedFields" :key="field.key" class="change-item">
                {{ field.label }}：{{ formatCalibrationValue(field.before, field.unit) }} 至 {{ formatCalibrationValue(field.after, field.unit) }}
              </div>
            </div>
          </template>
        </section>

        <section v-else-if="currentStep === 5" class="wizard-section">
          <div class="section-heading">
            <h3>语音与公众号预检</h3>
            <p>这一页会把现场最容易遗漏的语音和消息链路一起做完，公众号配置和责任人接收标识不完整时不能完成接入。</p>
          </div>

          <div class="section-actions">
            <el-button type="primary" :loading="preflightLoading" :disabled="!elevatorId" @click="loadPreflightChecks">刷新预检</el-button>
          </div>

          <el-alert
            v-if="voicePreflight"
            :title="voicePreflight.title"
            :type="voicePreflight.bannerType"
            :closable="false"
            class="wizard-alert"
          >
            <p>{{ voicePreflight.message }}</p>
          </el-alert>

          <el-alert
            v-if="wechatStatus"
            :title="wechatGuidance.title"
            :type="wechatGuidance.level"
            :closable="false"
            class="wizard-alert"
          >
            <p>{{ wechatGuidance.description || '公众号消息链路状态已同步。' }}</p>
          </el-alert>

          <el-alert
            v-if="messagePreflightBlocker.blocked"
            :title="messagePreflightBlocker.title"
            type="error"
            :closable="false"
            class="wizard-alert"
          >
            <p>{{ messagePreflightBlocker.message }}</p>
            <el-button
              v-if="messagePreflightBlocker.actionTarget === 'settings-wechat'"
              link
              type="primary"
              @click="goWeChatSettings"
            >
              {{ messagePreflightBlocker.actionLabel }}
            </el-button>
            <el-button
              v-else
              link
              type="primary"
              @click="goAssigneeManagement"
            >
              {{ messagePreflightBlocker.actionLabel }}
            </el-button>
          </el-alert>

          <el-descriptions :column="2" border class="preflight-summary">
            <el-descriptions-item label="责任人">{{ selectedAssignee?.name || '未绑定' }}</el-descriptions-item>
            <el-descriptions-item label="接收标识">{{ selectedAssignee?.wechat_openid ? '已配置' : '未配置' }}</el-descriptions-item>
            <el-descriptions-item label="语音目标">{{ voicePreflight?.deliveryTargetLabel || '-' }}</el-descriptions-item>
            <el-descriptions-item label="摄像头链路">{{ voicePreflight?.cameraStatusLabel || '-' }}</el-descriptions-item>
            <el-descriptions-item label="语音路由">{{ voicePreflight?.cameraRouteLabel || '-' }}</el-descriptions-item>
            <el-descriptions-item label="协议族">{{ voicePreflight?.cameraProtocolLabel || '-' }}</el-descriptions-item>
            <el-descriptions-item label="公众号配置">{{ wechatStatus?.configured ? '已配置' : '未配置' }}</el-descriptions-item>
            <el-descriptions-item label="已就绪接收人">{{ wechatStatus?.openid_ready_count ?? 0 }}</el-descriptions-item>
          </el-descriptions>

          <ul v-if="voicePreflight?.suggestedActions?.length" class="tip-list">
            <li v-for="(item, index) in voicePreflight.suggestedActions" :key="`${index}-${item}`">{{ item }}</li>
          </ul>
        </section>

        <section v-else class="wizard-section">
          <div class="section-heading">
            <h3>完成</h3>
            <p>交付前核对。</p>
          </div>

          <div class="readiness-list">
            <div v-for="item in readinessSummary.items" :key="item.key" class="readiness-item">
              <div class="readiness-item-main">
                <span class="readiness-title">{{ item.title }}</span>
                <span class="readiness-message">{{ item.message }}</span>
              </div>
              <el-tag :type="getReadinessTagType(item.status)">{{ item.status === 'success' ? '通过' : item.blocking ? '待补' : '提醒' }}</el-tag>
            </div>
          </div>

          <div class="completion-actions">
            <el-button type="primary" :disabled="!elevatorId" @click="openDetail">查看详情</el-button>
            <el-button :disabled="!elevatorId" @click="openConfig">进入配置页</el-button>
            <el-button @click="router.push('/elevators')">返回列表</el-button>
          </div>
        </section>
      </div>

      <div class="wizard-footer">
        <el-button :disabled="currentStep === 0" @click="goPreviousStep">上一步</el-button>
        <el-button
          v-if="currentStep < lastStep"
          type="primary"
          :loading="nextActionLoading"
          @click="goNextStep"
        >
          {{ nextButtonText }}
        </el-button>
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ElButtonGroup,
  ElInputNumber,
  ElMessage,
  ElStep,
  ElSteps,
} from 'element-plus'
import AdminPageHeader from '../components/AdminPageHeader.vue'
import MonitorHealthCard from '../components/MonitorHealthCard.vue'
import { useRoiCanvas } from '../composables/useRoiCanvas'
import { useAssigneeStore } from '../stores/assignee'
import { useElevatorStore } from '../stores/elevator'
import { apiClient as api } from '../utils/api'
import {
  formatCalibrationTimestamp,
  formatCalibrationValue,
  normalizeCalibrationRecord,
} from '../utils/calibrationSummary'
import { requestElevatorCalibration } from '../utils/calibrationApi'
import {
  buildOnboardingReadiness,
  buildResumeQuery,
  deriveResumeStep,
  deriveVendorCandidate,
  getOnboardingRoiChecklist,
  getVendorLabel,
  hasUsableOnboardingFrame,
} from '../utils/elevatorOnboarding'
import { buildElevatorConfigUpdatePayload } from '../utils/elevatorConfigPayload'
import { buildElevatorSnapshotUrl } from '../utils/dashboardSnapshot'
import { extractMonitorErrorInfo, localizeDiagnosticText } from '../utils/monitorDiagnostics'
import { buildVoiceTestPreflight } from '../utils/voiceTestFeedback'
import { deriveWeChatGuidance, deriveWeChatNotificationBlocker } from '../utils/wechatStatus'
import { localizeStatusCode } from '../utils/chineseDisplay'

const route = useRoute()
const router = useRouter()
const elevatorStore = useElevatorStore()
const assigneeStore = useAssigneeStore()

const currentStep = ref(0)
const lastStep = 6
const nextActionLoading = ref(false)
const savingBasic = ref(false)
const connectivityLoading = ref(false)
const savingRoi = ref(false)
const calibrating = ref(false)
const preflightLoading = ref(false)
const confirmingDoorBaseline = ref(false)
const calibrationError = ref(null)
const elevatorId = ref('')
const snapshotToken = ref(Date.now())
const snapshotError = ref('')
const snapshotLoaded = ref(false)
const drawingType = ref('')
const rois = ref([])
const calibrationSummary = ref(null)
const doorBaselineNote = ref('')
const voicePreflight = ref(null)
const wechatStatus = ref(null)
const routeSyncing = ref(false)
const routeHydrating = ref(false)
const onboardingSteps = [
  '基础信息',
  '视频连通',
  '首帧抓拍',
  '区域标定',
  '自动校准',
  '消息预检',
  '完成验收',
]

const basicForm = reactive({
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
  assignee_id: '',
})

const wizardImage = ref(null)
const roiCanvas = ref(null)

const currentDiagnostics = computed(() => elevatorStore.getMonitorDiagnostics(elevatorId.value))
const hasUsableFrame = computed(() => hasUsableOnboardingFrame({
  diagnostics: currentDiagnostics.value,
  snapshotLoaded: snapshotLoaded.value,
}))
const onboardingDiagnostics = computed(() => {
  if (!hasUsableFrame.value) {
    return currentDiagnostics.value
  }

  return {
    ...(currentDiagnostics.value || {}),
    latestFrameAvailable: true,
    firstFrameReceived: true,
  }
})
const monitorHealth = computed(() => elevatorStore.getMonitorHealth(elevatorId.value, {
  defaultAction: 'start-monitor',
}))
const monitorError = computed(() => elevatorStore.getMonitorError(elevatorId.value))
const snapshotUrl = computed(() => {
  if (!elevatorId.value) {
    return ''
  }
  return buildElevatorSnapshotUrl(elevatorId.value, {
    token: snapshotToken.value,
  })
})
const vendorCandidate = computed(() => deriveVendorCandidate({
  currentVendor: basicForm.camera_vendor,
  diagnostics: onboardingDiagnostics.value,
}))
const roiChecklist = computed(() => getOnboardingRoiChecklist(rois.value))
const doorBaselineSummary = computed(() => calibrationSummary.value?.doorBaseline || null)
const selectedAssignee = computed(() => {
  return assigneeStore.assignees.find((item) => item.id === basicForm.assignee_id) || null
})
const wechatGuidance = computed(() => deriveWeChatGuidance(wechatStatus.value))
const messagePreflightBlocker = computed(() => deriveWeChatNotificationBlocker({
  status: wechatStatus.value,
  assignee: selectedAssignee.value,
}))
const readinessSummary = computed(() => buildOnboardingReadiness({
  diagnostics: onboardingDiagnostics.value,
  roiChecklist: roiChecklist.value,
  calibrationSummary: calibrationSummary.value,
  voicePreflight: voicePreflight.value,
  wechatStatus: wechatStatus.value,
  assignee: selectedAssignee.value,
}))
const nextButtonText = computed(() => {
  const labels = [
    '保存并开始视频连通检查',
    '进入首帧抓拍',
    '进入区域标定',
    '保存标定区域并进入自动校准',
    '进入语音与公众号预检',
    '完成并查看结果',
  ]
  return labels[currentStep.value] || '下一步'
})
const onboardingHeaderSubtitle = computed(() => {
  if (elevatorId.value) {
    return `当前设备编号 ${elevatorId.value}，正在处理 ${onboardingSteps[currentStep.value] || '接入流程'}。`
  }
  return '按现场顺序完成接入。'
})
const onboardingCommandSummary = computed(() => {
  if (readinessSummary.value.ready) {
    return {
      title: '接入条件已闭环',
      description: '关键阻塞项已清空，可进入详情页做实时值守或继续微调参数。',
    }
  }

  const activeBlockingItem = readinessSummary.value.items.find((item) => item.blocking)
  if (activeBlockingItem) {
    return {
      title: activeBlockingItem.title,
      description: activeBlockingItem.message,
    }
  }

  return {
    title: onboardingSteps[currentStep.value] || '接入流程',
    description: readinessSummary.value.warningKeys.length
      ? '当前没有硬性阻塞，但仍有提醒项需要现场确认。'
      : '请按步骤完成当前接入任务。',
  }
})
const onboardingCommandMetrics = computed(() => [
  {
    label: '设备档案',
    value: elevatorId.value ? '已创建' : '待创建',
    hint: elevatorId.value ? `编号 ${elevatorId.value}` : '先保存基础信息',
    tone: elevatorId.value ? 'green' : 'amber',
  },
  {
    label: '视频连通',
    value: currentDiagnostics.value?.isRunning ? '运行中' : '未启动',
    hint: currentDiagnostics.value?.isConnected ? '连接已建立' : '等待取流诊断',
    tone: currentDiagnostics.value?.isRunning ? 'green' : 'amber',
  },
  {
    label: '首帧画面',
    value: hasUsableFrame.value ? '可用' : '不可用',
    hint: `帧率 ${currentDiagnostics.value?.fps ?? 0}`,
    tone: hasUsableFrame.value ? 'green' : 'red',
  },
  {
    label: '区域标定',
    value: roiChecklist.value.ready ? '已完成' : `缺 ${roiChecklist.value.missingTypes.length} 项`,
    hint: `门区 ${roiChecklist.value.counts.door}，检测区 ${roiChecklist.value.counts.detection}`,
    tone: roiChecklist.value.ready ? 'green' : 'amber',
  },
  {
    label: '自动校准',
    value: calibrationSummary.value ? '已执行' : '未执行',
    hint: doorBaselineSummary.value?.required ? '门状态待补测' : '等待现场采样',
    tone: calibrationSummary.value ? (doorBaselineSummary.value?.required ? 'amber' : 'green') : 'blue',
  },
  {
    label: '消息联动',
    value: messagePreflightBlocker.value.blocked ? '待修复' : '可接收',
    hint: messagePreflightBlocker.value.blocked ? messagePreflightBlocker.value.title : '公众号与责任人已就绪',
    tone: messagePreflightBlocker.value.blocked ? 'red' : 'green',
  },
])
const onboardingStepTiles = computed(() => onboardingSteps.map((title, index) => {
  const active = currentStep.value === index
  const completed = index < currentStep.value
  const clickable = index <= currentStep.value
  return {
    index,
    title,
    active,
    clickable,
    order: String(index + 1).padStart(2, '0'),
    status: active ? '进行中' : completed ? '已完成' : '待处理',
    tone: active ? 'blue' : completed ? 'green' : 'idle',
  }
}))

function getRoiName(type) {
  const labels = {
    door: '门区',
    mask: '遮挡区',
    detection: '检测区',
    doorway: '门槛区',
    floor_display: '楼层显示区',
    motion: '运动区',
  }
  return labels[type] || localizeStatusCode(type, '区域')
}

function getRoiTagType(type) {
  const tagTypes = {
    door: 'success',
    mask: 'info',
    detection: 'warning',
    doorway: 'danger',
    floor_display: 'primary',
    motion: 'success',
  }
  return tagTypes[type] || 'info'
}

function getReadinessTagType(status) {
  return status === 'success' ? 'success' : 'warning'
}

function formatAssigneeOption(assignee = {}) {
  const name = assignee.name || '未命名责任人'
  return assignee.wechat_openid ? `${name}（可接收）` : `${name}（缺接收标识）`
}

function goWeChatSettings() {
  router.push({ path: '/settings', query: { tab: 'wechat' } })
}

function goAssigneeManagement() {
  router.push({ path: '/assignees' })
}

const {
  onImageLoad: onWizardImageLoad,
  removeRoi,
  handleMouseDown,
  handleMouseMove,
  handleMouseUp,
  cancelDrawing,
} = useRoiCanvas({
  canvasRef: roiCanvas,
  imageRef: wizardImage,
  roisRef: rois,
  drawingTypeRef: drawingType,
  getTypeName: getRoiName,
})

function hydrateBasicForm(elevator) {
  Object.assign(basicForm, {
    name: elevator?.name || '',
    rtsp_url: elevator?.rtsp_url || '',
    location: elevator?.location || '',
    building: elevator?.building || '',
    floor: elevator?.floor || '',
    camera_ip: elevator?.camera_ip || '',
    camera_port: elevator?.camera_port || 554,
    camera_vendor: elevator?.camera_vendor || '',
    camera_model: elevator?.camera_model || '',
    has_audio: elevator?.has_audio ?? true,
    assignee_id: elevator?.assignee_id || '',
  })
}

function normalizeQueryValue(value) {
  if (Array.isArray(value)) {
    return value.join(',')
  }
  return String(value ?? '')
}

function areQueriesEqual(left, right) {
  const keys = new Set([
    ...Object.keys(left || {}),
    ...Object.keys(right || {}),
  ])
  for (const key of keys) {
    if (normalizeQueryValue(left?.[key]) !== normalizeQueryValue(right?.[key])) {
      return false
    }
  }
  return true
}

function clearActiveDiagnostics(id) {
  if (!id) {
    return
  }
  elevatorStore.clearMonitorError(id)
  elevatorStore.clearMonitorDiagnostics(id)
}

function resetWizardState() {
  clearActiveDiagnostics(elevatorId.value)
  currentStep.value = 0
  elevatorId.value = ''
  snapshotToken.value = Date.now()
  snapshotError.value = ''
  snapshotLoaded.value = false
  drawingType.value = ''
  rois.value = []
  calibrationSummary.value = null
  doorBaselineNote.value = ''
  voicePreflight.value = null
  wechatStatus.value = null
  calibrationError.value = null
  hydrateBasicForm(null)
}

function getResumeRouteState() {
  return {
    resumeId: String(route.query.elevator_id || route.query.id || '').trim(),
    preferredStep: String(route.query.step || '').trim(),
  }
}

async function hydrateFromElevator(id) {
  const elevator = await elevatorStore.getElevator(id)
  if (!elevator) {
    return null
  }

  if (elevatorId.value && elevatorId.value !== elevator.id) {
    clearActiveDiagnostics(elevatorId.value)
  }
  elevatorId.value = elevator.id
  hydrateBasicForm(elevator)
  rois.value = Array.isArray(elevator.rois) ? elevator.rois : []
  calibrationSummary.value = normalizeCalibrationRecord(elevator.last_calibration)
  await elevatorStore.fetchMonitorDiagnostics(elevator.id)
  refreshSnapshot()
  return elevator
}

async function applyRouteDraft() {
  const { resumeId, preferredStep } = getResumeRouteState()
  if (!resumeId) {
    resetWizardState()
    return
  }

  routeHydrating.value = true
  try {
    const elevator = await hydrateFromElevator(resumeId)
    if (!elevator) {
      resetWizardState()
      return
    }

    currentStep.value = deriveResumeStep({
      preferredStep,
      elevator,
      diagnostics: currentDiagnostics.value,
      calibrationSummary: calibrationSummary.value,
      assignee: assigneeStore.assignees.find((item) => item.id === elevator.assignee_id) || null,
    })

    if (currentStep.value >= 5) {
      await loadPreflightChecks({ quiet: true })
    }
  } finally {
    routeHydrating.value = false
  }
}

async function syncResumeRoute() {
  if (routeSyncing.value || routeHydrating.value) {
    return
  }

  const nextQuery = buildResumeQuery({
    currentQuery: route.query,
    elevatorId: elevatorId.value,
    step: currentStep.value,
  })
  const currentQuery = buildResumeQuery({
    currentQuery: route.query,
    elevatorId: route.query.elevator_id || route.query.id || '',
    step: route.query.step || '',
  })

  if (areQueriesEqual(currentQuery, nextQuery)) {
    return
  }

  routeSyncing.value = true
  try {
    await router.replace({
      path: route.path,
      query: nextQuery,
    })
  } finally {
    routeSyncing.value = false
  }
}

async function saveBasicInfo({ quiet = false } = {}) {
  if (!basicForm.name.trim()) {
    ElMessage.warning('请先填写电梯名称')
    return null
  }
  if (!basicForm.rtsp_url.trim()) {
    ElMessage.warning('请先填写视频流地址')
    return null
  }

  const payload = {
    ...basicForm,
    name: basicForm.name.trim(),
    rtsp_url: basicForm.rtsp_url.trim(),
    location: basicForm.location.trim(),
    building: basicForm.building.trim(),
    floor: basicForm.floor.trim(),
    camera_ip: basicForm.camera_ip.trim(),
    camera_model: basicForm.camera_model.trim(),
  }

  savingBasic.value = true
  try {
    const result = elevatorId.value
      ? await elevatorStore.updateElevator(elevatorId.value, payload)
      : await elevatorStore.createElevator(payload)

    if (!result) {
      ElMessage.error('基础信息保存失败')
      return null
    }

    elevatorId.value = result.id
    hydrateBasicForm(result)
    rois.value = Array.isArray(result.rois) ? result.rois : rois.value
    calibrationSummary.value = normalizeCalibrationRecord(result.last_calibration)
    if (!quiet) {
      ElMessage.success(elevatorId.value ? '基础信息已保存' : '电梯已创建')
    }
    return result
  } finally {
    savingBasic.value = false
  }
}

function refreshSnapshot() {
  snapshotError.value = ''
  snapshotLoaded.value = false
  snapshotToken.value = Date.now()
}

async function refreshDiagnostics() {
  if (!elevatorId.value) {
    return
  }
  connectivityLoading.value = true
  try {
    await elevatorStore.fetchMonitorDiagnostics(elevatorId.value)
    refreshSnapshot()
  } finally {
    connectivityLoading.value = false
  }
}

async function runConnectivityCheck() {
  if (!elevatorId.value) {
    const saved = await saveBasicInfo()
    if (!saved) {
      return false
    }
  }

  connectivityLoading.value = true
  try {
    const diagnostics = currentDiagnostics.value
    const success = diagnostics?.isRunning
      ? true
      : await elevatorStore.startMonitor(elevatorId.value)

    await elevatorStore.fetchMonitorDiagnostics(elevatorId.value)
    refreshSnapshot()

    if (!success) {
      ElMessage.error(elevatorStore.getMonitorError(elevatorId.value)?.message || '视频流诊断失败')
      return false
    }

    ElMessage.success('视频流诊断已刷新')
    return true
  } finally {
    connectivityLoading.value = false
  }
}

async function applyVendorHint() {
  if (!vendorCandidate.value.canApply) {
    return
  }

  basicForm.camera_vendor = vendorCandidate.value.suggestedValue
  const result = await saveBasicInfo({ quiet: true })
  if (result) {
    ElMessage.success(`已采用厂商提示：${vendorCandidate.value.suggestedLabel}`)
  }
}

function handleMonitorAction(actionKey) {
  if (actionKey === 'start-monitor') {
    void runConnectivityCheck()
    return
  }
  if (actionKey === 'refresh-diagnostics') {
    void refreshDiagnostics()
    return
  }
  if (actionKey === 'view-config') {
    openConfig()
    return
  }
  openDetail()
}

function handleSnapshotLoad(event) {
  snapshotError.value = ''
  snapshotLoaded.value = true
  onWizardImageLoad(event)

  if (elevatorId.value && !currentDiagnostics.value?.latestFrameAvailable) {
    void elevatorStore.fetchMonitorDiagnostics(elevatorId.value)
  }
}

function handleSnapshotError() {
  snapshotError.value = 'snapshot_unavailable'
  snapshotLoaded.value = false
}

function toggleDrawing(type) {
  if (!hasUsableFrame.value) {
    ElMessage.warning('请先拿到可用首帧，再开始标定区域')
    return
  }
  drawingType.value = drawingType.value === type ? '' : type
}

async function saveRois() {
  if (!elevatorId.value) {
    return false
  }
  if (!roiChecklist.value.ready) {
    ElMessage.warning(`仍缺少 ${roiChecklist.value.missingTypes.join('、')} 区域`)
    return false
  }

  savingRoi.value = true
  try {
    const payload = buildElevatorConfigUpdatePayload({ rois: rois.value })
    const result = await elevatorStore.updateElevator(elevatorId.value, payload)
    if (!result) {
      ElMessage.error('标定区域保存失败')
      return false
    }
    rois.value = Array.isArray(result.rois) ? result.rois : rois.value
    ElMessage.success('标定区域已保存')
    return true
  } finally {
    savingRoi.value = false
  }
}

async function startCalibration() {
  if (!elevatorId.value) {
    return
  }
  if (!hasUsableFrame.value) {
    ElMessage.warning('请先确认首帧可用，再执行自动校准')
    return
  }

  calibrating.value = true
  calibrationError.value = null
  try {
    const { data } = await requestElevatorCalibration(elevatorId.value)
    calibrationSummary.value = normalizeCalibrationRecord(data?.last_calibration)
    if (data?.config) {
      Object.assign(basicForm, {
        camera_vendor: basicForm.camera_vendor,
      })
    }
    refreshSnapshot()
    ElMessage.success('自动校准完成')
  } catch (error) {
    calibrationError.value = extractMonitorErrorInfo(error, '自动校准失败')
    ElMessage.error(calibrationError.value.message)
  } finally {
    calibrating.value = false
  }
}

async function confirmDoorBaseline() {
  if (!elevatorId.value || !doorBaselineSummary.value?.required) {
    return
  }

  confirmingDoorBaseline.value = true
  try {
    await api.post(`/elevators/${elevatorId.value}/door-baseline/confirm`, {
      note: doorBaselineNote.value.trim() || '现场补测通过',
    })
    await hydrateFromElevator(elevatorId.value)
    doorBaselineNote.value = ''
    ElMessage.success('门状态基线已确认')
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || '门状态基线确认失败')
  } finally {
    confirmingDoorBaseline.value = false
  }
}

async function loadWeChatStatus({ quiet = false } = {}) {
  try {
    const { data } = await api.get('/wechat/status')
    wechatStatus.value = data
    return true
  } catch (_error) {
    wechatStatus.value = null
    if (!quiet) {
      ElMessage.error('公众号状态读取失败')
    }
    return false
  }
}

async function loadPreflightChecks({ quiet = false } = {}) {
  if (!elevatorId.value) {
    return false
  }

  preflightLoading.value = true
  try {
    const [voiceResponse, wechatResponse] = await Promise.all([
      api.get('/config/voice/preflight', { params: { elevator_id: elevatorId.value } }),
      api.get('/wechat/status'),
    ])

    voicePreflight.value = buildVoiceTestPreflight(voiceResponse.data)
    wechatStatus.value = wechatResponse.data
    if (!quiet) {
      ElMessage.success('预检结果已刷新')
    }
    return true
  } catch (error) {
    if (!quiet) {
      ElMessage.error('预检刷新失败')
    }
    return false
  } finally {
    preflightLoading.value = false
  }
}

function openDetail() {
  if (!elevatorId.value) {
    return
  }
  router.push(`/elevators/${elevatorId.value}`)
}

function openConfig() {
  if (!elevatorId.value) {
    return
  }
  router.push(`/elevators/${elevatorId.value}/config`)
}

function goPreviousStep() {
  currentStep.value = Math.max(0, currentStep.value - 1)
}

function jumpToStep(stepIndex) {
  if (stepIndex > currentStep.value) {
    return
  }
  currentStep.value = Math.max(0, Math.min(Number(stepIndex) || 0, lastStep))
}

async function goNextStep() {
  if (nextActionLoading.value) {
    return
  }

  nextActionLoading.value = true
  try {
    if (currentStep.value === 0) {
      const result = await saveBasicInfo()
      if (!result) {
        return
      }
      currentStep.value = 1
      await runConnectivityCheck()
      return
    }

    if (currentStep.value === 1) {
      if (!currentDiagnostics.value?.isRunning) {
        ElMessage.warning('请先完成视频流启动和诊断')
        return
      }
      currentStep.value = 2
      refreshSnapshot()
      return
    }

    if (currentStep.value === 2) {
      if (!hasUsableFrame.value) {
        await refreshDiagnostics()
      }
      if (!hasUsableFrame.value) {
        ElMessage.warning('请先拿到可用首帧')
        return
      }
      currentStep.value = 3
      return
    }

    if (currentStep.value === 3) {
      const success = await saveRois()
      if (!success) {
        return
      }
      currentStep.value = 4
      return
    }

    if (currentStep.value === 4) {
      if (!calibrationSummary.value) {
        ElMessage.warning('请先完成自动校准')
        return
      }
      if (doorBaselineSummary.value?.required) {
        ElMessage.warning('请先确认门状态基线')
        return
      }
      currentStep.value = 5
      await loadPreflightChecks()
      return
    }

    if (currentStep.value === 5) {
      if (!voicePreflight.value || !wechatStatus.value) {
        await loadPreflightChecks()
      }
      if (messagePreflightBlocker.value.blocked) {
        ElMessage.error(messagePreflightBlocker.value.message)
        return
      }
      currentStep.value = 6
    }
  } finally {
    nextActionLoading.value = false
  }
}

function handleKeyDown(event) {
  if (event.key === 'Escape') {
    cancelDrawing()
  }
}

watch(
  () => [route.query.elevator_id, route.query.id, route.query.step],
  () => {
    if (routeSyncing.value) {
      return
    }
    void applyRouteDraft()
  },
)

watch([elevatorId, currentStep], () => {
  void syncResumeRoute()
})

onMounted(async () => {
  await assigneeStore.fetchAssignees()
  await loadWeChatStatus({ quiet: true })
  await applyRouteDraft()
  document.addEventListener('keydown', handleKeyDown)
})

onUnmounted(() => {
  document.removeEventListener('keydown', handleKeyDown)
})
</script>

<style scoped>
.elevator-onboarding {
  display: grid;
  gap: 16px;
  min-width: 0;
  padding: 0;
}

.onboarding-command-board {
  display: grid;
  grid-template-columns: minmax(260px, 0.82fr) minmax(420px, 1.4fr) minmax(320px, 1fr);
  align-items: start;
  gap: 12px;
  min-width: 0;
}

.onboarding-command-board__summary,
.onboarding-command-board__metrics,
.onboarding-step-radar {
  position: relative;
  min-width: 0;
  overflow: hidden;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md);
  background: var(--admin-surface);
  box-shadow: var(--admin-shadow-sm);
}

.onboarding-command-board__summary::before,
.onboarding-command-board__metrics::before,
.onboarding-step-radar::before {
  position: absolute;
  inset: 0 auto 0 0;
  width: 3px;
  background: var(--admin-accent);
  content: "";
}

.onboarding-command-board__summary {
  padding: 18px 18px 16px 20px;
}

.onboarding-command-board__summary span,
.onboarding-command-metric span {
  display: block;
  color: var(--admin-accent);
  font-family: var(--admin-font-led, monospace);
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0.08em;
}

.onboarding-command-board__summary strong {
  display: block;
  margin-top: 8px;
  color: var(--admin-text);
  font-size: 24px;
  line-height: 1.14;
}

.onboarding-command-board__summary p {
  margin: 10px 0 0;
  color: var(--admin-text-soft);
  line-height: 1.62;
}

.onboarding-command-board__metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  align-content: start;
  align-items: start;
  gap: 9px;
  padding: 14px 14px 14px 17px;
}

.onboarding-command-metric {
  position: relative;
  display: grid;
  grid-template-rows: auto 1fr auto;
  gap: 5px;
  min-width: 0;
  height: 78px;
  overflow: hidden;
  padding: 9px 10px 8px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  background: var(--admin-surface-raised);
}

.onboarding-command-metric::after {
  position: absolute;
  top: 11px;
  right: 11px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--admin-accent);
  box-shadow: var(--admin-amber-glow);
  content: "";
}

.onboarding-command-metric.is-green::after {
  background: var(--admin-green);
  box-shadow: 0 0 8px color-mix(in srgb, var(--admin-green) 45%, transparent);
}

.onboarding-step-tile.is-green span {
  color: #111111;
  background: var(--admin-green);
}

.onboarding-command-metric.is-amber::after {
  background: var(--admin-amber);
}

.onboarding-command-metric.is-red::after {
  background: var(--admin-red);
  box-shadow: 0 0 8px color-mix(in srgb, var(--admin-red) 45%, transparent);
}

.onboarding-command-metric strong {
  display: block;
  overflow: hidden;
  color: var(--admin-text);
  font-family: var(--admin-font-led, monospace);
  font-size: 20px;
  font-variant-numeric: tabular-nums;
  line-height: 1.08;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.onboarding-command-metric small {
  display: block;
  overflow: hidden;
  color: var(--admin-muted);
  font-size: 12px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.onboarding-step-radar {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  padding: 14px 14px 14px 17px;
}

.onboarding-step-tile {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr);
  grid-template-areas:
    "index title"
    "index status";
  gap: 2px 10px;
  min-width: 0;
  min-height: 54px;
  padding: 10px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  color: var(--admin-text);
  text-align: left;
  background: var(--admin-surface-raised);
  cursor: pointer;
  transition: transform var(--duration-fast) var(--ease-out), border-color var(--duration-fast) var(--ease-out), box-shadow var(--duration-fast) var(--ease-out);
}

.onboarding-step-tile:disabled {
  cursor: default;
}

.onboarding-step-tile:not(:disabled):hover,
.onboarding-step-tile.active {
  border-color: var(--admin-accent);
  box-shadow: 0 0 0 1px color-mix(in srgb, var(--admin-accent) 28%, transparent);
  transform: translateY(-1px);
}

.onboarding-step-tile span {
  grid-area: index;
  display: grid;
  width: 32px;
  height: 32px;
  border-radius: var(--radius-sm);
  color: var(--admin-accent-contrast);
  font-family: var(--admin-font-led, monospace);
  font-size: 12px;
  font-weight: 800;
  place-items: center;
  background: var(--admin-accent);
}

.onboarding-step-tile.is-idle span {
  color: var(--admin-muted);
  background: var(--admin-inset);
}

.onboarding-step-tile strong {
  grid-area: title;
  overflow: hidden;
  color: var(--admin-text);
  font-size: 14px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.onboarding-step-tile small {
  grid-area: status;
  overflow: hidden;
  color: var(--admin-muted);
  font-size: 12px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.wizard-card {
  overflow: hidden;
  border-color: var(--admin-line);
  border-radius: var(--radius-md);
  background: var(--admin-surface);
  box-shadow: var(--admin-shadow-sm);
}

.wizard-card :deep(.el-card__header) {
  border-bottom-color: var(--admin-line-soft);
  background: var(--admin-surface-raised);
}

.wizard-card :deep(.el-card__body) {
  padding: 18px;
}

.wizard-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
}

.wizard-title {
  color: var(--admin-text);
  font-size: 18px;
  font-weight: 800;
}

.wizard-subtitle {
  margin-top: 6px;
  color: var(--admin-text-soft);
  font-size: 13px;
}

.wizard-header-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.wizard-steps {
  margin-bottom: 20px;
  padding: 14px 12px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  background: var(--admin-surface-raised);
}

.wizard-body {
  display: grid;
  gap: 18px;
}

.wizard-section {
  display: grid;
  gap: 16px;
  min-width: 0;
}

.section-heading h3 {
  margin: 0 0 6px;
  color: var(--admin-text);
  font-size: 18px;
  font-weight: 800;
}

.section-heading p {
  margin: 0;
  color: var(--admin-text-soft);
  line-height: 1.6;
}

.wizard-form {
  margin-top: 4px;
  padding: 14px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  background: var(--admin-surface-raised);
}

.wizard-form :deep(.el-form-item) {
  min-width: 0;
}

.wizard-form :deep(.el-form-item__label) {
  color: var(--admin-text-soft);
  font-weight: 700;
}

.section-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.wizard-alert {
  margin-top: 4px;
}

.diagnostics-summary,
.calibration-summary,
.preflight-summary {
  margin-top: 4px;
}

.tip-list {
  margin: 0;
  padding-left: 18px;
  color: var(--admin-text-soft);
  line-height: 1.7;
}

.snapshot-panel {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 320px;
  overflow: hidden;
  border: 1px solid var(--admin-line-strong);
  border-radius: var(--radius-sm);
  background:
    repeating-linear-gradient(0deg, rgba(255, 176, 0, 0.05) 0, rgba(255, 176, 0, 0.05) 1px, transparent 1px, transparent 14px),
    radial-gradient(circle at 50% 50%, rgba(255, 176, 0, 0.09), transparent 44%),
    #0a0b0d;
  box-shadow: inset 0 0 0 1px rgba(255, 176, 0, 0.12), var(--admin-shadow-md);
}

.snapshot-image {
  display: block;
  max-width: 100%;
  max-height: 520px;
  object-fit: contain;
}

.snapshot-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  color: var(--admin-muted);
  font-size: 13px;
}

.roi-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.roi-stage {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(280px, 1fr);
  gap: 16px;
}

.roi-canvas-shell {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 320px;
  border: 1px solid var(--admin-line-strong);
  border-radius: var(--radius-sm);
  background:
    repeating-linear-gradient(0deg, rgba(255, 176, 0, 0.05) 0, rgba(255, 176, 0, 0.05) 1px, transparent 1px, transparent 14px),
    #0a0b0d;
  overflow: auto;
}

.roi-canvas {
  position: absolute;
  top: 0;
  left: 0;
  cursor: crosshair;
}

.roi-side {
  display: grid;
  align-content: start;
  gap: 12px;
}

.roi-summary,
.readiness-list {
  display: grid;
  gap: 10px;
}

.roi-count-item,
.readiness-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 12px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  background: var(--admin-surface-raised);
  color: var(--admin-text);
}

.roi-tag-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.baseline-actions {
  margin-top: 12px;
  display: grid;
  gap: 10px;
}

.change-list {
  display: grid;
  gap: 8px;
}

.change-item {
  padding: 10px 12px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  color: var(--admin-text-soft);
  font-size: 13px;
  background: var(--admin-surface-raised);
}

.readiness-item-main {
  display: grid;
  gap: 4px;
}

.readiness-title {
  color: var(--admin-text);
  font-weight: 800;
}

.readiness-message {
  color: var(--admin-text-soft);
  font-size: 13px;
}

.completion-actions,
.wizard-footer {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.wizard-footer {
  margin-top: 22px;
  padding-top: 14px;
  border-top: 1px solid var(--admin-line-soft);
  justify-content: flex-end;
}

@media (max-width: 1200px) {
  .onboarding-command-board {
    grid-template-columns: minmax(0, 1fr);
  }

  .onboarding-command-board__metrics {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .onboarding-step-radar {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

@media (max-width: 960px) {
  .wizard-header,
  .roi-toolbar {
    flex-direction: column;
    align-items: flex-start;
  }

  .roi-stage {
    grid-template-columns: 1fr;
  }

  .onboarding-command-board__metrics,
  .onboarding-step-radar {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .snapshot-panel,
  .roi-canvas-shell {
    min-height: 240px;
  }

  .wizard-footer {
    justify-content: flex-start;
  }
}

@media (max-width: 640px) {
  .onboarding-command-board__metrics,
  .onboarding-step-radar {
    grid-template-columns: minmax(0, 1fr);
  }

  .wizard-card :deep(.el-card__body) {
    padding: 14px;
  }
}
</style>
