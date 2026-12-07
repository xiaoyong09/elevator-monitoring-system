export const LLM_PROVIDER_PRESETS = {
  deepseek: {
    label: 'DeepSeek',
    base_url: 'https://api.deepseek.com/v1',
    default_model: 'deepseek-chat',
    default_vision_model: '',
  },
  dashscope: {
    label: '阿里云百炼 / 通义千问',
    base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    default_model: 'qwen-plus',
    default_vision_model: 'qwen-vl-plus',
  },
  volcengine: {
    label: '火山方舟 / 豆包',
    base_url: 'https://ark.cn-beijing.volces.com/api/v3',
    default_model: 'doubao-1-5-pro-32k-250115',
    default_vision_model: 'doubao-1-5-vision-pro-32k-250115',
  },
  zhipu: {
    label: '智谱 GLM',
    base_url: 'https://open.bigmodel.cn/api/paas/v4',
    default_model: 'glm-4-flash',
    default_vision_model: 'glm-4v-flash',
  },
  openai: {
    label: 'OpenAI',
    base_url: 'https://api.openai.com/v1',
    default_model: 'gpt-4o-mini',
    default_vision_model: 'gpt-4o-mini',
  },
  gemini: {
    label: 'Google Gemini (OpenAI 兼容)',
    base_url: 'https://generativelanguage.googleapis.com/v1beta/openai',
    default_model: 'gemini-2.5-flash',
    default_vision_model: 'gemini-2.5-flash',
  },
  ollama: {
    label: '本地 Ollama / vLLM',
    base_url: 'http://127.0.0.1:11434/v1',
    default_model: 'qwen2.5:7b',
    default_vision_model: 'qwen2.5vl:7b',
  },
  openai_compatible: {
    label: '自定义 OpenAI 兼容网关',
    base_url: '',
    default_model: '',
    default_vision_model: '',
  },
}

export function buildMcpClientSnippet({
  endpointUrl = 'http://127.0.0.1:8000/api/mcp',
  authMode = 'mcp_token',
  tokenPlaceholder = '',
  target = 'antigravity_or_cursor',
} = {}) {
  const cleanUrl = String(endpointUrl || 'http://127.0.0.1:8000/api/mcp').trim()
  const headers = authMode === 'operator_token'
    ? { 'X-Operator-Token': tokenPlaceholder || '<你的管理员操作令牌>' }
    : { Authorization: `Bearer ${tokenPlaceholder || '<你的MCP访问令牌>'}` }

  const serverConfig = target === 'claude_desktop'
    ? { type: 'http', url: cleanUrl, headers }
    : { url: cleanUrl, headers }

  return JSON.stringify(
    {
      mcpServers: {
        'elevator-monitor': serverConfig,
      },
    },
    null,
    2,
  )
}
