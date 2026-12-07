import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

import { buildMcpClientSnippet, LLM_PROVIDER_PRESETS } from './aiMcpPresets'

const here = dirname(fileURLToPath(import.meta.url))
const settingsSource = readFileSync(resolve(here, '../views/Settings.vue'), 'utf-8')
const panelSource = readFileSync(resolve(here, '../components/AiMcpPanel.vue'), 'utf-8')
const elevatorConfigSource = readFileSync(resolve(here, '../views/ElevatorConfig.vue'), 'utf-8')
const appSource = readFileSync(resolve(here, '../App.vue'), 'utf-8')

describe('aiMcpPresets & Settings integration', () => {
  it('provides expected OpenAI-compatible provider presets', () => {
    expect(LLM_PROVIDER_PRESETS.deepseek.base_url).toBe('https://api.deepseek.com/v1')
    expect(LLM_PROVIDER_PRESETS.dashscope.default_model).toBe('qwen-plus')
    expect(LLM_PROVIDER_PRESETS.ollama.base_url).toBe('http://127.0.0.1:11434/v1')
  })

  it('builds valid MCP Streamable HTTP snippets for supported auth modes', () => {
    const bearerJson = JSON.parse(
      buildMcpClientSnippet({
        endpointUrl: 'https://demo.example.com/api/mcp',
        authMode: 'mcp_token',
        tokenPlaceholder: 'emcp_abc123',
        target: 'antigravity_or_cursor',
      }),
    )
    expect(bearerJson.mcpServers['elevator-monitor']).toEqual({
      url: 'https://demo.example.com/api/mcp',
      headers: { Authorization: 'Bearer emcp_abc123' },
    })

    const claudeJson = JSON.parse(
      buildMcpClientSnippet({
        endpointUrl: 'http://127.0.0.1:8000/api/mcp',
        authMode: 'operator_token',
        tokenPlaceholder: 'op-tok',
        target: 'claude_desktop',
      }),
    )
    expect(claudeJson.mcpServers['elevator-monitor']).toEqual({
      type: 'http',
      url: 'http://127.0.0.1:8000/api/mcp',
      headers: { 'X-Operator-Token': 'op-tok' },
    })
  })

  it('wires AiMcpPanel into Settings.vue with explicit Element Plus imports', () => {
    expect(settingsSource).toContain("import AiMcpPanel from '../components/AiMcpPanel.vue'")
    expect(settingsSource).toContain('<el-tab-pane label="AI 大模型与 MCP" name="aiMcp">')
    expect(settingsSource).toContain("activeTab !== 'aiMcp'")
    expect(panelSource).toContain("import { ElInputNumber, ElMessage, ElTable, ElTableColumn } from 'element-plus'")
  })

  it('wires autonomous AI provisioning and Auto-ROI controls in frontend views', () => {
    expect(panelSource).toContain('/ai/agent/execute')
    expect(panelSource).toContain('/ai/auto-provision')
    expect(panelSource).toContain('amp-trace-list')
    expect(panelSource).toContain('amp-prompt-card')
    expect(appSource).toContain('AiAssistantDrawer')
    expect(appSource).not.toContain('admin-ai-trigger')
    expect(appSource).toContain('admin-ai-fab')
    expect(elevatorConfigSource).toContain('AI 自动绘制 ROI')
    expect(elevatorConfigSource).toContain('/auto-roi')
  })
})
