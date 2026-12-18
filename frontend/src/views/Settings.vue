<template>
  <div class="settings">
    <AdminPageHeader title="系统配置">
      <template v-if="deploymentGate.ready && !deploymentGate.blocked" #actions>
        <span class="settings-gate-pill" title="当前未发现责任人、自动校准、厂商识别三类现场阻断项">
          <i aria-hidden="true"></i>
          交付预检通过
        </span>
        <el-button
          size="small"
          :loading="deploymentReadinessLoading"
          @click="loadDeploymentReadiness"
        >
          重新预检
        </el-button>
      </template>
    </AdminPageHeader>

    <section
      v-if="showReleaseBlockerCard"
      class="release-blocker-card"
      :class="{ 'is-ready': deploymentGate.ready, 'is-blocked': deploymentGate.blocked }"
    >
      <div class="release-blocker-card__head">
        <div>
          <span class="release-blocker-card__eyebrow">现场交付门禁</span>
          <div class="release-blocker-card__title-row">
            <strong>{{ deploymentGate.title }}</strong>
            <el-tag
              class="release-blocker-status"
              :type="deploymentGate.blocked ? 'danger' : 'success'"
              effect="dark"
            >
              {{ deploymentGate.statusText }}
            </el-tag>
          </div>
          <p>{{ deploymentGate.blockingNotice }}</p>
        </div>
        <div class="release-blocker-actions">
          <el-button
            size="small"
            :loading="deploymentReadinessLoading"
            @click="loadDeploymentReadiness"
          >
            重新预检
          </el-button>
          <el-button
            size="small"
            :disabled="!releaseBlockerSummaryText"
            @click="copyReleaseBlockerSummary"
          >
            <el-icon><CopyDocument /></el-icon>
            复制发布阻断摘要
          </el-button>
          <el-button
            size="small"
            :disabled="!releaseBlockerSummaryText"
            @click="exportReleaseBlockerSummary"
          >
            <el-icon><Download /></el-icon>
            导出摘要
          </el-button>
          <el-button
            size="small"
            type="primary"
            :loading="deploymentReadinessLoading"
            @click="goReleasePrimaryAction"
          >
            {{ deploymentGate.primaryAction?.label || '打开设备管理' }}
          </el-button>
        </div>
      </div>

      <div v-if="deploymentGate.blocked" class="release-blocker-lock" role="alert">
        <strong>交付确认已锁定</strong>
        <span>责任人、自动校准、厂商识别未补齐前，不应在现场验收单或交付沟通中标记“已具备交付条件”。</span>
      </div>

      <div v-if="releaseBlockerItems.length" class="release-blocker-list">
        <article
          v-for="item in releaseBlockerItems"
          :key="item.key"
          class="release-blocker-item"
          :class="`is-${item.tone || 'red'}`"
        >
          <div class="release-blocker-item__summary">
            <span>{{ item.label }}</span>
            <strong>{{ item.count }} 台</strong>
            <small>{{ item.message }}</small>
          </div>
          <div class="release-blocker-elevators">
            <button
              v-for="elevator in (item.affected_elevators || []).slice(0, 4)"
              :key="`${item.key}-${elevator.id}`"
              type="button"
              @click="goReleaseBlockerElevator(elevator, item)"
            >
              <span>{{ elevator.name || elevator.id }}</span>
              <small>{{ elevator.location || '位置待补' }}</small>
            </button>
          </div>
          <div class="release-blocker-item__footer">
            <small v-if="item.affected_elevators?.length > 4">
              另有 {{ item.affected_elevators.length - 4 }} 台，进入页面后继续补齐
            </small>
            <el-button size="small" type="primary" plain @click="goReleaseBlockerAction(item)">
              {{ item.action?.label || '去处理' }}
            </el-button>
          </div>
        </article>
      </div>
    </section>

    <el-card class="settings-card">
      <template #header>
        <div class="settings-card-header">
          <div>
            <span>系统配置</span>
          </div>
          <el-tag type="info">{{ activeTabLabel }}</el-tag>
        </div>
      </template>

      <el-tabs v-model="activeTab" class="settings-tabs">
        <!-- 基础配置 -->
        <el-tab-pane label="基础配置" name="basic">
          <el-form :model="config" label-width="120px">
            <el-form-item label="服务器地址">
              <el-input v-model="config.host" />
            </el-form-item>
            <el-form-item label="服务器端口">
              <el-input-number v-model="config.port" :min="1" :max="65535" />
            </el-form-item>
            <el-form-item label="调试模式">
              <el-switch v-model="config.debug" />
            </el-form-item>
            <el-form-item label="日志级别">
              <el-select v-model="config.log_level">
                <el-option label="调试" value="DEBUG" />
                <el-option label="信息" value="INFO" />
                <el-option label="警告" value="WARNING" />
                <el-option label="错误" value="ERROR" />
              </el-select>
            </el-form-item>
          </el-form>
        </el-tab-pane>

        <el-tab-pane label="安全配置" name="security">
          <el-form :model="config" label-width="140px">
            <el-form-item label="启用写操作保护">
              <el-switch v-model="config.auth_enabled" />
            </el-form-item>
            <el-form-item label="本地操作令牌">
              <el-input
                v-model="operatorTokenInput"
                type="password"
                show-password
                placeholder="操作令牌"
              />
            </el-form-item>
            <el-form-item label="当前操作人">
              <el-input
                v-model="currentOperatorName"
                placeholder="操作人"
              />
            </el-form-item>
            <el-alert
              title="写操作需携带操作令牌。"
              type="warning"
              :closable="false"
            />
          </el-form>
        </el-tab-pane>

        <!-- 报警配置 -->
        <el-tab-pane label="报警配置" name="alarm">
          <el-form :model="config" label-width="140px">
            <el-form-item label="启用语音播报">
              <el-switch v-model="config.enable_voice" />
            </el-form-item>
            <el-form-item label="启用消息推送">
              <el-switch v-model="config.enable_push" />
            </el-form-item>
            <el-form-item label="报警冷却时间">
              <el-input-number v-model="config.alarm_cooldown" :min="30" :max="600" />
              <span class="form-tip">秒</span>
            </el-form-item>
            <el-form-item label="默认困人阈值">
              <el-input-number
                v-model="config.default_suspect_threshold"
                :min="TRAP_SUSPECT_THRESHOLD_LIMITS.min"
                :max="TRAP_SUSPECT_THRESHOLD_LIMITS.max"
                :step="TRAP_SUSPECT_THRESHOLD_LIMITS.step"
              />
              <span class="form-tip">秒</span>
            </el-form-item>
            <el-form-item label="默认提示音时间">
              <el-input-number v-model="config.default_tip_time" :min="10" :max="300" :step="5" />
              <span class="form-tip">秒</span>
            </el-form-item>
            <el-form-item label="默认挡门超时">
              <el-input-number v-model="config.default_door_block_time" :min="10" :max="300" :step="5" />
              <span class="form-tip">秒</span>
            </el-form-item>
            <el-divider content-position="left">工单自动提醒</el-divider>
            <el-form-item label="启用自动催办">
              <el-switch v-model="config.work_order_auto_reminder_enabled" />
            </el-form-item>
            <el-form-item label="轮询间隔">
              <el-input-number
                v-model="config.work_order_auto_reminder_interval_seconds"
                :min="30"
                :max="3600"
                :step="30"
                :disabled="!config.work_order_auto_reminder_enabled"
              />
              <span class="form-tip">秒</span>
            </el-form-item>
            <el-form-item label="静默开始">
              <el-input
                v-model="config.work_order_auto_reminder_quiet_hours_start"
                :disabled="!config.work_order_auto_reminder_enabled"
                placeholder="例如 23:00"
              />
            </el-form-item>
            <el-form-item label="静默结束">
              <el-input
                v-model="config.work_order_auto_reminder_quiet_hours_end"
                :disabled="!config.work_order_auto_reminder_enabled"
                placeholder="例如 07:00"
              />
            </el-form-item>
          </el-form>
        </el-tab-pane>

        <el-tab-pane label="公众号推送" name="wechat">
          <el-form :model="config" label-width="160px">
            <section
              v-if="wechatStatus"
              class="wechat-notice-card"
              :class="`is-${wechatGuidance.level || 'warning'}`"
            >
              <div class="wechat-notice-card__head">
                <div class="wechat-notice-card__title">
                  <span class="wechat-notice-card__icon" aria-hidden="true">
                    <CheckCircle2 v-if="wechatGuidance.level === 'success'" :size="16" />
                    <AlertTriangle v-else :size="16" />
                  </span>
                  <strong>{{ wechatGuidance.title || (wechatStatus.configured ? '公众号配置已填写' : '公众号配置未完成') }}</strong>
                </div>
                <div class="wechat-notice-card__pills">
                  <span class="wechat-status-pill">
                    验证：{{ getWechatValidationStatusText(wechatStatus.validation_status) }}
                  </span>
                  <span class="wechat-status-pill">
                    接收人：{{ wechatStatus.openid_ready_count }}/{{ wechatStatus.assignee_count ?? assigneeStore.assignees.length }}
                  </span>
                </div>
              </div>

              <p v-if="wechatGuidance.description" class="wechat-notice-card__desc">
                {{ wechatGuidance.description }}
              </p>

              <div v-if="wechatStatus.missing_fields?.length" class="wechat-missing-chips">
                <span class="wechat-missing-chips__label">缺失配置：</span>
                <span
                  v-for="field in wechatStatus.missing_fields"
                  :key="field"
                  class="wechat-missing-chip"
                >
                  {{ getWechatFieldText(field) }}
                </span>
              </div>

              <p v-if="wechatStatus.validation_error" class="wechat-notice-card__error">
                失败：{{ getWechatErrorText(wechatStatus.validation_error) }}
              </p>

              <div
                v-if="!wechatStatus.configured || (wechatReceiverNotice && wechatReceiverNotice.type !== 'success')"
                class="wechat-notice-card__actions"
              >
                <el-button
                  v-if="!wechatStatus.configured"
                  size="small"
                  type="primary"
                  @click="activeTab = 'wechat'"
                >
                  补配置
                </el-button>
                <el-button
                  v-if="wechatReceiverNotice && wechatReceiverNotice.type !== 'success'"
                  size="small"
                  @click="goAssigneeManagement"
                >
                  管理责任人
                </el-button>
              </div>
            </section>

            <section
              v-if="wechatReceiverNotice"
              class="wechat-notice-card wechat-notice-card--compact"
              :class="`is-${wechatReceiverNotice.type || 'warning'}`"
            >
              <div class="wechat-notice-card__compact-body">
                <span class="wechat-notice-card__icon" aria-hidden="true">
                  <CheckCircle2 v-if="wechatReceiverNotice.type === 'success'" :size="16" />
                  <AlertTriangle v-else :size="16" />
                </span>
                <div class="wechat-notice-card__compact-text">
                  <strong>{{ wechatReceiverNotice.title }}</strong>
                  <p>{{ wechatReceiverNotice.message }}</p>
                  <div v-if="wechatMissingAssignees.length" class="wechat-missing-chips">
                    <span
                      v-for="item in wechatMissingAssignees"
                      :key="item.id"
                      class="wechat-missing-chip"
                    >
                      {{ item.name || '未命名责任人' }}{{ item.phone ? `（${item.phone}）` : '' }}
                    </span>
                  </div>
                </div>
              </div>
              <el-button
                v-if="wechatReceiverNotice.type !== 'success'"
                size="small"
                type="primary"
                plain
                @click="goAssigneeManagement"
              >
                补责任人接收标识
              </el-button>
            </section>
            <el-form-item label="启用公众号推送">
              <el-switch v-model="config.wechat_enabled" />
            </el-form-item>
            <el-form-item label="公众号应用编号">
              <el-input v-model="config.wechat_app_id" />
            </el-form-item>
            <el-form-item label="公众号应用密钥">
              <el-input v-model="config.wechat_app_secret" type="password" show-password />
            </el-form-item>
            <el-form-item label="困人模板编号">
              <el-input v-model="config.wechat_template_id_trap" />
            </el-form-item>
            <el-form-item label="挡门模板编号">
              <el-input v-model="config.wechat_template_id_door_block" />
            </el-form-item>
            <el-alert
              title="工单推送需公众号凭据、模板和接收标识。"
              type="info"
              :closable="false"
            />
            <el-divider content-position="left">测试消息</el-divider>
            <el-form-item label="测试接收人">
              <el-select v-model="selectedTestAssigneeId" placeholder="选择接收人" style="width: 100%">
                <el-option
                  v-for="assignee in openidReadyAssignees"
                  :key="assignee.id"
                  :label="`${assignee.name} (${assignee.phone || '无手机号'})`"
                  :value="assignee.id"
                />
              </el-select>
            </el-form-item>
            <el-form-item>
              <el-button
                type="primary"
                :loading="wechatTesting"
                :disabled="wechatTestBlocked"
                @click="sendWeChatTestMessage"
              >
                发送测试消息
              </el-button>
            </el-form-item>
          </el-form>
        </el-tab-pane>

        <!-- 语音配置 -->
        <el-tab-pane label="语音配置" name="voice">
          <el-form :model="config" label-width="120px" class="voice-config-form">
            <el-form-item label="启用TTS音色">
              <el-switch v-model="config.tts_enabled" />
              <span class="form-tip">可选：关闭后仍使用基础语音播报链路。</span>
            </el-form-item>
            <el-form-item label="语音来源">
              <el-segmented
                v-model="config.tts_provider"
                :options="[
                  { label: '本机语音', value: 'local' },
                  { label: '自定义音色', value: 'custom_http' }
                ]"
                :disabled="!config.tts_enabled"
              />
            </el-form-item>
            <el-form-item label="语音引擎">
              <el-select v-model="config.tts_engine" :disabled="!config.tts_enabled">
                <el-option label="本地语音合成" value="pyttsx3" />
                <el-option label="在线语音合成" value="gtts" />
              </el-select>
            </el-form-item>
            <template v-if="config.tts_provider === 'custom_http'">
              <el-form-item label="音色服务">
                <el-input
                  v-model="config.custom_tts_endpoint"
                  placeholder="https://example.com/tts/render"
                  :disabled="!config.tts_enabled"
                />
              </el-form-item>
              <el-form-item label="音色密钥">
                <el-input
                  v-model="config.custom_tts_api_key"
                  type="password"
                  show-password
                  :placeholder="config.custom_tts_api_key_configured ? '已保存密钥，留空保持不变' : '请输入 API Key'"
                  :disabled="!config.tts_enabled"
                />
              </el-form-item>
              <el-form-item label="音色 ID">
                <el-input
                  v-model="config.custom_tts_voice_id"
                  placeholder="voice-xxx"
                  :disabled="!config.tts_enabled"
                />
              </el-form-item>
              <el-form-item label="音频格式">
                <el-select v-model="config.custom_tts_format" :disabled="!config.tts_enabled">
                  <el-option label="WAV" value="wav" />
                </el-select>
              </el-form-item>
              <el-form-item label="语速">
                <el-slider
                  v-model="config.custom_tts_speed"
                  :min="0.5"
                  :max="2"
                  :step="0.1"
                  :disabled="!config.tts_enabled"
                />
              </el-form-item>
            </template>
            <el-form-item label="播报话术">
              <div class="voice-preset-message-list">
                <div
                  v-for="item in voicePresetMessageFields"
                  :key="item.key"
                  class="voice-preset-message-item"
                >
                  <span>{{ item.label }}</span>
                  <el-input
                    v-model="config.voice_preset_messages[item.key]"
                    type="textarea"
                    :rows="2"
                    maxlength="120"
                    show-word-limit
                    :placeholder="item.placeholder"
                    :disabled="!config.enable_voice"
                  />
                </div>
              </div>
            </el-form-item>
            <el-form-item label="音量">
              <el-slider v-model="config.voice_volume" :min="0" :max="1" :step="0.1" :disabled="!config.enable_voice" />
            </el-form-item>
            <el-form-item label="测试电梯">
              <el-select
                v-model="selectedVoiceElevatorId"
                clearable
                placeholder="选择电梯"
                style="width: 100%"
              >
                <el-option
                  v-for="elevator in elevatorStore.elevators"
                  :key="elevator.id"
                  :label="`${elevator.name}${elevator.location ? ` (${elevator.location})` : ''}`"
                  :value="elevator.id"
                />
              </el-select>
              <span class="form-tip">选择后检测摄像机外放。</span>
            </el-form-item>
            <el-alert
              v-if="voicePreflightResult"
              :title="voicePreflightResult.title"
              :type="voicePreflightResult.bannerType"
              :closable="false"
              style="margin-bottom: 16px;"
            >
              <p>{{ voicePreflightResult.message }}</p>
              <div class="voice-result-grid">
                <div class="voice-result-state is-local">
                  <span>本机扬声器</span>
                  <strong>{{ voicePreflightResult.localPlaybackLabel }}</strong>
                </div>
                <div class="voice-result-state is-camera">
                  <span>摄像机外放</span>
                  <strong>{{ voicePreflightResult.cameraPlaybackLabel }}</strong>
                </div>
                <div class="voice-result-state is-blocker">
                  <span>阻断原因</span>
                  <strong>{{ voicePreflightResult.blockReasonLabel }}</strong>
                </div>
              </div>
              <p class="voice-site-conclusion">{{ voicePreflightResult.siteConclusion }}</p>
              <p>语音来源：{{ voicePreflightResult.ttsProviderLabel }}</p>
              <p>音色生成：{{ voicePreflightResult.ttsRenderStatusLabel }}</p>
              <p v-if="voicePreflightResult.ttsVoiceId">音色 ID：{{ voicePreflightResult.ttsVoiceId }}</p>
              <p v-if="voicePreflightResult.ttsRenderMessage">音色信息：{{ voicePreflightResult.ttsRenderMessage }}</p>
              <p>输出目标：{{ voicePreflightResult.deliveryTargetLabel }}</p>
              <p v-if="selectedVoiceElevator">测试电梯：{{ selectedVoiceElevator.name }}</p>
              <p>摄像头外放状态：{{ voicePreflightResult.cameraStatusLabel }}</p>
              <p>厂商分流：{{ voicePreflightResult.cameraRouteLabel }}</p>
            </el-alert>
            <el-form-item>
              <el-button @click="testVoice" :loading="voiceTesting" :disabled="voiceCameraTestBlocked">
                测试语音播报
              </el-button>
              <span class="form-tip">{{ voiceTestButtonTip }}</span>
            </el-form-item>
            <el-alert
              v-if="voiceTestResult?.showCapabilityCard"
              :title="voiceTestResult.resultTitle || (voiceTestResult.accepted ? '语音测试已执行' : '语音链路诊断结果')"
              :type="voiceTestResult.bannerType"
              :closable="false"
              style="margin-bottom: 16px;"
            >
              <p>{{ voiceTestResult.deliverySummary || '请以本页链路结果和后台审计记录为准。' }}</p>
              <div class="voice-result-grid">
                <div class="voice-result-state is-local">
                  <span>本机扬声器</span>
                  <strong>{{ voiceTestResult.localPlaybackLabel }}</strong>
                </div>
                <div class="voice-result-state is-camera">
                  <span>摄像机外放</span>
                  <strong>{{ voiceTestResult.cameraPlaybackLabel }}</strong>
                </div>
                <div class="voice-result-state is-blocker">
                  <span>阻断原因</span>
                  <strong>{{ voiceTestResult.blockReasonLabel }}</strong>
                </div>
              </div>
              <p class="voice-site-conclusion">{{ voiceTestResult.siteConclusion }}</p>
              <p>语音来源：{{ voiceTestResult.ttsProviderLabel }}</p>
              <p>音色生成：{{ voiceTestResult.ttsRenderStatusLabel }}</p>
              <p v-if="voiceTestResult.ttsVoiceId">音色 ID：{{ voiceTestResult.ttsVoiceId }}</p>
              <p v-if="voiceTestResult.ttsRenderMessage">音色信息：{{ voiceTestResult.ttsRenderMessage }}</p>
              <p>输出目标：{{ voiceTestResult.deliveryTargetLabel }}</p>
              <p v-if="selectedVoiceElevator">测试电梯：{{ selectedVoiceElevator.name }}</p>
              <p>摄像头识别：{{ voiceTestResult.cameraVendorLabel }}</p>
              <p v-if="voiceTestResult.cameraModel">摄像头型号：{{ voiceTestResult.cameraModel }}</p>
              <p v-if="voiceTestResult.cameraIdentificationSourceLabel">
                识别依据：{{ voiceTestResult.cameraIdentificationSourceLabel }}
              </p>
              <p>摄像头外放状态：{{ voiceTestResult.cameraStatusLabel }}</p>
              <p>厂商分流：{{ voiceTestResult.cameraRouteLabel }}</p>
              <p>协议族：{{ voiceTestResult.cameraProtocolLabel }}</p>
              <p>语音链路：{{ voiceTestResult.cameraDeliveryModeLabel }}</p>
              <p v-if="voiceTestResult.cameraAdapterKey">适配器键：{{ voiceTestResult.cameraAdapterKey }}</p>
              <p v-if="voiceTestResult.cameraDeliveryBackend">执行链路：{{ voiceTestResult.cameraDeliveryBackend }}</p>
              <p v-if="voiceTestResult.cameraDeliveryMessage">设备返回：{{ voiceTestResult.cameraDeliveryMessage }}</p>
            </el-alert>
            <el-form-item v-if="voiceTestLogs.length" label="测试记录">
              <div class="voice-test-log-list">
                <div
                  v-for="item in voiceTestLogs"
                  :key="item.id"
                  class="voice-test-log-item"
                >
                  <div class="voice-test-log-main">
                    <span>{{ item.timeLabel }}</span>
                    <strong>{{ item.resultTitle }}</strong>
                    <small>{{ item.elevatorName }}</small>
                  </div>
                  <div class="voice-test-log-detail">
                    <span>目标：{{ item.deliveryTargetLabel }}</span>
                    <span>摄像机：{{ item.cameraStatusLabel }}</span>
                    <span>阻断：{{ item.blockReasonLabel }}</span>
                  </div>
                  <p>{{ item.siteConclusion }}</p>
                  <small v-if="item.testId">日志编号：{{ item.testId }}</small>
                </div>
              </div>
            </el-form-item>
            <el-form-item v-if="voiceRequiredPrerequisites.length" label="前置条件">
              <div class="voice-test-actions">
                <div
                  v-for="(item, index) in voiceRequiredPrerequisites"
                  :key="`required-${index}-${item}`"
                  class="voice-test-action"
                >
                  {{ index + 1 }}. {{ item }}
                </div>
              </div>
            </el-form-item>
            <el-form-item v-if="voiceMissingRequirements.length" label="当前缺口">
              <div class="voice-test-actions">
                <div
                  v-for="(item, index) in voiceMissingRequirements"
                  :key="`missing-${index}-${item}`"
                  class="voice-test-action"
                >
                  {{ index + 1 }}. {{ item }}
                </div>
              </div>
            </el-form-item>
            <el-form-item v-if="voiceSuggestedActions.length" label="建议动作">
              <div class="voice-test-actions">
                <div
                  v-for="(action, index) in voiceSuggestedActions"
                  :key="`${index}-${action}`"
                  class="voice-test-action"
                >
                  {{ index + 1 }}. {{ action }}
                </div>
              </div>
            </el-form-item>
          </el-form>
        </el-tab-pane>

        <!-- 默认检测阈值 -->
        <el-tab-pane label="检测阈值" name="detection">
          <el-form :model="config" label-width="140px">
            <el-form-item label="门方差阈值">
              <el-input-number v-model="config.default_door_variance" :min="100" :max="2000" :step="50" />
              <span class="form-tip">门开关判定</span>
            </el-form-item>
            <el-form-item label="光流阈值">
              <el-input-number v-model="config.default_flow_threshold" :min="0.1" :max="2" :step="0.1" :precision="1" />
              <span class="form-tip">运行判定</span>
            </el-form-item>
            <el-form-item label="关门稳定时间">
              <el-input-number v-model="config.default_door_stable_time" :min="1" :max="10" />
              <span class="form-tip">秒</span>
            </el-form-item>
          </el-form>
        </el-tab-pane>

        <el-tab-pane label="运行引擎" name="engine">
          <div class="ai-vision-console runtime-engine-console">
            <div class="ai-vision-console__head">
              <div class="ai-vision-console__headline">
                <div class="ai-vision-console__title-row">
                  <h3>高性能监控引擎</h3>
                  <el-tag size="small" :type="rustEngineReadinessType">{{ rustEngineReadinessLabel }}</el-tag>
                </div>
                <p>{{ rustEnginePreflightSummary }}</p>
              </div>
              <el-button size="small" type="primary" @click="loadRustEnginePreflight" :loading="rustEnginePreflightLoading">
                刷新自检
              </el-button>
            </div>

            <div class="ai-vision-metrics">
              <div
                v-for="tile in rustEngineMetricTiles"
                :key="tile.label"
                :class="['ai-vision-metric', `is-${tile.tone}`]"
              >
                <div class="ai-vision-metric__label">
                  <i class="ai-vision-metric__dot"></i>
                  <span>{{ tile.label }}</span>
                </div>
                <strong>{{ tile.value }}</strong>
                <small>{{ tile.hint }}</small>
              </div>
            </div>

            <div class="ai-vision-visuals runtime-engine-visuals">
              <section class="ai-vision-pipeline runtime-engine-pipeline">
                <div class="ai-vision-visual-title">
                  <span>迁移链路</span>
                  <small>自检、桥接、注册、取流</small>
                </div>
                <div class="ai-vision-pipeline__track">
                  <div
                    v-for="(step, idx) in rustEnginePipelineSteps"
                    :key="step.label"
                    :class="['ai-vision-pipeline__node', `is-${step.tone}`, { active: step.active }]"
                  >
                    <div class="ai-vision-pipeline__step-head">
                      <em>0{{ idx + 1 }}</em>
                      <i></i>
                    </div>
                    <strong>{{ step.label }}</strong>
                    <span>{{ step.status }}</span>
                  </div>
                </div>
              </section>

              <section class="runtime-engine-bridge">
                <div class="ai-vision-visual-title">
                  <span>桥接状态</span>
                  <small>{{ rustEngineReadinessLabel }}</small>
                </div>
                <div class="runtime-engine-bridge__body">
                  <div>
                    <span>主链路</span>
                    <strong>现有监控链路</strong>
                    <small>告警、工单、抓拍保持当前稳定路径</small>
                  </div>
                  <div>
                    <span>加速底座</span>
                    <strong>{{ rustEnginePreflight?.available ? '已接入' : '待接入' }}</strong>
                    <small>{{ rustEnginePathLabel }}</small>
                  </div>
                </div>
                <div v-if="rustEngineSuggestedActions.length" class="runtime-engine-actions">
                  <span
                    v-for="(action, index) in rustEngineSuggestedActions"
                    :key="`${index}-${action}`"
                  >
                    {{ action }}
                  </span>
                </div>
              </section>
            </div>

            <section class="runtime-engine-channel-panel">
              <div class="ai-vision-visual-title">
                <span>通道态势</span>
                <small>{{ rustEngineChannelRows.length ? `已读取 ${rustEngineChannelRows.length} 路` : '等待通道快照' }}</small>
              </div>
              <div v-if="rustEngineChannelRows.length" class="runtime-engine-channel-list">
                <div
                  v-for="channel in rustEngineChannelRows"
                  :key="channel.id"
                  :class="['runtime-engine-channel', `is-${channel.readinessTone}`]"
                >
                  <div class="runtime-engine-channel__main">
                    <strong>{{ channel.name }}</strong>
                    <span>{{ channel.schemeLabel }} · {{ channel.sourceLabel }}</span>
                  </div>
                  <div class="runtime-engine-channel__state">
                    <span>{{ channel.stateLabel }}</span>
                    <b>{{ channel.readinessLabel }}</b>
                  </div>
                  <div class="runtime-engine-channel__action">
                    <div class="runtime-engine-channel__hint">
                      <small>{{ getRustEngineProbeResult(channel.id)?.summary || channel.nextAction }}</small>
                      <span
                        v-if="getRustEngineProbeResult(channel.id)"
                        :class="['runtime-engine-probe-result', `is-${getRustEngineProbeResult(channel.id).tone}`]"
                      >
                        {{ getRustEngineProbeResult(channel.id).stateLabel }}
                        · {{ getRustEngineProbeResult(channel.id).elapsedLabel }}
                        · {{ getRustEngineProbeResult(channel.id).frameLabel }}
                      </span>
                    </div>
                    <el-button
                      size="small"
                      type="primary"
                      plain
                      :loading="isRustEngineProbeLoading(channel.id)"
                      @click="runRustEngineChannelProbe(channel)"
                    >
                      取流试跑
                    </el-button>
                  </div>
                </div>
              </div>
              <div v-else class="runtime-engine-channel-empty">
                暂无可登记通道，请先在设备管理中补充视频流地址。
              </div>
            </section>
          </div>
        </el-tab-pane>

        <el-tab-pane label="视频人员识别" name="ai">
          <div class="ai-vision-console">
            <div class="ai-vision-console__head">
              <div class="ai-vision-console__headline">
                <div class="ai-vision-console__title-row">
                  <h3>视频人员识别</h3>
                  <el-tag
                    size="small"
                    :type="config.ai_vision_enabled ? (aiVisionPreflight?.ready ? 'success' : 'warning') : 'info'"
                  >
                    {{ aiVisionPreflight?.ready ? '已就绪' : config.ai_vision_enabled ? '未就绪' : '未启用' }}
                  </el-tag>
                  <el-tag
                    v-if="aiVisionPreflight?.accelerators"
                    size="small"
                    :type="aiVisionPreflight.accelerators.hardware_accelerated ? 'success' : 'info'"
                  >
                    {{ aiVisionAcceleratorSummary }}
                  </el-tag>
                </div>
                <p>{{ aiVisionPreflightSummary }}</p>
              </div>
              <el-button size="small" type="primary" @click="loadAIVisionPreflight" :loading="aiVisionPreflightLoading">
                刷新自检
              </el-button>
            </div>

            <div class="ai-vision-metrics">
              <div
                v-for="tile in aiVisionMetricTiles"
                :key="tile.label"
                :class="['ai-vision-metric', `is-${tile.tone}`]"
              >
                <div class="ai-vision-metric__label">
                  <i class="ai-vision-metric__dot"></i>
                  <span>{{ tile.label }}</span>
                </div>
                <strong>{{ tile.value }}</strong>
                <small>{{ tile.hint }}</small>
              </div>
            </div>

            <div class="ai-vision-visuals">
              <section class="ai-vision-load">
                <div class="ai-vision-visual-title">
                  <span>资源压力预估</span>
                  <small>按当前复核策略估算</small>
                </div>
                <div
                  v-for="bar in aiVisionLoadBars"
                  :key="bar.label"
                  class="ai-vision-load__item"
                >
                  <div class="ai-vision-load__row">
                    <span>{{ bar.label }}</span>
                    <strong>{{ bar.value }}</strong>
                  </div>
                  <div class="ai-vision-load__rail">
                    <i :class="`is-${bar.tone}`" :style="{ width: `${bar.percent}%` }"></i>
                  </div>
                  <small>{{ bar.hint }}</small>
                </div>
              </section>

              <section class="ai-vision-pipeline">
                <div class="ai-vision-visual-title">
                  <span>复核流程</span>
                  <small>模型识人，多帧确认，持续异常预警</small>
                </div>
                <div class="ai-vision-pipeline__track">
                  <div
                    v-for="(step, idx) in aiVisionPipelineSteps"
                    :key="step.label"
                    :class="['ai-vision-pipeline__node', `is-${step.tone}`, { active: step.active }]"
                  >
                    <div class="ai-vision-pipeline__step-head">
                      <em>0{{ idx + 1 }}</em>
                      <i></i>
                    </div>
                    <strong>{{ step.label }}</strong>
                    <span>{{ step.status }}</span>
                  </div>
                </div>
              </section>
            </div>
          </div>

          <el-form :model="config" label-position="top" class="ai-vision-form">
            <section class="ai-vision-section">
              <div class="ai-vision-section__head">
                <h4>引擎与模型参数</h4>
                <div class="ai-vision-master-toggle">
                  <span>启用人员识别</span>
                  <el-switch v-model="config.ai_vision_enabled" />
                </div>
              </div>
              <div :class="['ai-vision-section__grid', { 'is-muted': !config.ai_vision_enabled }]">
                <el-form-item label="推理后端">
                  <el-select v-model="config.ai_vision_backend" :disabled="!config.ai_vision_enabled">
                    <el-option label="本地模型推理" value="opencv_dnn_onnx" />
                  </el-select>
                </el-form-item>
                <el-form-item label="DNN 引擎">
                  <el-select
                    v-model="config.ai_vision_dnn_engine"
                    :disabled="!config.ai_vision_enabled || config.ai_vision_backend !== 'opencv_dnn_onnx'"
                  >
                    <el-option label="自动" value="auto" />
                    <el-option label="经典引擎" value="classic" />
                    <el-option label="OpenCV 5 引擎" value="new" />
                    <el-option label="ONNX Runtime" value="ort" />
                  </el-select>
                </el-form-item>
                <el-form-item label="推理加速">
                  <el-select
                    v-model="config.ai_vision_runtime"
                    :disabled="!config.ai_vision_enabled || config.ai_vision_backend !== 'opencv_dnn_onnx'"
                  >
                    <el-option label="自动优先 GPU（推荐）" value="auto" />
                    <el-option label="OpenCV CPU" value="opencv" />
                    <el-option label="DirectML GPU (Windows)" value="directml" />
                    <el-option label="CUDA GPU (NVIDIA)" value="cuda" />
                    <el-option label="OpenVINO (Intel)" value="openvino" />
                    <el-option label="ONNX Runtime CPU" value="cpu" />
                  </el-select>
                </el-form-item>
                <el-form-item label="模型共享池">
                  <div class="ai-vision-input-unit">
                    <el-input-number
                      v-model="config.ai_vision_pool_size"
                      :min="0"
                      :max="16"
                      :step="1"
                      :disabled="!config.ai_vision_enabled"
                    />
                    <span class="ai-vision-unit">槽（0=自动）</span>
                  </div>
                </el-form-item>
                <el-form-item label="模型路径" class="is-wide">
                  <el-input
                    v-model="config.ai_vision_model_path"
                    :disabled="!config.ai_vision_enabled"
                    placeholder="模型文件路径"
                  />
                </el-form-item>
                <el-form-item label="输入尺寸">
                  <div class="ai-vision-input-unit">
                    <el-input-number
                      v-model="config.ai_vision_input_size"
                      :min="160"
                      :max="960"
                      :step="32"
                      :disabled="!config.ai_vision_enabled"
                    />
                    <span class="ai-vision-unit">px</span>
                  </div>
                </el-form-item>
                <el-form-item label="触发方式">
                  <el-select v-model="config.ai_vision_trigger_mode" :disabled="!config.ai_vision_enabled">
                    <el-option label="固定间隔人员检测" value="always" />
                  </el-select>
                </el-form-item>
                <el-form-item label="复核间隔">
                  <div class="ai-vision-input-unit">
                    <el-input-number
                      v-model="config.ai_vision_min_interval_seconds"
                      :min="0.5"
                      :max="10"
                      :step="0.5"
                      :precision="1"
                      :disabled="!config.ai_vision_enabled"
                    />
                    <span class="ai-vision-unit">秒</span>
                  </div>
                </el-form-item>
              </div>
            </section>

            <section class="ai-vision-section">
              <div class="ai-vision-section__head">
                <h4>识别灵敏度阈值</h4>
                <span v-if="!config.ai_vision_enabled" class="ai-vision-section__meta">仅在启用人员识别后生效</span>
              </div>
              <div :class="['ai-vision-thresholds', { 'is-muted': !config.ai_vision_enabled }]">
                <el-form-item label="检测置信度">
                  <el-slider
                    v-model="config.ai_vision_confidence_threshold"
                    :min="0.1"
                    :max="0.9"
                    :step="0.05"
                    :disabled="!config.ai_vision_enabled"
                    show-input
                  />
                </el-form-item>
                <el-form-item label="重叠抑制阈值">
                  <el-slider
                    v-model="config.ai_vision_nms_threshold"
                    :min="0.1"
                    :max="0.9"
                    :step="0.05"
                    :disabled="!config.ai_vision_enabled"
                    show-input
                  />
                </el-form-item>
                <el-form-item label="人员确认阈值">
                  <el-slider
                    v-model="config.ai_vision_person_confirm_threshold"
                    :min="0.1"
                    :max="0.95"
                    :step="0.05"
                    :disabled="!config.ai_vision_enabled"
                    show-input
                  />
                </el-form-item>
              </div>
            </section>
          </el-form>
        </el-tab-pane>

        <el-tab-pane label="备份与热更新" name="hotUpdate">
          <HotUpdatePanel />
        </el-tab-pane>

        <el-tab-pane label="商用运维与授权" name="commercialOps">
          <CommercialOpsPanel />
        </el-tab-pane>

        <el-tab-pane label="AI 大模型与 MCP" name="aiMcp">
          <AiMcpPanel />
        </el-tab-pane>

        <!-- 关于 -->
        <el-tab-pane label="关于" name="about">
          <div class="about-info">
            <h3>电梯安全监测系统</h3>
            <p>版本: 1.0.0</p>
            <p>基于视频分析的电梯困人检测与语音交互系统</p>
            <el-divider />
            <h4>核心功能</h4>
            <ul>
              <li>电梯困人自动检测与报警</li>
              <li>挡门语音警示</li>
              <li>实时视频监控</li>
              <li>网页可视化配置</li>
              <li>多电梯统一管理</li>
            </ul>
          </div>
        </el-tab-pane>
      </el-tabs>

      <div v-if="activeTab !== 'hotUpdate' && activeTab !== 'commercialOps' && activeTab !== 'aiMcp' && activeTab !== 'about'" class="form-actions">
        <el-button type="primary" @click="saveConfig" :loading="saving">
          保存配置
        </el-button>
        <el-button @click="resetConfig">
          重置
        </el-button>
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { computed, ref, reactive, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ElInputNumber,
  ElMessage,
  ElSegmented,
  ElSlider,
  ElTabPane,
  ElTabs,
} from 'element-plus'
import { CopyDocument, Download } from '@element-plus/icons-vue'
import { AlertTriangle, CheckCircle2 } from '@lucide/vue'

