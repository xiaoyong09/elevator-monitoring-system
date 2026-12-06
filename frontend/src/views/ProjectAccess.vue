<template>
  <div class="access-admin">
    <header><div><h1>项目与员工</h1><p>设置电梯归属、手机端权限及本项目的报警接收人员。</p></div><a href="/m" target="_blank" rel="noopener">打开员工手机端 ↗</a><button :disabled="busy" @click="load">刷新</button></header>
    <p v-if="error" role="alert" class="error">{{ error }}</p><p v-if="message" role="status" class="success">{{ message }}</p>
    <p class="notice">{{ snapshot.isolation_enabled ? '项目隔离已启用。员工只可查看已授权项目，移除权限后立即生效。' : '首次创建员工后将启用项目隔离。请先在系统配置中开启登录并设置管理员口令，再分配电梯和员工。' }} 历史报警保留产生时的项目归属。手机地址：{{ mobileUrl }}</p>
    <ProjectFollowUps v-if="projectId" :project-id="projectId" desktop />
    <section><h2>1. 项目与电梯</h2><form @submit.prevent="createProject"><label>新增项目<input v-model.trim="projectName" required maxlength="100" placeholder="如：滨江花园" /></label><label class="check"><input v-model="newProjectIsTest" type="checkbox" />办公室测试项目</label><button :disabled="busy">创建项目</button></form>
      <label class="project-select">管理项目<select v-model="projectId" :disabled="busy" @change="syncRoute"><option v-for="p in snapshot.projects" :key="p.id" :value="p.id">{{ p.name }}{{ p.is_test ? '（办公室测试）' : '' }}</option></select></label>
      <div class="table-wrap"><table><thead><tr><th>电梯</th><th>当前项目</th><th>调整归属</th></tr></thead><tbody><tr v-for="e in snapshot.elevators" :key="e.id"><td>{{ e.name }}</td><td>{{ projectNameFor(e.project_id) }}</td><td><select :value="e.project_id" :disabled="busy" :aria-label="`${e.name}所属项目`" @change="assign(e.id, $event.target.value)"><option v-for="p in snapshot.projects" :key="p.id" :value="p.id">{{ p.name }}</option></select></td></tr></tbody></table></div>
    </section>
    <section><h2>2. 员工账号</h2><p>员工使用各自账号登录，不分发系统管理员口令。密码至少12位。</p>
      <form @submit.prevent="createUser"><label>登录账号<input v-model.trim="employee.username" required pattern="[a-zA-Z0-9][a-zA-Z0-9_.\-]{2,63}" placeholder="英文、数字，3至64位" autocomplete="off" /></label><label>姓名<input v-model.trim="employee.display_name" required maxlength="80" /></label><label>初始密码<input v-model="employee.password" required minlength="12" maxlength="128" type="password" autocomplete="new-password" /></label><button :disabled="busy">创建员工</button></form>
      <div class="table-wrap"><table><thead><tr><th>员工</th><th>账号</th><th>状态</th><th>账号管理</th></tr></thead><tbody><tr v-for="u in snapshot.users" :key="u.id"><td>{{ u.display_name }}{{ u.is_admin ? '（平台管理员）' : '' }}</td><td>{{ u.username }}</td><td>{{ u.is_active ? '启用' : '停用' }}</td><td><button class="secondary" :disabled="busy" @click="toggleUser(u)">{{ u.is_active ? '停用' : '启用' }}</button><button class="secondary" @click="resetUser = u.id; resetPassword = ''">重置密码</button></td></tr></tbody></table></div>
      <form v-if="resetUser" @submit.prevent="savePassword"><label>新密码<input v-model="resetPassword" type="password" required minlength="12" maxlength="128" autocomplete="new-password" /></label><button :disabled="busy">保存并注销该账号现有登录</button><button class="secondary" type="button" @click="resetUser = ''">取消</button></form>
    </section>
    <section><h2>3. 项目权限与值班</h2><p>项目主管可复核关闭报警；处置人员可接单处理；查看人员只可查看。当班且开启通知的主管、处置人员才会接收本项目新报警。</p>
      <form @submit.prevent="saveMembership"><label>员工<select v-model="member.user_id" required><option value="">请选择</option><option v-for="u in snapshot.users" :key="u.id" :value="u.id">{{ u.display_name }}（{{ u.username }}）</option></select></label><label>项目角色<select v-model="member.role"><option value="staff">处置人员</option><option value="manager">项目主管</option><option value="viewer">查看人员</option></select></label><label class="check"><input v-model="member.on_duty" type="checkbox" />当班</label><label class="check"><input v-model="member.notify_enabled" type="checkbox" />接收通知</label><button :disabled="busy || !projectId">保存到当前项目</button></form>
      <div class="table-wrap"><table><thead><tr><th>员工</th><th>角色</th><th>当班 / 通知</th><th>操作</th></tr></thead><tbody><tr v-for="m in members" :key="m.user_id"><td>{{ userName(m.user_id) }}</td><td>{{ roles[m.role] }}</td><td>{{ m.on_duty ? '当班' : '非当班' }} / {{ m.notify_enabled ? '接收' : '不接收' }}</td><td><button class="secondary" @click="Object.assign(member, m)">编辑</button><button class="secondary" :disabled="busy" @click="removeMember(m)">移除授权</button></td></tr></tbody></table></div>
    </section>
    <section><h2>4. 企业微信应用通知</h2><p>默认关闭。应用须具备接收员工的可见范围，手机需能访问下方HTTPS地址。应用密钥由运维配置到服务器环境变量，本页面仅保存变量名称。</p>
      <form @submit.prevent="saveRoute"><label>企业ID<input v-model.trim="channel.corp_id" required maxlength="100" /></label><label>应用AgentId<input v-model.trim="channel.agent_id" required pattern="\d{1,12}" inputmode="numeric" /></label><label>密钥环境变量名<input v-model.trim="channel.secret_env" required pattern="[A-Z][A-Z0-9_]{2,100}" placeholder="ELEVATOR_WECOM_SECRET" /></label><label>手机访问地址<input v-model.trim="channel.public_base_url" required type="url" placeholder="https://lift.example.com" /></label><label class="check"><input v-model="channel.enabled" type="checkbox" />启用本项目通知</label><button :disabled="busy || !projectId">保存通知配置</button></form>
      <form @submit.prevent="saveBinding"><label>绑定本项目员工<select v-model="binding.user_id" required><option value="">请选择</option><option v-for="m in members" :key="m.user_id" :value="m.user_id">{{ userName(m.user_id) }}</option></select></label><label>企业微信成员UserID<input v-model.trim="binding.provider_user_id" required maxlength="64" placeholder="企业微信通讯录中的成员账号" /></label><button :disabled="busy || !channel.corp_id">保存成员绑定</button></form>
      <ul><li v-for="b in bindings" :key="b.user_id">{{ userName(b.user_id) }} → {{ b.provider_user_id }}（{{ b.corp_id }}）</li></ul>
      <p class="notice">本项目所有“当班 + 接收通知”的处置人员和主管可共同接收报警。平台接收消息不代表员工已读；员工需在手机详情点击“确认收到”或接单。平台接收后60秒仍无人接单，将提醒本项目当班主管一次。</p>
      <h3>接收确认、超时提醒与优先级</h3><p>规则保存后用于新报警；每次确认保留人员和时间。接单会同时确认收到，确认收到不会自动接单。</p>
      <form class="receipt-policy-form" @submit.prevent="saveReceiptPolicy"><label>确认方式<select v-model="receiptPolicy.ack_mode"><option value="any">任意一人确认后停止催确认</option><option value="all">全部接收人确认后停止催确认</option></select></label>
        <div class="table-wrap policy-table"><table><thead><tr><th>优先级</th><th>场景</th><th>首次确认超时（秒）</th><th>再次提醒间隔（秒）</th><th>每人最多提醒次数</th></tr></thead><tbody><tr v-for="(rule, priority) in receiptPolicy.rules" :key="priority"><td>{{ priorityLabels[priority] }}</td><td>{{ priority === 'p1' ? '困人、紧急异常' : priority === 'p2' ? '挡门、反复开关门、严重异常' : '离线等一般异常' }}</td><td><input v-model.number="rule.ack_timeout_seconds" :aria-label="`${priority}首次确认超时`" type="number" min="10" max="3600" required /></td><td><input v-model.number="rule.repeat_interval_seconds" :aria-label="`${priority}再次提醒间隔`" type="number" min="10" max="86400" required /></td><td><input v-model.number="rule.max_repeats" :aria-label="`${priority}最多提醒次数`" type="number" min="0" max="10" required /></td></tr></tbody></table></div><button :disabled="busy || policyLoading || !projectId">保存确认与提醒规则</button></form>
      <p>紧急报警优先进入发送队列。超时提醒发送给尚未确认的接收人；满足确认规则或报警已接单处理后，停止后续催确认。发送失败和结果未知保留诊断记录。</p>
    </section>
    <section><h2>5. 通知预检与发送诊断</h2>
      <button class="secondary" :disabled="diagnosticsLoading" @click="loadDiagnostics()">刷新预检与诊断</button>
      <p class="notice">{{ notificationReadiness(deliveryStatus) }}。预检只检查本地配置，不发送消息，不代表企业微信已接受配置。</p>
      <template v-if="deliveryStatus"><div class="checks"><p v-for="check in deliveryStatus.checks" :key="check.code">{{ check.ok ? '✓' : '○' }} {{ check.label }}</p></div>
        <p>发送线程：{{ workerLabels[deliveryStatus.worker.status] || '待核查' }}（{{ deliveryStatus.worker.live_workers }}/{{ deliveryStatus.worker.worker_count }}）；异常累计 {{ deliveryStatus.worker.error_count || 0 }} 次<span v-if="deliveryStatus.oldest_due_age_seconds != null">；最早到期任务已等待 {{ deliveryStatus.oldest_due_age_seconds }} 秒</span>。</p>
        <p v-for="recipient in deliveryStatus.recipients" :key="recipient.user_id">{{ recipient.display_name }}：{{ recipient.binding_ready ? '成员绑定就绪' : '成员绑定缺失或企业不一致' }}</p>
      </template>
      <p>发送结果不确定时先核查企业微信，人工重试可能重复提醒。下方为当前项目的通知记录；“平台接收耗时”不包含手机出现提醒的时间。</p>
      <div class="table-wrap"><table><thead><tr><th>报警 / 接收人</th><th>状态</th><th>诊断原因</th><th>排队 / 最近尝试 / 平台接收耗时</th><th>次数</th><th>操作</th></tr></thead><tbody><tr v-for="n in notifications" :key="n.id"><td><a :href="`/m?alarm=${encodeURIComponent(n.alarm_id)}`" target="_blank" rel="noopener">{{ n.alarm_id.slice(0, 12) }}</a><br />{{ n.user_id ? userName(n.user_id) : '未配置当班人员' }}</td><td>{{ notificationLabels[n.status] || n.status }}</td><td>{{ reasons[n.reason] || n.reason || '—' }}</td><td>{{ notificationDuration(n.queue_wait_ms) }} / {{ notificationDuration(n.finished_at && n.started_at ? n.duration_ms : null) }} / {{ notificationDuration(n.platform_latency_ms) }}</td><td>{{ n.attempts }}</td><td><button class="secondary" @click="showAttempts(n.id)">查看过程</button><button v-if="['blocked', 'failed', 'uncertain'].includes(n.status)" class="secondary" :disabled="busy" @click="retry(n)">{{ n.user_id ? '人工重试' : '重新分派' }}</button></td></tr></tbody></table></div>
      <button v-if="notificationCursor" class="secondary" :disabled="diagnosticsLoading" @click="loadDiagnostics(true)">加载更早通知</button>
      <div v-if="attemptDetail" class="notice"><button class="secondary" @click="attemptDetail = null; selectedNotification = ''">收起过程</button><p>通知 {{ attemptDetail.notification.id }}</p><template v-if="attemptDetail.receipt"><p>{{ attemptDetail.receipt.priority_label }} · {{ attemptDetail.receipt.complete ? '已满足接收确认要求' : '仍有人未确认收到' }}</p><p v-for="r in attemptDetail.receipt.confirmations" :key="r.user_id">{{ r.actor_name }} · {{ notificationTime(r.confirmed_at) }} · 已确认收到</p></template><p v-if="!attemptDetail.attempts.length">暂无发送尝试记录。</p><ol><li v-for="a in attemptDetail.attempts" :key="a.id">{{ notificationTime(a.started_at) }} → {{ notificationTime(a.finished_at) }} · {{ notificationLabels[a.status] || a.status }} · {{ notificationDuration(a.finished_at ? a.duration_ms : null) }}<br />{{ reasons[a.reason] || a.reason || '—' }}</li></ol></div>
    </section>
    <section><h2>6. 办公室手机端流程测试</h2><p>在办公室测试项目创建带标记的模拟报警。它仅保存处置记录，不调用摄像机、语音、企业微信或其他消息通道。</p><p v-if="!currentProject?.is_test" class="notice">请先创建或选择“办公室测试项目”，再给测试员工授权。</p><form @submit.prevent="createSimulation"><label>模拟场景<select v-model="simulationType"><option value="trap">疑似困人</option><option value="door_block">疑似挡门</option><option value="door_cycle">门异常</option></select></label><button :disabled="busy || !currentProject?.is_test">创建模拟报警</button></form><p v-if="simulationId"><a :href="`/m?alarm=${simulationId}`" target="_blank" rel="noopener">打开本次模拟报警 →</a> 请使用该测试项目的员工账号验证接单和主管复核。</p></section>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { apiClient } from '../utils/api'
