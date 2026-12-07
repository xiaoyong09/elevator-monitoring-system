<template>
  <section class="smoking-panel">
    <div class="smoking-heading"><h2>疑似吸烟识别与提示（试点）</h2><el-button :loading="loading" @click="refresh">刷新记录</el-button></div>
    <p>先静默复核，再开启自动提示。仅记录疑似吸烟，不生成困人报警、工单或微信消息。摄像机无喇叭时只能静默记录。</p>
    <p v-if="error" role="alert" class="smoking-error">{{ error }}</p>
    <template v-if="status">
      <div class="smoking-facts">
        <span>专用模型：{{ status.model.available ? '文件已准备，待本机位验证' : '未准备' }}</span>
        <span>运行状态：{{ smokingStateLabel(status.runtime.state) }}</span>
        <span v-if="status.runtime.last_inference_ms != null">最近推理：{{ status.runtime.last_inference_ms }} ms</span>
      </div>
      <p>当前使用同路视频，最低640×360，建议清晰720P或1080P；人员原图高度至少120像素。识别最多处理3名人员，超出部分不保证覆盖。模型未验证电子烟。</p>
      <div class="smoking-form">
        <label>工作模式<select v-model="form.mode"><option value="off">关闭</option><option value="observe">静默观察与留证</option><option value="voice">确认后自动语音提示</option></select></label>
        <label>模型路径（留空使用已准备模型）<input v-model.trim="form.model_path" placeholder="后端电脑上的兼容ONNX路径" /></label>
        <label>候选置信度<input v-model.number="form.confidence" type="number" min="0.3" max="0.99" step="0.05" /></label>
        <label>采样间隔（秒）<input v-model.number="form.interval_seconds" type="number" min="1" max="5" step="0.5" /></label>
        <label>连续确认时间（秒）<input v-model.number="form.confirm_seconds" type="number" min="2" max="10" /></label>
        <label>最少独立观测数<input v-model.number="form.min_samples" type="number" min="3" max="10" /></label>
        <label>重复提示冷却（秒）<input v-model.number="form.cooldown_seconds" type="number" min="30" max="3600" /></label>
      </div>
      <label class="smoking-check"><input v-model="form.field_validated" type="checkbox" /> 已完成本机位吸烟与喝水、吃东西、打电话等对照复核，并确认设备实际播音可用</label>
      <div class="smoking-actions"><el-button type="primary" :loading="saving" @click="save">保存吸烟提示设置</el-button><el-button @click="$router.push('/voice-lab')">办公室模拟语音测试</el-button></div>
      <p>困人和门异常语音优先；吸烟提示超时取消，不延后补播。模型确认、排队、设备发送与实际首声需分别验证。办公室模拟只能证明语音链路，不证明吸烟识别准确率。</p>
      <h3>最近疑似吸烟记录</h3>
      <p v-if="!events.length">暂无记录。未检出不代表没有吸烟。</p>
      <article v-for="event in events" :key="event.id" class="smoking-event">
        <div><strong>{{ event.occurred_at }} · 疑似吸烟</strong><p>采集帧 {{ event.sample.frame_id }} · 连续 {{ event.observation_count }} 次 · {{ event.mode === 'voice' ? '自动提示模式' : '静默观察' }}</p></div>
        <a v-if="event.image_available" :href="imageUrl(event.id)" target="_blank" rel="noopener"><img :src="imageUrl(event.id)" alt="该次疑似吸烟事件的原始采集帧" loading="lazy" /></a>
        <p>语音：{{ smokingVoiceLabel(event.voice) }} · 人工复核：{{ verdictLabel(event.feedback) }}</p>
        <div class="smoking-actions"><el-button :disabled="saving" @click="feedback(event, 'true_positive')">确认吸烟</el-button><el-button :disabled="saving" @click="feedback(event, 'false_positive')">标记误报</el-button><el-button :disabled="saving" @click="feedback(event, 'uncertain')">证据不足</el-button></div>
      </article>
      <p>原图和记录最多保留7天、500条或100MB；先到限额先清理。本轮为开发试点，尚无本机位准确率结论。</p>
    </template>
  </section>
</template>

