import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

describe('ProjectAccess project list clarity', () => {
  it('renders a clear project list table, collapsible creation drawer, and elevator scope filter', () => {
    const source = readFileSync(
      resolve(__dirname, '../src/views/ProjectAccess.vue'),
      'utf8',
    )

    expect(source).toContain('<h2>项目列表</h2>')
    expect(source).toContain('v-for="p in projectRows"')
    expect(source).toContain('showCreateProject')
    expect(source).toContain("elevatorScope === 'all'")
    expect(source).toContain('全部电梯 ({{ snapshot.elevators.length }})')
    expect(source).toContain('当前项目 ({{ currentProjectElevatorCount }})')
    expect(source).toContain('新建片区以分组')
    expect(source).toContain('`${snapshot.value.projects.length}项目 · ${snapshot.value.elevators.length}梯`')
  })
})