import ProjectFollowUps from '../components/ProjectFollowUps.vue'
import { notificationLabels, priorityLabels, staffError, createScopeGate } from '../utils/mobileApi'
import { notificationDuration, notificationTime, notificationReadiness, workerLabels } from '../utils/projectNotifications'
const snapshot = ref({ projects: [], users: [], memberships: [], elevators: [], routes: [], bindings: [], notifications: [] })
const projectId = ref(''), projectName = ref(''), error = ref(''), message = ref(''), busy = ref(false), resetUser = ref(''), resetPassword = ref('')
const employee = reactive({ username: '', display_name: '', password: '', is_admin: false })
const member = reactive({ user_id: '', role: 'staff', on_duty: false, notify_enabled: true })
const channel = reactive({ enabled: false, corp_id: '', agent_id: '', secret_env: 'ELEVATOR_WECOM_SECRET', public_base_url: '' })
const binding = reactive({ user_id: '', provider_user_id: '' })
const newProjectIsTest = ref(false), simulationType = ref('trap'), simulationId = ref('')
const deliveryStatus = ref(null), notifications = ref([]), notificationCursor = ref(''), diagnosticsLoading = ref(false), attemptDetail = ref(null), selectedNotification = ref('')
const deliveryGate = createScopeGate()
const defaultReceiptPolicy = () => ({ ack_mode: 'any', rules: { p1: { ack_timeout_seconds: 30, repeat_interval_seconds: 60, max_repeats: 3 }, p2: { ack_timeout_seconds: 120, repeat_interval_seconds: 120, max_repeats: 3 }, p3: { ack_timeout_seconds: 300, repeat_interval_seconds: 300, max_repeats: 2 } } })
const receiptPolicy = ref(defaultReceiptPolicy()), policyLoading = ref(false)
let policyVersion = 0
const mobileUrl = `${window.location.origin}/m`
const members = computed(() => snapshot.value.memberships.filter(m => m.project_id === projectId.value))
const bindings = computed(() => snapshot.value.bindings.filter(b => b.project_id === projectId.value))
const currentProject = computed(() => snapshot.value.projects.find(p => p.id === projectId.value))
const roles = { viewer: '查看人员', staff: '处置人员', manager: '项目主管' }
const reasons = { receipt_confirmed: '已满足接收确认要求', recipient_already_confirmed: '该员工已确认收到', no_on_duty_recipient: '没有当班接收人员', project_channel_not_enabled: '本项目尚未启用通知', project_user_binding_missing: '缺少本项目企业微信成员绑定', wecom_secret_not_configured: '服务器未设置密钥环境变量', human_acknowledgement_pending: '待员工确认收到/接单', recipient_permission_revoked: '权限或值班设置已变更', alarm_already_handled: '报警已开始处理', wecom_token_rejected: '企业微信拒绝访问令牌，请核查应用配置', wecom_token_unavailable: '暂时无法获取企业微信令牌', wecom_send_response_unknown: '发送响应未知，请先核查后重试', wecom_message_rejected: '企业微信拒绝消息', wecom_recipient_rejected: '成员无效或不在应用可见范围', wecom_token_expired: '访问令牌失效，等待重新获取', wecom_rate_limited: '接口限流，等待重试', worker_interrupted_review_required: '发送时进程中断，请人工核查', retry_limit_reached: '已达到自动重试上限', wecom_message_id_missing: '未获得消息编号，请人工核查', escalation_manager_missing: '未配置当班主管，无法升级提醒' }
function userName(id) { return snapshot.value.users.find(u => u.id === id)?.display_name || '已移除员工' }
function projectNameFor(id) { return snapshot.value.projects.find(p => p.id === id)?.name || '待分配' }
function syncRoute() { const value = snapshot.value.routes.find(r => r.project_id === projectId.value); Object.assign(channel, value || { enabled: false, corp_id: '', agent_id: '', secret_env: 'ELEVATOR_WECOM_SECRET', public_base_url: '' }); channel.enabled = Boolean(channel.enabled); member.user_id = ''; binding.user_id = ''; binding.provider_user_id = ''; simulationId.value = ''; deliveryGate.reset(); deliveryStatus.value = null; notifications.value = []; notificationCursor.value = ''; attemptDetail.value = null; selectedNotification.value = ''; loadReceiptPolicy(); loadDiagnostics() }
async function loadReceiptPolicy() {
  const version = ++policyVersion, id = projectId.value
  receiptPolicy.value = defaultReceiptPolicy(); policyLoading.value = true
  try { const { data } = await apiClient.get(`/access/admin/projects/${id}/notification-policy`); if (version === policyVersion && id === projectId.value) receiptPolicy.value = data }
  catch (e) { if (version === policyVersion) error.value = staffError(e) }
  finally { if (version === policyVersion) policyLoading.value = false }
}
async function loadDiagnostics(append = false) {
  if (!projectId.value) return
  const epoch = deliveryGate.reset(), id = projectId.value
  diagnosticsLoading.value = true
  try {
    const [status, jobs] = await Promise.all([apiClient.get(`/access/admin/projects/${id}/notification-status`), apiClient.get(`/access/admin/projects/${id}/notifications`, { params: { before: append === true ? notificationCursor.value : '' } })])
    if (!deliveryGate.matches(epoch)) return
    deliveryStatus.value = status.data; notifications.value = append === true ? [...notifications.value, ...jobs.data.items] : jobs.data.items; notificationCursor.value = jobs.data.next_cursor
  } catch (e) { if (deliveryGate.matches(epoch)) error.value = staffError(e) }
  finally { if (deliveryGate.matches(epoch)) diagnosticsLoading.value = false }
}
async function showAttempts(id) {
  const project = projectId.value; selectedNotification.value = id; attemptDetail.value = null
  try { const { data } = await apiClient.get(`/access/admin/notifications/${id}`); if (projectId.value === project && selectedNotification.value === id) attemptDetail.value = data }
  catch (e) { if (projectId.value === project) error.value = staffError(e) }
}
async function load() { try { const { data } = await apiClient.get('/access/admin'); snapshot.value = data; if (!projectId.value) projectId.value = data.projects[0]?.id || ''; syncRoute() } catch (e) { error.value = staffError(e) } }
async function mutate(call, text = '已保存') { if (busy.value) return false; busy.value = true; error.value = ''; message.value = ''; try { await call(); message.value = text; await load(); return true } catch (e) { error.value = staffError(e); return false } finally { busy.value = false } }
async function createProject() { const name = projectName.value; if (await mutate(async () => { const { data } = await apiClient.post('/access/admin/projects', { name, is_test: newProjectIsTest.value }); projectId.value = data.id })) { projectName.value = ''; newProjectIsTest.value = false } }
async function createSimulation() { let id = ''; if (await mutate(async () => { const { data } = await apiClient.post(`/access/admin/projects/${projectId.value}/simulations`, { alarm_type: simulationType.value }); id = data.alarm_id }, '模拟报警已创建，未触发语音或真实推送')) simulationId.value = id }
async function createUser() { if (await mutate(() => apiClient.post('/access/admin/users', employee), '员工已创建，请分配项目和角色')) Object.assign(employee, { username: '', display_name: '', password: '' }) }
function assign(id, project_id) { mutate(() => apiClient.put(`/access/admin/elevators/${id}/project`, { project_id })) }
function toggleUser(user) { mutate(() => apiClient.put(`/access/admin/users/${user.id}`, { is_active: !user.is_active }), '账号已更新，现有登录已注销') }
async function savePassword() { const user = snapshot.value.users.find(u => u.id === resetUser.value); if (await mutate(() => apiClient.put(`/access/admin/users/${user.id}`, { is_active: Boolean(user.is_active), password: resetPassword.value }))) { resetUser.value = ''; resetPassword.value = '' } }
function saveMembership() { mutate(() => apiClient.put('/access/admin/memberships', { ...member, project_id: projectId.value, on_duty: Boolean(member.on_duty), notify_enabled: Boolean(member.notify_enabled) })) }
function removeMember(m) { mutate(() => apiClient.delete(`/access/admin/memberships/${m.project_id}/${m.user_id}`)) }
function saveRoute() { mutate(() => apiClient.put(`/access/admin/projects/${projectId.value}/notification-route`, channel)) }
function saveReceiptPolicy() { if (policyLoading.value) return; mutate(() => apiClient.put(`/access/admin/projects/${projectId.value}/notification-policy`, receiptPolicy.value), '确认与提醒规则已保存，将用于新报警') }
function saveBinding() { mutate(() => apiClient.put(`/access/admin/projects/${projectId.value}/notification-bindings`, { ...binding, corp_id: channel.corp_id })) }
function retry(n) { if (n.status === 'uncertain' && !window.confirm('请确认已核查企业微信发送结果。继续重试可能重复提醒。')) return; mutate(() => apiClient.post(`/access/admin/notifications/${n.id}/retry`), '通知已进入发送队列') }
onMounted(load)
onUnmounted(() => { deliveryGate.reset(); policyVersion++ })
</script>

