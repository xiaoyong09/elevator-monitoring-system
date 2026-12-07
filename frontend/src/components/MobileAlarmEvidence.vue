<template>
  <section class="mobile-evidence" aria-label="报警现场图片">
    <div class="evidence-heading"><h3>报警现场图片</h3><button type="button" :disabled="refreshing" @click="refresh(true)">{{ refreshing ? '更新中…' : '刷新图片' }}</button></div>
    <p class="evidence-status" role="status">{{ status.label }}</p>
    <p v-if="status.description" class="evidence-note">{{ status.description }}</p>
    <p v-if="refreshError" class="evidence-error" role="alert">{{ refreshError }}</p>
    <p class="evidence-note">报警发生：{{ evidenceTime(evidence?.event_at) }}。以下为该次报警留存画面。</p>
    <div class="evidence-images">
      <figure v-for="item in evidence?.images || []" :key="`${alarmId}:${item.index}:${item.revision}`" :class="{ 'evidence-primary': item.kind === 'trigger' }">
        <button v-if="item.available && !imageErrors[item.index] && imageUrl(item)" class="image-button" type="button" :aria-label="`放大${evidenceImageLabel(item)}${item.index + 1}`" @click="open(item)">
          <img :src="imageUrl(item)" :alt="`${evidenceImageLabel(item)}${item.index + 1}`" @error="markError(item)" />
          <span>点击放大</span>
        </button>
        <div v-else class="image-unavailable"><p>{{ item.available ? '图片暂时加载失败' : '此张图片文件不可用' }}</p><button type="button" @click="retryImage(item)">重试加载</button></div>
        <figcaption><strong>{{ evidenceImageLabel(item) }}</strong><span>画面采集：{{ evidenceTime(item.captured_at) }}</span><span>{{ evidenceAlignment(item) }}</span></figcaption>
      </figure>
    </div>
    <dialog ref="viewer" class="evidence-viewer" @close="selected = null" @click="dismissBackdrop">
      <template v-if="selected"><header><strong>{{ evidenceImageLabel(selected) }}</strong><button type="button" @click="close">关闭大图</button></header><img :src="imageUrl(selected)" :alt="`${evidenceImageLabel(selected)}大图`" @error="markError(selected)" /><p>画面采集：{{ evidenceTime(selected.captured_at) }}</p><p>{{ evidenceAlignment(selected) }}</p><p v-if="imageErrors[selected.index]" role="alert">大图暂时加载失败，请关闭后重试。</p></template>
    </dialog>
  </section>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { mobileApi, staffError } from '../utils/mobileApi'
import { evidenceStatus, evidenceImageLabel, evidenceAlignment, evidenceImageUrl, evidenceTime } from '../utils/mobileEvidence'
const props = defineProps({ alarmId: { type: String, required: true }, initialEvidence: { type: Object, default: null } })
const emit = defineEmits(['access-lost'])
const evidence = ref(props.initialEvidence), refreshing = ref(false), refreshError = ref(''), imageErrors = ref({}), retries = ref({}), selected = ref(null), viewer = ref(null)
const status = computed(() => evidenceStatus(evidence.value || {}))
let timer, disposed = false, version = 0
function imageUrl(item) { return evidenceImageUrl(item, retries.value[item.index] || 0) }
function apply(data) {
  const previous = evidence.value
  for (const item of data?.images || []) {
    const before = previous?.images?.find(old => old.index === item.index)
    if (!before || before.revision !== item.revision) { delete imageErrors.value[item.index]; delete retries.value[item.index] }
  }
  evidence.value = data
}
watch(() => props.initialEvidence, data => { if (data && !refreshing.value) apply(data) })
function schedule() {
  clearTimeout(timer)
  if (!disposed) timer = setTimeout(() => { if (!document.hidden) refresh(); else schedule() }, evidence.value?.status === 'pending' ? 3000 : 10000)
}
async function refresh(retry = false) {
  if (disposed || refreshing.value || document.hidden) return
  const stamp = ++version
  refreshing.value = true
  try {
    const { data } = await mobileApi.get(`/alarms/${encodeURIComponent(props.alarmId)}/evidence`)
    if (disposed || stamp !== version) return
    apply(data); refreshError.value = ''
    if (retry) {
      for (const item of data.images || []) {
        if (item.available && imageErrors.value[item.index]) { retries.value[item.index] = (retries.value[item.index] || 0) + 1; delete imageErrors.value[item.index] }
      }
    }
  } catch (error) {
    if (disposed || stamp !== version) return
    if ([401, 403, 404].includes(error.response?.status)) {
      evidence.value = null; close(); emit('access-lost', error)
    } else refreshError.value = staffError(error)
  } finally { if (!disposed && stamp === version) { refreshing.value = false; schedule() } }
}
function markError(item) { imageErrors.value[item.index] = true }
function retryImage(item) { retries.value[item.index] = (retries.value[item.index] || 0) + 1; delete imageErrors.value[item.index]; refresh() }
async function open(item) { selected.value = item; await nextTick(); viewer.value?.showModal() }
function close() { viewer.value?.close(); selected.value = null }
function dismissBackdrop(event) { if (event.target === viewer.value) close() }
function visible() { if (!document.hidden) refresh(); else clearTimeout(timer) }
onMounted(() => { schedule(); document.addEventListener('visibilitychange', visible) })
onUnmounted(() => { disposed = true; version++; clearTimeout(timer); close(); document.removeEventListener('visibilitychange', visible) })
</script>

