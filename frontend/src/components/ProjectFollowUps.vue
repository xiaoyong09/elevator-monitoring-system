<template>
  <section class="project-followups" :class="{ 'followups-mobile': !desktop }" aria-label="项目报警跟进">
    <header class="pf-head">
      <div class="pf-head__copy">
        <h3>报警跟进</h3>
      </div>
      <button type="button" class="pf-refresh-btn" :disabled="loading" @click="load()">
        {{ loading ? '刷新中...' : '刷新跟进' }}
      </button>
    </header>

    <p v-if="error" role="alert" class="followup-error">{{ error }}</p>

    <div class="pf-toolbar">
      <div class="followup-counts" role="tablist" aria-label="处置阶段">
        <button
          v-for="stage in stages"
          :key="stage.value"
          type="button"
          role="tab"
          :aria-selected="status === stage.value"
          class="pf-stage-tab"
          :class="{ 'is-active': status === stage.value }"
          @click="selectStage(stage.value)"
        >
          <span>{{ stage.label }}</span>
          <b>{{ counts[stage.value] || 0 }}</b>
        </button>
      </div>

      <label class="pf-priority-filter">
        <span>报警优先级</span>
        <select v-model="priority" @change="reset">
          <option value="">全部</option>
          <option value="p1">P1紧急</option>
          <option value="p2">P2重要</option>
          <option value="p3">P3一般</option>
        </select>
      </label>
    </div>

    <div v-if="items.length" class="pf-list">
      <article v-for="item in items" :key="item.id" class="followup-card" :class="{ attention: item.needs_manual_attention }">
        <div class="followup-heading">
          <strong>{{ item.priority_label }} · {{ item.elevator_name }}</strong>
          <a v-if="desktop" :href="`/m?alarm=${encodeURIComponent(item.id)}`" target="_blank" rel="noopener">查看并跟进 ↗</a>
          <button v-else type="button" @click="$emit('open-alarm', item.id)">查看任务</button>
        </div>
        <p>发生：{{ String(item.occurred_at).replace('T', ' ').slice(0, 19) }}<span v-if="item.claimant_name"> · 接单人：{{ item.claimant_name }}</span></p>
        <div v-if="item.flags?.length" class="followup-flags">
          <span v-for="flag in item.flags" :key="flag">{{ followupLabels[flag] || flag }}</span>
        </div>
        <p>
          <template v-if="!item.flags.includes(item.receipt_progress)">{{ receiptProgressLabels[item.receipt_progress] || '接收状态待核查' }} · </template>
          确认记录 {{ item.confirmed_count }} 人 / 当前需确认 {{ item.required_count }} 人
        </p>
        <p v-if="item.next_reminder_at">下一次催确认计划：{{ notificationTime(item.next_reminder_at) }}</p>
      </article>
    </div>

    <div v-if="!items.length && !loading" class="followup-empty">
      <span>当前筛选下没有待跟进记录</span>
    </div>

    <button v-if="nextCursor" type="button" class="pf-load-more" :disabled="loading" @click="load(true)">
      加载更多
    </button>

    <footer class="pf-foot">
      <small>按优先级、发生时间排列；每 15 秒自动同步。消息平台接收、人员确认、接单分别记录。</small>
    </footer>
  </section>
</template>

<script setup>
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { apiClient } from '../utils/api'
import { mobileApi, staffError, createScopeGate } from '../utils/mobileApi'
import { followupLabels, receiptProgressLabels, notificationTime } from '../utils/projectNotifications'

const props = defineProps({ projectId: { type: String, required: true }, desktop: Boolean })
const emit = defineEmits(['open-alarm', 'access-lost'])

const stages = [
  { value: 'pending', label: '待接单' },
  { value: 'handling', label: '处理中' },
  { value: 'resolved', label: '待复核' },
]

const items = ref([]), counts = ref({}), status = ref('pending'), priority = ref(''), nextCursor = ref(''), loading = ref(false), error = ref('')
const gate = createScopeGate()
let timer, disposed = false

function selectStage(nextStatus) {
  if (status.value === nextStatus) return
  status.value = nextStatus
  reset()
}

function reset() { gate.reset(); items.value = []; counts.value = {}; nextCursor.value = ''; error.value = ''; loading.value = false; load() }
async function load(append = false) {
  if (!props.projectId || disposed) return
  const epoch = gate.reset(), project = props.projectId
  loading.value = true
  try {
    const client = props.desktop ? apiClient : mobileApi
    const { data } = await client.get(`${props.desktop ? '/access' : ''}/projects/${project}/follow-ups`, {
      params: { status: status.value, priority: priority.value, before: append === true ? nextCursor.value : '' },
    })
    if (!gate.matches(epoch) || disposed) return
    items.value = append === true ? [...items.value, ...data.items] : data.items; counts.value = data.counts; nextCursor.value = data.next_cursor; error.value = ''
  } catch (e) {
    if (!gate.matches(epoch) || disposed) return
    error.value = staffError(e)
    if ([401, 403, 404].includes(e.response?.status)) { items.value = []; counts.value = {}; emit('access-lost', e) }
  } finally { if (gate.matches(epoch)) loading.value = false }
}
function visible() { if (!document.hidden && !loading.value) load() }
watch(() => props.projectId, reset)
onMounted(() => { load(); timer = setInterval(visible, 15000); document.addEventListener('visibilitychange', visible) })
onUnmounted(() => { disposed = true; gate.reset(); clearInterval(timer); document.removeEventListener('visibilitychange', visible) })
</script>

