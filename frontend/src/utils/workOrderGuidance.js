function normalizeText(value = '') {
  return typeof value === 'string' ? value.trim() : ''
}

export function buildWorkOrderAssigneeSetupNotice({
  assigneeCount = 0,
  workOrderCount = 0,
} = {}) {
  if (Number(assigneeCount) > 0 || Number(workOrderCount) <= 0) {
    return null
  }

  return {
    type: 'warning',
    title: '\u5c1a\u672a\u914d\u7f6e\u8d23\u4efb\u4eba',
    message: '\u5f53\u524d\u5de5\u5355\u53ef\u7ee7\u7eed\u8bb0\u5f55\u5907\u6ce8\u548c\u72b6\u6001\uff0c\u4f46\u5206\u6d3e\u3001\u6d3e\u5355\u901a\u77e5\u548c\u8d85\u65f6\u63d0\u9192\u9700\u8981\u5148\u914d\u7f6e\u8d23\u4efb\u4eba\u3002',
    actionLabel: '\u53bb\u8d23\u4efb\u4eba\u7ba1\u7406',
  }
}

export function buildWorkOrderAuditEmptyNotice({
  resourceType = '',
  resourceId = '',
  itemCount = 0,
  error = '',
} = {}) {
  if (normalizeText(error) || resourceType !== 'work_order' || !normalizeText(resourceId) || Number(itemCount) > 0) {
    return null
  }

  return {
    type: 'info',
    title: '\u5f53\u524d\u5de5\u5355\u8fd8\u6ca1\u6709\u5ba1\u8ba1\u8bb0\u5f55',
    message: '\u8fd9\u901a\u5e38\u662f\u65e7\u5de5\u5355\u5728\u5de5\u5355\u5ba1\u8ba1\u4e0a\u7ebf\u524d\u521b\u5efa\uff1b\u540e\u7eed\u5206\u6d3e\u3001\u91cd\u65b0\u63a8\u9001\u3001\u5904\u7406\u5907\u6ce8\u548c\u72b6\u6001\u6d41\u8f6c\u4f1a\u81ea\u52a8\u8bb0\u5f55\u5230\u8fd9\u91cc\u3002',
  }
}
