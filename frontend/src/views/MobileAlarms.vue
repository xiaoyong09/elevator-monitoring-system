<template>
  <main class="staff-app">
    <header class="staff-top"><div><small>电梯安全 · 移动值守</small><h1>{{ identity ? '项目报警中心' : '员工登录' }}</h1></div><button v-if="identity" class="quiet" @click="logout">退出</button></header>
    <p v-if="error" role="alert" class="staff-error">{{ error }}</p>
    <form v-if="!identity" class="staff-card login-card" @submit.prevent="login">
      <h2>使用独立员工账号</h2><p>账号由项目管理员开通。</p>
      <label>账号<input v-model.trim="credentials.username" autocomplete="username" required maxlength="64" /></label>
      <label>密码<input v-model="credentials.password" type="password" autocomplete="current-password" required maxlength="128" /></label>
      <button :disabled="busy">{{ busy ? '登录中…' : '登录' }}</button>
    </form>
    <template v-else>
      <section class="staff-project">
        <div class="staff-identity">{{ identity.display_name }} <span>{{ roleLabels[project?.role] || '未分配项目' }}</span></div>
        <label>当前项目<select v-model="projectId" @change="switchProject"><option v-for="p in projects" :key="p.id" :value="p.id">{{ p.name }}{{ p.is_test ? '（办公室测试）' : '' }}</option></select></label>
        <p v-if="!projects.length">暂未分配项目，请联系管理员。</p>
      </section>
      <template v-if="project">
        <nav class="staff-tabs" aria-label="手机端导航" :style="{ gridTemplateColumns: `repeat(${tabs.length}, 1fr)` }"><button v-for="t in tabs" :key="t.id" :class="{ selected: tab === t.id }" @click="changeTab(t.id)">{{ t.label }}</button></nav>
        <Transition name="panel-swap" mode="out-in">
          <section v-if="detail" :key="`detail:${detail.id}`" class="staff-card detail-card">
          <button class="quiet back" @click="detail = null">← 返回列表</button>
          <div class="staff-row"><span class="staff-tag">{{ alarmLabels[detail.alarm_type] || '异常报警' }}</span><span>{{ caseLabels[detail.case_state] }}</span></div>
          <p class="staff-priority" :class="`priority-${detail.priority}`">{{ detail.priority_label }}</p>
          <p v-if="detail.is_simulation" class="staff-muted">办公室模拟记录 · 未触发摄像机、语音或真实推送</p>
          <h2>{{ detail.elevator_name }}</h2><p>{{ detail.location || '未填写位置' }}</p><p>发生时间：{{ time(detail.occurred_at) }}</p>
          <p>{{ detail.description }}</p><p v-if="detail.handler">处理人员：{{ detail.handler }}</p>
          <p v-if="detail.handle_note">处理记录：{{ detail.handle_note }}</p>
          <section v-if="detail.receipt" class="staff-receipt" aria-label="报警接收确认">
            <h3>接收确认</h3><p>{{ detail.receipt.complete ? '已满足接收确认要求' : '等待人员确认收到' }} · {{ detail.receipt.ack_mode === 'all' ? '全部接收人确认' : '任意一人确认' }}</p>
            <p class="staff-muted">确认收到只记录消息已知悉，仍需接单处理。</p>
            <button v-if="!detail.receipt.my_confirmed && project.role !== 'viewer'" :disabled="busy || loading" @click="confirmReceived">确认收到</button><p v-else-if="detail.receipt.my_confirmed">您已确认收到</p>
            <p v-for="record in detail.receipt.confirmations" :key="record.user_id" class="staff-muted">{{ record.actor_name }} · {{ receiptTime(record.confirmed_at) }} · {{ record.source === 'accept' ? '接单时确认' : '确认收到' }}</p>
            <p class="staff-muted">{{ receiptProgressLabels[detail.receipt.progress] || '接收状态待核查' }}</p>
            <details v-if="detail.receipt.recipients.length"><summary>接收人员（{{ detail.receipt.required_count }}人需确认）</summary><p v-for="recipient in detail.receipt.recipients" :key="recipient.user_id" class="staff-muted">{{ recipient.display_name }}：{{ receiptProgressLabels[recipient.state] || '状态待核查' }}<span v-if="recipient.next_reminder_at"> · 计划 {{ receiptTime(recipient.next_reminder_at) }}</span></p></details>
            <p v-if="detail.receipt.reminders_active" class="staff-muted">平台接收后{{ detail.receipt.ack_timeout_seconds }}秒仍未满足确认要求时提醒；后续间隔{{ detail.receipt.repeat_interval_seconds }}秒，每人最多再提醒{{ detail.receipt.max_repeats }}次。</p>
            <p v-if="!detail.receipt.rule_snapshotted" class="staff-muted">此历史记录未启用自动催确认，请人工跟进。</p>
          </section>
          <MobileAlarmEvidence :key="detail.id" :alarm-id="detail.id" :initial-evidence="detail.evidence" @access-lost="evidenceAccessLost" />
          <video v-if="detail.video?.success" :key="detail.id" controls preload="none" :src="mediaUrl(detail.id, 'video')" />
          <ol class="staff-timeline"><li v-for="(event, i) in detail.timeline" :key="i"><strong>{{ actionLabels[event.action] }} · {{ event.actor_name }}</strong><small>{{ time(event.at) }}</small><p v-if="event.target_name">转给：{{ event.target_name }}</p><p v-if="event.note">{{ event.note }}</p></li></ol>
          <section v-if="project.role === 'manager' && ['accepted', 'arrived'].includes(detail.case_state)" class="staff-receipt" aria-label="任务转派"><button v-if="!transferOpen" :disabled="busy || loading" @click="loadTransferCandidates">转派任务</button><form v-else @submit.prevent="transferTask"><p>转派后新人员需要重新确认到场；原操作记录保留。</p><label>接收人员<select v-model="transferTarget" required><option value="">请选择</option><option v-for="person in transferCandidates" :key="person.id" :value="person.id">{{ person.display_name }}{{ person.on_duty ? '（当班）' : '（非当班）' }}</option></select></label><label>转派原因<textarea v-model.trim="transferNote" required maxlength="2000" rows="3" /></label><button :disabled="busy">确认转派</button><button type="button" class="quiet" @click="transferOpen = false">取消</button></form></section>
          <form v-if="actions.length" class="staff-actions" @submit.prevent="act(actions[0])"><label v-if="['resolve', 'close'].includes(actions[0])">{{ actions[0] === 'close' ? '复核意见' : '处理结果' }}<textarea v-model="note" required maxlength="2000" rows="3" /></label><button :disabled="busy">{{ busy ? '提交中…' : actionLabels[actions[0]] }}</button></form>
          <p v-else class="staff-muted">{{ project.role === 'viewer' ? '当前账号可查看报警。' : detail.case_state === 'resolved' ? '等待项目主管复核。' : detail.case_state === 'closed' ? '此报警已完成处置。' : '请由接单人员或项目主管继续处理。' }}</p>
        </section>
          <div v-else :key="`tab:${tab}`" class="staff-tab-pane">
          <div v-if="tab !== 'followups'" class="staff-summary"><div><b>{{ counts.pending || 0 }}</b><span>待接单</span></div><div><b>{{ counts.handling || 0 }}</b><span>处理中</span></div><div><b>{{ counts.resolved || 0 }}</b><span>待复核</span></div></div>
          <div v-if="tab !== 'followups'" class="staff-row staff-filter"><label v-if="['alarms', 'mine'].includes(tab)">状态<select v-model="filter" @change="changeFilter"><option value="">全部</option><option value="pending">待接单</option><option value="handling">处理中</option><option value="resolved">待复核</option><option value="closed">已关闭</option></select></label><span>{{ updatedAt ? `更新于 ${updatedAt}` : '正在读取…' }}</span><button class="quiet" :disabled="loading" @click="reload()">刷新</button></div>
          <template v-if="['alarms', 'mine'].includes(tab)"><button v-for="item in alarms" :key="item.id" class="staff-card alarm-row" @click="openAlarm(item.id)"><div class="staff-row"><span class="staff-tag" :class="{ urgent: item.alarm_type === 'trap' || item.alarm_type === 'ebike' }">{{ item.priority_label }} · {{ alarmLabels[item.alarm_type] || '异常报警' }}</span><span>{{ caseLabels[item.case_state] }}</span></div><h2>{{ item.elevator_name }}</h2><p>{{ item.location }}</p><small>{{ time(item.occurred_at) }}</small></button><p v-if="!alarms.length && !loading" class="staff-empty">{{ tab === 'mine' ? '暂无由您接单的报警' : '暂无符合条件的报警' }}</p><button v-if="nextCursor" class="quiet load-more" :disabled="loading" @click="reload(true)">加载更早记录</button></template>
          <template v-if="tab === 'devices'"><article v-for="item in devices" :key="item.id" class="staff-card"><div class="staff-row"><h2>{{ item.name }}</h2><span>{{ stateLabels[item.state] || '状态待核查' }}</span></div><p>{{ item.location || item.building || '未填写位置' }}</p></article><p v-if="!devices.length" class="staff-empty">本项目暂无电梯</p></template>
          <ProjectFollowUps v-if="tab === 'followups' && project.role === 'manager'" :project-id="projectId" @open-alarm="openAlarm" @access-lost="evidenceAccessLost" />
          <template v-if="tab === 'notices'"><button v-for="item in notices" :key="item.id" class="staff-card alarm-row" @click="openAlarm(item.alarm_id)"><h2>{{ item.elevator_name }}</h2><p>{{ notificationLabels[item.status] || '待核查' }}</p><small>{{ item.alarm_status === 'pending' ? '待人工接单' : '已开始处置' }} · {{ notificationKindLabel(item.kind) }} · {{ time(item.occurred_at) }}</small></button><p v-if="!notices.length" class="staff-empty">暂无通知记录</p></template>
        </div>
        </Transition>
        <footer class="staff-foot">页面打开时每10秒刷新。锁屏或退出后的提醒需管理员开通企业微信通知。平台接收消息后，仍需人工接单。</footer>
      </template>
    </template>
  </main>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import MobileAlarmEvidence from '../components/MobileAlarmEvidence.vue'
