export function getAIVisionReadinessType(preflight) {
  if (!preflight) {
    return 'info'
  }

  if (preflight.ready) {
    return 'success'
  }

  if (preflight.enabled) {
    return 'warning'
  }

  return 'info'
}

export function formatAIVisionPreflightSummary(preflight) {
  if (!preflight) {
    return '智能视觉复核状态待获取。'
  }

  if (!preflight.enabled) {
    return '人员识别未启用，疑似困人预警不可用；门状态监测继续运行。'
  }

  const message = preflight.message || '智能视觉复核状态待确认'
  const plan = preflight.resource_plan || preflight.resourcePlan || {}
  const estimates = plan.estimated_cpu_increase_percent || plan.estimatedCpuIncreasePercent || {}
  const threeChannelEstimate = Array.isArray(estimates.three_channels)
    ? estimates.three_channels
    : Array.isArray(estimates.threeChannels)
      ? estimates.threeChannels
      : null
  const parts = [message]
  if (plan.guidance) parts.push(plan.guidance)

  if (plan.cpu_only_max_channels !== undefined || plan.cpuOnlyMaxChannels !== undefined) {
    parts.push(`处理器建议最多 ${plan.cpu_only_max_channels ?? plan.cpuOnlyMaxChannels} 路`)
  }

  if (threeChannelEstimate) {
    parts.push(`3 路预计增加 ${threeChannelEstimate[0]}%~${threeChannelEstimate[1]}%`)
  }

  return `${parts.join('，')}。`
}

export function buildAIVisionMetricTiles(preflight) {
  if (!preflight) {
    return [
      {
        label: '当前状态',
        value: '待获取',
        hint: '等待自检结果',
        tone: 'blue',
      },
      {
        label: '资源建议',
        value: '-',
        hint: '保存配置后刷新',
        tone: 'blue',
      },
      {
        label: '复核策略',
        value: '-',
        hint: '尚未读取配置',
        tone: 'blue',
      },
    ]
  }

  const plan = preflight.resource_plan || preflight.resourcePlan || {}
  const estimates = plan.estimated_cpu_increase_percent || plan.estimatedCpuIncreasePercent || {}
  const threeChannelEstimate = Array.isArray(estimates.three_channels)
    ? estimates.three_channels
    : Array.isArray(estimates.threeChannels)
      ? estimates.threeChannels
      : null
  const maxChannels = plan.cpu_only_max_channels ?? plan.cpuOnlyMaxChannels
  const interval = preflight.min_interval_seconds ?? preflight.minIntervalSeconds ?? '-'
  const inputSize = preflight.input_size ?? preflight.inputSize ?? '-'
  const mode = plan.mode || (preflight.trigger_mode === 'candidate' ? '低频疑似复核' : '固定间隔复核')
  const disabled = !preflight.enabled

  return [
    {
      label: '当前状态',
      value: preflight.ready ? '可启用' : preflight.enabled ? '未就绪' : '未启用',
      hint: preflight.message || '状态待确认',
      tone: preflight.ready ? 'green' : preflight.enabled ? 'warning' : 'blue',
    },
    {
      label: '资源建议',
      value: disabled ? '无负载' : maxChannels === undefined ? '待实测' : `${maxChannels} 路`,
      hint: disabled
        ? '当前不会增加推理负载'
        : threeChannelEstimate
        ? `3 路预计增加 ${threeChannelEstimate[0]}%~${threeChannelEstimate[1]}%`
        : plan.guidance || '需在目标电脑测量推理负载',
      tone: 'blue',
    },
    {
      label: '复核策略',
      value: mode,
      hint: `每 ${interval} 秒，输入 ${inputSize} 尺寸`,
      tone: 'green',
    },
  ]
}

function getResourcePlan(preflight) {
  return preflight?.resource_plan || preflight?.resourcePlan || {}
}

export function buildAIVisionSettingsMetricTiles(preflight) {
  return [
    ...buildAIVisionMetricTiles(preflight),
    {
      label: '目标统计',
      value: '待运行样本',
      hint: '人/物数量由监控诊断回传',
      tone: 'blue',
    },
    {
      label: '目标追踪',
      value: '已接入',
      hint: '报警截图显示 track id 与停留秒数',
      tone: 'green',
    },
  ]
}

function getEstimatePair(estimates, snakeKey, camelKey) {
  const pair = Array.isArray(estimates?.[snakeKey])
    ? estimates[snakeKey]
    : Array.isArray(estimates?.[camelKey])
      ? estimates[camelKey]
      : [0, 0]
  return pair.map((value) => {
    const number = Number(value)
    return Number.isFinite(number) ? number : 0
  })
}

function formatPercent(value) {
  const rounded = Math.round(Number(value) * 10) / 10
  return Number.isInteger(rounded) ? String(rounded) : String(rounded).replace(/\.0$/, '')
}

function getLoadTone(upper) {
  if (upper <= 0) {
    return 'blue'
  }

  if (upper <= 40) {
    return 'green'
  }

  if (upper <= 90) {
    return 'warning'
  }

  return 'danger'
}

function getLoadHint(tone) {
  const hints = {
    blue: '当前无额外负载',
    green: '适合先行验证',
    warning: '需要观察处理器余量',
    danger: '建议拆分或使用加速设备',
  }
  return hints[tone] || hints.blue
}

export function buildAIVisionLoadBars(preflight) {
  const plan = getResourcePlan(preflight)
  const estimates = plan.estimated_cpu_increase_percent || plan.estimatedCpuIncreasePercent || {}
  const disabled = !preflight?.enabled
  if (!disabled && !Object.keys(estimates).length) {
    return ['3 路试点', '16 路全量'].map((label) => ({
      label, value: '待实测', percent: 0, tone: 'blue',
      hint: plan.guidance || '尚无目标电脑容量实测，先从 1 路开始',
    }))
  }

  return [
    {
      label: '3 路试点',
      pair: getEstimatePair(estimates, 'three_channels', 'threeChannels'),
    },
    {
      label: '16 路全量',
      pair: getEstimatePair(estimates, 'sixteen_channels', 'sixteenChannels'),
    },
  ].map((item) => {
    const [lower, upper] = item.pair
    const tone = disabled ? 'blue' : getLoadTone(upper)

    return {
      label: item.label,
      value: `${formatPercent(lower)}%~${formatPercent(upper)}%`,
      percent: Math.min(100, Math.max(0, upper)),
      tone,
      hint: disabled ? '当前无额外负载' : getLoadHint(tone),
    }
  })
}

export function buildAIVisionPipelineSteps(preflight) {
  const enabled = Boolean(preflight?.enabled)
  const ready = Boolean(preflight?.ready)
  const modelStatus = enabled
    ? ready
      ? '模型可用'
      : preflight?.message || '等待模型配置'
    : '未启用'

  return [
    {
      label: '视频采样',
      status: '固定间隔采样',
      active: true,
      tone: 'green',
    },
    {
      label: '样本队列',
      status: enabled ? '保留最新画面' : '未启用',
      active: enabled,
      tone: 'blue',
    },
    {
      label: '人员识别',
      status: modelStatus,
      active: ready,
      tone: ready ? 'green' : enabled ? 'warning' : 'blue',
    },
    {
      label: '疑似困人预警',
      status: ready ? '需验证实时推理与多帧证据' : '人员预警不可用',
      active: ready,
      tone: ready ? 'green' : 'blue',
    },
  ]
}
