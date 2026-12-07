import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

import { metricIcons } from '../src/utils/metricIcons'

describe('UI vector icon system', () => {
  it('exports Lucide component icons from metricIcons instead of legacy PNG paths', () => {
    const entries = Object.entries(metricIcons)
    expect(entries.length).toBeGreaterThanOrEqual(6)

    for (const [key, icon] of entries) {
      expect(typeof icon, `metricIcons.${key} should be a component function`).toBe('function')
      expect(String(icon)).not.toContain('/assets/generated-icons/')
    }
  })

  it('uses vector icons for DashboardScreen analysis cards without legacy cyber PNGs', () => {
    const dashboardSource = readFileSync(
      resolve(__dirname, '../src/views/DashboardScreen.vue'),
      'utf8',
    )
    const shaftSkinSource = readFileSync(
      resolve(__dirname, '../src/styles/screen-skin-shaft.css'),
      'utf8',
    )

    expect(dashboardSource).not.toContain('ai-analysis.png')
    expect(dashboardSource).not.toContain('elevator-device.png')
    expect(dashboardSource).not.toContain('system-settings.png')
    expect(dashboardSource).toContain('<span class="analysis-card__icon"')
    expect(dashboardSource).toContain('<component :is="item.iconComponent"')
    expect(shaftSkinSource).toContain(".dashboard-screen-frame[data-screen-skin='shaft'] .analysis-card__icon.is-amber")
  })

  it('renders component icons cleanly in AdminStatStrip and avoids img icon binding in AlarmList', () => {
    const statStripSource = readFileSync(
      resolve(__dirname, '../src/components/AdminStatStrip.vue'),
      'utf8',
    )
    const alarmListSource = readFileSync(
      resolve(__dirname, '../src/views/AlarmList.vue'),
      'utf8',
    )

    expect(statStripSource).toContain('<component :is="item.icon"')
    expect(statStripSource).toContain('.admin-stat-card__icon.is-green')
    expect(alarmListSource).not.toContain('trend-summary-icon')
    expect(alarmListSource).not.toContain(':src="card.icon"')
  })

  it('prevents layout shift and transform twitch on loading el-button elements', () => {
    const frameworkCss = readFileSync(
      resolve(__dirname, '../src/styles/admin-framework.css'),
      'utf8',
    )
    const darkMotionCss = readFileSync(
      resolve(__dirname, '../src/styles/admin-dark-motion.css'),
      'utf8',
    )

    expect(frameworkCss).not.toMatch(/\.admin-main \.el-button\s*\{[^}]*transition:\s*all\b/)
    expect(frameworkCss).toContain('.el-button.is-loading > .el-icon.is-loading')
    expect(frameworkCss).toContain('margin-left: 0 !important;')
    expect(darkMotionCss).toContain('.el-button--primary:not(.is-loading):not(.is-disabled):hover')
    expect(darkMotionCss).toContain('.el-button--primary:not(.is-loading):not(.is-disabled):active')
  })

  it('keeps link buttons uncrushed and renders modern notice cards for WeChat guidance', () => {
    const frameworkCss = readFileSync(
      resolve(__dirname, '../src/styles/admin-framework.css'),
      'utf8',
    )
    const appSource = readFileSync(
      resolve(__dirname, '../src/App.vue'),
      'utf8',
    )
    const settingsSource = readFileSync(
      resolve(__dirname, '../src/views/Settings.vue'),
      'utf8',
    )

    expect(frameworkCss).toContain('.admin-main .el-button--primary:not(.is-link)')
    expect(frameworkCss).not.toContain('border-left: 3px solid var(--admin-accent)')
    expect(appSource).toContain('class="wechat-guidance-card__body"')
    expect(settingsSource).toContain('class="wechat-notice-card"')
    expect(settingsSource).toContain('class="wechat-missing-chips"')
  })

  it('removes redundant intro subtitles from headers and panel cards', () => {
    const drawer = readFileSync(resolve(__dirname, '../src/components/AiAssistantDrawer.vue'), 'utf8')
    const pageHeader = readFileSync(resolve(__dirname, '../src/components/AdminPageHeader.vue'), 'utf8')
    const aiMcp = readFileSync(resolve(__dirname, '../src/components/AiMcpPanel.vue'), 'utf8')
    const commercial = readFileSync(resolve(__dirname, '../src/components/CommercialOpsPanel.vue'), 'utf8')
    const hotUpdate = readFileSync(resolve(__dirname, '../src/components/HotUpdatePanel.vue'), 'utf8')
    const followUps = readFileSync(resolve(__dirname, '../src/components/ProjectFollowUps.vue'), 'utf8')
    const projectAccess = readFileSync(resolve(__dirname, '../src/views/ProjectAccess.vue'), 'utf8')

    expect(drawer).not.toContain('一句话新增电梯、自动画 ROI、调优阈值与检查平台状态')
    expect(drawer).not.toContain('aad-provision-tip')
    expect(pageHeader).not.toContain('admin-page-header__subtitle')
    expect(aiMcp).not.toContain('支持 DeepSeek、通义千问')
    expect(commercial).not.toContain('按保留天数自动清理过期抓拍')
    expect(hotUpdate).not.toContain('覆盖重装与热更新均不会清空')
    expect(followUps).not.toContain('优先查看紧急报警')
    expect(projectAccess).not.toContain('每个项目对应一个小区或维保片区')
  })
})
