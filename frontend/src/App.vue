<template>
  <Transition :name="rootRouteTransition" mode="out-in">
    <router-view v-if="isStandaloneRoute" :key="route.fullPath" />

    <div
      v-else-if="isScreenRoute"
      :key="routeShellKey"
      class="screen-route-shell"
      :class="{ 'screen-route-shell--booting': screenLaunchActive }"
    >
      <router-view />
    </div>

    <el-container
      v-else
      :key="routeShellKey"
      class="admin-shell"
      :class="{
        'admin-shell--compact': uiStore.isCompactDensity,
        'admin-shell--nav-collapsed': uiStore.navigationCollapsed,
      }"
    >
    <el-aside :width="sidebarWidth" class="admin-sider">
      <div class="admin-brand">
        <div class="admin-brand__mark">
          <img :src="brandAsset" alt="" />
        </div>
        <div class="admin-brand__copy">
          <span class="admin-brand__name">电梯监控系统</span>
          <span class="admin-brand__eyebrow">运维管理控制台</span>
        </div>
      </div>

      <el-menu
        :default-active="activeNavPath"
        class="admin-menu"
      >
        <template v-for="group in navigationGroups" :key="group.label">
          <p class="admin-menu__group-label">{{ group.label }}</p>
          <el-menu-item
            v-for="item in group.items"
            :key="item.path"
            :index="item.path"
            :title="uiStore.navigationCollapsed ? item.label : undefined"
            :class="{ 'is-launching': screenLaunchActive && item.path === '/' }"
            @click="handleNavItemClick(item)"
          >
            <component :is="item.icon" class="admin-menu__icon" :size="18" aria-hidden="true" />
            <span>{{ item.label }}</span>
            <small v-if="getNavigationBadge(item)" class="admin-menu__badge">
              {{ getNavigationBadge(item) }}
            </small>
          </el-menu-item>
        </template>
      </el-menu>

      <div class="admin-sider__footer">
        <i
          class="admin-sider__footer-dot"
          :class="`is-${systemStatus.tone}`"
          aria-hidden="true"
        ></i>
        <span>{{ systemStatus.text }}</span>
      </div>
    </el-aside>

    <el-drawer
      v-model="showMobileNav"
      title="切换模块"
      direction="ltr"
      size="280px"
      class="admin-mobile-drawer"
    >
      <div class="admin-mobile-brand">
        <img :src="brandAsset" alt="" />
        <div>
          <strong>电梯监控系统</strong>
          <span>运维管理后台</span>
        </div>
      </div>
      <div class="admin-mobile-nav">
        <section v-for="group in navigationGroups" :key="group.label" class="admin-mobile-nav__group">
          <p>{{ group.label }}</p>
          <button
            v-for="item in group.items"
            :key="item.path"
            type="button"
            :class="{ active: isNavItemActive(item) }"
            @click="handleMobileNavItemClick(item)"
          >
            <component :is="item.icon" :size="19" aria-hidden="true" />
            <span>{{ item.label }}</span>
            <small>{{ item.hint }}</small>
            <i v-if="getNavigationBadge(item)" class="admin-mobile-nav__badge">
              {{ getNavigationBadge(item) }}
            </i>
          </button>
        </section>
      </div>
    </el-drawer>

    <el-container class="admin-layout">
      <el-header class="admin-header">
        <div class="admin-header__inner">
          <div class="admin-header__left">
            <button
              type="button"
              class="admin-sidebar-toggle"
              :title="uiStore.navigationCollapsed ? '展开导航' : '收起导航'"
              @click="uiStore.toggleNavigation"
            >
              <PanelLeftOpen v-if="uiStore.navigationCollapsed" />
              <PanelLeftClose v-else />
            </button>
            <button
              type="button"
              class="admin-mobile-menu-button"
              title="打开导航"
              @click="showMobileNav = true"
            >
              <el-icon><MenuIcon /></el-icon>
            </button>
            <div class="admin-header__route">
              <span class="admin-header__eyebrow">{{ currentRouteHint }}</span>
              <strong class="admin-header__title">{{ currentRouteTitle }}</strong>
            </div>
            <div class="admin-mobile-title">
              <span>{{ currentRouteHint }}</span>
              <strong>{{ currentRouteTitle }}</strong>
            </div>
          </div>
          <div class="admin-header__right">
            <StatusPill
              v-for="status in headerStatusItems"
              :key="status.key"
              :tone="status.tone"
              :label="status.text"
            />
            <el-button
              v-if="authStore.authEnabled && !authStore.writeAccess"
              size="small"
              type="primary"
              @click="goToLogin"
            >
              登录写入
            </el-button>
            <el-button
              v-else-if="authStore.authEnabled && authStore.writeAccess"
              size="small"
              @click="handleLogout"
            >
              退出写入
            </el-button>
            <button type="button" class="admin-refresh-button" title="刷新数据" @click="refreshData">
              <RefreshCw />
            </button>
            <div class="admin-toolbox">
              <button
                type="button"
                class="admin-icon-button"
                :class="{ active: showQuickSearch }"
                title="快捷检索"
                @click="showQuickSearch = !showQuickSearch"
              >
                <Search />
              </button>
              <button
                type="button"
                class="admin-icon-button"
                :title="uiStore.isCompactDensity ? '舒适密度' : '紧凑密度'"
                @click="uiStore.toggleContentDensity"
              >
                <Rows3 />
              </button>
              <button
                type="button"
                class="admin-icon-button"
                title="进入全屏"
                @click="toggleFullscreen"
              >
                <Maximize2 />
              </button>
              <el-dropdown trigger="click" @command="handleThemeCommand">
                <button
                  type="button"
                  class="admin-icon-button"
                  :title="`主题：${themePreferenceLabel}`"
                >
                  <Moon v-if="uiStore.isDarkTheme" />
                  <Sun v-else />
                </button>
                <template #dropdown>
                  <el-dropdown-menu class="admin-theme-dropdown">
                    <el-dropdown-item
                      :class="{ 'is-active': uiStore.themePreference === THEME_PREFERENCES.DARK }"
                      :command="THEME_PREFERENCES.DARK"
                    >
                      <Moon />
                      深色模式
                    </el-dropdown-item>
                    <el-dropdown-item
                      :class="{ 'is-active': uiStore.themePreference === THEME_PREFERENCES.LIGHT }"
                      :command="THEME_PREFERENCES.LIGHT"
                    >
                      <Sun />
                      浅色模式
                    </el-dropdown-item>
                    <el-dropdown-item
                      :class="{ 'is-active': uiStore.themePreference === THEME_PREFERENCES.SYSTEM }"
                      :command="THEME_PREFERENCES.SYSTEM"
                    >
                      <MonitorCog />
                      跟随系统
                    </el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
              <button
                type="button"
                class="admin-icon-button"
                :class="{ active: pendingAlarmCount > 0 }"
                title="待处理告警"
                @click="router.push('/alarms')"
              >
                <BellDot />
              </button>

              <div v-if="showQuickSearch" class="admin-quick-panel">
                <el-input
                  v-model="quickKeyword"
                  size="small"
                  placeholder="搜索菜单或页面"
                  clearable
                  @keyup.enter="openQuickTarget(quickTargets[0])"
                />
                <div class="admin-quick-list">
                  <button
                    v-for="target in quickTargets"
                    :key="target.path"
                    type="button"
                    @click="openQuickTarget(target)"
                  >
                    <span>{{ target.label }}</span>
                    <small>{{ target.hint }}</small>
                  </button>
                </div>
                <p v-if="quickTargets.length === 0" class="admin-quick-empty">未找到匹配页面</p>
              </div>
            </div>
          </div>
        </div>
      </el-header>

      <el-main class="admin-main">
        <div class="admin-content">
          <div v-if="showBackendUnavailableBanner" class="backend-unavailable-banner" role="alert" aria-live="polite">
            <div class="backend-unavailable-banner__body">
              <strong>后端未就绪/不可用</strong>
              <span>{{ backendUnavailableMessage }}</span>
            </div>
            <button type="button" @click="refreshData">重新检查</button>
          </div>
          <div v-if="showWeChatGuidance" class="wechat-guidance-card">
            <el-alert
              :title="wechatGuidance.title"
              :type="wechatGuidance.level"
              show-icon
              :closable="false"
            >
              <p>{{ wechatGuidance.description }}</p>
              <el-button type="primary" size="small" @click="openWeChatSettings">去完成公众号配置</el-button>
            </el-alert>
          </div>
          <div
            v-if="showDeploymentGateBanner"
            class="deployment-gate-banner"
            role="alert"
            aria-live="assertive"
          >
            <div class="deployment-gate-banner__body">
              <span>{{ deploymentGate.statusText }}</span>
              <strong>{{ deploymentGate.title }}</strong>
              <p>{{ deploymentGate.blockingNotice }}</p>
              <div class="deployment-gate-banner__issues">
                <button
                  v-for="item in deploymentGate.items"
                  :key="item.key"
                  type="button"
                  @click="openDeploymentGateIssue(item)"
                >
                  {{ item.label }} {{ item.count }} 台
                </button>
              </div>
            </div>
            <div class="deployment-gate-banner__actions">
              <button type="button" @click="loadDeploymentReadiness">
                {{ deploymentReadinessLoading ? '预检中' : '重新预检' }}
              </button>
              <button type="button" class="is-primary" @click="openDeploymentGatePrimary">
                {{ deploymentGate.primaryAction?.label || '打开设备管理' }}
              </button>
            </div>
          </div>
          <router-view v-slot="{ Component, route: viewRoute }">
            <Transition name="admin-page-scan" mode="out-in">
              <component :is="Component" :key="getAdminViewKey(viewRoute)" />
            </Transition>
          </router-view>
        </div>
      </el-main>
    </el-container>
  </el-container>
  </Transition>

  <div v-if="screenLaunchActive" class="screen-launch-overlay" aria-hidden="true">
    <div class="screen-launch-overlay__grid"></div>
    <div class="screen-launch-overlay__beam"></div>
    <div class="screen-launch-overlay__core">
      <span>监控链路接入</span>
      <strong>大屏启动中</strong>
    </div>
  </div>

  <AlarmDialog
    v-if="!isStandaloneRoute"
    v-model:visible="alarmDialogVisible"
    :alarm="currentAlarm"
    @handle="handleAlarm"
  />