import AdminPageHeader from '../components/AdminPageHeader.vue'
import AiMcpPanel from '../components/AiMcpPanel.vue'
import HotUpdatePanel from '../components/HotUpdatePanel.vue'
import CommercialOpsPanel from '../components/CommercialOpsPanel.vue'
import { apiClient as api, getOperatorToken, setOperatorToken } from '../utils/api'
import {
  buildDeploymentBlockerFilename,
  buildDeploymentBlockerSummary,
} from '../utils/deploymentBlockerSummary'
import {
  buildDeploymentGate,
  getDeploymentGatePrimaryRoute,
  getDeploymentIssueRoute,
} from '../utils/deploymentGate'
import { triggerBlobDownload } from '../utils/fileDownload'
import { useAssigneeStore } from '../stores/assignee'
import { useAuthStore } from '../stores/auth'
import { useElevatorStore } from '../stores/elevator'
import {
  buildAIVisionLoadBars,
  buildAIVisionMetricTiles,
  buildAIVisionPipelineSteps,
  buildAIVisionSettingsMetricTiles,
  formatAIVisionPreflightSummary,
} from '../utils/aiVisionPreflight'
import {
  buildRustEngineChannelRows,
  buildRustEngineMetricTiles,
  buildRustEnginePipelineSteps,
  formatRustEnginePreflightSummary,
  getRustEngineReadinessType,
  normalizeRustEnginePreflight,
  normalizeRustEngineProbeResult,
} from '../utils/rustEnginePreflight'
import { getCurrentOperatorName, setCurrentOperatorName } from '../utils/operatorSession'
import {
  buildVoiceTestFeedback,
  buildVoiceTestPreflight,
  shouldBlockVoiceCameraTest,
} from '../utils/voiceTestFeedback'
import { validateWorkOrderReminderConfig } from '../utils/workOrderReminderConfig'
import {
  deriveWeChatGuidance,
  getWeChatErrorText as resolveWeChatErrorText,
  getWeChatFieldText as resolveWeChatFieldText,
} from '../utils/wechatStatus'
import {
  DEFAULT_TRAP_SUSPECT_THRESHOLD,
  TRAP_SUSPECT_THRESHOLD_LIMITS,
} from '../utils/detectionConfigLimits'

