<template>
  <div class="voice-lab">
    <AdminPageHeader title="语音联调" subtitle="使用办公室设备测试安抚、报警和吸烟提示，无需真实异常场景。" />
    <div class="lab-notice"><strong>模拟测试</strong> 不创建正式报警、工单或微信消息，不改真实监控状态。所有测试语音带有测试提示。</div>
    <section class="lab-panel">
      <h2>1. 选择声音出口</h2>
      <div class="lab-fields">
        <label>办公室测试设备
          <select v-model="deviceId" :disabled="session?.active || busy">
            <option value="">请选择设备</option>
            <option v-for="device in devices" :key="device.id" :value="device.id">{{ device.name }}（{{ device.id }}）</option>
          </select>
        </label>
        <label>播放位置
          <select v-model="target" :disabled="session?.active || busy">
            <option value="camera_speaker">指定摄像机喇叭</option>
            <option value="local_speaker">运行后端的电脑扬声器</option>
          </select>
        </label>
      </div>
      <p>摄像机测试不回退电脑播放。没有喇叭或不支持对讲时应记录为不可用；RTSP视频正常不等于语音可用。</p>
      <label class="lab-check"><input v-model="confirmed" type="checkbox" :disabled="session?.active" /> 已确认选中的是获准播放声音的办公室测试设备</label>
      <div class="lab-fields">
        <label class="lab-check"><input v-model="reminders" type="checkbox" :disabled="session?.active" /> 模拟困人后自动提醒（最多3次）</label>
        <label>提醒间隔（秒）<input v-model.number="interval" type="number" min="5" max="300" :disabled="session?.active" /></label>
      </div>
      <div class="lab-buttons">
        <el-button :disabled="!deviceId || busy || session?.active" @click="preflight">检查语音链路</el-button>
        <el-button type="primary" :disabled="!deviceId || !confirmed || busy || session?.active" @click="createSession">创建测试会话</el-button>
        <el-button @click="$router.push({path:'/settings',query:{tab:'voice'}})">配置语音</el-button>
      </div>
      <p v-if="capability" class="lab-result">链路预检：{{ capability.delivery_summary || capability.message || '请复核系统配置' }}。预检不代表实际出声。</p>
    </section>

    <p v-if="error" role="alert" class="lab-error">{{ error }}</p>
    <section v-if="session" class="lab-panel">
      <h2>2. 模拟事件和播放</h2>
      <p><strong>{{ session.active ? '会话进行中' : '会话已结束' }}</strong> · {{ session.device_name }} · {{ session.target === 'camera_speaker' ? '摄像机喇叭' : '后端电脑扬声器' }} · 最长15分钟，离开页面会请求结束。</p>
      <p>先预生成常用语音以缩短首次播放等待。预生成不出声；模拟报警立即提交，不等待下一次提醒间隔。</p>
      <div class="lab-buttons">
        <el-button :disabled="!session.active || busy" @click="prepare">预生成常用测试语音</el-button>
        <el-button v-for="event in voiceEvents" :key="event.key" :type="event.key === 'trap_alarm' ? 'primary' : undefined"
          :disabled="!session.active || busy" @click="trigger(event.key)">{{ event.label }}</el-button>
      </div>
      <div class="lab-buttons">
        <el-button type="warning" :disabled="!session.active || busy" @click="trigger('door_opened')">模拟可靠开门／解除</el-button>
        <el-button type="danger" :disabled="!session.active || busy" @click="stop">停止全部测试</el-button>
        <el-button @click="exportResult">导出本次测试记录</el-button>
      </div>
      <p>解除或停止会取消后续提醒及待播放任务，并中止活动网络请求、尝试关闭对讲会话。设备已缓冲的声音可能无法立即停止，实际停止时间须现场测量。</p>
    </section>

    <section v-if="session" class="lab-panel" aria-live="polite">
      <h2>3. 耗时和实际听感</h2>
      <p>排队、音频准备、设备发送和总耗时分别记录。发送耗时可能包含设备播放保持时间，不等于首声延迟。首声延迟请用录像或秒表测量后填写。</p>
      <p v-if="!session.jobs.length">尚未提交语音任务。</p>
      <article v-for="job in [...session.jobs].reverse()" :key="job.id" class="lab-job">
        <div class="lab-job-heading"><strong>{{ eventLabel(job.event) }}{{ job.prepare ? ' · 预生成' : '' }}</strong><span>{{ voiceJobStatus[job.status] || job.status }}</span></div>
        <p>{{ job.text }}</p>
        <p>{{ voiceNetworkConclusion(job) }}</p>
        <p v-if="job.status_reason && !['queued','sent','played','ready'].includes(job.status)">协议结果原因：{{ voiceReasonLabel(job.status_reason) }}</p>
        <p v-if="job.transport">音频：{{ job.transport.codec || '待确认编码' }} · {{ job.transport.sample_rate_hz || '—' }} Hz · {{ job.transport.paced_upload ? '按音频节奏发送' : '未记录发送节奏' }}。设备响应成功仍需人工确认是否完整。</p>
        <dl class="lab-timings">
          <div><dt>排队</dt><dd>{{ formatVoiceMs(job.queue_ms) }}</dd></div>
          <div><dt>音频准备</dt><dd>{{ formatVoiceMs(job.render_ms) }}{{ job.cache_hit ? ' · 缓存命中' : '' }}</dd></div>
          <div><dt>投递处理（含响应等待）</dt><dd>{{ formatVoiceMs(job.delivery_ms) }}</dd></div>
          <div><dt>开始上传音频</dt><dd>{{ formatVoiceMs(job.upload_started_ms) }}</dd></div>
          <div><dt>总耗时</dt><dd>{{ formatVoiceMs(job.total_ms) }}</dd></div>
          <div><dt>人工测量首声</dt><dd>{{ formatVoiceMs(job.first_audio_ms) }}</dd></div>
        </dl>
        <template v-if="job.transport?.schema_version">
          <p>以下阶段时间从本次设备投递开始计算，与点击到首声不同。字节数表示交给网络层，不能证明设备收听或播放。</p>
          <dl class="lab-timings"><div v-for="fact in voiceTransportFacts(job)" :key="fact.label"><dt>{{ fact.label }}</dt><dd>{{ fact.value }}</dd></div></dl>
        </template>
        <p :class="{'lab-error': job.audible_confirmed === false || job.playback_complete === false || job.status === 'failed'}">{{ voiceConclusion(job) }}{{ job.error_code ? `（${errorLabel(job.error_code)}）` : '' }}</p>
        <p v-if="job.feedback_note">已保存的听感备注：{{ job.feedback_note }}</p>
        <div v-if="canConfirmVoice(job)" class="lab-buttons">
          <label>实测从点击到首声（毫秒，可不填）<input v-model="measured[job.id]" type="number" min="0" max="120000" /></label>
          <label>音质<select v-model="qualities[job.id]"><option value="unknown">未评价</option><option value="clear">清晰</option><option value="stuttering">卡顿</option><option value="quiet">音量小</option><option value="distorted">失真</option></select></label>
          <label>现象备注<input v-model="notes[job.id]" type="text" maxlength="1000" placeholder="如只听到前半句、尾音丢失" /></label>
          <el-button :disabled="busy" @click="confirmHearing(job, true, true)">完整听到</el-button>
          <el-button :disabled="busy" @click="confirmHearing(job, true, false)">听到但不完整</el-button>
          <el-button :disabled="busy" @click="confirmHearing(job, false)">未听到</el-button>
        </div>
      </article>
    </section>
  </div>