</template>

<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Menu as MenuIcon } from '@element-plus/icons-vue'
import {
  BellDot,
  Building2,
  CalendarClock,
  ClipboardList,
  LayoutDashboard,
  Maximize2,
  MonitorCog,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  Rows3,
  Search,
  ScrollText,
  Settings,
  Siren,
  Sun,
  UsersRound,
} from '@lucide/vue'

import AlarmDialog from './components/AlarmDialog.vue'
import StatusPill from './components/StatusPill.vue'
import { useAlarmSocket } from './composables/useAlarmSocket'
import { useAlarmStore } from './stores/alarm'
import { useAuthStore } from './stores/auth'
import { useElevatorStore } from './stores/elevator'
import { useUiStore } from './stores/ui'
import { apiClient as api } from './utils/api'
import { navigateFromMenu } from './utils/appNavigation'
import { getBackendConnectionState } from './utils/backendConnection'
import {
  buildDeploymentGate,
  getDeploymentGatePrimaryRoute,
  getDeploymentIssueRoute,
} from './utils/deploymentGate'
import { getRealtimeLinkStatus } from './utils/realtimeLinkStatus'
import {
  getThemePreferenceLabel,
  THEME_PREFERENCES,
} from './utils/themePreference'
import { deriveWeChatGuidance } from './utils/wechatStatus'