import ProjectFollowUps from '../components/ProjectFollowUps.vue'
import { receiptProgressLabels } from '../utils/projectNotifications'
import { mobileApi, setStaffCsrf, staffError, caseLabels, alarmLabels, notificationLabels, notificationKindLabel, caseActions, createScopeGate } from '../utils/mobileApi'

const route = useRoute()
const identity = ref(null), projects = ref([]), projectId = ref(''), detail = ref(null), alarms = ref([]), devices = ref([]), notices = ref([]), counts = ref({})
const credentials = reactive({ username: '', password: '' })
const error = ref(''), busy = ref(false), loading = ref(false), tab = ref('alarms'), filter = ref(''), note = ref(''), updatedAt = ref(''), nextCursor = ref('')
const project = computed(() => projects.value.find(p => p.id === projectId.value))
const actions = computed(() => caseActions(detail.value, project.value?.role, identity.value?.id))
const tabs = computed(() => [{ id: 'alarms', label: '报警' }, { id: 'mine', label: '我的任务' }, { id: 'devices', label: '电梯' }, { id: 'notices', label: '通知' }, ...(project.value?.role === 'manager' ? [{ id: 'followups', label: '跟进' }] : [])])
const roleLabels = { viewer: '查看人员', staff: '处置人员', manager: '项目主管' }
const actionLabels = { accept: '接单', arrive: '确认到场', resolve: '提交处理结果', close: '复核关闭', transfer: '任务转派' }
const transferOpen = ref(false), transferTarget = ref(''), transferNote = ref(''), transferCandidates = ref([])
const stateLabels = { online: '在线', offline: '离线', running: '运行', idle: '停止', suspect: '异常核查中', alarm: '报警中', door_open: '门开启', maintenance: '维保中' }
const gate = createScopeGate()
let timer, disposed = false
function time(value) { return value ? String(value).replace('T', ' ').slice(0, 19) : '—' }
function receiptTime(value) { return new Date(Number(value) * 1000).toLocaleString('zh-CN', { hour12: false }) }
function mediaUrl(id, suffix) { return `/api/access/alarms/${encodeURIComponent(id)}/${suffix}` }
function clearView() { gate.reset(); loading.value = false; detail.value = null; alarms.value = []; devices.value = []; notices.value = []; counts.value = {}; nextCursor.value = ''; updatedAt.value = ''; note.value = ''; transferOpen.value = false; transferCandidates.value = [] }
function resetSession() { clearView(); identity.value = null; projects.value = []; projectId.value = ''; setStaffCsrf('') }
function fail(e) { if (e.response?.status === 401) resetSession(); error.value = staffError(e) }
function evidenceAccessLost(error) { clearView(); fail(error) }
function applyIdentity(data) { identity.value = data.user; projects.value = data.projects; setStaffCsrf(data.csrf_token); if (tab.value === 'followups' && !data.projects.some(p => p.id === projectId.value && p.role === 'manager')) tab.value = 'alarms' }
async function restore() {
  try { const { data } = await mobileApi.get('/me'); if (disposed) return; applyIdentity(data); projectId.value = projects.value[0]?.id || ''; if (route.query.alarm) await openAlarm(String(route.query.alarm)); else await reload() }
  catch (e) { if (e.response?.status !== 401) fail(e) }
}
async function login() {
  busy.value = true; error.value = ''
  try { const { data } = await mobileApi.post('/login', credentials); applyIdentity(data); credentials.password = ''; projectId.value = projects.value[0]?.id || ''; if (route.query.alarm) await openAlarm(String(route.query.alarm)); else await reload() }
  catch (e) { fail(e) } finally { busy.value = false }
}
async function logout() { busy.value = true; try { await mobileApi.post('/logout'); resetSession() } catch (e) { fail(e) } finally { busy.value = false } }
function switchProject() { clearView(); error.value = ''; reload() }
function changeTab(value) { tab.value = value; clearView(); reload() }
function changeFilter() { clearView(); reload() }
async function reload(append = false) {
  if (!identity.value || disposed) return
  append = append === true
  const epoch = gate.reset(); loading.value = true
  try {
    const { data: me } = await mobileApi.get('/me')
    if (!gate.matches(epoch) || disposed) return
    applyIdentity(me)
    if (!projects.value.some(p => p.id === projectId.value)) { clearView(); projectId.value = projects.value[0]?.id || ''; if (projectId.value) return reload(); return }
    const id = projectId.value
    if (!id) return
    const [alarmRes, deviceRes, noticeRes] = await Promise.all([
      mobileApi.get(`/projects/${id}/alarms`, { params: { status: filter.value, mine: tab.value === 'mine', before: append ? nextCursor.value : '', limit: 50 } }),
      mobileApi.get(`/projects/${id}/elevators`), mobileApi.get(`/projects/${id}/notifications`),
    ])
    if (!gate.matches(epoch) || disposed) return
    alarms.value = append ? [...alarms.value, ...alarmRes.data.items] : alarmRes.data.items
    counts.value = alarmRes.data.counts; nextCursor.value = alarmRes.data.next_cursor || ''
    devices.value = deviceRes.data.items; notices.value = noticeRes.data.items
    if (detail.value) {
      const { data } = await mobileApi.get(`/alarms/${detail.value.id}`)
      if (!gate.matches(epoch) || disposed) return
      detail.value = data
    }
    error.value = ''; updatedAt.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
  } catch (e) { if (gate.matches(epoch) && !disposed) { if ([401, 403, 404].includes(e.response?.status)) clearView(); fail(e) } }
  finally { if (gate.matches(epoch)) loading.value = false }
}
async function openAlarm(id) {
  const epoch = gate.reset(); loading.value = true; detail.value = null; note.value = ''; error.value = ''; transferOpen.value = false
  try {
    const { data } = await mobileApi.get(`/alarms/${encodeURIComponent(id)}`)
    if (!gate.matches(epoch) || disposed) return
    if (!projects.value.some(p => p.id === data.project_id)) throw new Error('project unavailable')
    const changedProject = projectId.value !== data.project_id
    projectId.value = data.project_id; detail.value = data
    if (changedProject) { alarms.value = []; devices.value = []; notices.value = []; counts.value = {}; nextCursor.value = ''; updatedAt.value = '' }
  } catch (e) { if (gate.matches(epoch)) fail(e) }
  finally { if (gate.matches(epoch)) loading.value = false }
}
async function act(action) {
  if (busy.value || !detail.value) return
  const epoch = gate.current(), id = detail.value.id
  busy.value = true; error.value = ''
  try {
    await mobileApi.post(`/alarms/${id}/actions`, { action, note: note.value, version: detail.value.version })
    if (gate.matches(epoch)) { note.value = ''; await reload() }
  } catch (e) { if (gate.matches(epoch)) { await reload(); fail(e) } }
  finally { busy.value = false }
}
async function confirmReceived() {
  if (busy.value || loading.value || !detail.value) return
  const epoch = gate.current(), id = detail.value.id
  busy.value = true; error.value = ''
  try { const { data } = await mobileApi.post(`/alarms/${id}/confirm-receipt`); if (gate.matches(epoch) && detail.value?.id === id) detail.value.receipt = data }
  catch (e) { if (gate.matches(epoch)) fail(e) }
  finally { busy.value = false }
}
function visibleRefresh() { if (!document.hidden && identity.value && !busy.value && !loading.value) reload() }
async function loadTransferCandidates() {
  if (busy.value || loading.value || !detail.value) return
  const epoch = gate.current(), id = detail.value.id
  busy.value = true; error.value = ''
  try { const { data } = await mobileApi.get(`/alarms/${id}/transfer-candidates`); if (gate.matches(epoch) && detail.value?.id === id) { transferCandidates.value = data.items.filter(p => p.id !== detail.value.claimant_id); transferTarget.value = ''; transferNote.value = ''; transferOpen.value = true } }
  catch (e) { if (gate.matches(epoch)) fail(e) } finally { busy.value = false }
}
async function transferTask() {
  if (busy.value || loading.value || !detail.value) return
  const epoch = gate.current(), id = detail.value.id
  busy.value = true; error.value = ''
  try { await mobileApi.post(`/alarms/${id}/transfer`, { target_id: transferTarget.value, note: transferNote.value, version: detail.value.version }); if (gate.matches(epoch)) { transferOpen.value = false; await reload() } }
  catch (e) { if (gate.matches(epoch)) { await reload(); fail(e) } } finally { busy.value = false }
}
onMounted(() => { restore(); timer = setInterval(visibleRefresh, 10000); document.addEventListener('visibilitychange', visibleRefresh) })
onUnmounted(() => { disposed = true; gate.reset(); clearInterval(timer); document.removeEventListener('visibilitychange', visibleRefresh) })
</script>

