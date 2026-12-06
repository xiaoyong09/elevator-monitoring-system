import { onUnmounted } from 'vue'
import { buildWsUrl } from '../utils/api'

function closeSocket(socket) {
  if (!socket) {
    return
  }

  socket.onopen = null
  socket.onmessage = null
  socket.onerror = null
  socket.onclose = null
  socket.close()
}

export function createMonitorSessionController({
  isMonitoring,
  elevatorId,
  createSocket,
  buildUrl,
  onStats,
  recover,
  visibilityState,
  reconnectDelay = 1500,
  setTimeoutFn = setTimeout,
  clearTimeoutFn = clearTimeout,
}) {
  let socket = null
  let reconnectTimer = null

  const clearReconnectTimer = () => {
    if (reconnectTimer) {
      clearTimeoutFn(reconnectTimer)
      reconnectTimer = null
    }
  }

  const scheduleReconnect = () => {
    clearReconnectTimer()
    if (!isMonitoring() || visibilityState() !== 'visible') {
      return
    }

    reconnectTimer = setTimeoutFn(() => {
      recover({ reason: 'ws-close' })
    }, reconnectDelay)
  }

  const connect = () => {
    clearReconnectTimer()
    if (!isMonitoring()) {
      return
    }

    if (socket) {
      closeSocket(socket)
      socket = null
    }

    const nextSocket = createSocket(buildUrl(`/ws/monitor/${elevatorId()}`))
    socket = nextSocket

    nextSocket.onopen = () => {
      nextSocket.send(JSON.stringify({ type: 'subscribe' }))
    }

    nextSocket.onmessage = (event) => {
      const payload = JSON.parse(event.data)
      if (payload.type === 'stats') {
        onStats(payload.data)
      }
    }

    nextSocket.onclose = () => {
      if (socket === nextSocket) {
        socket = null
        scheduleReconnect()
      }
    }
  }

  const disconnect = () => {
    clearReconnectTimer()
    if (socket) {
      closeSocket(socket)
      socket = null
    }
  }

  return {
    connect,
    disconnect,
    scheduleReconnect,
  }
}

export function useMonitorSession({
  isMonitoring,
  elevatorId,
  onStats,
  recover,
}) {
  const controller = createMonitorSessionController({
    isMonitoring: () => Boolean(isMonitoring.value),
    elevatorId: () => elevatorId.value,
    createSocket: (url) => new WebSocket(url),
    buildUrl: buildWsUrl,
    onStats,
    recover,
    visibilityState: () => document.visibilityState,
  })

  onUnmounted(() => {
    controller.disconnect()
  })

  return controller
}