const route = useRoute()
const router = useRouter()
const assigneeStore = useAssigneeStore()
const authStore = useAuthStore()
const elevatorStore = useElevatorStore()
const VOICE_TEST_REQUEST_TIMEOUT_MS = 35000
const VOICE_PRESET_MESSAGE_DEFAULTS = {
  trap_warning: '检测到电梯异常停止，救援流程已启动，请保持冷静，不要强行扒门。',
  trap_reminder: '系统检测到您可能被困在电梯内，请保持冷静，救援人员正在赶来。',
  trap_tip: '请保持冷静，救援人员正在路上。',
  door_block: '请勿长时间阻挡电梯门，以免影响其他人使用。',
  test: '这是一次摄像机或本机语音播报测试。',
}
const voicePresetMessageFields = [
  { key: 'trap_warning', label: '困人告警', placeholder: VOICE_PRESET_MESSAGE_DEFAULTS.trap_warning },
  { key: 'trap_reminder', label: '困人提醒', placeholder: VOICE_PRESET_MESSAGE_DEFAULTS.trap_reminder },
  { key: 'trap_tip', label: '安抚提示', placeholder: VOICE_PRESET_MESSAGE_DEFAULTS.trap_tip },
  { key: 'door_block', label: '挡门提醒', placeholder: VOICE_PRESET_MESSAGE_DEFAULTS.door_block },
  { key: 'test', label: '测试播报', placeholder: VOICE_PRESET_MESSAGE_DEFAULTS.test },
]
const activeTab = ref('basic')
const saving = ref(false)
const operatorTokenInput = ref('')
const currentOperatorName = ref('')
const wechatStatus = ref(null)
const wechatTesting = ref(false)
const voiceTesting = ref(false)
const selectedTestAssigneeId = ref('')
const selectedVoiceElevatorId = ref('')
const voicePreflightResult = ref(null)
const voiceTestResult = ref(null)
const voiceTestLogs = ref([])
const aiVisionPreflight = ref(null)
const aiVisionPreflightLoading = ref(false)
const rustEnginePreflight = ref(null)
const rustEnginePreflightLoading = ref(false)
const deploymentReadiness = ref(null)
const deploymentReadinessLoading = ref(false)
const rustEngineProbeResults = reactive({})
const rustEngineProbeLoading = reactive({})