<style scoped>
.staff-app {
  min-height: 100dvh;
  background:
    repeating-linear-gradient(90deg, rgba(255, 255, 255, 0.012) 0 1px, transparent 1px 4px),
    var(--admin-bg);
  color: var(--admin-text);
  padding: 20px 16px 36px;
  max-width: 780px;
  margin: 0 auto;
  font: 15px/1.6 var(--admin-font-display);
  box-sizing: border-box;
}

.staff-top,
.staff-row,
.staff-identity {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.staff-top {
  position: relative;
  margin-bottom: 20px;
  padding: 14px 16px 18px;
  background: var(--admin-surface);
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md);
  overflow: hidden;
  box-shadow: var(--admin-shadow-sm);
}

.staff-top::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  height: 3px;
  background: var(--admin-hazard);
}

.staff-top small {
  display: block;
  font-family: var(--admin-font-led);
  font-size: 11px;
  color: var(--admin-accent);
  letter-spacing: 0.16em;
  text-transform: uppercase;
}

.staff-app h1 {
  font-size: 22px;
  font-weight: 700;
  margin: 4px 0 0;
  color: var(--admin-text);
  letter-spacing: 0.02em;
}

.staff-app h2 {
  font-size: 18px;
  font-weight: 700;
  margin: 10px 0 4px;
  color: var(--admin-text);
}