const route = useRoute()
const router = useRouter()
const elevatorStore = useElevatorStore()
const alarmStore = useAlarmStore()
const authStore = useAuthStore()
const uiStore = useUiStore()
const backendConnection = getBackendConnectionState()

const alarmDialogVisible = ref(false)
const currentAlarm = ref(null)
const alarmSocketStatus = ref('closed')
const wechatStatus = ref(null)
const deploymentReadiness = ref(null)
const deploymentReadinessLoading = ref(false)
const showQuickSearch = ref(false)
const showMobileNav = ref(false)
const quickKeyword = ref('')
const screenLaunchActive = ref(false)
let screenLaunchTimer = null

const brandAsset = '/assets/generated-icons/brand-shield.png'

const navigationGroups = [
  {
    label: '监控态势',
    items: [
      { path: '/', label: '监控大屏', hint: '实时总览', icon: LayoutDashboard },
      { path: '/elevators', label: '设备管理', hint: '设备台账', icon: Building2 },
      { path: '/alarms', label: '告警记录', hint: '告警中心', icon: Siren, badge: 'alarms' },
    ],
  },
  {
    label: '运维处置',
    items: [
      { path: '/work-orders', label: '工单管理', hint: '处置闭环', icon: ClipboardList },
      { path: '/lifecycle', label: '生命周期', hint: '全寿命台账', icon: CalendarClock },
      { path: '/assignees', label: '责任人管理', hint: '接收人档案', icon: UsersRound },
    ],
  },
  {
    label: '系统管理',
    items: [
      { path: '/audit', label: '审计日志', hint: '操作追踪', icon: ScrollText },
      { path: '/project-access', label: '项目与员工', hint: '手机端与通知权限', icon: UsersRound },
      { path: '/settings', label: '系统配置', hint: '平台参数', icon: Settings },
      { path: '/voice-lab', label: '语音联调', hint: '办公室模拟测试', icon: Settings },
    ],
  },
]