<script setup>
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { apiClient as api } from '../utils/api'
import { smokingStateLabel, smokingVoiceLabel, verdictLabel } from '../utils/smoking'
const props = defineProps({ elevatorId: { type: String, required: true } })
const status = ref(null), form = ref({}), events = ref([]), error = ref(''), loading = ref(false), saving = ref(false)
let timer, disposed = false
const base = () => `/elevators/${encodeURIComponent(props.elevatorId)}/smoking`
const imageUrl = id => `/api${base()}/events/${encodeURIComponent(id)}/image`
async function refresh() {
  loading.value = true
  try {
    const [current, history] = await Promise.all([api.get(base()), api.get(base()+'/events')])
    if (disposed) return
    if (!status.value) form.value = { ...current.data.settings }
    status.value = current.data; events.value = history.data.items
    error.value = ''
  } catch { if (!disposed) error.value = '吸烟识别状态读取失败，请检查后端版本或重试。' }
  finally { loading.value = false }
}
async function save() {
  saving.value = true; error.value = ''
  try {
    const {data} = await api.put(base()+'/settings', form.value)
    status.value = data; form.value = { ...data.settings }
  } catch (e) { error.value = typeof e.response?.data?.detail === 'string' ? e.response.data.detail : '设置未保存，请检查参数及自动播音前的复核确认。' }
  finally { saving.value = false }
}
async function feedback(event, verdict) {
  saving.value = true
  try { await api.post(base()+`/events/${event.id}/feedback`, {verdict}); await refresh() }
  catch { error.value = '复核结果未保存，请重试。' }
  finally { saving.value = false }
}
function poll() { timer = setTimeout(async () => { if (!saving.value) await refresh(); if (!disposed) poll() }, 10000) }
onMounted(async () => { await refresh(); if (!disposed) poll() })
onBeforeUnmount(() => { disposed = true; clearTimeout(timer) })
</script>

<style scoped>
.smoking-panel {
  padding: var(--space-5, 20px);
  border: 1px solid var(--admin-line, #2a3b4e);
  border-radius: var(--radius-md, 8px);
  background: var(--admin-surface, #162230);
  box-shadow: var(--admin-shadow-sm, 0 2px 8px rgba(0, 0, 0, 0.16));
  color: var(--admin-text, #edf5fb);
  margin-bottom: 20px;
}

.smoking-panel p {
  line-height: 1.75;
  color: var(--admin-text-soft, #bdcbd8);
  font-size: 13px;
}

.smoking-panel h3 {
  margin: 20px 0 10px;
  font-size: 14px;
  font-weight: 700;
  color: var(--admin-text, #edf5fb);
}

.smoking-heading,
.smoking-facts,
.smoking-actions {
  display: flex;
  gap: 12px;
  align-items: center;
  flex-wrap: wrap;
}

.smoking-heading {
  justify-content: space-between;
  padding-bottom: 12px;
  margin-bottom: 12px;
  border-bottom: 1px solid var(--admin-line-soft, #1f2e3f);
}

.smoking-heading h2 {
  font-size: 16px;
  font-weight: 700;
  color: var(--admin-text, #edf5fb);
}

.smoking-facts {
  margin: 12px 0;
}

.smoking-facts span {
  display: inline-flex;
  align-items: center;
  min-height: 28px;
  padding: 0 10px;
  border: 1px solid var(--admin-line, #2a3b4e);
  border-radius: var(--radius-full, 999px);
  background: var(--admin-surface-raised, #1b2938);
  color: var(--admin-text-soft, #bdcbd8);
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.smoking-form {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 16px;
  margin: 18px 0;
}

.smoking-form label {
  display: grid;
  gap: 7px;
  font-size: 13px;
  font-weight: 600;
  color: var(--admin-text-soft, #bdcbd8);
}

.smoking-form input,
.smoking-form select {
  min-height: 38px;
  padding: 8px 10px;
  background: var(--admin-surface-raised, #1b2938);
  border: 1px solid var(--admin-line, #2a3b4e);
  border-radius: var(--radius-base, 6px);
  color: var(--admin-text, #edf5fb);
  width: 100%;
  box-sizing: border-box;
  outline: none;
  transition: border-color var(--duration-fast, 120ms) ease, box-shadow var(--duration-fast, 120ms) ease;
}

.smoking-form input:focus,
.smoking-form select:focus {
  border-color: var(--admin-accent, #20b8c7);
  box-shadow: var(--admin-shadow-glow, 0 0 0 3px rgba(32, 184, 199, 0.14));
}

.smoking-check {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  line-height: 1.75;
  margin: 16px 0;
  font-size: 13px;
  color: var(--admin-text-soft, #bdcbd8);
  cursor: pointer;
}

.smoking-check input {
  width: 16px;
  height: 16px;
  margin-top: 4px;
  accent-color: var(--admin-accent, #20b8c7);
}

.smoking-event {
  margin-top: 12px;
  padding: 16px;
  border: 1px solid var(--admin-line, #2a3b4e);
  border-radius: var(--radius-md, 8px);
  background: var(--admin-surface-raised, #1b2938);
  display: grid;
  gap: 10px;
}

.smoking-event strong {
  color: var(--admin-text, #edf5fb);
  font-size: 14px;
}

.smoking-event img {
  max-width: 100%;
  width: 420px;
  height: auto;
  border-radius: var(--radius-base, 6px);
  border: 1px solid var(--admin-line, #2a3b4e);
}

.smoking-error {
  padding: 10px 14px;
  margin: 10px 0;
  border: 1px solid color-mix(in srgb, var(--admin-red, #f16b78) 40%, var(--admin-line, #2a3b4e));
  border-radius: var(--radius-base, 6px);
  background: var(--admin-red-soft, rgba(241, 107, 120, 0.14));
  color: var(--admin-red, #f16b78) !important;
}
</style>