.staff-app p {
  margin: 6px 0;
  color: var(--admin-text-soft);
}

.staff-app button,
.staff-app input,
.staff-app select,
.staff-app textarea {
  font: inherit;
  box-sizing: border-box;
}

.staff-app button {
  border: 1px solid var(--admin-accent);
  border-radius: var(--radius-base);
  padding: 10px 16px;
  background: var(--admin-accent);
  color: var(--admin-accent-contrast);
  font-weight: 700;
  cursor: pointer;
  transition: background var(--duration-fast), border-color var(--duration-fast), box-shadow var(--duration-fast);
}

.staff-app button:hover:not(:disabled) {
  background: var(--admin-accent-hover);
  box-shadow: var(--admin-amber-glow);
}

.staff-app button:disabled {
  opacity: 0.48;
  cursor: wait;
}

.staff-app .quiet {
  background: linear-gradient(180deg, var(--admin-surface-raised), var(--admin-surface));
  color: var(--admin-text-soft);
  border: 1px solid var(--admin-line-strong);
  font-weight: 600;
  padding: 7px 12px;
  font-size: 13px;
}

.staff-app .quiet:hover:not(:disabled) {
  border-color: var(--admin-accent);
  color: var(--admin-accent);
  background: var(--admin-surface-raised);
  box-shadow: none;
}

