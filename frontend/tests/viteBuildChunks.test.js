import { describe, expect, it } from 'vitest'

import config from '../vite.config'

describe('vite production chunks', () => {
  it('keeps Element Plus modules in one chunk to avoid initialization order errors', () => {
    const manualChunks = config.build.rollupOptions.output.manualChunks

    expect(
      manualChunks('E:/project/node_modules/element-plus/es/components/table/src/table.vue.js'),
    ).toBe('element-plus')
    expect(
      manualChunks('E:/project/node_modules/element-plus/es/components/radio/src/radio2.js'),
    ).toBe('element-plus')
    expect(
      manualChunks('E:/project/node_modules/element-plus/theme-chalk/el-table.css'),
    ).toBe('element-plus')
  })
})
