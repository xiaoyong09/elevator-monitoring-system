import assert from 'node:assert/strict'
import test from 'node:test'

import {
  buildWindowsBackendSupervisorCommand,
  createDevBackendSupervisor,
} from './devBackendSupervisor.mjs'

test('Windows supervisor command starts the existing backend watchdog and writes diagnostics to logs', () => {
  const command = buildWindowsBackendSupervisorCommand()

  assert.match(command, /call deploy\\windows\\start_backend\.bat/)
  assert.match(command, /BACKEND_OPEN_EXISTING=0/)
  assert.match(command, /BACKEND_AUTO_RESTART=1/)
})

test('supervisor reuses a healthy backend without spawning a duplicate watchdog', async () => {
  const spawns = []
  const supervisor = createDevBackendSupervisor({
    healthCheck: async () => true,
    spawnProcess: (...args) => spawns.push(args),
    platform: 'win32',
  })

  const result = await supervisor.ensure({ waitForHealth: true })

  assert.deepEqual(result, { healthy: true, started: false, reused: true })
  assert.equal(spawns.length, 0)
})

test('supervisor starts the backend watchdog when health is down', async () => {
  const spawns = []
  let checks = 0
  const supervisor = createDevBackendSupervisor({
    healthCheck: async () => {
      checks += 1
      return checks > 1
    },
    spawnProcess: (...args) => {
      spawns.push(args)
      return { unref() {} }
    },
    platform: 'win32',
    sleep: async () => {},
  })

  const result = await supervisor.ensure({ waitForHealth: true, timeoutMs: 100 })

  assert.equal(result.healthy, true)
  assert.equal(result.started, true)
  assert.equal(spawns.length, 1)
  assert.equal(spawns[0][0], 'cmd.exe')
})

test('supervisor does not spawn duplicate watchdogs while its existing watchdog is still alive', async () => {
  const spawns = []
  const supervisor = createDevBackendSupervisor({
    healthCheck: async () => false,
    spawnProcess: (...args) => {
      spawns.push(args)
      return { killed: false, exitCode: null, unref() {} }
    },
    platform: 'win32',
  })

  await supervisor.ensure()
  await supervisor.ensure()

  assert.equal(spawns.length, 1)
})

