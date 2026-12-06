import { localizeStatusCode } from './chineseDisplay'

export function getWorkOrderStatusText(status) {
  const map = {
    pending: '待派发',
    notified: '已通知',
    acknowledged: '已确认',
    handling: '处理中',
    resolved: '已解决',
    closed: '已关闭',
  }
  return map[status] || localizeStatusCode(status)
}

export function getWorkOrderStatusTag(status) {
  const map = {
    pending: 'warning',
    notified: 'success',
    acknowledged: 'info',
    handling: 'primary',
    resolved: 'success',
    closed: 'info',
  }
  return map[status] || 'info'
}

export function getMessageStatusText(status) {
  const map = {
    pending: '待发送',
    success: '发送成功',
    failed: '发送失败',
  }
  return map[status] || localizeStatusCode(status)
}

export function getMessageStatusTag(status) {
  const map = {
    pending: 'warning',
    success: 'success',
    failed: 'danger',
  }
  return map[status] || 'info'
}
