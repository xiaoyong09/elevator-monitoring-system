<template>
  <div class="assignee-list">
    <AdminPageHeader
      title="责任人管理"
      eyebrow="接收人档案"
      :breadcrumbs="[{ label: '运维处置' }, { label: '责任人管理' }]"
    >
      <template #actions>
        <el-button type="primary" @click="openDialog()">
          新增责任人
        </el-button>
      </template>
    </AdminPageHeader>

    <AdminStatStrip :items="assigneeStatItems" />

    <section class="assignee-command-board">
      <div class="assignee-command-board__summary">
        <div class="command-copy">
          <span>派单通讯录</span>
          <strong>{{ assigneeCommandSummary.title }}</strong>
          <p>{{ assigneeCommandSummary.description }}</p>
        </div>
        <div class="command-metrics">
          <div
            v-for="item in assigneeCommandMetrics"
            :key="item.label"
            class="command-metric"
            :class="`is-${item.tone}`"
          >
            <span>{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
          </div>
        </div>
      </div>

      <div class="assignee-command-board__queue">
        <div class="board-title-row">
          <span>待补队列</span>
          <strong>{{ assigneeAttentionQueue.length }} 项</strong>
        </div>
        <div v-if="assigneeAttentionQueue.length" class="assignee-queue">
          <button
            v-for="item in assigneeAttentionQueue"
            :key="item.id"
            type="button"
            class="assignee-queue-item"
            :class="`is-${getAssigneeTone(item)}`"
            @click="openDialog(item)"
          >
            <span>{{ item.name || '未命名责任人' }}</span>
            <strong>{{ getAssigneeAttentionLabel(item) }}</strong>
          </button>
        </div>
        <div v-else class="queue-empty">资料完整</div>
      </div>

      <div class="assignee-command-board__checks">
        <div
          v-for="item in assigneeReadinessChecks"
          :key="item.label"
          class="readiness-check"
          :class="`is-${item.tone}`"
        >
          <span>{{ item.label }}</span>
          <strong>{{ item.value }}</strong>
        </div>
      </div>
    </section>

    <el-card class="assignee-table-card">
      <template #header>
        <div class="card-header">
          <div>
            <span>责任人通讯录</span>
          </div>
          <div class="header-actions">
            <el-tag type="info">共 {{ assigneeStore.assignees.length }} 人</el-tag>
            <el-button size="small" @click="assigneeStore.fetchAssignees()">刷新</el-button>
          </div>
        </div>
      </template>

      <div
        v-if="readFallbackNotice"
        class="read-state-message is-error read-fallback-alert"
      >
        <div>
          <strong>{{ readFallbackNotice.title }}</strong>
          <p>{{ readFallbackNotice.message }}</p>
        </div>
        <el-button size="small" @click="assigneeStore.fetchAssignees()">重新读取</el-button>
      </div>

      <el-table
        :data="assigneeStore.assignees"
        v-loading="assigneeStore.loading"
        stripe
        class="assignee-table"
        empty-text="暂无责任人档案"
        max-height="620"
      >
        <el-table-column label="接收人" min-width="180">
          <template #default="{ row }">
            <div class="assignee-identity">
              <span class="assignee-identity__mark" :class="`is-${getAssigneeTone(row)}`"></span>
              <div>
                <strong>{{ row.name || '未命名责任人' }}</strong>
                <small>{{ getPhoneLabel(row) }}</small>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="接收" min-width="180">
          <template #default="{ row }">
            <div class="receiver-cell">
              <StatusPill :tone="hasReceiver(row) ? 'green' : 'amber'">
                {{ formatWechatReceiver(row.wechat_openid) }}
              </StatusPill>
              <small>{{ getReceiverHint(row) }}</small>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="130">
          <template #default="{ row }">
            <StatusPill :tone="row.is_active ? 'green' : 'amber'">
              {{ row.is_active ? '启用' : '停用' }}
            </StatusPill>
          </template>
        </el-table-column>
        <el-table-column label="备注" min-width="180">
          <template #default="{ row }">
            <div class="notes-cell">
              {{ localizeFreeText(row.notes, '暂无备注') }}
            </div>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="120">
          <template #default="{ row }">
            <el-button size="small" type="primary" @click="openDialog(row)">编辑</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑责任人' : '新增责任人'" width="520px">
      <el-form :model="form" label-width="110px">
        <el-form-item label="姓名">
          <el-input v-model="form.name" />
        </el-form-item>
        <el-form-item label="手机号">
          <el-input v-model="form.phone" />
        </el-form-item>
        <el-form-item label="接收标识">
          <el-input v-model="form.wechat_openid" />
        </el-form-item>
        <el-form-item label="状态">
          <el-switch v-model="form.is_active" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.notes" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="submit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import {
  ElMessage,
  ElTable,
  ElTableColumn,
} from 'element-plus'
import AdminPageHeader from '../components/AdminPageHeader.vue'
import AdminStatStrip from '../components/AdminStatStrip.vue'
import StatusPill from '../components/StatusPill.vue'
import { useAssigneeStore } from '../stores/assignee'
import { createAssigneeFormModel, normalizeAssigneePayload } from '../utils/assigneeForm'
import { formatWechatReceiver, localizeFreeText } from '../utils/chineseDisplay'
import { buildReadFallbackNotice } from '../utils/readFallbackNotice'

const assigneeStore = useAssigneeStore()

const dialogVisible = ref(false)
const editingId = ref('')
const form = reactive(createAssigneeFormModel())
const readFallbackNotice = computed(() => buildReadFallbackNotice({
  error: assigneeStore.error,
  itemCount: assigneeStore.assignees.length,
  entityLabel: '责任人',
}))

const hasReceiver = (item = {}) => String(item.wechat_openid || '').trim().length > 0
const hasPhone = (item = {}) => String(item.phone || '').trim().length > 0

const activeAssignees = computed(() => assigneeStore.assignees.filter((item) => item.is_active))
const receiverReadyAssignees = computed(() => assigneeStore.assignees.filter((item) => hasReceiver(item)))
const phoneReadyAssignees = computed(() => assigneeStore.assignees.filter((item) => hasPhone(item)))
const inactiveAssignees = computed(() => assigneeStore.assignees.filter((item) => !item.is_active))
const assigneeAttentionQueue = computed(() => (
  assigneeStore.assignees
    .filter((item) => !item.is_active || !hasReceiver(item) || !hasPhone(item))
    .slice(0, 5)
))

const assigneeStatItems = computed(() => {
  const total = assigneeStore.assignees.length
  const active = activeAssignees.value.length
  const withReceiver = receiverReadyAssignees.value.length
  const inactive = inactiveAssignees.value.length
  const activePercent = total > 0 ? Math.round((active / total) * 100) : 0
  const receiverPercent = total > 0 ? Math.round((withReceiver / total) * 100) : 0
  const inactivePercent = total > 0 ? Math.round((inactive / total) * 100) : 0

  return [
    {
      label: '责任人总数',
      value: total,
      hint: total > 0 ? '可参与派单对象' : '请先新增责任人',
      tone: total > 0 ? 'blue' : 'amber',
      percent: Math.min(100, total * 18),
    },
    {
      label: '启用人数',
      value: active,
      hint: total > 0 ? `启用率 ${activePercent}%` : '暂无启用对象',
      tone: active > 0 ? 'green' : 'amber',
      percent: activePercent,
    },
    {
      label: '接收标识完整',
      value: withReceiver,
      hint: total > 0 ? `完整度 ${receiverPercent}%` : '等待配置接收标识',
      tone: receiverPercent >= 80 ? 'green' : withReceiver > 0 ? 'amber' : 'red',
      percent: receiverPercent,
    },
    {
      label: '停用人数',
      value: inactive,
      hint: inactive > 0 ? '不会接收派单' : '暂无停用对象',
      tone: inactive > 0 ? 'amber' : 'green',
      percent: inactivePercent,
    },
  ]
})

const assigneeCommandSummary = computed(() => {
  const total = assigneeStore.assignees.length
  const issueCount = assigneeAttentionQueue.value.length
  const readyCount = assigneeStore.assignees.filter((item) => item.is_active && hasReceiver(item)).length

  if (!total) {
    return {
      title: '通讯录等待录入',
      description: '新增责任人并补齐接收标识。',
    }
  }

  if (!issueCount) {
    return {
      title: '派单链路完整',
      description: `${readyCount} 名责任人可接收处置任务，告警闭环可以直接进入分派流程。`,
    }
  }

  return {
    title: `${issueCount} 项资料待补`,
    description: '优先处理停用、缺手机号和缺接收标识的档案，减少工单分派时的人工确认。',
  }
})

const assigneeCommandMetrics = computed(() => {
  const total = assigneeStore.assignees.length
  const active = activeAssignees.value.length
  const receiverReady = receiverReadyAssignees.value.length
  const issueCount = assigneeAttentionQueue.value.length

  return [
    {
      label: '启用对象',
      value: `${active}/${total}`,
      hint: active > 0 ? '可参与工单分派' : '暂无可派单对象',
      tone: active > 0 ? 'green' : 'amber',
    },
    {
      label: '接收标识',
      value: `${receiverReady}/${total}`,
      hint: receiverReady === total && total > 0 ? '公众号接收完整' : '仍需补录标识',
      tone: receiverReady === total && total > 0 ? 'green' : receiverReady > 0 ? 'amber' : 'red',
    },
    {
      label: '待补档案',
      value: issueCount,
      hint: issueCount > 0 ? '点击队列处理' : '无需补录',
      tone: issueCount > 0 ? 'amber' : 'green',
    },
  ]
})

const assigneeReadinessChecks = computed(() => {
  const total = assigneeStore.assignees.length
  const activeRate = total > 0 ? Math.round((activeAssignees.value.length / total) * 100) : 0
  const receiverRate = total > 0 ? Math.round((receiverReadyAssignees.value.length / total) * 100) : 0

  return [
    {
      label: '派单对象',
      value: total > 0 ? `${activeRate}%` : '待录入',
      hint: total > 0 ? '责任人启用率' : '暂无责任人档案',
      tone: activeRate >= 80 ? 'green' : activeRate > 0 ? 'amber' : 'red',
    },
    {
      label: '接收',
      value: total > 0 ? `${receiverRate}%` : '待配置',
      hint: '接收标识完整度',
      tone: receiverRate >= 80 ? 'green' : receiverRate > 0 ? 'amber' : 'red',
    },
    {
      label: '联系人电话',
      value: `${phoneReadyAssignees.value.length}/${total}`,
      hint: phoneReadyAssignees.value.length === total && total > 0 ? '电话完整' : '兜底联系',
      tone: phoneReadyAssignees.value.length === total && total > 0 ? 'green' : phoneReadyAssignees.value.length > 0 ? 'amber' : 'red',
    },
  ]
})

const getAssigneeTone = (row = {}) => {
  if (!row.is_active) {
    return 'amber'
  }
  if (!hasReceiver(row) || !hasPhone(row)) {
    return 'red'
  }
  return 'green'
}

const getAssigneeAttentionLabel = (row = {}) => {
  if (!row.is_active) {
    return '停用待启用'
  }
  if (!hasReceiver(row)) {
    return '补接收标识'
  }
  if (!hasPhone(row)) {
    return '补手机号'
  }
  return '资料完整'
}

const getPhoneLabel = (row = {}) => String(row.phone || '').trim() || '手机号待补'

const getReceiverHint = (row = {}) => (
  hasReceiver(row) ? '公众号接收已就绪' : '未配置公众号接收标识'
)

const resetForm = () => {
  Object.assign(form, createAssigneeFormModel())
  editingId.value = ''
}

const openDialog = (row = null) => {
  if (row) {
    editingId.value = row.id
    Object.assign(form, row)
  } else {
    resetForm()
  }
  dialogVisible.value = true
}

const submit = async () => {
  const payload = normalizeAssigneePayload(form)
  if (!payload.name) {
    ElMessage.error('请输入责任人姓名')
    return
  }

  try {
    if (editingId.value) {
      await assigneeStore.updateAssignee(editingId.value, payload)
      ElMessage.success('责任人已更新')
    } else {
      await assigneeStore.createAssignee(payload)
      ElMessage.success('责任人已创建')
    }
    dialogVisible.value = false
    resetForm()
  } catch (e) {
    ElMessage.error('保存失败')
  }
}

onMounted(() => {
  assigneeStore.fetchAssignees()
})
</script>

<style scoped>
.assignee-list {
  display: grid;
  gap: 12px;
  padding: 0;
}

.assignee-command-board {
  display: grid;
  grid-template-columns: minmax(0, 1.16fr) minmax(232px, 0.72fr) minmax(232px, 0.72fr);
  align-items: start;
  gap: 8px;
  min-width: 0;
}

.assignee-command-board__summary,
.assignee-command-board__queue,
.assignee-command-board__checks {
  position: relative;
  min-width: 0;
  overflow: hidden;
  border: 1px solid #dfe7f2;
  border-radius: 7px;
  background: #ffffff;
  box-shadow: none;
}

.assignee-command-board__summary::before,
.assignee-command-board__queue::before,
.assignee-command-board__checks::before {
  position: absolute;
  top: 0;
  left: 0;
  width: 2px;
  height: 100%;
  background: #2f7df6;
  content: "";
}

.assignee-command-board__summary {
  display: grid;
  grid-template-columns: minmax(0, 0.82fr) minmax(260px, 1fr);
  align-items: start;
  gap: 10px;
  padding: 12px 12px 12px 16px;
}

.command-copy {
  display: grid;
  align-content: center;
  gap: 4px;
  min-width: 0;
}

.command-copy span,
.board-title-row span,
.command-metric span,
.readiness-check span {
  display: block;
  color: #2f6fd8;
  font-size: 12px;
  font-weight: 700;
}

.command-copy strong {
  display: block;
  color: #10233f;
  font-size: 19px;
  line-height: 1.18;
}

.command-copy p {
  display: -webkit-box;
  margin: 2px 0 0;
  overflow: hidden;
  color: #64748b;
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
  gap: 6px !important;
  min-width: 0;
}

.command-metric {
  position: relative;
  display: grid;
  grid-template-rows: auto 1fr;
  gap: 4px;
  min-width: 0;
  min-height: 48px !important;
  height: auto !important;
  overflow: hidden;
  padding: 7px 9px;
  border: 1px solid #e2eaf4;
  border-radius: 5px;
  background: #f8fafc;
}

.command-metric::after,
.readiness-check::after {
  position: absolute;
  top: 10px;
  right: 10px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #2f7df6;
  box-shadow: none;
  content: "";
}

.command-metric.is-green::after,
.readiness-check.is-green::after,
.assignee-identity__mark.is-green {
  background: #13a782;
}

.command-metric.is-amber::after,
.readiness-check.is-amber::after,
.assignee-identity__mark.is-amber {
  background: #d9931b;
}

.command-metric.is-red::after,
.readiness-check.is-red::after,
.assignee-identity__mark.is-red {
  background: #df4b45;
}

.command-metric strong {
  display: block;
  color: #10233f;
  font-size: 17px;
  font-variant-numeric: tabular-nums;
  line-height: 1.12;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.command-metric small {
  display: block;
  min-width: 0;
  overflow: hidden;
  color: #71839b;
  font-size: 12px;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.assignee-command-board__queue,
.assignee-command-board__checks {
  padding: 12px 12px 12px 14px;
}

.board-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.board-title-row strong {
  color: #162b4c;
  font-size: 13px;
}

.assignee-queue {
  display: grid;
  gap: 8px;
}

.assignee-queue-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  width: 100%;
  min-height: 32px;
  padding: 7px 9px;
  border: 1px solid #dfe7f2;
  border-radius: 5px;
  color: #10233f;
  background: #f8fafc;
  cursor: pointer;
  transition: border-color 160ms ease, background 160ms ease;
}

.assignee-queue-item:hover {
  border-color: #9bbcf7;
  background: #eef5ff;
}

.assignee-queue-item.is-red {
  border-color: rgba(255, 93, 113, 0.28);
}

.assignee-queue-item.is-amber {
  border-color: rgba(247, 185, 85, 0.38);
}

.assignee-queue-item span,
.assignee-queue-item strong {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.assignee-queue-item span {
  font-weight: 700;
}

.assignee-queue-item strong {
  flex: 0 0 auto;
  color: #ef9b25;
  font-size: 12px;
}

.queue-empty {
  display: grid;
  min-height: 54px;
  place-items: center;
  color: #64748b;
  font-size: 13px;
  text-align: center;
}

.assignee-command-board__checks {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.readiness-check {
  position: relative;
  min-width: 0;
  padding: 7px 30px 7px 10px;
  border: 1px solid #e2eaf4;
  border-radius: 5px;
  background: #f8fafc;
}

.readiness-check strong {
  display: block;
  margin-top: 3px;
  color: #10233f;
  font-size: 17px;
  font-variant-numeric: tabular-nums;
  line-height: 1.12;
}

.readiness-check small {
  display: block;
  margin-top: 3px;
  color: #70829f;
  font-size: 12px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 14px;
}

.card-header small {
  display: block;
  margin-top: 4px;
  color: #73839e;
  font-size: 12px;
  font-weight: 400;
}

.header-actions {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 8px;
}

.read-fallback-alert {
  margin-bottom: 12px;
}

.assignee-table-card {
  border-color: #dfe7f2;
  border-radius: 7px;
  box-shadow: none;
}

.assignee-table-card :deep(.el-card__header) {
  padding: 12px 14px;
}

.assignee-table-card :deep(.el-card__body) {
  padding: 14px;
}

.assignee-table :deep(.el-table__row) {
  transition: background 160ms ease;
}

.assignee-table :deep(.el-table__row:hover) {
  box-shadow: inset 2px 0 0 #2f7df6;
}

.assignee-identity,
.receiver-cell {
  display: grid;
  min-width: 0;
}

.assignee-identity {
  grid-template-columns: 12px minmax(0, 1fr);
  align-items: center;
  gap: 10px;
}

.assignee-identity__mark {
  width: 10px;
  height: 34px;
  border-radius: 999px;
  background: #2f7df6;
  box-shadow: none;
}

.assignee-identity strong,
.assignee-identity small,
.receiver-cell small,
.notes-cell {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.assignee-identity strong {
  display: block;
  color: #132945;
  font-size: 14px;
}

.assignee-identity small,
.receiver-cell small {
  display: block;
  margin-top: 5px;
  color: #74839a;
  font-size: 12px;
}

.receiver-cell {
  gap: 6px;
}

.notes-cell {
  color: #4c5d73;
}

@media (max-width: 1180px) {
  .assignee-command-board {
    grid-template-columns: minmax(0, 1fr);
  }

  .assignee-command-board__summary {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 720px) {
  .command-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
  }

  .assignee-command-board__checks {
    grid-template-columns: minmax(0, 1fr);
  }

  .card-header {
    align-items: flex-start;
    flex-direction: column;
  }

  .header-actions {
    width: 100%;
    justify-content: space-between;
  }
}
</style>