const navItems = navigationGroups.flatMap((group) => group.items)
const sidebarWidth = computed(() => (uiStore.navigationCollapsed ? '72px' : '248px'))

const isNavItemActive = (item) => {
  if (!item?.path) {
    return false
  }
  if (item.path === '/') {
    return route.path === '/'
  }
  return route.path === item.path || route.path.startsWith(`${item.path}/`)
}

const activeNavPath = computed(() => {
  const activeItem = navItems
    .filter((item) => isNavItemActive(item))
    .sort((left, right) => right.path.length - left.path.length)[0]

  return activeItem?.path || route.path
})

const currentNavItem = computed(() => (
  navItems.find((item) => item.path === activeNavPath.value) || null
))

const currentRouteTitle = computed(() => (
  route.meta?.title || currentNavItem.value?.label || '管理后台'
))

const currentRouteHint = computed(() => (
  currentNavItem.value?.hint || '运维控制台'
))

const isStandaloneRoute = computed(() => route.meta?.hideShell === true)
const isScreenRoute = computed(() => route.meta?.visualMode === 'screen')
const routeShellKey = computed(() => {
  if (isStandaloneRoute.value) {
    return `standalone:${route.fullPath}`
  }
  if (isScreenRoute.value) {
    return `screen:${route.fullPath}`
  }
  return 'admin-shell'
})
const getAdminViewKey = (viewRoute = {}) => {
  const matched = Array.isArray(viewRoute.matched) ? viewRoute.matched : []
  const routePath = matched[matched.length - 1]?.path || viewRoute.path || ''
  const params = Object.entries(viewRoute.params || {})
    .sort(([leftKey], [rightKey]) => leftKey.localeCompare(rightKey))
    .map(([key, value]) => `${key}:${Array.isArray(value) ? value.join(',') : value}`)
    .join('|')

  return params ? `${routePath}?${params}` : routePath
}
const rootRouteTransition = computed(() => (
  screenLaunchActive.value || isScreenRoute.value ? 'screen-warp' : 'route-fade'
))
const realtimeEnabled = computed(() => !isStandaloneRoute.value)
const pendingAlarmCount = computed(() => alarmStore.pendingCount)
const themePreferenceLabel = computed(() => getThemePreferenceLabel(uiStore.themePreference))
const wechatGuidance = computed(() => deriveWeChatGuidance(wechatStatus.value))
const deploymentGate = computed(() => buildDeploymentGate(deploymentReadiness.value))
const showWeChatGuidance = computed(() => (
  route.name === 'Settings' && wechatGuidance.value.showReminder
))
const showDeploymentGateBanner = computed(() => (
  deploymentGate.value.blocked && !isStandaloneRoute.value && !isScreenRoute.value
))
const showBackendUnavailableBanner = computed(() => backendConnection.reconnecting)
const backendUnavailableMessage = computed(() => (
  backendConnection.message || '后端未连接。确认 127.0.0.1:8000 服务已启动后重试。'
))
const quickTargets = computed(() => {
  const keyword = quickKeyword.value.trim().toLowerCase()
  const targets = navItems

  if (!keyword) {
    return targets.slice(0, 6)
  }

  return targets.filter((target) => (
    `${target.label} ${target.hint}`.toLowerCase().includes(keyword)
  )).slice(0, 6)
})

