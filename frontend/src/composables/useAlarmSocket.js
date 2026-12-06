import { onUnmounted } from 'vue'
import { buildWsUrl } from '../utils/api'
import {
  getBackendConnectionSnapshot,
  getBackendReconnectDelayMs,
} from '../utils/backendConnection'

const DEFAULT_HEARTBEAT_INTERVAL_MS = 15_000

function getCurrentBackendReconnectDelayMs() {
  return getBackendConnectionSnapshot().reconnecting ? getBackendReconnectDelayMs() : 0
}

export function createAlarmSocketController({
  createSocket,
  buildUrl,
  onAlarm,
  onStatus = () => {},
  reconnectDelay = 3000,
  heartbeatInterval = DEFAULT_HEARTBEAT_INTERVAL_MS,
  setTimeoutFn = setTimeout,
  clearTimeoutFn = clearTimeout,
  setIntervalFn = setInterval,
  clearIntervalFn = clearInterval,
  getBackendReconnectDelayMsFn = getCurrentBackendReconnectDelayMs,
}) {
  let socket = null
  let reconnectTimer = null
  let heartbeatTimer = null
  let intentionalClose = false
  let reconnectGeneration = 0
  let reconnectAttempts = 0
  let awaitingPong = false

  const clearReconnectTimer = () => {
    if (reconnectTimer) {
      clearTimeoutFn(reconnectTimer)
      reconnectTimer = null
    }
    reconnectGeneration += 1
  }

  const clearHeartbeatTimer = () => {
    if (heartbeatTimer) {
      clearIntervalFn(heartbeatTimer)
      heartbeatTimer = null
    }
  }

  const reportStatus = (status) => {
    onStatus(status)
  }

  const scheduleReconnect = () => {
    if (reconnectTimer) {
      return
    }

    const backendDelay = Number(getBackendReconnectDelayMsFn() || 0)
    const socketDelay = Math.min(30_000, reconnectDelay * (2 ** Math.min(reconnectAttempts, 4)))
    reconnectAttempts += 1
    const delay = Math.max(socketDelay, Number.isFinite(backendDelay) ? backendDelay : 0)
    const generation = ++reconnectGeneration
    reconnectTimer = setTimeoutFn(() => {
      if (generation !== reconnectGeneration || intentionalClose) {
        return
      }

      connect()
    }, delay)
  }

  const isSocketActive = (targetSocket) => {
    if (!targetSocket) {
      return false
    }

    if (targetSocket.readyState == null || typeof WebSocket === 'undefined') {
      return true
    }

    return targetSocket.readyState === WebSocket.CONNECTING || targetSocket.readyState === WebSocket.OPEN
  }

  const startHeartbeat = (targetSocket) => {
    clearHeartbeatTimer()
    heartbeatTimer = setIntervalFn(() => {
      if (socket !== targetSocket) {
        clearHeartbeatTimer()
        return
      }

      if (targetSocket.readyState != null && targetSocket.readyState !== WebSocket.OPEN) {
        return
      }

      try {
        if (awaitingPong) {
          targetSocket.close()
          return
        }
        awaitingPong = true
        targetSocket.send('ping')
      } catch (_error) {
        targetSocket.close()
      }
    }, heartbeatInterval)
  }

  const detachAndClose = () => {
    clearHeartbeatTimer()

    if (!socket) {
      return
    }

    socket.onopen = null
    socket.onmessage = null
    socket.onclose = null
    socket.onerror = null
    socket.close()
    socket = null
  }

  const connect = () => {
    if (isSocketActive(socket)) {
      return
    }

    clearReconnectTimer()
    intentionalClose = false
    detachAndClose()

    reportStatus('connecting')
    const nextSocket = createSocket(buildUrl('/ws/alarms'))
    socket = nextSocket

    nextSocket.onopen = () => {
      if (socket === nextSocket) {
        reconnectAttempts = 0
        awaitingPong = false
        startHeartbeat(nextSocket)
        reportStatus('open')
      }
    }

    nextSocket.onmessage = (event) => {
      let payload
      try {
        if (event.data === 'pong') {
          awaitingPong = false
          return
        }
        payload = JSON.parse(event.data)
      } catch (e) {
        reportStatus('message_error')
        return
      }

      if (payload.type === 'new_alarm') {
        onAlarm(payload.data)
      }
    }

    nextSocket.onerror = () => {
      if (socket === nextSocket) {
        reportStatus('error')
      }
    }

    nextSocket.onclose = () => {
      if (socket !== nextSocket) {
        return
      }

      socket = null
      clearHeartbeatTimer()
      if (!intentionalClose) {
        reportStatus('reconnecting')
        scheduleReconnect()
      }
    }
  }

  const disconnect = () => {
    intentionalClose = true
    reconnectAttempts = 0
    awaitingPong = false
    clearReconnectTimer()
    clearHeartbeatTimer()
    detachAndClose()
    reportStatus('closed')
  }

  return {
    connect,
    disconnect,
  }
}

export function useAlarmSocket({ onAlarm, onStatus }) {
  const controller = createAlarmSocketController({
    createSocket: (url) => new WebSocket(url),
    buildUrl: buildWsUrl,
    onAlarm,
    onStatus,
  })

  onUnmounted(() => {
    controller.disconnect()
  })

  return controller
}