const config = reactive({
  host: '0.0.0.0',
  port: 8000,
  debug: false,
  auth_enabled: false,
  log_level: 'INFO',
  enable_voice: true,
  enable_push: false,
  wechat_enabled: false,
  wechat_app_id: '',
  wechat_app_secret: '',
  wechat_template_id_trap: '',
  wechat_template_id_door_block: '',
  alarm_cooldown: 120,
  work_order_auto_reminder_enabled: true,
  work_order_auto_reminder_interval_seconds: 60,
  work_order_auto_reminder_quiet_hours_start: '',
  work_order_auto_reminder_quiet_hours_end: '',
  tts_enabled: false,
  tts_engine: 'pyttsx3',
  voice_volume: 0.8,
  tts_provider: 'local',
  custom_tts_provider: 'custom_http',
  custom_tts_endpoint: '',
  custom_tts_api_key: '',
  custom_tts_api_key_configured: false,
  custom_tts_voice_id: '',
  custom_tts_format: 'wav',
  custom_tts_speed: 1.0,
  voice_preset_messages: { ...VOICE_PRESET_MESSAGE_DEFAULTS },
  default_suspect_threshold: DEFAULT_TRAP_SUSPECT_THRESHOLD,
  default_tip_time: 20,
  default_door_block_time: 15,
  default_door_stable_time: 3,
  default_door_variance: 500,
  default_flow_threshold: 0.3,
  live_preview_enabled: true,
  live_preview_target_fps: 45,
  live_preview_max_width: 1280,
  live_preview_quality: 70,
  live_preview_idle_timeout_seconds: 15,
  ai_vision_enabled: false,
  ai_vision_backend: 'opencv_dnn_onnx',
  ai_vision_model_path: '',
  ai_vision_input_size: 640,
  ai_vision_confidence_threshold: 0.35,
  ai_vision_nms_threshold: 0.45,
  ai_vision_min_interval_seconds: 1.0,
  ai_vision_trigger_mode: 'always',
  ai_vision_person_confirm_threshold: 0.55,
  ai_vision_dnn_engine: 'auto',
  ai_vision_runtime: 'auto',
  ai_vision_pool_size: 0
})

const settingsTabLabels = {
  basic: '基础配置',
  security: '安全配置',
  alarm: '报警配置',
  wechat: '公众号推送',
  voice: '语音配置',
  detection: '检测阈值',
  engine: '运行引擎',
  ai: '智能视觉复核',
  hotUpdate: '备份与热更新',
  commercialOps: '商用运维与授权',
  aiMcp: 'AI 大模型与 MCP',
  about: '关于',
}
const activeTabLabel = computed(() => settingsTabLabels[activeTab.value] || '系统配置')
const openidReadyAssignees = computed(() => assigneeStore.assignees.filter((item) => item.wechat_openid))
const wechatGuidance = computed(() => deriveWeChatGuidance(wechatStatus.value))
const wechatMissingAssignees = computed(() => (
  Array.isArray(wechatStatus.value?.openid_missing_assignees)
    ? wechatStatus.value.openid_missing_assignees
    : assigneeStore.assignees.filter((item) => item.is_active !== false && !item.wechat_openid)
))
const wechatReceiverNotice = computed(() => {
  if (!wechatStatus.value) {
    return null
  }
  const missingCount = Number(wechatStatus.value.openid_missing_count || wechatMissingAssignees.value.length || 0)
  const readyCount = Number(wechatStatus.value.openid_ready_count || 0)
  const assigneeCount = Number(wechatStatus.value.assignee_count || assigneeStore.assignees.length || 0)
  if (assigneeCount === 0) {
    return {
      title: '尚未配置责任人',
      message: '请先新增可通知责任人。',
      type: 'warning',
    }
  }
  if (readyCount === 0) {
    return {
      title: '没有可接收责任人',
      message: '启用责任人缺少接收标识。',
      type: 'error',
    }
  }
  if (missingCount > 0) {
    return {
      title: `${missingCount} 名责任人缺少接收标识`,
      message: '补齐后再派单。',
      type: 'warning',
    }
  }
  return {
    title: '责任人接收标识已就绪',
    message: '启用责任人均可作为公众号通知接收对象。',
    type: 'success',
  }
})
const wechatTestBlocked = computed(() => !wechatStatus.value?.configured || openidReadyAssignees.value.length === 0)
const selectedVoiceElevator = computed(() => (
  elevatorStore.elevators.find((item) => item.id === selectedVoiceElevatorId.value) || null
))
const releaseBlockerCard = computed(() => deploymentReadiness.value?.release_blocker_card || null)
const deploymentGate = computed(() => buildDeploymentGate(deploymentReadiness.value))
const showReleaseBlockerCard = computed(() => Boolean(deploymentGate.value.blocked))
const releaseBlockerItems = computed(() => (
  deploymentGate.value.items
))
const releaseBlockerSummaryText = computed(() => buildDeploymentBlockerSummary(deploymentReadiness.value))
const settingsSwitchItems = computed(() => [
  {
    label: '写操作保护',
    configKey: 'auth_enabled',
    value: config.auth_enabled ? '已启用' : '未启用',
    hint: config.auth_enabled ? '提交修改需要令牌' : '写入保护未开启',
    tone: config.auth_enabled ? 'green' : 'amber',
    enabled: config.auth_enabled,
  },
  {
    label: '消息推送',
    configKey: 'enable_push',
    value: config.enable_push ? '已启用' : '未启用',
    hint: config.enable_push ? '工单可触发推送' : '仅记录工单状态',
    tone: config.enable_push ? 'green' : 'blue',
    enabled: config.enable_push,
  },
  {
    label: '语音联动',
    configKey: 'enable_voice',
    value: config.enable_voice ? '已启用' : '未启用',
    hint: config.tts_enabled ? 'TTS音色已开启' : 'TTS可选，使用基础语音',
    tone: config.enable_voice ? 'green' : 'amber',
    enabled: config.enable_voice,
  },
  {
    label: '智能复核',
    configKey: 'ai_vision_enabled',
    value: config.ai_vision_enabled ? '已启用' : '未启用',
    hint: config.ai_vision_enabled ? '需在监控诊断中确认推理正常' : '疑似困人预警不可用',
    tone: config.ai_vision_enabled ? 'green' : 'amber',
    enabled: config.ai_vision_enabled,
  },
])
const setSettingsSwitch = (key, value) => {
  if (Object.prototype.hasOwnProperty.call(config, key)) {
    config[key] = Boolean(value)
  }
}
const enabledSwitchCount = computed(() => settingsSwitchItems.value.filter((item) => item.enabled).length)
const settingsCheckItems = computed(() => {
  const tokenReady = (
    !config.auth_enabled
    || Boolean(operatorTokenInput.value)
    || Boolean(authStore.mode?.startsWith('rbac:') && authStore.writeAccess)
  )
  const wechatReady = Boolean(wechatStatus.value?.configured)
  const voiceReady = Boolean(config.enable_voice)
  const reminderReady = config.work_order_auto_reminder_enabled
  const rustReady = Boolean(rustEnginePreflight.value?.available)

  return [
    {
      label: '操作令牌',
      value: tokenReady ? '就绪' : '待填写',
      hint: config.auth_enabled ? '本地令牌校验' : '写保护未启用',
      tone: tokenReady ? 'green' : 'amber',
    },
    {
      label: '公众号凭据',
      value: wechatReady ? '完整' : '待补',
      hint: wechatStatus.value ? '已读取配置状态' : '等待状态回读',
      tone: wechatReady ? 'green' : 'amber',
    },
    {
      label: '语音输出',
      value: voiceReady ? '可用' : '待启用',
      hint: config.enable_voice
        ? (config.tts_enabled ? 'TTS音色可用' : '基础语音可用')
        : '语音播报关闭',
      tone: voiceReady ? 'green' : 'amber',
    },
    {
      label: '工单催办',
      value: reminderReady ? '启用' : '关闭',
      hint: reminderReady ? '后台定时扫描' : '需人工催办',
      tone: reminderReady ? 'green' : 'blue',
    },
    {
      label: '加速引擎',
      value: rustReady ? '已接入' : '待接入',
      hint: rustEnginePreflight.value ? rustEngineReadinessLabel.value : '等待自检结果',
      tone: rustReady ? 'green' : 'blue',
    },
  ]
})
const settingsCheckIssueCount = computed(() => (
  settingsCheckItems.value.filter((item) => ['amber', 'red'].includes(item.tone)).length
))
const settingsCheckSummaryLabel = computed(() => (
  settingsCheckIssueCount.value > 0
    ? `${settingsCheckIssueCount.value} 项待处理`
    : '全部就绪'
))
const settingsCommandSummary = computed(() => {
  const enabled = enabledSwitchCount.value
  const blocked = settingsCheckItems.value.filter((item) => item.tone === 'amber').length

  if (blocked > 0) {
    return {
      title: `${blocked} 项配置待确认`,
      description: '优先检查令牌、公众号、语音和引擎自检状态，避免告警闭环链路出现断点。',
    }
  }

  return {
    title: '平台参数运行稳定',
    description: `${enabled} 个核心联动开关已启用，当前配置可支撑监控、告警、工单和复核流程。`,
  }
})
const settingsCommandMetrics = computed(() => [
  {
    label: '服务端口',
    value: config.port,
    hint: `监听地址 ${config.host || '待填写'}`,
    tone: config.port ? 'green' : 'amber',
  },
  {
    label: '日志级别',
    value: getLogLevelText(config.log_level),
    hint: config.debug ? '调试模式已开启' : '调试模式关闭',
    tone: config.debug ? 'amber' : 'green',
  },
  {
    label: '告警冷却',
    value: `${config.alarm_cooldown}秒`,
    hint: '重复报警间隔',
    tone: config.alarm_cooldown >= 60 ? 'green' : 'amber',
  },
])
const voiceCapabilityDetails = computed(() => voiceTestResult.value || voicePreflightResult.value)
const voiceRequiredPrerequisites = computed(() => (
  Array.isArray(voiceCapabilityDetails.value?.cameraRequiredPrerequisites)
    ? voiceCapabilityDetails.value.cameraRequiredPrerequisites
    : []
))
const voiceMissingRequirements = computed(() => (
  Array.isArray(voiceCapabilityDetails.value?.cameraMissingRequirements)
    ? voiceCapabilityDetails.value.cameraMissingRequirements
    : []
))
const voiceSuggestedActions = computed(() => (
  Array.isArray(voiceCapabilityDetails.value?.suggestedActions) ? voiceCapabilityDetails.value.suggestedActions : []
))
const voiceCameraTestBlocked = computed(() => shouldBlockVoiceCameraTest(voicePreflightResult.value))
const voiceTestButtonTip = computed(() => (
  voiceCameraTestBlocked.value
    ? (selectedVoiceElevatorId.value
        ? '摄像机厂商或协议未识别时不会执行外放验证，请先补齐厂商信息或链路条件。'
        : '请先选择具体电梯；未选择电梯时不会执行语音测试。')
    : '选择电梯后会优先尝试摄像机外放，并显示真实链路结果。'
))

