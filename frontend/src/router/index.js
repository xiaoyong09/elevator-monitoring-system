import { createRouter, createWebHistory } from 'vue-router'

import { useAuthStore } from '../stores/auth'

const elementPlusCssLoaders = {
  'el-button-group': () => import('element-plus/theme-chalk/el-button-group.css?inline'),
  'el-checkbox': () => import('element-plus/theme-chalk/el-checkbox.css?inline'),
  'el-date-picker': () => import('element-plus/theme-chalk/el-date-picker.css?inline'),
  'el-date-picker-panel': () => import('element-plus/theme-chalk/el-date-picker-panel.css?inline'),
  'el-drawer': () => import('element-plus/theme-chalk/el-drawer.css?inline'),
  'el-image': () => import('element-plus/theme-chalk/el-image.css?inline'),
  'el-image-viewer': () => import('element-plus/theme-chalk/el-image-viewer.css?inline'),
  'el-input-number': () => import('element-plus/theme-chalk/el-input-number.css?inline'),
  'el-page-header': () => import('element-plus/theme-chalk/el-page-header.css?inline'),
  'el-pagination': () => import('element-plus/theme-chalk/el-pagination.css?inline'),
  'el-radio': () => import('element-plus/theme-chalk/el-radio.css?inline'),
  'el-radio-button': () => import('element-plus/theme-chalk/el-radio-button.css?inline'),
  'el-radio-group': () => import('element-plus/theme-chalk/el-radio-group.css?inline'),
  'el-segmented': () => import('element-plus/theme-chalk/el-segmented.css?inline'),
  'el-skeleton': () => import('element-plus/theme-chalk/el-skeleton.css?inline'),
  'el-skeleton-item': () => import('element-plus/theme-chalk/el-skeleton-item.css?inline'),
  'el-slider': () => import('element-plus/theme-chalk/el-slider.css?inline'),
  'el-step': () => import('element-plus/theme-chalk/el-step.css?inline'),
  'el-steps': () => import('element-plus/theme-chalk/el-steps.css?inline'),
  'el-table': () => import('element-plus/theme-chalk/el-table.css?inline'),
  'el-table-column': () => import('element-plus/theme-chalk/el-table-column.css?inline'),
  'el-tab-pane': () => import('element-plus/theme-chalk/el-tab-pane.css?inline'),
  'el-tabs': () => import('element-plus/theme-chalk/el-tabs.css?inline'),
  'el-timeline': () => import('element-plus/theme-chalk/el-timeline.css?inline'),
  'el-timeline-item': () => import('element-plus/theme-chalk/el-timeline-item.css?inline'),
}

const elementPlusStyleGroups = {
  buttonGroup: ['el-button-group'],
  datePicker: ['el-date-picker-panel', 'el-date-picker'],
  drawer: ['el-drawer'],
  image: ['el-image-viewer', 'el-image'],
  inputNumber: ['el-input-number'],
  pageHeader: ['el-page-header'],
  pagination: ['el-pagination'],
  radioButton: ['el-radio-button'],
  radioGroup: ['el-radio', 'el-radio-group'],
  segmented: ['el-segmented'],
  skeleton: ['el-skeleton-item', 'el-skeleton'],
  slider: ['el-input-number', 'el-slider'],
  step: ['el-step'],
  steps: ['el-steps'],
  table: ['el-checkbox', 'el-table'],
  tableColumn: ['el-checkbox', 'el-table-column'],
  tabPane: ['el-tab-pane'],
  tabs: ['el-tabs'],
  timeline: ['el-timeline'],
  timelineItem: ['el-timeline-item'],
}

const elementPlusCssPromises = new Map()

function appendElementPlusCss(cssKey, cssText) {
  if (!cssText || typeof document === 'undefined') {
    return
  }

  const attribute = 'data-element-plus-lazy-style'
  if (document.querySelector(`style[${attribute}="${cssKey}"]`)) {
    return
  }

  const style = document.createElement('style')
  style.setAttribute(attribute, cssKey)
  style.textContent = cssText
  document.head.append(style)
}

function loadElementPlusCss(cssKey) {
  if (!elementPlusCssPromises.has(cssKey)) {
    const loadCss = elementPlusCssLoaders[cssKey]
    if (!loadCss) {
      throw new Error(`Unknown Element Plus lazy style: ${cssKey}`)
    }

    elementPlusCssPromises.set(
      cssKey,
      loadCss().then((module) => {
        appendElementPlusCss(cssKey, module.default)
      }),
    )
  }

  return elementPlusCssPromises.get(cssKey)
}

function loadElementPlusStyles(styleKeys) {
  const cssKeys = new Set()

  for (const styleKey of styleKeys) {
    const group = elementPlusStyleGroups[styleKey]
    if (!group) {
      throw new Error(`Unknown Element Plus style group: ${styleKey}`)
    }

    for (const cssKey of group) {
      cssKeys.add(cssKey)
    }
  }

  return Promise.all([...cssKeys].map((cssKey) => loadElementPlusCss(cssKey)))
}