.staff-app label {
  display: block;
  font-size: 13px;
  color: var(--admin-text-soft);
}

.staff-app input,
.staff-app select,
.staff-app textarea {
  display: block;
  width: 100%;
  margin-top: 6px;
  padding: 10px 12px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base);
  background: var(--admin-inset);
  color: var(--admin-text);
  transition: border-color var(--duration-fast), box-shadow var(--duration-fast);
}

.staff-app input:focus,
.staff-app select:focus,
.staff-app textarea:focus {
  outline: none;
  border-color: var(--admin-accent);
  box-shadow: var(--admin-shadow-glow);
}

.staff-card {
  display: block;
  width: 100%;
  background: var(--admin-surface);
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md);
  padding: 18px;
  margin: 12px 0;
  color: var(--admin-text);
  text-align: left;
  box-shadow: var(--admin-shadow-sm);
  font-weight: 400;
}

.staff-app button.staff-card {
  background: var(--admin-surface);
  color: var(--admin-text);
  border: 1px solid var(--admin-line);
  font-weight: 400;
  text-align: left;
  padding: 16px 18px;
}

.staff-app button.staff-card:hover:not(:disabled) {
  border-color: var(--admin-accent);
  background: var(--admin-surface-raised);
  box-shadow: var(--admin-shadow-sm);
}

