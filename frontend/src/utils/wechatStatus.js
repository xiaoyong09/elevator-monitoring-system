import { localizeStatusCode } from './chineseDisplay'

const WECHAT_ERROR_LABELS = {
  missing_assignee: '尚未绑定责任人',
  missing_openid: '责任人缺少微信接收标识',
  openid_not_ready: '接收人未就绪',
  wechat_disabled: '公众号推送未启用',
  wechat_not_configured: '公众号模板消息未完成配置',
  wechat_service_unavailable: '公众号推送服务不可用',
  wechat_status_unknown: '公众号状态未同步',
}

const WECHAT_FIELD_LABELS = {
  wechat_enabled: '启用公众号推送',
  wechat_app_id: '公众号应用编号',
  wechat_app_secret: '公众号应用密钥',
  wechat_template_id_trap: '困人模板编号',
  wechat_template_id_door_block: '挡门模板编号',
}

function normalizeText(value = '') {
  return String(value || '').trim()
}

function getAssigneeDisplayName(assignee = null) {
  return normalizeText(assignee?.name) || '当前责任人'
}

export function getWeChatErrorText(error = '') {
  return WECHAT_ERROR_LABELS[normalizeText(error)] || (error ? localizeStatusCode(error, '公众号链路验证失败') : '')
}

export function getWeChatFieldText(field = '') {
  return WECHAT_FIELD_LABELS[normalizeText(field)] || '未知字段'
}

export function hasWeChatOpenId(assignee = null) {
  return Boolean(normalizeText(assignee?.wechat_openid))
}

export function deriveWeChatNotificationBlocker({
  status = null,
  assignee = null,
} = {}) {
  if (!status) {
    return {
      blocked: true,
      code: 'wechat_status_unknown',
      title: '公众号状态未同步',
      message: '请先刷新公众号状态，确认配置和接收人档案后再发送通知。',
      actionLabel: '去公众号配置',
      actionTarget: 'settings-wechat',
    }
  }

  if (!status.configured) {
    const missingFields = Array.isArray(status.missing_fields) ? status.missing_fields : []
    const missingText = missingFields.length
      ? `缺少 ${missingFields.map(getWeChatFieldText).join('、')}。`
      : ''
    return {
      blocked: true,
      code: 'wechat_not_configured',
      title: '公众号配置未完成',
      message: `${missingText}请先完成公众号凭据和模板配置，否则工单通知会直接失败。`,
      actionLabel: '去公众号配置',
      actionTarget: 'settings-wechat',
    }
  }

  if (!assignee?.id) {
    return {
      blocked: true,
      code: 'missing_assignee',
      title: '尚未绑定责任人',
      message: '请先选择具备微信接收标识的责任人，再发送派单通知或催办提醒。',
      actionLabel: '去责任人管理',
      actionTarget: 'assignees',
    }
  }

  if (!hasWeChatOpenId(assignee)) {
    return {
      blocked: true,
      code: 'missing_openid',
      title: '责任人缺少微信接收标识',
      message: `${getAssigneeDisplayName(assignee)} 未配置微信接收标识，请先补齐后再发送通知。`,
      actionLabel: '补责任人接收标识',
      actionTarget: 'assignees',
      assigneeId: normalizeText(assignee.id),
    }
  }

  return {
    blocked: false,
    code: '',
    title: '公众号通知可发送',
    message: '公众号配置和责任人接收标识已满足派单通知前置条件。',
    actionLabel: '',
    actionTarget: '',
  }
}

export function deriveWeChatGuidance(status) {
  if (!status) {
    return {
      showReminder: false,
      level: 'info',
      title: '',
      description: '',
    }
  }

  if (!status.configured) {
    return {
      showReminder: true,
      level: 'warning',
      title: '公众号推送未完成配置',
      description: '请先完成公众号凭据、模板编号和启用状态，否则工单通知会在派发环节失败。',
    }
  }

  const hasAssigneeStats = (
    status.assignee_count !== undefined
    || status.openid_ready_count !== undefined
    || status.openid_missing_count !== undefined
  )
  const assigneeCount = Number(status.assignee_count || 0)
  const openidReadyCount = Number(status.openid_ready_count || 0)
  const openidMissingCount = Number(status.openid_missing_count || 0)

  if (hasAssigneeStats && assigneeCount === 0) {
    return {
      showReminder: true,
      level: 'warning',
      title: '尚未配置公众号接收人',
      description: '请先新增责任人并填写微信接收标识，工单才能稳定送达现场人员。',
    }
  }

  if (hasAssigneeStats && openidReadyCount === 0) {
    return {
      showReminder: true,
      level: 'warning',
      title: '责任人缺少微信接收标识',
      description: '当前没有任何责任人具备公众号接收能力，请先补齐微信接收标识。',
    }
  }

  if (hasAssigneeStats && openidMissingCount > 0) {
    return {
      showReminder: true,
      level: 'warning',
      title: '部分责任人缺少微信接收标识',
      description: `还有 ${openidMissingCount} 名责任人缺少微信接收标识，分派给这些人员时通知会被前置阻断。`,
    }
  }

  if (status.validation_status !== 'success') {
    return {
      showReminder: true,
      level: 'warning',
      title: '公众号推送尚未验证',
      description: status.validation_error
        ? getWeChatErrorText(status.validation_error)
        : '请发送测试消息确认公众号模板消息链路可用。',
    }
  }

  return {
    showReminder: false,
    level: 'success',
    title: '公众号推送已验证',
    description: '',
  }
}