function withElementPlusStyles(componentLoader, styleKeys) {
  return async () => {
    const [component] = await Promise.all([
      componentLoader(),
      loadElementPlusStyles(styleKeys),
    ])

    return component
  }
}

function getSafeRedirectTarget(value, fallback = '/') {
  const normalized = String(value || '').trim()
  if (!normalized || !normalized.startsWith('/') || normalized.startsWith('//')) {
    return fallback
  }
  return normalized
}

export const routes = [
  { path: '/m', name: 'MobileAlarms', component: () => import('../views/MobileAlarms.vue'), meta: { title: '员工手机端', hideShell: true, mobile: true } },
  { path: '/project-access', name: 'ProjectAccess', component: () => import('../views/ProjectAccess.vue'), meta: { title: '项目与员工', requiresWriteAccess: true } },
  {
    path: '/voice-lab', name: 'VoiceLab', component: () => import('../views/VoiceLab.vue'),
    meta: { title: '语音联调', requiresWriteAccess: true },
  },
  {
    path: '/login',
    name: 'Login',
    component: () => import('../views/Login.vue'),
    meta: {
      title: '平台登录',
      hideShell: true,
    },
  },
  {
    path: '/',
    name: 'Dashboard',
    component: () => import('../views/DashboardScreen.vue'),
    meta: {
      title: '监控大屏',
      visualMode: 'screen',
    },
  },
  {
    path: '/elevators',
    name: 'Elevators',
    component: withElementPlusStyles(() => import('../views/ElevatorList.vue'), ['table', 'tableColumn']),
    meta: { title: '设备管理' },
  },
  {
    path: '/elevators/onboarding',
    name: 'ElevatorOnboardingRedirect',
    redirect: () => ({ path: '/elevators', query: {} }),
    meta: {
      title: '设备管理',
    },
  },
  {
    path: '/elevators/:id',
    name: 'ElevatorDetail',
    component: withElementPlusStyles(() => import('../views/ElevatorDetail.vue'), ['buttonGroup']),
    meta: { title: '设备详情' },
  },
  {
    path: '/elevators/:id/config',
    name: 'ElevatorConfig',
    component: withElementPlusStyles(() => import('../views/ElevatorConfig.vue'), [
      'buttonGroup',
      'inputNumber',
      'pageHeader',
    ]),
    meta: {
      title: '参数配置',
      requiresWriteAccess: true,
    },
  },
  {
    path: '/alarms',
    name: 'Alarms',
    component: withElementPlusStyles(() => import('../views/AlarmList.vue'), [
      'datePicker',
      'pagination',
      'table',
      'tableColumn',
    ]),
    meta: { title: '告警记录' },
  },
  {
    path: '/assignees',
    name: 'Assignees',
    component: withElementPlusStyles(() => import('../views/AssigneeList.vue'), ['table', 'tableColumn']),
    meta: {
      title: '责任人管理',
      requiresWriteAccess: true,
    },
  },
  {
    path: '/work-orders',
    name: 'WorkOrders',
    component: withElementPlusStyles(() => import('../views/WorkOrderList.vue'), [
      'datePicker',
      'drawer',
      'radioButton',
      'radioGroup',
      'table',
      'tableColumn',
      'timeline',
      'timelineItem',
    ]),
    meta: {
      title: '工单管理',
      requiresWriteAccess: true,
    },
  },
  {
    path: '/lifecycle',
    name: 'LifecycleManagement',
    component: withElementPlusStyles(() => import('../views/LifecycleManagement.vue'), [
      'datePicker',
      'drawer',
      'table',
      'tableColumn',
      'timeline',
      'timelineItem',
    ]),
    meta: {
      title: '生命周期管理',
      requiresWriteAccess: true,
    },
  },
  {
    path: '/audit',
    name: 'AuditLog',
    component: withElementPlusStyles(() => import('../views/AuditLog.vue'), [
      'datePicker',
      'table',
      'tableColumn',
      'timeline',
      'timelineItem',
    ]),
    meta: { title: '审计日志' },
  },
  {
    path: '/settings',
    name: 'Settings',
    component: withElementPlusStyles(() => import('../views/Settings.vue'), [
      'inputNumber',
      'segmented',
      'slider',
      'tabPane',
      'table',
      'tableColumn',
      'tabs',
    ]),
    meta: {
      title: '系统配置',
      requiresWriteAccess: true,
    },
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach(async (to) => {
  if (to.meta?.mobile) return true
  const authStore = useAuthStore()
  const shouldRefresh = to.path === '/login' || to.meta?.requiresWriteAccess || !authStore.ready

  if (shouldRefresh) {
    try {
      await authStore.refreshStatus()
    } catch (e) {
      if (to.path === '/login') {
        return true
      }
      return true
    }
  }

  if (to.path === '/login') {
    if (!authStore.authEnabled) {
      return '/'
    }

    if (authStore.writeAccess) {
      return getSafeRedirectTarget(to.query.redirect, '/')
    }

    return true
  }

  if (to.meta?.requiresWriteAccess && authStore.authEnabled && !authStore.writeAccess) {
    return {
      path: '/login',
      query: { redirect: to.fullPath },
    }
  }

  return true
})

export default router
