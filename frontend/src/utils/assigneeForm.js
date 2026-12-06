export function createAssigneeFormModel() {
  return {
    name: '',
    phone: '',
    wechat_openid: '',
    is_active: true,
    notes: '',
  }
}

function normalizeText(value = '') {
  return typeof value === 'string' ? value.trim() : ''
}

export function normalizeAssigneePayload(source = {}) {
  return {
    name: normalizeText(source.name),
    phone: normalizeText(source.phone),
    wechat_openid: normalizeText(source.wechat_openid),
    is_active: source.is_active !== false,
    notes: normalizeText(source.notes),
  }
}