<style scoped>
.mobile-evidence {
  border-top: 1px solid var(--admin-line-soft);
  border-bottom: 1px solid var(--admin-line-soft);
  padding: 16px 0;
  margin: 18px 0;
}

.evidence-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.evidence-heading h3 {
  font-size: 16px;
  font-weight: 700;
  margin: 0;
  padding-left: 10px;
  border-left: 3px solid var(--admin-accent);
  color: var(--admin-text);
}

.mobile-evidence button {
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  border: 1px solid var(--admin-line-strong);
  border-radius: var(--radius-base);
  background: linear-gradient(180deg, var(--admin-surface-raised), var(--admin-surface));
  color: var(--admin-text-soft);
  padding: 7px 11px;
  cursor: pointer;
  transition: border-color var(--duration-fast), color var(--duration-fast);
}

.mobile-evidence button:hover:not(:disabled) {
  border-color: var(--admin-accent);
  color: var(--admin-accent);
}

.mobile-evidence button:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}

.evidence-status {
  font-weight: 600;
  color: var(--admin-accent);
  font-size: 13px;
  margin: 8px 0 4px;
}

.evidence-note {
  font-size: 12px;
  color: var(--admin-muted);
  line-height: 1.7;
}

.evidence-images {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 14px;
}

.evidence-images figure {
  margin: 0;
  min-width: 0;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base);
  background: var(--admin-surface-raised);
  overflow: hidden;
}

.evidence-images figure.evidence-primary {
  grid-column: 1 / -1;
  border-color: var(--admin-accent);
}

.mobile-evidence .image-button {
  display: block;
  width: 100%;
  padding: 0;
  border: 0;
  background: var(--admin-bg);
  color: var(--admin-text-soft);
  border-radius: 0;
}

.image-button img {
  display: block;
  width: 100%;
  max-height: 320px;
  object-fit: contain;
  aspect-ratio: 4/3;
}

.image-button span {
  display: block;
  font-size: 12px;
  padding: 6px;
  color: var(--admin-accent);
  background: var(--admin-inset);
  border-top: 1px solid var(--admin-line-soft);
}

.evidence-images figcaption {
  padding: 10px 12px;
}

.evidence-images figcaption strong {
  font-size: 13px;
  color: var(--admin-text);
}

.evidence-images figcaption span {
  display: block;
  font-size: 11px;
  color: var(--admin-muted);
  line-height: 1.7;
  overflow-wrap: anywhere;
  font-variant-numeric: tabular-nums;
}

.image-unavailable {
  background: var(--admin-inset);
  color: var(--admin-muted);
  text-align: center;
  padding: 18px 8px;
  font-size: 12px;
}

.evidence-error {
  font-size: 13px;
  color: var(--admin-red);
  font-weight: 600;
}

.evidence-viewer {
  position: fixed;
  inset: 0;
  margin: auto;
  width: min(94vw, 1000px);
  max-height: 94dvh;
  box-sizing: border-box;
  border: 1px solid var(--admin-line);
  border-top: 3px solid var(--admin-accent);
  border-radius: var(--radius-md);
  background: var(--admin-surface);
  color: var(--admin-text);
  padding: 16px;
  overflow: auto;
  box-shadow: var(--admin-shadow-lg);
}

.evidence-viewer::backdrop {
  background: rgba(8, 9, 11, 0.84);
}

.evidence-viewer header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 14px;
  margin-bottom: 14px;
}

.evidence-viewer img {
  display: block;
  width: 100%;
  max-height: 72dvh;
  object-fit: contain;
  background: var(--admin-bg);
  border-radius: var(--radius-sm);
}

.evidence-viewer p {
  font-size: 13px;
  margin: 6px 0;
  color: var(--admin-muted);
}

@media (max-width: 420px) {
  .evidence-images {
    grid-template-columns: 1fr;
  }

  .evidence-viewer {
    padding: 12px;
  }
}
</style>
