import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))
const source = readFileSync(resolve(here, 'DashboardScreen.vue'), 'utf-8')

describe('DashboardScreen command strip', () => {
  it('does not show the current split command tile', () => {
    const commandItemsStart = source.indexOf('const commandItems = computed(() => [')
    const commandItemsEnd = source.indexOf('])', commandItemsStart)
    const commandItemsSource = source.slice(commandItemsStart, commandItemsEnd)

    expect(commandItemsSource).not.toContain("key: 'split'")
    expect(commandItemsSource).not.toContain("label: '当前分屏'")
  })
})