const getNavigationBadge = (item) => {
  if (item?.badge !== 'alarms' || pendingAlarmCount.value <= 0) {
    return ''
  }

  return pendingAlarmCount.value > 99 ? '99+' : String(pendingAlarmCount.value)
}

const systemStatus = computed(() => {
  if (backendConnection.reconnecting) {
    return { tone: 'red', text: '后端不可用' }
  }

  const running = elevatorStore.runningCount
  const total = elevatorStore.elevators.length

  if (total === 0) {
    return { tone: 'amber', text: '未配置设备' }
  }
  if (running === 0) {
    return { tone: 'amber', text: '监控未启动' }
  }
  if (pendingAlarmCount.value > 0) {
    return { tone: 'red', text: `待处理 ${pendingAlarmCount.value}` }
  }
  return { tone: 'green', text: `运行 ${running} 台，共 ${total} 台` }
})

const authStatus = computed(() => {
  if (authStore.loading && !authStore.ready) {
    return { tone: 'blue', text: '认证加载中' }
  }

  if (!authStore.authEnabled) {
    return { tone: 'blue', text: '写保护未启用' }
  }

  if (authStore.mode === 'status_unavailable') {
    return { tone: 'amber', text: '认证离线' }
  }

  if (authStore.writeAccess) {
    return {
      tone: 'green',
      text: authStore.currentOperatorName
        ? `可写：${authStore.currentOperatorName}`
        : '可写模式',
    }
  }

  return { tone: 'amber', text: '只读模式' }
})

const realtimeLinkStatus = computed(() => getRealtimeLinkStatus(alarmSocketStatus.value))
const deploymentGateStatus = computed(() => {
  if (!deploymentGate.value.blocked) {
    return null
  }

  return {
    key: 'deployment-gate',
    tone: 'red',
    text: `交付拦截 ${deploymentGate.value.items.length}类`,
  }
})

const headerStatusItems = computed(() => {
  if (backendConnection.reconnecting) {
    return [
      { key: 'backend', tone: 'red', text: '后端不可用' },
    ]
  }

  const items = [
    { key: 'system', ...systemStatus.value },
    { key: 'realtime', ...realtimeLinkStatus.value },
  ]

  if (deploymentGateStatus.value) {
    items.unshift(deploymentGateStatus.value)
  }

  if (authStore.authEnabled) {
    items.push({ key: 'auth', ...authStatus.value })
  }

  return items
})

const refreshData = async () => {
  await authStore.refreshStatus().catch(() => null)
  await Promise.allSettled([
    elevatorStore.fetchElevators(),
    alarmStore.fetchAlarms(),
    loadDeploymentReadiness(),
  ])
}

