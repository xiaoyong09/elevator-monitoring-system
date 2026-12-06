const statusLabels = {
  ready: '现场图片已就绪', partial: '部分现场图片可查看', pending: '现场截图正在保存',
  missing: '现场图片文件暂不可用', failed: '本次截图未成功', unavailable: '暂无现场图片',
  simulation: '本次模拟未生成现场图片',
}
const reasons = {
  monitor_not_running: '报警时视频监控未运行。',
  frozen_trigger_frame_unavailable: '报警时刻的冻结画面未能取得。',
  frozen_snapshot_save_failed: '报警时刻画面保存未成功。',
  latest_frame_unavailable: '报警时未取得可用画面。',
  post_processing_queue_full: '取证任务繁忙，请稍后刷新。',
  snapshot_save_failed: '现场图片保存未成功。',
}
export function evidenceStatus(evidence = {}) {
  return {
    label: statusLabels[evidence.status] || statusLabels.unavailable,
    description: evidence.status === 'pending' ? '报警消息先行发送，图片保存后会自动出现在这里。' :
      evidence.status === 'simulation' ? '此模拟仅验证处置流程，不代表视频识别或真实取证。' :
        reasons[evidence.reason] || (['missing', 'failed', 'unavailable'].includes(evidence.status) ? '可继续接单核查；本次记录不会用当前实时画面替换报警图片。' : ''),
  }
}
export function evidenceImageLabel(item = {}) {
  return item.kind === 'context' ? '报警前后辅助画面' : item.kind === 'trigger' ? '报警时刻截图' : '报警附图（时刻待核实）'
}
export function evidenceTime(value) {
  if (!value) return '未记录'
  return String(value).replace('T', ' ').slice(0, 23)
}
export function evidenceAlignment(item = {}) {
  if (item.kind === 'context') {
    const offset = item.offset_seconds
    return typeof offset === 'number' && Number.isFinite(offset) ?
      offset === 0 ? '与报警时间接近的辅助画面' : `报警${offset < 0 ? '前' : '后'} ${Math.abs(offset).toFixed(1)} 秒` : '辅助画面可能与报警时刻状态不同'
  }
  return item.paired === true ? '图片与报警分析帧已配对' : '图片与分析状态的配对尚未确认'
}
export function evidenceImageUrl(item, retry = 0) {
  // Only the known same-origin image endpoint may receive employee cookies.
  const url = String(item?.url || '')
  if (!/^\/api\/access\/alarms\/[^/?#]+\/images\/\d+\?v=[a-f0-9]{20}$/.test(url)) return ''
  return retry > 0 ? `${url}&retry=${Number(retry) || 0}` : url
}