<style scoped>
.project-followups {
  font: 14px/1.6 var(--admin-font-sans);
  color: var(--admin-text);
  padding: 20px 24px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md, 12px);
  background: var(--admin-surface);
  box-shadow: var(--admin-shadow-sm);
}

.project-followups.followups-mobile {
  padding: 16px;
}

.pf-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--admin-line-soft);
}

.pf-head__copy h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  line-height: 1.35;
  color: var(--admin-text);
}

.pf-head__copy p {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--admin-muted);
}

.pf-refresh-btn,
.pf-load-more,
.followup-heading button {
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  height: 34px;
  padding: 0 14px;
  background: var(--admin-surface);
  color: var(--admin-text-soft);
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base, 8px);
  cursor: pointer;
  white-space: nowrap;
  transition: border-color 140ms ease, color 140ms ease, background-color 140ms ease;
}

.pf-refresh-btn:hover:not(:disabled),
.pf-load-more:hover:not(:disabled),
.followup-heading button:hover:not(:disabled) {
  border-color: var(--admin-accent);
  color: var(--admin-accent);
  background: var(--admin-accent-soft);
}

.pf-refresh-btn:disabled,
.pf-load-more:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}

.pf-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px 16px;
  margin: 16px 0;
}

.followup-counts {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  padding: 4px;
  border: 1px solid var(--admin-line-soft);
  border-radius: 10px;
  background: var(--admin-inset);
}

.pf-stage-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 30px;
  padding: 0 12px;
  border: 1px solid transparent;
  border-radius: 7px;
  background: transparent;
  color: var(--admin-muted);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease, box-shadow 140ms ease;
}

.pf-stage-tab b {
  font-family: var(--admin-font-mono);
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  padding: 1px 6px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--admin-muted) 14%, transparent);
  color: var(--admin-text-soft);
}

.pf-stage-tab:hover {
  color: var(--admin-text);
}

.pf-stage-tab.is-active {
  background: var(--admin-surface);
  border-color: var(--admin-line);
  color: var(--admin-text);
  font-weight: 600;
  box-shadow: var(--admin-shadow-xs);
}

.pf-stage-tab.is-active b {
  background: var(--admin-accent-soft);
  color: var(--admin-accent);
}

.pf-priority-filter {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--admin-muted);
}

.pf-priority-filter span {
  white-space: nowrap;
}

.pf-priority-filter select {
  font: inherit;
  height: 36px;
  min-width: 140px;
  padding: 0 32px 0 12px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base, 8px);
  background-color: var(--admin-surface);
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 16 16' fill='none'%3E%3Cpath d='M4 6l4 4 4-4' stroke='%2364748b' stroke-width='1.75' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E");
  background-repeat: no-repeat;
  background-position: right 10px center;
  appearance: none;
  color: var(--admin-text);
  font-size: 13px;
  cursor: pointer;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}

.pf-priority-filter select:focus {
  outline: none;
  border-color: var(--admin-accent);
  box-shadow: var(--admin-shadow-glow);
}

.pf-list {
  display: grid;
  gap: 10px;
}

.followup-card {
  padding: 14px 16px;
  border: 1px solid var(--admin-line);
  border-radius: 10px;
  background: var(--admin-surface-raised);
  transition: border-color 140ms ease, box-shadow 140ms ease;
}

.followup-card:hover {
  border-color: var(--admin-line-strong);
  box-shadow: var(--admin-shadow-xs);
}

.followup-card.attention {
  border-left: 3px solid var(--admin-red);
  background: linear-gradient(90deg, var(--admin-red-soft) 0%, var(--admin-surface-raised) 32%);
}

.followup-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.followup-heading strong {
  overflow-wrap: anywhere;
  color: var(--admin-text);
  font-size: 14px;
  font-weight: 600;
}

.followup-heading a {
  flex-shrink: 0;
  color: var(--admin-accent);
  font-weight: 600;
  font-size: 13px;
  text-decoration: none;
}

.followup-heading a:hover {
  color: var(--admin-accent-hover);
  text-decoration: underline;
}

.followup-flags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 8px 0;
}

.followup-flags > span {
  padding: 2px 9px;
  border-radius: 999px;
  background: var(--admin-amber-soft);
  border: 1px solid color-mix(in srgb, var(--admin-amber) 35%, transparent);
  color: var(--admin-amber);
  font-size: 12px;
  font-weight: 600;
}

.followup-card p {
  margin: 6px 0 0;
  font-size: 12.5px;
  color: var(--admin-text-soft);
}

.followup-error {
  margin: 12px 0;
  padding: 10px 14px;
  border-radius: var(--radius-base, 8px);
  background: var(--admin-red-soft);
  border: 1px solid color-mix(in srgb, var(--admin-red) 40%, transparent);
  color: var(--admin-red);
  font-size: 13px;
  font-weight: 600;
}

.followup-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 76px;
  padding: 18px;
  border-radius: 10px;
  background: var(--admin-inset);
  color: var(--admin-muted);
  font-size: 13px;
}

.pf-load-more {
  margin-top: 12px;
}

.pf-foot {
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--admin-line-soft);
}

.pf-foot small {
  display: block;
  font-size: 12px;
  color: var(--admin-muted);
}

@media (max-width: 680px) {
  .project-followups {
    padding: 16px;
  }

  .pf-priority-filter {
    width: 100%;
    justify-content: space-between;
  }

  .pf-priority-filter select {
    flex: 1;
  }
}
</style>