</template>

<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue'
import AdminPageHeader from '../components/AdminPageHeader.vue'
import { apiClient as api } from '../utils/api'
import { voiceEvents, voiceJobStatus, formatVoiceMs, canConfirmVoice, voiceConclusion, voiceNetworkConclusion, voiceTransportFacts, voiceReasonLabel } from '../utils/voiceLab'
import { triggerBlobDownload } from '../utils/fileDownload'

const devices = ref([]), deviceId = ref(''), target = ref('camera_speaker'), confirmed = ref(false)
const reminders = ref(false), interval = ref(60), busy = ref(false), error = ref('')
const session = ref(null), capability = ref(null), measured = ref({}), qualities = ref({}), notes = ref({})
let timer, disposed = false
const endpoint = () => `/voice-lab/sessions/${session.value.id}`
const eventLabel = (key) => voiceEvents.find(e => e.key === key)?.label || key
const errorLabel = (key) => ({ voice_disabled:'语音未启用', camera_delivery_blocked:'设备语音链路不支持', voice_delivery_failed:'语音生成或发送失败', invalid_audio_asset:'音频生成结果无效' })[key] || key

async function operation(action) {
  if (busy.value) return
  busy.value = true; error.value = ''
  try { await action() } catch (e) { error.value = typeof e.response?.data?.detail === 'string' ? e.response.data.detail : '请求失败，请检查服务状态' }
  finally { busy.value = false }
}
async function preflight() {
  await operation(async () => { const {data} = await api.get('/config/voice/preflight', { params:{elevator_id:deviceId.value}, timeout:5000 }); capability.value = data })
}
async function createSession() {
  await operation(async () => {
    const {data} = await api.post('/voice-lab/sessions', {elevator_id:deviceId.value, target:target.value,
      confirmed_test_device:confirmed.value, reminders:reminders.value, reminder_interval:interval.value})
    session.value = data
    if (disposed) { void api.delete(endpoint()).catch(() => {}); return }
    schedulePoll()
  })
}
async function trigger(event, prepare = false) {
  await operation(async () => { const {data} = await api.post(endpoint()+'/events', {event, prepare}); session.value = data })
}
async function prepare() {
  await operation(async () => {
    for (const event of ['trap_alarm','comfort','door_block','trap_reminder','smoking']) {
      const {data} = await api.post(endpoint()+'/events', {event, prepare:true}); session.value = data
    }
  })
}
async function stop() {
  await operation(async () => { const {data} = await api.delete(endpoint()); session.value = data })
}
async function confirmHearing(job, heard, complete = false) {
  const raw = measured.value[job.id]
  const value = raw === '' || raw == null ? null : Number(raw)
  if (value != null && (!Number.isFinite(value) || value < 0 || value > 120000)) { error.value='首声延迟须在0～120000毫秒之间'; return }
  await operation(async () => { const {data} = await api.post(endpoint()+`/jobs/${job.id}/audible`, {heard, first_audio_ms:value,
    playback_complete:complete, quality:qualities.value[job.id] || 'unknown', note:notes.value[job.id] || ''}); session.value=data })
}
function exportResult() {
  triggerBlobDownload({blob:new Blob([JSON.stringify({exported_at:new Date().toISOString(),...session.value},null,2)],{type:'application/json'}),filename:`voice-test-${session.value.id}.json`})
}
function schedulePoll() {
  clearTimeout(timer)
  if (disposed) return
  timer = setTimeout(async () => {
    try { if (!busy.value && session.value) { const {data} = await api.get(endpoint(), {timeout:3000}); if (!disposed && !busy.value) session.value=data } }
    catch (e) { if (!disposed) error.value = e.response?.status === 404 ? '会话不存在或服务已重启，请重新创建会话' : '状态刷新失败，可重试或停止测试' }
    finally { schedulePoll() }
  }, 750)
}
onMounted(async () => { try { const {data}=await api.get('/elevators'); devices.value=data } catch { error.value='设备列表读取失败' } })
onBeforeUnmount(() => { disposed=true; clearTimeout(timer); if(session.value?.active) void api.delete(endpoint()).catch(()=>{}) })
</script>

