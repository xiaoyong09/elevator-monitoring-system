const REALTIME_LINK_STATUS = {
  connecting: {
    tone: 'blue',
    text: '实时链路连接中',
    shortText: '连接中',
    railText: '实时告警链路连接中',
    attention: true,
  },
  open: {
    tone: 'green',
    text: '实时链路在线',
    shortText: '在线',
    railText: '实时告警链路在线',
    attention: false,
  },
  reconnecting: {
    tone: 'amber',
    text: '实时链路重连中',
    shortText: '重连中',
    railText: '实时告警链路重连中',
    attention: true,
  },
  error: {
    tone: 'red',
    text: '实时链路异常',
    shortText: '异常',
    railText: '实时告警链路异常',
    attention: true,
  },
  message_error: {
    tone: 'amber',
    text: '实时消息待校验',
    shortText: '待校验',
    railText: '收到异常消息，等待下一帧',
    attention: true,
  },
  closed: {
    tone: 'blue',
    text: '实时链路关闭',
    shortText: '关闭',
    railText: '实时告警链路关闭',
    attention: false,
  },
}

export function getRealtimeLinkStatus(status) {
  return REALTIME_LINK_STATUS[status] || REALTIME_LINK_STATUS.connecting
}