const formatVoiceLogTime = (value) => {
  const date = value ? new Date(value) : new Date()
  if (Number.isNaN(date.getTime())) {
    return value || '-'
  }
  return date.toLocaleString('zh-CN', { hour12: false })
}

const appendVoiceTestLog = (feedback) => {
  if (!feedback) {
    return
  }
  const testedAt = feedback.testedAt || new Date().toISOString()
  voiceTestLogs.value = [
    {
      id: feedback.testId || `${Date.now()}-${voiceTestLogs.value.length}`,
      testId: feedback.testId || '',
      testedAt,
      timeLabel: formatVoiceLogTime(testedAt),
      resultTitle: feedback.resultTitle || '语音测试结果',
      elevatorName: selectedVoiceElevator.value?.name || '未选择电梯',
      deliveryTargetLabel: feedback.deliveryTargetLabel || '-',
      cameraStatusLabel: feedback.cameraStatusLabel || '-',
      blockReasonLabel: feedback.blockReasonLabel || '-',
      siteConclusion: feedback.siteConclusion || feedback.toastMessage || '语音测试已记录。',
    },
    ...voiceTestLogs.value,
  ].slice(0, 5)
}

const appendVoiceTestErrorLog = (message) => {
  const testedAt = new Date().toISOString()
  voiceTestLogs.value = [
    {
      id: `error-${Date.now()}`,
      testId: '',
      testedAt,
      timeLabel: formatVoiceLogTime(testedAt),
      resultTitle: '语音测试请求失败',
      elevatorName: selectedVoiceElevator.value?.name || '未选择电梯',
      deliveryTargetLabel: '-',
      cameraStatusLabel: '-',
      blockReasonLabel: message || '请求失败',
      siteConclusion: '本次没有形成有效语音投递结果，请不要作为现场播报成功依据。',
    },
    ...voiceTestLogs.value,
  ].slice(0, 5)
}

const aiVisionPreflightSummary = computed(() => formatAIVisionPreflightSummary(aiVisionPreflight.value))
const aiVisionAcceleratorSummary = computed(() => {
  const acc = aiVisionPreflight.value?.accelerators
  if (!acc) return '推理后端待检测'
  if (acc.hardware_accelerated) {
    return `硬件加速就绪: ${acc.recommended_provider}`
  }
  return acc.onnxruntime_installed
    ? `仅 CPU (${acc.recommended_provider})`
    : '仅 OpenCV CPU（安装 onnxruntime-directml 可用 GPU）'
})
const aiVisionMetricTiles = computed(() => buildAIVisionSettingsMetricTiles(aiVisionPreflight.value))
const aiVisionLoadBars = computed(() => buildAIVisionLoadBars(aiVisionPreflight.value))
const aiVisionPipelineSteps = computed(() => buildAIVisionPipelineSteps(aiVisionPreflight.value))
const rustEnginePreflightSummary = computed(() => formatRustEnginePreflightSummary(rustEnginePreflight.value))
const rustEngineMetricTiles = computed(() => buildRustEngineMetricTiles(rustEnginePreflight.value))
const rustEnginePipelineSteps = computed(() => buildRustEnginePipelineSteps(rustEnginePreflight.value))
const rustEngineChannelRows = computed(() => buildRustEngineChannelRows(rustEnginePreflight.value))
const rustEngineSuggestedActions = computed(() => (
  Array.isArray(rustEnginePreflight.value?.suggestedActions) ? rustEnginePreflight.value.suggestedActions : []
))
const rustEngineReadinessLabel = computed(() => {
  const type = getRustEngineReadinessType(rustEnginePreflight.value)
  const map = {
    success: '自检通过',
    warning: '需要配置',
    info: '状态待确认',
  }
  return map[type] || '状态待确认'
})
const rustEnginePathLabel = computed(() => {
  if (!rustEnginePreflight.value) {
    return '等待读取自检结果'
  }
  return rustEnginePreflight.value.available ? '程序路径已验证' : '程序路径待设置'
})

function getRustEngineProbeResult(channelId) {
  return rustEngineProbeResults[channelId] || null
}

function isRustEngineProbeLoading(channelId) {
  return Boolean(rustEngineProbeLoading[channelId])
}

function getWechatValidationStatusText(status) {
  const map = {
    never: '未验证',
    success: '已通过',
    failed: '验证失败',
    missing_openid: '缺少接收标识',
    openid_not_ready: '接收人未就绪',
  }
  return map[status] || (status ? '待确认' : '未验证')
}

function getLogLevelText(level = '') {
  const map = {
    DEBUG: '调试',
    INFO: '信息',
    WARNING: '警告',
    ERROR: '错误',
  }
  return map[level] || '未设置'
}

function getWechatFieldText(field) {
  return resolveWeChatFieldText(field)
}

function getWechatErrorText(error) {
  return resolveWeChatErrorText(error)
}

const initialAuthEnabled = ref(false)

const loadConfig = async () => {
  try {
    const { data } = await api.get('/config')
    Object.assign(config, data)
    initialAuthEnabled.value = Boolean(data?.auth_enabled)
    operatorTokenInput.value = getOperatorToken()
    currentOperatorName.value = getCurrentOperatorName()
  } catch (e) {
    console.error('加载配置失败', e)
  }
}

const loadWeChatStatus = async () => {
  try {
    const { data } = await api.get('/wechat/status')
    wechatStatus.value = data
  } catch (e) {
    wechatStatus.value = null
  }
}

const loadVoicePreflight = async () => {
  try {
    const params = selectedVoiceElevatorId.value
      ? { elevator_id: selectedVoiceElevatorId.value }
      : {}
    const { data } = await api.get('/config/voice/preflight', { params })
    voicePreflightResult.value = buildVoiceTestPreflight(data)
  } catch (e) {
    voicePreflightResult.value = null
  }
}

const loadAIVisionPreflight = async () => {
  aiVisionPreflightLoading.value = true
  try {
    const { data } = await api.get('/config/ai-vision/preflight')
    aiVisionPreflight.value = data
  } catch (e) {
    aiVisionPreflight.value = null
  } finally {
    aiVisionPreflightLoading.value = false
  }
}

const loadRustEnginePreflight = async () => {
  rustEnginePreflightLoading.value = true
  try {
    const { data } = await api.get('/config/rust-engine/preflight')
    rustEnginePreflight.value = normalizeRustEnginePreflight(data)
  } catch (e) {
    rustEnginePreflight.value = normalizeRustEnginePreflight({
      available: false,
      health_label: '异常',
      summary: '高性能监控引擎自检失败',
      suggested_actions: ['确认后端服务是否可用后重新自检'],
    })
  } finally {
    rustEnginePreflightLoading.value = false
  }
}

const loadDeploymentReadiness = async () => {
  deploymentReadinessLoading.value = true
  try {
    const { data } = await api.get('/system/deployment-readiness')
    deploymentReadiness.value = data
  } catch (e) {
    deploymentReadiness.value = null
  } finally {
    deploymentReadinessLoading.value = false
  }
}

const runRustEngineChannelProbe = async (channel) => {
  if (!channel?.id || rustEngineProbeLoading[channel.id]) {
    return
  }

  rustEngineProbeLoading[channel.id] = true
  try {
    const { data } = await api.post(`/config/rust-engine/channels/${encodeURIComponent(channel.id)}/probe`)
    const result = normalizeRustEngineProbeResult(data)
    if (result) {
      rustEngineProbeResults[channel.id] = result
      if (result.tone === 'green') {
        ElMessage.success(result.summary)
      } else {
        ElMessage.warning(result.summary)
      }
    }
  } catch (e) {
    const detail = e?.response?.data?.detail
    const result = normalizeRustEngineProbeResult({
      elevator_id: channel.id,
      elevator_name: channel.name,
      status: 'probe_exception',
      supported: true,
      connected: false,
      first_frame_available: false,
      elapsed_ms: 0,
      frame_width: 0,
      frame_height: 0,
      summary: typeof detail === 'string' ? detail : '取流试跑失败',
      next_action: '确认后端服务和视频流配置后重试',
    })
    rustEngineProbeResults[channel.id] = result
    ElMessage.error(result.summary)
  } finally {
    rustEngineProbeLoading[channel.id] = false
  }
}

const saveConfig = async () => {
  const rbacWritable = Boolean(authStore.mode?.startsWith('rbac:') && authStore.writeAccess)
  if (config.auth_enabled && !operatorTokenInput.value && !(rbacWritable && initialAuthEnabled.value)) {
    ElMessage.error('启用写操作保护前，请先输入本地操作令牌')
    return
  }

  const reminderValidation = validateWorkOrderReminderConfig(config)
  if (!reminderValidation.valid) {
    ElMessage.error(reminderValidation.message)
    return
  }

  saving.value = true
  try {
    const payload = { ...config }
    if (!payload.custom_tts_api_key) {
      delete payload.custom_tts_api_key
    }
    if (operatorTokenInput.value) {
      payload.operator_token = operatorTokenInput.value
    }
    const { data } = await api.put('/config', payload)
    Object.assign(config, data)
    initialAuthEnabled.value = Boolean(data?.auth_enabled)
    if (operatorTokenInput.value || !rbacWritable) {
      setOperatorToken(operatorTokenInput.value)
    }
    setCurrentOperatorName(currentOperatorName.value)
    await authStore.refreshStatus({ force: true })
    ElMessage.success('配置已保存')
    await loadWeChatStatus()
    await loadVoicePreflight()
    await loadAIVisionPreflight()
    await loadRustEnginePreflight()
    await loadDeploymentReadiness()
    window.dispatchEvent(new Event('wechat-status-updated'))
  } catch (e) {
    ElMessage.error('保存失败')
  }
  saving.value = false
}

const resetConfig = () => {
  Object.assign(config, {
    host: '0.0.0.0',
    port: 8000,
    debug: false,
    auth_enabled: false,
    log_level: 'INFO',
    enable_voice: true,
    enable_push: false,
    wechat_enabled: false,
    wechat_app_id: '',
    wechat_app_secret: '',
    wechat_template_id_trap: '',
    wechat_template_id_door_block: '',
    alarm_cooldown: 120,
    work_order_auto_reminder_enabled: true,
    work_order_auto_reminder_interval_seconds: 60,
    work_order_auto_reminder_quiet_hours_start: '',
    work_order_auto_reminder_quiet_hours_end: '',
    tts_enabled: false,
    tts_engine: 'pyttsx3',
    voice_volume: 0.8,
    tts_provider: 'local',
    custom_tts_provider: 'custom_http',
    custom_tts_endpoint: '',
    custom_tts_api_key: '',
    custom_tts_api_key_configured: false,
    custom_tts_voice_id: '',
    custom_tts_format: 'wav',
    custom_tts_speed: 1.0,
    voice_preset_messages: { ...VOICE_PRESET_MESSAGE_DEFAULTS },
    default_suspect_threshold: DEFAULT_TRAP_SUSPECT_THRESHOLD,
    default_tip_time: 20,
    default_door_block_time: 15,
    default_door_stable_time: 3,
    default_door_variance: 500,
    default_flow_threshold: 0.3,
    live_preview_enabled: true,
    live_preview_target_fps: 45,
    live_preview_max_width: 1280,
    live_preview_quality: 70,
    live_preview_idle_timeout_seconds: 15,
    ai_vision_enabled: false,
    ai_vision_backend: 'opencv_dnn_onnx',
    ai_vision_model_path: '',
    ai_vision_input_size: 640,
    ai_vision_confidence_threshold: 0.35,
    ai_vision_nms_threshold: 0.45,
    ai_vision_min_interval_seconds: 1.0,
    ai_vision_trigger_mode: 'always',
    ai_vision_person_confirm_threshold: 0.55,
    ai_vision_dnn_engine: 'auto',
    ai_vision_runtime: 'auto',
    ai_vision_pool_size: 0
  })
  operatorTokenInput.value = getOperatorToken()
  currentOperatorName.value = getCurrentOperatorName()
  ElMessage.info('已重置为默认值')
}

