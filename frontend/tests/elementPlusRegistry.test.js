import { readdirSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

describe('Element Plus component registry', () => {
  it('keeps admin shell components in the global registry', () => {
    const source = readFileSync(resolve(__dirname, '../src/main.js'), 'utf8')

    expect(source).toContain('ElContainer')
    expect(source).toContain('ElMenu')
    expect(source).toContain('ElButton')
    expect(source).not.toContain('ElDatePicker')
    expect(source).not.toContain('ElRadioButton')
    expect(source).not.toContain('ElTable')
  })

  it('keeps Element Plus styles scoped to registered components', () => {
    const source = readFileSync(resolve(__dirname, '../src/main.js'), 'utf8')

    expect(source).not.toContain("element-plus/dist/index.css")
    expect(source).not.toContain("element-plus/es/components/radio-button/style/css")
    expect(source).not.toContain("element-plus/es/components/table/style/css")
    expect(source).toContain("element-plus/es/components/message-box/style/css")
    expect(source).toContain("element-plus/es/components/loading/style/css")
  })

  it('lazy-loads rich Element Plus styles from route components', () => {
    const routerSource = readFileSync(resolve(__dirname, '../src/router/index.js'), 'utf8')
    const viewsDir = resolve(__dirname, '../src/views')
    const richStyleImportPattern =
      /element-plus\/es\/components\/(button-group|date-picker|drawer|image|input-number|page-header|pagination|radio-button|radio-group|segmented|skeleton|slider|step|steps|table|table-column|tab-pane|tabs|timeline|timeline-item)\/style\/css/

    const eagerViewImports = readdirSync(viewsDir)
      .filter((fileName) => fileName.endsWith('.vue'))
      .filter((fileName) =>
        richStyleImportPattern.test(readFileSync(resolve(viewsDir, fileName), 'utf8')),
      )

    expect(eagerViewImports).toEqual([])
    expect(routerSource).toContain("element-plus/theme-chalk/el-table.css?inline")
    expect(routerSource).toContain('data-element-plus-lazy-style')
  })
})
