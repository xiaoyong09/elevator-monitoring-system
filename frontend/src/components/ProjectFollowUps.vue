<template>
  <section class="project-followups" :class="{ 'followups-mobile': !desktop }" aria-label="项目报警跟进">
    <header><div><h3>报警跟进</h3><p>优先查看紧急报警、已确认未接单、发送异常及需要转派的任务。</p></div><button type="button" :disabled="loading" @click="load()">刷新跟进</button></header>
    <p v-if="error" role="alert" class="followup-error">{{ error }}</p>
    <div class="followup-counts"><span>待接单 {{ counts.pending || 0 }}</span><span>处理中 {{ counts.handling || 0 }}</span><span>待复核 {{ counts.resolved || 0 }}</span></div>
    <div class="followup-filters"><label>处置阶段<select v-model="status" @change="reset"><option value="pending">待接单</option><option value="handling">处理中</option><option value="resolved">待复核</option></select></label><label>报警优先级<select v-model="priority" @change="reset"><option value="">全部</option><option value="p1">P1紧急</option><option value="p2">P2重要</option><option value="p3">P3一般</option></select></label></div>
    <article v-for="item in items" :key="item.id" class="followup-card" :class="{ attention: item.needs_manual_attention }">
      <div class="followup-heading"><strong>{{ item.priority_label }} · {{ item.elevator_name }}</strong><a v-if="desktop" :href="`/m?alarm=${encodeURIComponent(item.id)}`" target="_blank" rel="noopener">查看并跟进 ↗</a><button v-else type="button" @click="$emit('open-alarm', item.id)">查看任务</button></div>
      <p>发生：{{ String(item.occurred_at).replace('T', ' ').slice(0, 19) }}<span v-if="item.claimant_name"> · 接单人：{{ item.claimant_name }}</span></p>
      <div class="followup-flags"><span v-for="flag in item.flags" :key="flag">{{ followupLabels[flag] || flag }}</span></div>
      <p><template v-if="!item.flags.includes(item.receipt_progress)">{{ receiptProgressLabels[item.receipt_progress] || '接收状态待核查' }} · </template>确认记录 {{ item.confirmed_count }} 人 / 当前需确认 {{ item.required_count }} 人</p>
      <p v-if="item.next_reminder_at">下一次催确认计划：{{ notificationTime(item.next_reminder_at) }}</p>
    </article>
    <p v-if="!items.length && !loading" class="followup-empty">当前筛选下没有待跟进记录</p>
    <button v-if="nextCursor" type="button" :disabled="loading" @click="load(true)">加载更多</button>
    <small>按优先级、发生时间排列；每15秒更新首页。消息平台接收、人员确认、接单分别记录。</small>
  </section>
</template>

<script setup>
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { apiClient } from '../utils/api'
import { mobileApi, staffError, createScopeGate } from '../utils/mobileApi'
import { followupLabels, receiptProgressLabels, notificationTime } from '../utils/projectNotifications'
const props = defineProps({ projectId: { type: String, required: true }, desktop: Boolean })
const emit = defineEmits(['open-alarm', 'access-lost'])
const items = ref([]), counts = ref({}), status = ref('pending'), priority = ref(''), nextCursor = ref(''), loading = ref(false), error = ref('')
const gate = createScopeGate()
let timer, disposed = false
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
.followups-mobile{--el-fill-color:#e6edf3;--el-fill-color-light:#e4eef2;--el-border-color:#cbd8e2;color:#182d40;color-scheme:light}
.project-followups{font:14px/1.65 system-ui,sans-serif;color:inherit}.project-followups header,.followup-heading{display:flex;align-items:center;justify-content:space-between;gap:12px}.project-followups h3{margin:0;font-size:18px}.project-followups p{margin:6px 0}.project-followups button,.project-followups select{font:inherit;background:var(--el-fill-color,#e6edf3);color:inherit;border:1px solid var(--el-border-color,#cbd8e2);border-radius:7px;padding:7px 10px;cursor:pointer}.project-followups button:disabled{opacity:.5}.followup-counts,.followup-flags,.followup-filters{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0}.followup-counts>span,.followup-flags>span{padding:3px 9px;border-radius:6px;background:var(--el-fill-color-light,#e4eef2)}.followup-filters label{min-width:125px;flex:1}.followup-filters select{display:block;width:100%;margin-top:5px}.followup-card{padding:14px;border:1px solid var(--el-border-color,#d3dfe7);border-radius:10px;margin:12px 0}.followup-card.attention{border-left:4px solid #cd7844}.followup-heading{align-items:start}.followup-heading a{color:#168299}.followup-flags{font-size:12px;margin:8px 0}.followup-card p,.project-followups small{font-size:12px;opacity:.85}.project-followups small{display:block;margin-top:16px}.followup-error{color:#c64030}.followup-empty{text-align:center;padding:20px}.followup-heading strong{overflow-wrap:anywhere}.followup-heading button,.followup-heading a{flex-shrink:0}
</style>