const testVoice = async () => {
  if (!selectedVoiceElevatorId.value) {
    ElMessage.warning('请先选择具体电梯；未选择电梯时不会执行语音测试。')
    return
  }

  if (voiceCameraTestBlocked.value) {
    ElMessage.warning(voicePreflightResult.value?.message || '请先补齐摄像机厂商信息或链路条件后再验证外放')
    return
  }

  voiceTesting.value = true
  try {
    const payload = selectedVoiceElevatorId.value
      ? { elevator_id: selectedVoiceElevatorId.value }
      : {}
    const { data } = await api.post('/config/voice/test', payload, {
      timeout: VOICE_TEST_REQUEST_TIMEOUT_MS,
    })
    const feedback = buildVoiceTestFeedback(data)

    voiceTestResult.value = feedback
    appendVoiceTestLog(feedback)

    if (feedback?.toastLevel === 'success') {
      ElMessage.success(feedback.toastMessage)
      return
    }

    ElMessage.warning(feedback?.toastMessage || '语音测试未成功执行')
  } catch (e) {
    voiceTestResult.value = null
    const detail = e?.response?.data?.detail
    const message = detail?.message || '语音测试失败'
    appendVoiceTestErrorLog(message)
    ElMessage.error(message)
  } finally {
    voiceTesting.value = false
  }
}

const writeTextWithTextarea = (text) => {
  const documentRef = globalThis.document
  if (!documentRef?.body || typeof documentRef.createElement !== 'function') {
    throw new Error('clipboard_unavailable')
  }

  const textarea = documentRef.createElement('textarea')
  textarea.value = text
  textarea.setAttribute('readonly', '')
  textarea.style.position = 'fixed'
  textarea.style.left = '-9999px'
  textarea.style.top = '0'
  documentRef.body.appendChild(textarea)
  textarea.select()

  try {
    const copied = documentRef.execCommand?.('copy')
    if (!copied) {
      throw new Error('clipboard_unavailable')
    }
  } finally {
    textarea.remove?.()
  }
}

const writeTextToClipboard = async (text) => {
  const clipboard = globalThis.navigator?.clipboard
  if (clipboard?.writeText) {
    try {
      await clipboard.writeText(text)
      return
    } catch (e) {
      // Fall back to the classic textarea copy path when browser permissions block Clipboard API.
    }
  }

  writeTextWithTextarea(text)
}

const copyReleaseBlockerSummary = async () => {
  const summary = releaseBlockerSummaryText.value
  if (!summary) {
    ElMessage.warning('暂无发布阻断摘要可复制')
    return
  }

  try {
    await writeTextToClipboard(summary)
    ElMessage.success('发布阻断摘要已复制')
  } catch (e) {
    ElMessage.error('复制失败，请使用导出摘要')
  }
}

const exportReleaseBlockerSummary = () => {
  const summary = releaseBlockerSummaryText.value
  if (!summary) {
    ElMessage.warning('暂无发布阻断摘要可导出')
    return
  }

  try {
    triggerBlobDownload({
      blob: new Blob([summary], { type: 'text/plain;charset=utf-8' }),
      filename: buildDeploymentBlockerFilename(),
    })
    ElMessage.success('发布阻断摘要已导出')
  } catch (e) {
    ElMessage.error('导出失败')
  }
}

const pushReleaseBlockerRoute = (target) => {
  if (!target) {
    return
  }
  router.push(target)
}

const goReleasePrimaryAction = () => {
  pushReleaseBlockerRoute(getDeploymentGatePrimaryRoute(deploymentGate.value))
}

const goReleaseBlockerAction = (item) => {
  pushReleaseBlockerRoute(getDeploymentIssueRoute(item))
}

const goReleaseBlockerElevator = (elevator, item) => {
  const target = elevator?.target_route || item?.action?.route || '/elevators'
  pushReleaseBlockerRoute(target)
}

const goAssigneeManagement = () => {
  router.push({ path: '/assignees' })
}

const sendWeChatTestMessage = async () => {
  if (!wechatStatus.value?.configured) {
    ElMessage.error('请先完成公众号配置')
    return
  }
  if (openidReadyAssignees.value.length === 0) {
    ElMessage.error('请先配置可接收责任人')
    return
  }
  if (!selectedTestAssigneeId.value) {
    ElMessage.error('请选择可接收责任人')
    return
  }

  wechatTesting.value = true
  try {
    await api.post('/wechat/test-message', { assignee_id: selectedTestAssigneeId.value })
    ElMessage.success('测试消息发送成功')
  } catch (e) {
    const detail = e?.response?.data?.detail
    ElMessage.error(getWechatErrorText(detail?.code) || '测试消息发送失败')
  } finally {
    wechatTesting.value = false
    await loadWeChatStatus()
    window.dispatchEvent(new Event('wechat-status-updated'))
  }
}

onMounted(() => {
  if (route.query.tab) {
    activeTab.value = route.query.tab
  }
  loadConfig()
  loadWeChatStatus()
  loadVoicePreflight()
  loadAIVisionPreflight()
  loadRustEnginePreflight()
  loadDeploymentReadiness()
  assigneeStore.fetchAssignees()
  elevatorStore.fetchElevators()
})

watch(() => route.query.tab, (tab) => {
  if (tab) {
    activeTab.value = tab
  }
})

watch(selectedVoiceElevatorId, () => {
  voiceTestResult.value = null
  loadVoicePreflight()
})
</script>

<style scoped>
.settings {
  display: grid;
  gap: 14px;
  width: min(100%, 1480px);
  margin: 0 auto;
  padding: 0 2px 18px;
}

.settings-command-board {
  display: grid;
  grid-template-columns: minmax(360px, 1.15fr) minmax(320px, 0.9fr) minmax(340px, 0.95fr);
  align-items: stretch;
  gap: 10px;
  min-width: 0;
}

.settings-command-board__summary,
.settings-command-board__switches,
.settings-command-board__checks {
  position: relative;
  min-width: 0;
  overflow: hidden;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md);
  background: var(--admin-surface);
  box-shadow: var(--admin-shadow-sm);
}

.settings-command-board__summary::before,
.settings-command-board__switches::before,
.settings-command-board__checks::before {
  position: absolute;
  top: 0;
  left: 0;
  width: 3px;
  height: 100%;
  background: var(--admin-accent);
  content: "";
}

.settings-command-board__summary {
  display: grid;
  grid-template-columns: minmax(142px, 0.72fr) minmax(0, 1.28fr);
  align-items: center;
  gap: 14px;
  min-height: 112px;
  padding: 14px 16px 14px 18px;
}

.settings-command-board__switches,
.settings-command-board__checks {
  display: grid;
  grid-template-rows: auto 1fr;
  gap: 9px;
  min-height: 112px;
  padding: 14px 16px 14px 18px;
}

.settings-gate-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 28px;
  padding: 0 10px;
  border: 1px solid color-mix(in srgb, var(--admin-green) 28%, var(--admin-line));
  border-radius: 999px;
  background: var(--admin-green-soft);
  color: var(--admin-green);
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
}

.settings-gate-pill i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--admin-green);
}

.release-blocker-card {
  display: grid;
  gap: 14px;
  min-width: 0;
  padding: 16px 18px 18px;
  overflow: hidden;
  border: 1px solid color-mix(in srgb, var(--admin-red) 34%, var(--admin-line));
  border-radius: var(--radius-md);
  background: var(--admin-surface);
  box-shadow: var(--admin-shadow-sm);
}

.release-blocker-card.is-ready {
  border-color: color-mix(in srgb, var(--admin-green) 36%, var(--admin-line));
  background: var(--admin-surface);
}

.release-blocker-card.is-blocked {
  border-color: color-mix(in srgb, var(--admin-red) 45%, var(--admin-line));
  box-shadow: var(--admin-shadow-md);
}

.release-blocker-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  min-width: 0;
}

.release-blocker-card__head div,
.release-blocker-item__summary {
  min-width: 0;
}

.release-blocker-card__eyebrow,
.release-blocker-item__summary span {
  display: block;
  color: var(--admin-red);
  font-size: 12px;
  font-weight: 800;
}

.release-blocker-card.is-ready .release-blocker-card__eyebrow {
  color: var(--admin-green);
}

.release-blocker-card__title-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 4px;
}

.release-blocker-card__head strong {
  display: block;
  margin-top: 0;
  color: var(--admin-text);
  font-size: 17px;
  line-height: 1.25;
}

.release-blocker-card__head p {
  margin: 5px 0 0;
  color: var(--admin-text-soft);
  font-size: 13px;
  line-height: 1.4;
}

.release-blocker-status {
  flex: 0 0 auto;
  border-radius: 5px;
  font-weight: 800;
}

.release-blocker-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  min-width: 360px;
}

.release-blocker-actions .el-button {
  margin-left: 0;
}

.release-blocker-lock {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  padding: 10px 12px;
  border: 1px solid color-mix(in srgb, var(--admin-red) 32%, var(--admin-line));
  border-radius: var(--radius-md);
  color: var(--admin-red);
  background: var(--admin-red-soft);
}

.release-blocker-lock strong {
  flex: 0 0 auto;
  font-size: 13px;
  font-weight: 900;
}

.release-blocker-lock span {
  min-width: 0;
  color: var(--admin-text-soft);
  font-size: 12px;
  line-height: 1.45;
  overflow-wrap: anywhere;
}

.release-blocker-list {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  min-width: 0;
}

.release-blocker-item {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  align-items: stretch;
  gap: 10px;
  min-width: 0;
  min-height: 176px;
  padding: 12px;
  border: 1px solid color-mix(in srgb, var(--admin-red) 28%, var(--admin-line));
  border-radius: var(--radius-md);
  background: var(--admin-surface-raised);
}

.release-blocker-card.is-blocked .release-blocker-item {
  background:
    linear-gradient(180deg, var(--admin-surface-raised), color-mix(in srgb, var(--admin-red-soft) 45%, var(--admin-surface-raised)));
}

.release-blocker-item__summary strong {
  display: block;
  margin-top: 3px;
  color: var(--admin-text);
  font-size: 20px;
  font-variant-numeric: tabular-nums;
  line-height: 1.1;
}

.release-blocker-item__summary small {
  display: block;
  margin-top: 5px;
  color: var(--admin-muted);
  font-size: 12px;
  line-height: 1.35;
  overflow-wrap: anywhere;
}

.release-blocker-elevators {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  min-width: 0;
}

.release-blocker-elevators button {
  display: grid;
  gap: 2px;
  min-width: 0;
  padding: 8px 10px;
  border: 1px solid color-mix(in srgb, var(--admin-red) 28%, var(--admin-line));
  border-radius: var(--radius-base);
  color: var(--admin-text);
  background: var(--admin-surface);
  text-align: left;
  cursor: pointer;
  transition: border-color var(--duration-fast) ease, background-color var(--duration-fast) ease;
}

.release-blocker-item > .el-button {
  justify-self: start;
  padding-left: 0;
}

.release-blocker-item__footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.release-blocker-item__footer small {
  min-width: 0;
  color: var(--admin-muted);
  font-size: 11px;
  line-height: 1.35;
}

.release-blocker-item__footer .el-button {
  flex: 0 0 auto;
  margin-left: 0;
}

.release-blocker-elevators button:hover {
  border-color: var(--admin-red);
  background: var(--admin-red-soft);
}