<style scoped>
.receipt-policy-form{display:block}.receipt-policy-form>label{max-width:480px;margin-bottom:16px}.policy-table{width:100%}
.access-admin{max-width:1250px;margin:auto;padding:24px;color:var(--el-text-color-primary,#233849)}header{display:flex;align-items:center;gap:20px}header>div{flex:1}h1{font-size:25px}h2{font-size:19px}p{font-size:14px;line-height:1.7;color:var(--el-text-color-secondary,#5b6e80)}section{padding:22px;margin:20px 0;border:1px solid var(--el-border-color,#dce4ec);border-radius:12px;background:var(--el-bg-color,#fff)}form{display:flex;flex-wrap:wrap;align-items:end;gap:14px;margin:18px 0}label{display:block;font-size:13px;min-width:150px;flex:1}input,select{font:inherit;display:block;width:100%;padding:9px 11px;border:1px solid var(--el-border-color,#bdccd7);border-radius:7px;margin-top:6px;background:var(--el-bg-color,#fff);color:inherit;box-sizing:border-box}.check{min-width:90px;flex:0 0 auto;padding:9px 0}.check input{display:inline;width:auto;margin-right:5px}button{font:inherit;border:0;border-radius:7px;background:#08687c;color:white;padding:10px 15px;cursor:pointer}button:disabled{opacity:.5}.secondary{background:var(--el-fill-color,#eaf0f4);color:var(--el-text-color-primary,#25465e);margin:2px 5px 2px 0;padding:7px 10px;font-size:13px}.notice{padding:14px;background:var(--el-fill-color-light,#edf3f7);border-radius:8px}.error{padding:12px;background:#ffebe6;color:#a5291b}.success{padding:12px;background:#e3f4ed;color:#126c4b}.project-select{max-width:450px}.table-wrap{overflow:auto;margin:18px 0}table{width:100%;border-collapse:collapse;font-size:13px;text-align:left}th,td{padding:12px;border-bottom:1px solid var(--el-border-color,#dce4ec);white-space:nowrap}td select{margin:0}td:nth-child(3){white-space:normal;min-width:180px}a{color:#08778c}li{font-size:14px;margin:7px 0}@media(max-width:700px){.access-admin{padding:12px}header{flex-wrap:wrap}section{padding:15px}label{min-width:45%}}
</style>