const loadWeChatStatus = async () => {
  try {
    const { data } = await api.get('/wechat/status')
    wechatStatus.value = data
  } catch (e) {
    wechatStatus.value = null
  }
}

const loadDeploymentReadiness = async () => {
  if (deploymentReadinessLoading.value) {
    return
  }

  deploymentReadinessLoading.value = true
  try {
    const { data } = await api.get('/system/deployment-readiness')
    deploymentReadiness.value = data
  } catch (e) {
    deploymentReadiness.value = null
  } finally {
    deploymentReadinessLoading.value = false
  }
}

const openQuickTarget = (target) => {
  if (!target?.path) {
    return
  }

  showQuickSearch.value = false
  showMobileNav.value = false
  quickKeyword.value = ''
  router.push(target.path)
}

const handleThemeCommand = (preference) => {
  uiStore.setThemePreference(preference)
}

const finishScreenLaunch = () => {
  screenLaunchActive.value = false
  document.documentElement.classList.remove('screen-launching')
  screenLaunchTimer = null
}

const triggerScreenLaunch = () => {
  if (screenLaunchTimer) {
    clearTimeout(screenLaunchTimer)
  }

  screenLaunchActive.value = true
  document.documentElement.classList.add('screen-launching')
  screenLaunchTimer = window.setTimeout(finishScreenLaunch, 980)
}

const handleNavItemClick = (item) => {
  void navigateFromMenu({ item, router, triggerScreenLaunch })
}

const handleMobileNavItemClick = (item) => {
  showMobileNav.value = false
  handleNavItemClick(item)
}

const toggleFullscreen = async () => {
  if (!document.fullscreenElement) {
    await document.documentElement.requestFullscreen?.()
    return
  }

  await document.exitFullscreen?.()
}

const openWeChatSettings = () => {
  router.push({ path: '/settings', query: { tab: 'wechat' } })
}

const openDeploymentGatePrimary = () => {
  router.push(getDeploymentGatePrimaryRoute(deploymentGate.value))
}

const openDeploymentGateIssue = (item) => {
  router.push(getDeploymentIssueRoute(item))
}

const handleAlarm = async (action, alarm) => {
  if (action === 'handle') {
    await alarmStore.startHandle(alarm.id)
  } else if (action === 'resolve') {
    await alarmStore.resolveAlarm(alarm.id)
  }
  alarmDialogVisible.value = false
}

const alarmSocket = useAlarmSocket({
  onAlarm: (alarm) => {
    currentAlarm.value = alarm
    alarmDialogVisible.value = true
    alarmStore.fetchAlarms()
  },
  onStatus: (status) => {
    alarmSocketStatus.value = status
  },
})

const goToLogin = () => {
  router.push({
    path: '/login',
    query: { redirect: route.fullPath },
  })
}

const handleLogout = async () => {
  await authStore.logout()
  if (route.meta?.requiresWriteAccess) {
    router.push({
      path: '/login',
      query: { redirect: route.fullPath },
    })
  }
}

const onWechatStatusUpdated = () => {
  loadWeChatStatus()
}

let realtimeActive = false

const activateRealtime = () => {
  if (realtimeActive) {
    return
  }

  realtimeActive = true
  refreshData()
  loadWeChatStatus()
  alarmSocket.connect()
  window.addEventListener('wechat-status-updated', onWechatStatusUpdated)
}

const deactivateRealtime = () => {
  if (!realtimeActive) {
    return
  }

  realtimeActive = false
  alarmSocket.disconnect()
  window.removeEventListener('wechat-status-updated', onWechatStatusUpdated)
}

watch(realtimeEnabled, (enabled) => {
  if (enabled) {
    activateRealtime()
    return
  }
  deactivateRealtime()
}, { immediate: true })

onUnmounted(() => {
  deactivateRealtime()
  if (screenLaunchTimer) {
    clearTimeout(screenLaunchTimer)
  }
  document.documentElement.classList.remove('screen-launching')
})
</script>