.release-blocker-elevators span,
.release-blocker-elevators small {
  display: block;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.release-blocker-elevators span {
  font-size: 12px;
  font-weight: 800;
}

.release-blocker-elevators small {
  color: var(--admin-muted);
  font-size: 11px;
}

.command-hero {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-items: center;
  min-width: 0;
}

.command-copy {
  display: grid;
  gap: 4px;
  min-width: 0;
}

.command-copy span,
.board-title-row span {
  display: block;
  color: var(--admin-accent);
  font-size: 12px;
  font-weight: 800;
}

.command-copy strong {
  display: block;
  color: var(--admin-text);
  font-size: 16px;
  line-height: 1.2;
}

.command-copy p {
  display: -webkit-box;
  margin: 0;
  overflow: hidden;
  color: var(--admin-muted);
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
  gap: 8px !important;
  min-width: 0;
}

.command-metric {
  position: relative;
  display: grid;
  gap: 4px;
  min-width: 0;
  min-height: 48px !important;
  padding: 7px 9px;
  overflow: hidden;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  background: var(--admin-surface-raised);
}

.command-metric span {
  display: block;
  color: var(--admin-text-soft);
  font-size: 12px;
  font-weight: 800;
}

.command-metric::after {
  display: none;
}

.command-metric.is-green::after {
  background: linear-gradient(90deg, #14b8a6, #20d59b);
}

.command-metric.is-amber::after {
  background: linear-gradient(90deg, #f7b955, #ffd166);
}

.command-metric.is-red::after {
  background: linear-gradient(90deg, #ff5d71, #f59e0b);
}

.command-metric strong {
  display: block;
  color: var(--admin-text);
  font-size: 17px;
  font-variant-numeric: tabular-nums;
  line-height: 1.05;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.command-metric small {
  display: block;
  min-width: 0;
  overflow: hidden;
  color: var(--admin-muted);
  font-size: 12px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.board-panel-head {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-items: center;
}

.board-title-row {
  display: flex;
  align-items: flex-start;
  flex-direction: column;
  justify-content: space-between;
  gap: 4px;
  min-width: 0;
}

.board-title-row strong {
  color: var(--admin-text);
  font-size: 14px;
  line-height: 1.2;
}

.settings-status-list {
  display: grid;
  align-content: start;
  gap: 6px;
  min-width: 0;
}

.settings-command-board__checks .settings-status-list {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.settings-command-board__switches .settings-status-list {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.settings-status-item {
  display: grid;
  grid-template-columns: 12px minmax(0, 1fr) 86px;
  align-items: center;
  gap: 8px;
  min-width: 0;
  min-height: 34px;
  padding: 5px 8px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-sm);
  background: var(--admin-surface-raised);
}

.settings-command-board__checks .settings-status-item {
  grid-template-columns: 10px minmax(0, 1fr) auto;
}

.settings-command-board__switches .settings-status-item {
  grid-template-columns: 10px minmax(0, 1fr) auto;
}

.settings-status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--admin-accent);
  box-shadow: none;
}

.settings-status-dot.is-green {
  background: var(--admin-green);
}

.settings-status-dot.is-amber {
  background: var(--admin-amber);
}

.settings-status-dot.is-red {
  background: var(--admin-red);
}

.settings-status-item span {
  display: grid;
  gap: 2px;
  min-width: 0;
}

.settings-status-item b {
  overflow: hidden;
  color: var(--admin-text-soft);
  font-size: 13px;
  line-height: 1.2;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.settings-status-item small {
  overflow: hidden;
  color: var(--admin-muted);
  font-size: 11px;
  line-height: 1.2;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.settings-status-item strong {
  color: var(--admin-text);
  font-size: 15px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
  line-height: 1.1;
  white-space: nowrap;
}

.settings-switch-action {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
  min-width: 0;
}

.settings-command-board__switches .settings-switch-action {
  gap: 0;
}

.settings-switch-action strong {
  min-width: 40px;
  font-size: 12px;
  text-align: right;
}

.settings-command-board__switches .settings-switch-action strong {
  display: none;
}

.settings-card {
  overflow: hidden;
  border-color: var(--admin-line);
  border-radius: var(--radius-md);
  box-shadow: var(--admin-shadow-sm);
}

.settings-card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}

.settings-card-header span {
  color: var(--admin-text);
  font-size: 16px;
  font-weight: 700;
}

.settings-card-header small {
  display: block;
  margin-top: 4px;
  color: var(--admin-muted);
  font-size: 12px;
  font-weight: 400;
}

.settings-card :deep(.el-card__body) {
  padding: 12px 14px 16px;
}

.settings-card :deep(.el-card__header) {
  padding: 10px 14px;
  background: var(--admin-surface-raised);
}

.settings-tabs :deep(.el-tabs__header) {
  margin-bottom: 16px;
  padding: 0 0 10px;
  border-bottom: 1px solid var(--admin-line-soft);
  background: transparent;
}

.settings-tabs :deep(.el-tabs__nav-wrap::after) {
  display: none;
}

.settings-tabs :deep(.el-tabs__nav) {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
}

.settings-tabs :deep(.el-tabs__item) {
  height: 32px;
  padding: 0 12px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  color: var(--admin-text-soft);
  font-weight: 700;
  transition: color 160ms ease, background 160ms ease, border-color 160ms ease;
}

.settings-tabs :deep(.el-tabs__item.is-active) {
  border-color: color-mix(in srgb, var(--admin-accent) 42%, var(--admin-line));
  color: var(--admin-accent);
  background: var(--admin-accent-soft);
}

.settings-tabs :deep(.el-tabs__active-bar) {
  display: none;
}

.settings-tabs :deep(.el-tab-pane) {
  min-height: 260px;
  padding: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
}

.settings-tabs :deep(.el-form) {
  width: 100%;
  max-width: 920px;
  margin: 0;
  padding: 0 !important;
  border: 0 !important;
  border-radius: 0 !important;
  background: transparent !important;
}

.settings-tabs :deep(.el-form-item) {
  min-height: 44px;
  margin-bottom: 0;
  padding: 10px 0;
  border: 0;
  border-bottom: 1px solid var(--admin-line-soft);
  border-radius: 0;
  background: transparent;
}

.settings-tabs :deep(.el-form-item__label) {
  color: var(--admin-text-soft);
  font-weight: 700;
}

.settings-tabs :deep(.el-input),
.settings-tabs :deep(.el-select),
.settings-tabs :deep(.el-input-number) {
  max-width: 420px;
}

.settings-tabs :deep(.el-slider) {
  max-width: 620px;
}

.form-tip {
  margin-left: 15px;
  color: var(--admin-muted);
  font-size: 12px;
}

.wechat-missing-list {
  display: grid;
  gap: 5px;
  margin: 8px 0 0;
  padding-left: 18px;
  color: var(--admin-amber);
  line-height: 1.45;
}

.wechat-notice-card {
  --notice-tone: var(--admin-amber, #d97706);
  display: grid;
  gap: 10px;
  margin-bottom: 14px;
  padding: 14px 16px;
  border: 1px solid color-mix(in srgb, var(--notice-tone) 26%, var(--admin-line));
  border-radius: 10px;
  background: color-mix(in srgb, var(--notice-tone) 6%, var(--admin-surface));
  box-shadow: var(--admin-shadow-xs);
}

.wechat-notice-card.is-info {
  --notice-tone: var(--admin-blue, #2563eb);
}

.wechat-notice-card.is-success {
  --notice-tone: var(--admin-green, #0f9b6e);
}

.wechat-notice-card.is-error,
.wechat-notice-card.is-danger {
  --notice-tone: var(--admin-red, #dc2626);
}

.wechat-notice-card--compact {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px 16px;
}

.wechat-notice-card__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 14px;
}

.wechat-notice-card__title,
.wechat-notice-card__compact-body {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.wechat-notice-card__compact-body {
  flex: 1 1 320px;
  align-items: flex-start;
}

.wechat-notice-card__icon {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border: 1px solid color-mix(in srgb, var(--notice-tone) 28%, transparent);
  border-radius: 8px;
  color: var(--notice-tone);
  background: color-mix(in srgb, var(--notice-tone) 12%, transparent);
}

.wechat-notice-card__title strong,
.wechat-notice-card__compact-text strong {
  color: var(--admin-text);
  font-size: 14px;
  font-weight: 650;
  line-height: 1.35;
}

.wechat-notice-card__compact-text {
  display: grid;
  gap: 4px;
  min-width: 0;
}

.wechat-notice-card__desc,
.wechat-notice-card__compact-text p,
.wechat-notice-card__error {
  margin: 0;
  color: var(--admin-text-soft);
  font-size: 13px;
  line-height: 1.5;
}

.wechat-notice-card__error {
  color: var(--admin-red);
  font-weight: 500;
}

.wechat-notice-card__pills {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.wechat-status-pill {
  display: inline-flex;
  align-items: center;
  padding: 3px 9px;
  border: 1px solid var(--admin-line);
  border-radius: 999px;
  background: var(--admin-surface);
  color: var(--admin-text-soft);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
}

.wechat-missing-chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.wechat-missing-chips__label {
  color: var(--admin-muted);
  font-size: 12px;
  font-weight: 600;
}

.wechat-missing-chip {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border: 1px solid color-mix(in srgb, var(--notice-tone) 26%, var(--admin-line));
  border-radius: 6px;
  background: color-mix(in srgb, var(--notice-tone) 10%, var(--admin-surface));
  color: var(--admin-text-soft);
  font-size: 12px;
  font-weight: 500;
}

.wechat-notice-card__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.ai-vision-console,
.runtime-engine-console {
  margin-bottom: 16px;
  padding: 20px;
  border-radius: 12px;
  border: 1px solid var(--admin-line);
  background: var(--admin-surface);
  box-shadow: var(--admin-shadow-xs);
}

.ai-vision-console__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.ai-vision-console__headline {
  min-width: 0;
}

.ai-vision-console__title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.ai-vision-console__title-row h3 {
  margin: 0;
  color: var(--admin-text);
  font-size: 16px;
  font-weight: 650;
  line-height: 1.3;
}

.ai-vision-console__head p {
  margin: 6px 0 0;
  color: var(--admin-text-soft);
  font-size: 13px;
  line-height: 1.5;
}

.ai-vision-metrics {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 1px;
  margin-top: 16px;
  border: 1px solid var(--admin-line);
  border-radius: 10px;
  background: var(--admin-line-soft);
  overflow: hidden;
}

.ai-vision-metric {
  --metric-tone: var(--admin-blue, #2563eb);
  display: grid;
  grid-template-rows: auto auto 1fr;
  gap: 6px;
  min-width: 0;
  padding: 14px 16px;
  background: var(--admin-surface);
}

.ai-vision-metric.is-green {
  --metric-tone: var(--admin-green, #0f9b6e);
}

.ai-vision-metric.is-warning {
  --metric-tone: var(--admin-amber, #d97706);
}

.ai-vision-metric.is-danger {
  --metric-tone: var(--admin-red, #dc2626);
}

.ai-vision-metric__label {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
}

.ai-vision-metric__dot {
  flex: 0 0 auto;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--metric-tone);
}

.ai-vision-metric__label span {
  display: block;
  overflow: hidden;
  color: var(--admin-muted);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.ai-vision-metric strong {
  display: block;
  overflow: hidden;
  color: var(--admin-text);
  font-size: 18px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.ai-vision-metric small {
  display: block;
  color: var(--admin-text-soft);
  font-size: 12px;
  line-height: 1.4;
}

.ai-vision-visuals {
  display: grid;
  grid-template-columns: minmax(280px, 0.78fr) minmax(480px, 1.22fr);
  gap: 12px;
  margin-top: 12px;
}

.ai-vision-load,
.ai-vision-pipeline,
.runtime-engine-bridge,
.runtime-engine-channel-panel {
  min-width: 0;
  padding: 16px;
  overflow: hidden;
  border: 1px solid var(--admin-line);
  border-radius: 10px;
  background: var(--admin-surface-raised);
  box-shadow: none;
}

.runtime-engine-visuals {
  grid-template-columns: minmax(380px, 1.25fr) minmax(260px, 0.75fr);
}

.runtime-engine-bridge__body {
  display: grid;
  grid-template-columns: 1fr;
  gap: 10px;
}

.runtime-engine-bridge__body div {
  min-height: 72px;
  padding: 13px 14px;
  border: 1px solid var(--admin-line);
  border-top: 2px solid var(--admin-green);
  border-radius: 8px;
  background: var(--admin-surface);
}

.runtime-engine-bridge__body span,
.runtime-engine-bridge__body strong,
.runtime-engine-bridge__body small {
  display: block;
}

.runtime-engine-bridge__body span {
  color: var(--admin-muted);
  font-size: 12px;
}

.runtime-engine-bridge__body strong {
  margin-top: 6px;
  color: var(--admin-text);
  font-size: 18px;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
}

.runtime-engine-bridge__body small {
  margin-top: 6px;
  color: var(--admin-text-soft);
  font-size: 12px;
  line-height: 1.4;
}

.runtime-engine-actions {
  display: grid;
  gap: 8px;
  margin-top: 12px;
}

.runtime-engine-actions span {
  padding: 9px 11px;
  border: 1px solid color-mix(in srgb, var(--admin-amber) 35%, var(--admin-line));
  border-radius: 8px;
  color: var(--admin-amber);
  background: var(--admin-amber-soft);
  font-size: 12px;
  line-height: 1.45;
}

.runtime-engine-channel-panel {
  margin-top: 12px;
}

.runtime-engine-channel-list {
  display: grid;
  gap: 10px;
}

.runtime-engine-channel {
  --channel-tone: var(--admin-blue, #2563eb);
  display: grid;
  grid-template-columns: minmax(180px, 1.05fr) minmax(140px, 0.62fr) minmax(280px, 1.25fr);
  align-items: center;
  gap: 12px;
  min-width: 0;
  padding: 12px 14px;
  border: 1px solid var(--admin-line);
  border-radius: 8px;
  background: var(--admin-surface);
}

.runtime-engine-channel.is-green {
  --channel-tone: var(--admin-green, #0f9b6e);
  border-color: color-mix(in srgb, var(--channel-tone) 32%, var(--admin-line));
}

.runtime-engine-channel.is-warning {
  --channel-tone: var(--admin-amber, #d97706);
  border-color: color-mix(in srgb, var(--channel-tone) 34%, var(--admin-line));
}

.runtime-engine-channel__main,
.runtime-engine-channel__state,
.runtime-engine-channel__hint {
  min-width: 0;
}

.runtime-engine-channel__action {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.runtime-engine-channel__main strong,
.runtime-engine-channel__main span,
.runtime-engine-channel__state span,
.runtime-engine-channel__state b,
.runtime-engine-channel small,
.runtime-engine-probe-result {
  display: block;
  min-width: 0;
  overflow-wrap: anywhere;
}

.runtime-engine-channel__main strong {
  color: var(--admin-text);
  font-size: 15px;
  line-height: 1.25;
}

.runtime-engine-channel__main span {
  margin-top: 6px;
  color: var(--admin-muted);
  font-size: 12px;
}

.runtime-engine-channel__state span {
  color: var(--admin-muted);
  font-size: 12px;
}

.runtime-engine-channel__state b {
  margin-top: 6px;
  color: var(--admin-text);
  font-size: 14px;
}

.runtime-engine-channel small {
  color: var(--admin-text-soft);
  font-size: 12px;
  line-height: 1.45;
}

.runtime-engine-probe-result {
  width: max-content;
  max-width: 100%;
  margin-top: 7px;
  padding: 5px 8px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base);
  color: var(--admin-blue);
  background: var(--admin-blue-soft);
  font-size: 12px;
  line-height: 1.2;
}

.runtime-engine-probe-result.is-green {
  border-color: color-mix(in srgb, var(--admin-green) 40%, var(--admin-line));
  color: var(--admin-green);
  background: var(--admin-green-soft);
}

.runtime-engine-probe-result.is-warning {
  border-color: color-mix(in srgb, var(--admin-amber) 40%, var(--admin-line));
  color: var(--admin-amber);
  background: var(--admin-amber-soft);
}

.runtime-engine-probe-result.is-danger {
  border-color: color-mix(in srgb, var(--admin-red) 40%, var(--admin-line));
  color: var(--admin-red);
  background: var(--admin-red-soft);
}

.runtime-engine-channel-empty {
  padding: 14px;
  border: 1px dashed var(--admin-line-strong);
  border-radius: var(--radius-md);
  color: var(--admin-muted);
  background: var(--admin-surface);
  font-size: 13px;
}

.ai-vision-visual-title {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 14px;
}

.ai-vision-visual-title span {
  color: var(--admin-text);
  font-size: 14px;
  font-weight: 650;
}

.ai-vision-visual-title small {
  color: var(--admin-muted);
  font-size: 12px;
}

.ai-vision-load__item + .ai-vision-load__item {
  margin-top: 14px;
}

.ai-vision-load__row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  color: var(--admin-text-soft);
  font-size: 13px;
}

.ai-vision-load__row strong {
  color: var(--admin-text);
  font-size: 16px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
}

.ai-vision-load__rail {
  position: relative;
  height: 6px;
  margin-top: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: color-mix(in srgb, var(--admin-muted) 14%, transparent);
}

.ai-vision-load__rail i {
  display: block;
  height: 100%;
  min-width: 0;
  border-radius: inherit;
  background: linear-gradient(90deg, var(--admin-blue), var(--admin-accent));
  transition: width 0.3s ease;
}

.ai-vision-load__rail i.is-green {
  background: linear-gradient(90deg, #10b981, #34d399);
}

.ai-vision-load__rail i.is-warning {
  background: linear-gradient(90deg, #f59e0b, #fbbf24);
}

.ai-vision-load__rail i.is-danger {
  background: linear-gradient(90deg, #ef4444, #f97316);
}

.ai-vision-load__item small {
  display: block;
  margin-top: 6px;
  color: var(--admin-muted);
  font-size: 12px;
}

.ai-vision-pipeline__track {
  position: relative;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

@media (max-width: 1280px) {
  .settings-command-board {
    grid-template-columns: minmax(320px, 1fr) minmax(320px, 1fr);
  }

  .settings-command-board__checks {
    grid-column: 1 / -1;
  }

  .release-blocker-list {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .ai-vision-metrics {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .ai-vision-visuals {
    grid-template-columns: minmax(260px, 0.9fr) minmax(360px, 1.1fr);
  }
}

.ai-vision-pipeline__node {
  --step-tone: var(--admin-blue, #2563eb);
  display: grid;
  grid-template-rows: auto auto 1fr;
  gap: 6px;
  min-width: 0;
  padding: 12px 13px;
  border: 1px solid var(--admin-line);
  border-radius: 8px;
  background: var(--admin-surface);
}

.ai-vision-pipeline__node.is-green {
  --step-tone: var(--admin-green, #0f9b6e);
}

.ai-vision-pipeline__node.is-warning {
  --step-tone: var(--admin-amber, #d97706);
}

.ai-vision-pipeline__node.active {
  border-color: color-mix(in srgb, var(--step-tone) 38%, var(--admin-line));
}

.ai-vision-pipeline__step-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.ai-vision-pipeline__step-head em {
  font-style: normal;
  font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace;
  font-size: 11px;
  font-weight: 600;
  color: var(--admin-muted);
}

.ai-vision-pipeline__step-head i {
  display: block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--step-tone);
}

.ai-vision-pipeline__node strong,
.ai-vision-pipeline__node span {
  display: block;
  min-width: 0;
}

.ai-vision-pipeline__node strong {
  color: var(--admin-text);
  font-size: 13px;
  font-weight: 650;
  line-height: 1.3;
}

.ai-vision-pipeline__node span {
  color: var(--admin-muted);
  font-size: 12px;
  line-height: 1.4;
}

.ai-vision-form {
  width: 100%;
  max-width: none !important;
  display: grid;
  gap: 14px;
}

.ai-vision-section {
  padding: 18px 20px;
  border: 1px solid var(--admin-line);
  border-radius: 12px;
  background: var(--admin-surface);
  box-shadow: var(--admin-shadow-xs);
}

.ai-vision-section__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 14px;
  margin-bottom: 16px;
  border-bottom: 1px solid var(--admin-line-soft);
}

.ai-vision-section__head h4 {
  margin: 0;
  color: var(--admin-text);
  font-size: 14px;
  font-weight: 650;
}

.ai-vision-section__meta {
  color: var(--admin-muted);
  font-size: 12px;
}

.ai-vision-master-toggle {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}

.ai-vision-master-toggle span {
  color: var(--admin-text-soft);
  font-size: 13px;
  font-weight: 600;
}

.ai-vision-section__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px 20px;
  transition: opacity 0.2s ease;
}

.ai-vision-section__grid.is-muted,
.ai-vision-thresholds.is-muted {
  opacity: 0.72;
}

.ai-vision-section__grid .is-wide {
  grid-column: 1 / -1;
}

.ai-vision-thresholds {
  display: grid;
  gap: 14px;
  transition: opacity 0.2s ease;
}

.ai-vision-form :deep(.el-form-item) {
  min-height: 0;
  margin-bottom: 0;
  padding: 0;
  border-bottom: 0;
}

.ai-vision-form :deep(.el-form-item__label) {
  margin-bottom: 6px;
  padding: 0;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
}

.ai-vision-form :deep(.el-input),
.ai-vision-form :deep(.el-select),
.ai-vision-form :deep(.el-slider) {
  width: 100%;
  max-width: none;
}

.ai-vision-input-unit {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
}

.ai-vision-input-unit :deep(.el-input-number) {
  flex: 1 1 auto;
  width: 100%;
  max-width: none;
}

.ai-vision-unit {
  flex: 0 0 auto;
  color: var(--admin-muted);
  font-size: 12px;
  font-weight: 500;
}

.form-actions {
  position: sticky;
  bottom: 0;
  z-index: 5;
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin: 14px -14px -14px;
  padding: 10px 14px;
  border-top: 1px solid var(--admin-line-soft);
  background: color-mix(in srgb, var(--admin-surface) 92%, transparent);
  backdrop-filter: blur(12px);
}

.voice-result-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  width: 100%;
  margin: 10px 0 8px;
}

.voice-config-form :deep(.el-alert) {
  width: 100%;
}

.voice-config-form :deep(.el-alert__content) {
  width: 100%;
  min-width: 0;
}

.voice-preset-message-list {
  display: grid;
  gap: 10px;
  width: 100%;
}

.voice-preset-message-item {
  display: grid;
  grid-template-columns: 88px minmax(0, 1fr);
  align-items: start;
  gap: 10px;
  min-width: 0;
}

.voice-preset-message-item span {
  padding-top: 7px;
  color: var(--admin-text-soft);
  font-size: 13px;
  font-weight: 700;
  line-height: 1.35;
}

.voice-result-state {
  min-width: 0;
  padding: 10px 11px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base);
  background: var(--admin-surface-raised);
}

.voice-result-state span,
.voice-result-state strong {
  display: block;
  min-width: 0;
  overflow-wrap: anywhere;
}

.voice-result-state span {
  color: var(--admin-muted);
  font-size: 12px;
}

.voice-result-state strong {
  margin-top: 5px;
  color: var(--admin-text);
  font-size: 14px;
  line-height: 1.25;
}

.voice-result-state.is-local {
  border-color: color-mix(in srgb, var(--admin-blue) 32%, var(--admin-line));
}

.voice-result-state.is-camera {
  border-color: color-mix(in srgb, var(--admin-green) 35%, var(--admin-line));
}

.voice-result-state.is-blocker {
  border-color: color-mix(in srgb, var(--admin-amber) 38%, var(--admin-line));
}

.voice-site-conclusion {
  margin: 8px 0;
  color: var(--admin-amber);
  font-weight: 700;
  line-height: 1.55;
}

.voice-test-log-list {
  display: grid;
  gap: 9px;
  width: 100%;
}

.voice-test-log-item {
  min-width: 0;
  padding: 10px 12px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base);
  background: var(--admin-surface-raised);
}

.voice-test-log-main,
.voice-test-log-detail {
  display: grid;
  grid-template-columns: minmax(150px, 0.7fr) minmax(160px, 1fr) minmax(120px, 0.7fr);
  gap: 10px;
  align-items: center;
  width: 100%;
  min-width: 0;
}

.voice-test-log-main span,
.voice-test-log-main strong,
.voice-test-log-main small,
.voice-test-log-detail span,
.voice-test-log-item p,
.voice-test-log-item > small {
  min-width: 0;
  overflow-wrap: anywhere;
}

.voice-test-log-main span,
.voice-test-log-main small,
.voice-test-log-detail span,
.voice-test-log-item > small {
  color: var(--admin-muted);
  font-size: 12px;
}

.voice-test-log-main strong {
  color: var(--admin-text);
  font-size: 14px;
}

.voice-test-log-detail {
  margin-top: 7px;
  color: var(--admin-text-soft);
}

.voice-test-log-item p {
  margin: 7px 0 0;
  color: var(--admin-amber);
  font-size: 12px;
  line-height: 1.45;
}

.voice-test-actions {
  width: 100%;
  border: 1px dashed var(--admin-line-strong);
  border-radius: var(--radius-base);
  padding: 8px 12px;
  background: var(--admin-surface-raised);
}

.voice-test-action {
  color: var(--admin-text-soft);
  line-height: 1.8;
}

.about-info {
  text-align: center;
  padding: 20px;
}

.about-info h3 {
  color: var(--admin-accent);
  margin-bottom: 10px;
}

.about-info p {
  color: var(--admin-text-soft);
  margin-bottom: 5px;
}

.about-info h4 {
  text-align: left;
  margin-top: 20px;
  color: var(--admin-text);
}

.about-info ul {
  text-align: left;
  padding-left: 20px;
}

.about-info li {
  margin-bottom: 8px;
  color: var(--admin-text-soft);
}

@media (max-width: 900px) {
  .settings-command-board,
  .settings-command-board__summary {
    grid-template-columns: minmax(0, 1fr);
  }

  .command-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
  }

  .settings-command-board__switches .settings-status-list,
  .settings-command-board__checks .settings-status-list {
    grid-template-columns: minmax(0, 1fr);
  }

  .settings-card-header {
    align-items: flex-start;
    flex-direction: column;
  }

  .ai-vision-console__head {
    flex-direction: column;
  }

  .ai-vision-metrics,
  .ai-vision-visuals,
  .runtime-engine-visuals,
  .ai-vision-section__grid {
    grid-template-columns: 1fr;
  }

  .ai-vision-pipeline__track {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .runtime-engine-channel {
    grid-template-columns: 1fr;
    align-items: stretch;
  }

  .release-blocker-card__head,
  .release-blocker-item {
    grid-template-columns: 1fr;
    align-items: stretch;
  }

  .release-blocker-card__head {
    display: grid;
  }

  .release-blocker-lock,
  .release-blocker-item__footer {
    align-items: stretch;
    flex-direction: column;
  }

  .release-blocker-actions {
    justify-content: flex-start;
    min-width: 0;
  }

  .runtime-engine-channel__action {
    grid-template-columns: 1fr;
    align-items: stretch;
  }

  .runtime-engine-channel__action .el-button {
    justify-self: flex-start;
  }

  .voice-result-grid,
  .voice-preset-message-item,
  .voice-test-log-main,
  .voice-test-log-detail {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 560px) {
  .settings :deep(.admin-page-header) {
    display: none;
  }

  .settings-tabs :deep(.el-tabs__item) {
    flex: 1 1 calc(50% - 6px);
    padding: 0 8px;
    text-align: center;
  }

  .form-tip {
    display: block;
    margin: 8px 0 0;
  }

  .voice-config-form :deep(.el-form-item) {
    display: block;
  }

  .voice-config-form :deep(.el-form-item__label) {
    justify-content: flex-start;
    width: 100% !important;
    height: auto;
    margin-bottom: 8px;
    line-height: 1.35;
  }

  .voice-config-form :deep(.el-form-item__content) {
    margin-left: 0 !important;
    width: 100%;
  }

  .voice-preset-message-item {
    gap: 4px;
  }

  .voice-preset-message-item span {
    padding-top: 0;
  }

  .form-actions {
    justify-content: stretch;
    flex-direction: column;
  }

  .ai-vision-pipeline__track {
    grid-template-columns: 1fr;
  }
}
</style>