<style scoped>
.voice-lab{display:grid;gap:20px;max-width:1220px;margin:0 auto;padding:24px;color:var(--admin-text,#21334c)}
.lab-panel{border:1px solid var(--el-border-color,#dce5ef);border-radius:10px;padding:24px;background:var(--el-bg-color,#fff);min-width:0}
h2{font-size:19px;margin:0 0 16px}.lab-panel p{line-height:1.75;color:var(--admin-text-soft,#51627a)}
.lab-notice{background:var(--el-fill-color-light,#eaf3ff);border-left:4px solid var(--el-color-primary,#2872d5);padding:16px;line-height:1.7}.lab-notice strong{margin-right:12px}
.lab-fields,.lab-buttons{display:flex;flex-wrap:wrap;gap:14px;align-items:center;margin:14px 0}
label{display:grid;gap:8px;font-size:14px}select,input[type=number]{background:var(--el-bg-color,#fff);color:inherit;border:1px solid var(--el-border-color,#c5d3e2);border-radius:5px;padding:10px;max-width:100%;min-height:40px}
select{min-width:260px}.lab-check{display:flex;align-items:center;gap:8px}.lab-error{color:var(--el-color-danger,#bc3636)!important}.lab-result{padding:10px;background:var(--el-fill-color-light,#f0f5fb)}
.lab-job{border-top:1px solid var(--el-border-color,#dce5ef);padding:20px 0}.lab-job-heading{display:flex;justify-content:space-between;gap:14px;flex-wrap:wrap}
.lab-job-heading span{color:var(--el-color-primary,#2268b4)}.lab-timings{display:flex;flex-wrap:wrap;gap:24px}.lab-timings dt{font-size:13px;color:var(--admin-text-soft,#62758e)}.lab-timings dd{margin:8px 0;font-weight:600}
@media(max-width:700px){.voice-lab{padding:12px}.lab-panel{padding:16px}select{min-width:0;width:100%}.lab-fields>label{width:100%}.lab-buttons .el-button{margin-left:0}}
</style>
