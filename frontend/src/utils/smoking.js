export function smokingStateLabel(state) {
  return ({off:'已关闭',source_resolution_insufficient:'源视频清晰度不足，需至少640×360',source_resolution_exceeds_budget:'超过1080P资源预算，请调整码流',settings_changed:'设置已保存，等待新观测',waiting_for_person:'等待人员',waiting_for_fresh_clear_person:'等待新鲜、清晰且已确认的人员画面',yielding_to_safety_alarm:'优先处理困人报警',capacity_limited:'识别容量不足，已跳过',model_or_worker_unavailable:'模型或推理进程不可用',model_or_inference_unavailable:'模型不兼容或推理失败',candidate:'候选复核中',observing:'静默识别中',confirmed_suspected_smoking:'已记录疑似吸烟',monitor_stopped:'监控已停止'})[state] || '等待有效观测'
}
export function verdictLabel(value) {
  return ({unreviewed:'待复核',true_positive:'人工确认吸烟',false_positive:'误报',uncertain:'证据不足'})[value] || '待复核'
}
export function smokingVoiceLabel(voice = {}) {
  return ({silent_observation:'静默记录',queued:'排队中',rendering:'准备音频',sending:'发送设备中',sent:'已投递，实际出声待确认',unconfirmed:'设备投递未确认',cancelled:'已取消',expired:'已过期，不补播',failed:'失败',unavailable:'未播音或被更高优先级任务抑制'})[voice.status] || '等待语音结果'
}