.login-card,
.detail-card {
  border-top: 3px solid var(--admin-accent);
}

.login-card label {
  margin: 16px 0;
}

.login-card button {
  width: 100%;
  margin-top: 10px;
}

.staff-error {
  background: var(--admin-red-soft);
  color: var(--admin-red);
  border: 1px solid var(--admin-red);
  border-left: 4px solid var(--admin-red);
  padding: 12px 14px;
  border-radius: var(--radius-base);
  font-weight: 600;
  overflow-wrap: anywhere;
}

.staff-identity {
  margin-bottom: 12px;
  padding: 10px 14px;
  background: var(--admin-surface);
  border: 1px solid var(--admin-line-soft);
  border-radius: var(--radius-base);
}

.staff-identity span,
.staff-muted,
.staff-foot,
.staff-filter span {
  font-size: 12px;
  color: var(--admin-muted);
}

.staff-tabs {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 6px;
  margin: 16px 0;
  padding: 5px;
  background: var(--admin-inset);
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md);
}

.staff-app .staff-tabs button {
  background: transparent;
  border: 1px solid transparent;
  color: var(--admin-text-soft);
  font-size: 13px;
  font-weight: 600;
  padding: 9px 4px;
  padding-inline: 2px;
  white-space: nowrap;
  box-shadow: none;
}

