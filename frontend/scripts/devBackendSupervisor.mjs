import { spawn } from 'node:child_process'
import { closeSync, openSync } from 'node:fs'
import { mkdir } from 'node:fs/promises'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

export const BACKEND_HEALTH_URL = 'http://127.0.0.1:8000/health'
const DEFAULT_WAIT_TIMEOUT_MS = 30_000
const DEFAULT_POLL_INTERVAL_MS = 500

function getProjectRoot() {
  return resolve(dirname(fileURLToPath(import.meta.url)), '..', '..')
}

export function buildWindowsBackendSupervisorCommand() {
  return 'set "BACKEND_OPEN_EXISTING=0" && set "BACKEND_AUTO_RESTART=1" && call deploy\\windows\\start_backend.bat'
}

export async function requestBackendHealth(url = BACKEND_HEALTH_URL, fetchImpl = fetch) {
  try {
    const response = await fetchImpl(url, { cache: 'no-store', signal: AbortSignal.timeout(1_500) })
    return response.ok
  } catch {
    return false
  }
}

export function createDevBackendSupervisor({
  healthCheck = requestBackendHealth,
  spawnProcess = spawn,
  platform = process.platform,
  sleep = (ms) => new Promise((resolveSleep) => setTimeout(resolveSleep, ms)),
  rootDir = getProjectRoot(),
  logDir = resolve(getProjectRoot(), 'logs'),
} = {}) {
  let child = null
  let ensurePromise = null

  async function start() {
    if (platform !== 'win32') {
      return false
    }

    if (child && !child.killed && child.exitCode == null) {
      return false
    }

    await mkdir(logDir, { recursive: true })
    const stdoutPath = resolve(logDir, 'frontend-dev-backend.out.log')
    const stderrPath = resolve(logDir, 'frontend-dev-backend.err.log')
    const stdoutFd = openSync(stdoutPath, 'a')
    const stderrFd = openSync(stderrPath, 'a')

    try {
      child = spawnProcess('cmd.exe', ['/d', '/s', '/c', buildWindowsBackendSupervisorCommand()], {
        cwd: rootDir,
        detached: true,
        stdio: ['ignore', stdoutFd, stderrFd],
        windowsHide: true,
      })
      child?.unref?.()
    } finally {
      closeSync(stdoutFd)
      closeSync(stderrFd)
    }
    return true
  }

  async function waitUntilHealthy(timeoutMs) {
    const deadline = Date.now() + timeoutMs
    while (Date.now() < deadline) {
      if (await healthCheck()) {
        return true
      }
      await sleep(DEFAULT_POLL_INTERVAL_MS)
    }
    return healthCheck()
  }

  async function ensure({ waitForHealth = false, timeoutMs = DEFAULT_WAIT_TIMEOUT_MS } = {}) {
    if (await healthCheck()) {
      return { healthy: true, started: false, reused: true }
    }

    const started = await start()
    if (!waitForHealth) {
      return { healthy: false, started, reused: false }
    }

    return { healthy: await waitUntilHealthy(timeoutMs), started, reused: false }
  }

  function ensureOnce(options) {
    if (!ensurePromise) {
      ensurePromise = ensure(options).finally(() => {
        ensurePromise = null
      })
    }
    return ensurePromise
  }

  function dispose() {
    if (child && !child.killed) {
      child.unref?.()
    }
    child = null
  }

  return { ensure, ensureOnce, dispose }
}



