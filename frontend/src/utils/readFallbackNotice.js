import { localizeFreeText } from './chineseDisplay'

function normalizeErrorMessage(error) {
  const message = typeof error === 'string' ? error.trim() : ''
  return message ? localizeFreeText(message, '服务读取异常') : ''
}

export function buildReadFallbackNotice({
  error,
  itemCount = 0,
  entityLabel = '列表',
} = {}) {
  const message = normalizeErrorMessage(error)
  if (!message) {
    return null
  }

  if (itemCount > 0) {
    return {
      type: 'warning',
      title: `${entityLabel}数据刷新失败，当前显示的是上次成功结果`,
      message: `最近一次读取失败：${message}。请稍后刷新页面或重试。`,
    }
  }

  return {
    type: 'error',
    title: `${entityLabel}数据读取失败`,
    message: `最近一次读取失败：${message}。当前暂无可展示的数据，请检查服务状态后重试。`,
  }
}