.staff-app .staff-tabs button:hover:not(:disabled) {
  color: var(--admin-text);
  background: var(--admin-surface-raised);
  box-shadow: none;
}

.staff-app .staff-tabs button.selected {
  background: var(--admin-accent-soft);
  border-color: var(--admin-accent);
  color: var(--admin-accent);
  box-shadow: var(--admin-amber-glow);
}

.staff-summary {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  background: var(--admin-inset);
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md);
  padding: 14px 10px;
}

.staff-summary div {
  text-align: center;
}

.staff-summary b,
.staff-summary span {
  display: block;
}

.staff-summary b {
  font-family: var(--admin-font-led);
  font-size: 28px;
  line-height: 1.15;
  font-variant-numeric: tabular-nums;
  color: var(--admin-accent);
}

.staff-summary span {
  font-size: 12px;
  color: var(--admin-muted);
  margin-top: 2px;
}

.staff-filter {
  margin: 14px 0;
}

.staff-filter label {
  min-width: 104px;
}

.staff-filter select {
  padding: 7px 9px;
}

.staff-tag {
  background: var(--admin-accent-soft);
  border: 1px solid var(--admin-accent);
  color: var(--admin-accent);
  font-size: 12px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: var(--radius-xs);
}

.staff-tag.urgent {
  background: var(--admin-red-soft);
  border-color: var(--admin-red);
  color: var(--admin-red);
}

.staff-priority {
  font-weight: 700;
  font-size: 14px;
  font-family: var(--admin-font-led);
  letter-spacing: 0.04em;
}

.priority-p1 {
  color: var(--admin-red);
}

.priority-p2 {
  color: var(--admin-amber);
}

.priority-p3 {
  color: var(--admin-blue);
}

.staff-receipt {
  margin: 16px 0;
  padding: 14px 16px;
  background: var(--admin-inset);
  border: 1px solid var(--admin-line);
  border-left: 3px solid var(--admin-accent);
  border-radius: var(--radius-base);
}

.staff-receipt h3 {
  font-size: 15px;
  margin: 0 0 8px;
  color: var(--admin-text);
}

.staff-receipt button {
  margin: 10px 0;
}

.staff-receipt summary {
  font-size: 13px;
  color: var(--admin-accent);
  cursor: pointer;
}

.alarm-row small {
  color: var(--admin-muted);
}

.alarm-row .staff-row > span:last-child {
  font-size: 12px;
  color: var(--admin-muted);
  font-variant-numeric: tabular-nums;
}

.staff-evidence {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  margin: 15px 0;
}

.staff-evidence img {
  width: 100%;
  border-radius: var(--radius-sm);
  aspect-ratio: 4/3;
  object-fit: contain;
  background: var(--admin-inset);
  border: 1px solid var(--admin-line-soft);
}

.staff-app video {
  width: 100%;
  border-radius: var(--radius-base);
  border: 1px solid var(--admin-line);
  background: var(--admin-bg);
}

.staff-timeline {
  padding-left: 20px;
  margin: 20px 0;
  border-left: 2px solid var(--admin-line);
}

.staff-timeline li {
  padding: 0 0 14px 6px;
  color: var(--admin-text-soft);
}

.staff-timeline small {
  display: block;
  color: var(--admin-muted);
  font-variant-numeric: tabular-nums;
}

.staff-timeline strong {
  font-size: 14px;
  color: var(--admin-text);
}

.staff-actions button {
  width: 100%;
  margin-top: 10px;
}

.staff-foot {
  margin-top: 24px;
  padding: 12px 0;
  border-top: 1px solid var(--admin-line-soft);
}

.staff-empty {
  text-align: center;
  padding: 32px 16px;
  color: var(--admin-muted);
  border: 1px dashed var(--admin-line);
  border-radius: var(--radius-md);
}

.load-more {
  width: 100%;
}

.staff-tab-pane {
  display: grid;
  gap: 12px;
}

.back {
  margin-bottom: 14px;
}

@media (min-width: 600px) {
  .staff-app {
    padding: 28px 36px;
  }

  .staff-evidence {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
</style>
