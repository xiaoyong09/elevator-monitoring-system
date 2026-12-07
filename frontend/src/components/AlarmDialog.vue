<template>
  <el-dialog
    v-model="dialogVisible"
    :title="dialogTitle"
    width="520px"
    :close-on-click-modal="false"
    @close="handleClose"
  >
    <div class="alarm-content" v-if="alarm">
      <el-alert
        :title="localizeFreeText(alarm.description, '现场告警记录')"
        type="error"
        :closable="false"
        show-icon
        class="alarm-alert"
      >
      </el-alert>

      <el-descriptions :column="2" border class="alarm-info">
        <el-descriptions-item label="电梯名称">{{ formatEntityName(alarm.elevator_name || alarm.elevator_id, '电梯') }}</el-descriptions-item>
        <el-descriptions-item label="报警位置">{{ formatLocationLabel(alarm.location) }}</el-descriptions-item>
        <el-descriptions-item label="报警类型">{{ getAlarmTypeText(alarm.alarm_type) }}</el-descriptions-item>
        <el-descriptions-item label="发生时间">{{ formatTime(alarm.occurred_at) }}</el-descriptions-item>
        <el-descriptions-item label="当前状态">
          <el-tag :type="getStatusType(alarm.status)">{{ getStatusText(alarm.status) }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="持续时间">{{ getDuration(alarm.occurred_at) }}</el-descriptions-item>
      </el-descriptions>

      <div class="alarm-actions">
        <el-button type="primary" @click="handleStart">开始处理</el-button>
        <el-button type="success" @click="handleResolve">标记解决</el-button>
        <el-button @click="handleClose">关闭</el-button>
      </div>
    </div>
  </el-dialog>
</template>

<script setup>
import { computed, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { formatEntityName, formatLocationLabel, localizeFreeText, localizeStatusCode } from '../utils/chineseDisplay'

const props = defineProps({
  visible: Boolean,
  alarm: Object
})

const emit = defineEmits(['update:visible', 'handle'])

const dialogVisible = computed({
  get: () => props.visible,
  set: (val) => emit('update:visible', val)
})

const dialogTitle = computed(() => (
  props.alarm?.alarm_type ? getAlarmTypeText(props.alarm.alarm_type) : '电梯安全报警'
))

const handleClose = () => {
  emit('update:visible', false)
}

const handleStart = () => {
  emit('handle', 'handle', props.alarm)
  ElMessage.success('已标记为处理中')
}

const handleResolve = () => {
  emit('handle', 'resolve', props.alarm)
  ElMessage.success('报警已解决')
}

const getAlarmTypeText = (type) => {
  const map = {
    'trap': '困人报警',
    'door_block': '挡门报警',
    'door_cycle': '反复开关门',
    'ebike': '电动车入梯',
    'offline': '设备离线',
    'other': '其他'
  }
  return map[type] || localizeStatusCode(type, '其他')
}

const getStatusText = (status) => {
  const map = {
    'pending': '待处理',
    'handling': '处理中',
    'resolved': '已解决',
    'closed': '已关闭'
  }
  return map[status] || localizeStatusCode(status)
}

const getStatusType = (status) => {
  const map = {
    'pending': 'danger',
    'handling': 'warning',
    'resolved': 'success',
    'closed': 'info'
  }
  return map[status] || ''
}

const formatTime = (time) => {
  if (!time) return '-'
  return new Date(time).toLocaleString('zh-CN')
}

const getDuration = (startTime) => {
  if (!startTime) return '-'
  const diff = Date.now() - new Date(startTime).getTime()
  const minutes = Math.floor(diff / 60000)
  const hours = Math.floor(minutes / 60)
  if (hours > 0) {
    return `${hours}小时${minutes % 60}分钟`
  }
  return `${minutes}分钟`
}

watch(() => props.alarm, (newVal) => {
  if (newVal) {
    // 播放提示音
    const audio = new Audio()
    audio.src = 'data:audio/wav;base64,UklGRnoGAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQoGAACBhYqFbF1fdJivrJBhNjVgodDbq2EcBj+a2teleTs='
    audio.play().catch(() => {})
  }
})
</script>

<style scoped>
.alarm-content {
  padding: 6px 0 4px;
  font-variant-numeric: tabular-nums;
}

.alarm-alert {
  margin-bottom: 16px;
  border-left: 4px solid var(--admin-red, #f16b78);
}

.alarm-info {
  margin-bottom: 18px;
}

.alarm-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 12px;
  border-top: 1px solid var(--admin-line-soft, #1f2e3f);
}
</style>
