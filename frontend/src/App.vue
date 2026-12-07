<template>
  <router-view v-slot="{ Component, route: viewRoute }">
    <Transition :name="rootRouteTransition" mode="out-in" @after-leave="resetWindowScroll">
      <div
        v-if="viewRoute.meta?.hideShell === true"
        :key="`standalone:${viewRoute.path}`"
        class="standalone-route-shell"
      >
        <component :is="Component" />
      </div>

      <div
        v-else-if="viewRoute.meta?.visualMode === 'screen'"
        :key="`screen:${viewRoute.path}`"
        class="screen-route-shell"
        :class="{ 'screen-route-shell--booting': screenLaunchActive }"
      >
        <component :is="Component" />
      </div>

      <el-container
        v-else
        key="admin-shell"
        class="admin-shell"
        :class="{
          'admin-shell--compact': uiStore.isCompactDensity,
          'admin-shell--nav-collapsed': uiStore.navigationCollapsed,
          'admin-shell--backend-offline': showBackendUnavailableBanner,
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
        <el-menu-item
          v-for="item in primaryModules"
          :key="item.path"
          :index="item.path"
          :title="uiStore.navigationCollapsed ? item.label : item.hint"
          :class="{ 'is-launching': screenLaunchActive && item.path === '/' }"
          @click="handleNavItemClick(item)"
        >
          <component :is="item.icon" class="admin-menu__icon" :size="18" aria-hidden="true" />
          <span>{{ item.label }}</span>
          <small v-if="getNavigationBadge(item)" class="admin-menu__badge">
            {{ getNavigationBadge(item) }}
          </small>
        </el-menu-item>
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
        <section v-for="mod in primaryModules" :key="mod.key" class="admin-mobile-nav__group">
          <button
            type="button"
            :class="{ active: activeModule?.key === mod.key }"
            @click="handleMobileNavItemClick(mod)"
          >
            <component :is="mod.icon" :size="19" aria-hidden="true" />
            <span>{{ mod.label }}</span>
            <small>{{ mod.hint }}</small>
            <i v-if="getNavigationBadge(mod)" class="admin-mobile-nav__badge">
              {{ getNavigationBadge(mod) }}
            </i>
          </button>
          <template v-if="mod.tabs && mod.tabs.length > 1">
            <button
              v-for="tab in mod.tabs"
              :key="tab.path"
              type="button"
              :class="{ active: isSubTabActive(tab) }"
              @click="handleMobileNavItemClick(tab)"
            >
              <component :is="tab.icon" :size="16" aria-hidden="true" />
              <span>{{ tab.label }}</span>
              <small>{{ tab.hint }}</small>
            </button>
          </template>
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
            <div class="admin-header__crumb">
              <span>{{ activeModule?.label || '管理后台' }}</span>
              <template v-if="currentRouteTitle && currentRouteTitle !== activeModule?.label">
                <i>/</i>
                <strong>{{ currentRouteTitle }}</strong>
              </template>
            </div>
            <div class="admin-mobile-title">
              <span>{{ activeModule?.label || currentRouteHint }}</span>
              <strong>{{ currentRouteTitle }}</strong>
            </div>
          </div>
          <div class="admin-header__right">
            <template v-if="!showBackendUnavailableBanner">
              <StatusPill
                v-for="status in headerStatusItems"
                :key="status.key"
                :tone="status.tone"
                :label="status.text"
              />
            </template>
            <el-button
              v-if="authStore.authEnabled && !authStore.authenticated"
              size="small"
              type="primary"
              @click="goToLogin"
            >
              登录写入
            </el-button>
            <el-button
              v-else-if="authStore.authEnabled && authStore.authenticated"
              size="small"
              @click="handleLogout"
            >
              {{ authStore.writeAccess ? '退出写入' : '退出登录' }}
            </el-button>
            <button
              type="button"
              class="admin-refresh-button"
              :class="{ 'is-refreshing': refreshing }"
              :disabled="refreshing"
              title="刷新数据"
              @click="refreshData"
            >
              <RefreshCw />
            </button>
            <div ref="quickSearchRef" class="admin-toolbox">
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
                class="admin-icon-button admin-icon-button--badge"
                :class="{ active: pendingAlarmCount > 0 }"
                title="待处理告警"
                @click="router.push('/alarms')"
              >
                <BellDot />
                <span v-if="pendingAlarmCount > 0" class="admin-icon-button__badge">
                  {{ pendingAlarmCount > 99 ? '99+' : pendingAlarmCount }}
                </span>
              </button>

              <div v-if="showQuickSearch" class="admin-quick-panel">
                <el-input
                  ref="quickInputRef"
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
                <div class="admin-quick-panel__hint">
                  <span><kbd class="admin-quick-panel__kbd">Ctrl K</kbd> 唤起</span>
                  <span><kbd class="admin-quick-panel__kbd">Enter</kbd> 跳转</span>
                  <span><kbd class="admin-quick-panel__kbd">Esc</kbd> 关闭</span>
                </div>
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
          <section
            v-if="showWeChatGuidance"
            class="wechat-guidance-card"
            :class="`is-${wechatGuidance.level || 'warning'}`"
            role="alert"
          >
            <div class="wechat-guidance-card__main">
              <span class="wechat-guidance-card__icon" aria-hidden="true">
                <BellDot :size="16" />
              </span>
              <div class="wechat-guidance-card__body">
                <strong>{{ wechatGuidance.title }}</strong>
                <p v-if="wechatGuidance.description">{{ wechatGuidance.description }}</p>
              </div>
            </div>
            <el-button type="primary" size="small" @click="openWeChatSettings">去完成公众号配置</el-button>
          </section>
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
          <nav
            v-if="activeModuleTabs.length > 1"
            class="admin-module-tabs"
            :aria-label="`${activeModule?.label || '模块'}子页面`"
          >
            <button
              v-for="tab in activeModuleTabs"
              :key="tab.path"
              type="button"
              class="admin-module-tabs__item"
              :class="{ 'is-active': isSubTabActive(tab) }"
              @click="router.push(tab.path)"
            >
              {{ tab.label }}
            </button>
          </nav>
          <Transition name="admin-page-scan" mode="out-in" @after-leave="resetWindowScroll">
            <component :is="Component" :key="getAdminViewKey(viewRoute)" />
          </Transition>
        </div>
      </el-main>
    </el-container>
  </el-container>
    </Transition>
  </router-view>

  <button
    v-if="!isStandaloneRoute && !isScreenRoute"
    type="button"
    class="admin-ai-fab"
    title="打开 AI 全自动配置助手 (Alt+A)"
    @click="showAiAssistant = true"
  >
    <Sparkles :size="17" />
    <span>AI 助手</span>
  </button>

  <AiAssistantDrawer
    v-if="!isStandaloneRoute && !isScreenRoute"
    v-model:visible="showAiAssistant"
  />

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
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Menu as MenuIcon } from '@element-plus/icons-vue'
import {
  BellDot,
  Building2,
  CalendarClock,
  ClipboardList,
  LayoutDashboard,
  Maximize2,
  Minimize2,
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
  Sparkles,
  Sun,
  UsersRound,
  Volume2,
} from '@lucide/vue'

import AiAssistantDrawer from './components/AiAssistantDrawer.vue'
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
const showAiAssistant = ref(false)
const quickKeyword = ref('')
const quickSearchRef = ref(null)
const quickInputRef = ref(null)
const refreshing = ref(false)
const isFullscreen = ref(typeof document !== 'undefined' ? Boolean(document.fullscreenElement) : false)
const screenLaunchActive = ref(false)
let screenLaunchTimer = null

const brandAsset = '/assets/generated-icons/brand-shield.png?v=2'

const primaryModules = [
  {
    key: 'screen',
    path: '/',
    label: '监控大屏',
    hint: '实时态势总览',
    icon: LayoutDashboard,
    tabs: [],
  },
  {
    key: 'elevators',
    path: '/elevators',
    label: '电梯与接入',
    hint: '设备台账与调试',
    icon: Building2,
    matchPrefixes: ['/elevators', '/lifecycle', '/voice-lab'],
    tabs: [
      { path: '/elevators', label: '电梯台账', hint: '设备档案与视频接入', icon: Building2 },
      { path: '/lifecycle', label: '生命周期', hint: '全周期维保台账', icon: CalendarClock },
      { path: '/voice-lab', label: '语音联调', hint: '办公室模拟测试', icon: Volume2 },
    ],
  },
  {
    key: 'incidents',
    path: '/alarms',
    label: '告警与工单',
    hint: '告警与处置闭环',
    icon: Siren,
    badge: 'alarms',
    matchPrefixes: ['/alarms', '/work-orders'],
    tabs: [
      { path: '/alarms', label: '告警记录', hint: '实时与历史告警', icon: Siren },
      { path: '/work-orders', label: '工单管理', hint: '处置闭环追踪', icon: ClipboardList },
    ],
  },
  {
    key: 'people',
    path: '/project-access',
    label: '项目与人员',
    hint: '项目权限与接收人',
    icon: UsersRound,
    matchPrefixes: ['/project-access', '/assignees'],
    tabs: [
      { path: '/project-access', label: '项目与员工', hint: '手机端与通知权限', icon: UsersRound },
      { path: '/assignees', label: '责任人档案', hint: '传统派单接收人', icon: UsersRound },
    ],
  },
  {
    key: 'system',
    path: '/settings',
    label: '系统设置',
    hint: '平台参数与审计',
    icon: Settings,
    matchPrefixes: ['/settings', '/audit'],
    tabs: [
      { path: '/settings', label: '系统配置', hint: '平台参数与接入配置', icon: Settings },
      { path: '/audit', label: '审计日志', hint: '操作追踪记录', icon: ScrollText },
    ],
  },
]

const navItems = Array.from(
  new Map(
    primaryModules
      .flatMap((mod) => (mod.tabs?.length ? mod.tabs : [mod]))
      .map((item) => [item.path, item]),
  ).values(),
)
const sidebarWidth = computed(() => (uiStore.navigationCollapsed ? '72px' : '220px'))

const matchesRoutePrefix = (prefix) => {
  if (!prefix) {
    return false
  }
  if (prefix === '/') {
    return route.path === '/'
  }
  return route.path === prefix || route.path.startsWith(`${prefix}/`)
}

const activeModule = computed(() => (
  primaryModules.find((mod) => (
    mod.path === route.path
    || (mod.matchPrefixes || []).some((prefix) => matchesRoutePrefix(prefix))
  )) || primaryModules[1]
))

const isNavItemActive = (item) => {
  if (!item?.path) {
    return false
  }
  return activeModule.value?.path === item.path || matchesRoutePrefix(item.path)
}

const isSubTabActive = (tab) => {
  if (!tab?.path) {
    return false
  }
  if (tab.path === '/elevators') {
    return route.path === '/elevators' || route.path.startsWith('/elevators/')
  }
  return matchesRoutePrefix(tab.path)
}

const activeNavPath = computed(() => activeModule.value?.path || route.path)
const activeModuleTabs = computed(() => activeModule.value?.tabs || [])

const currentNavItem = computed(() => (
  navItems.find((item) => isSubTabActive(item)) || activeModule.value || null
))

const currentRouteTitle = computed(() => (
  route.meta?.title || currentNavItem.value?.label || '管理后台'
))

const currentRouteHint = computed(() => (
  currentNavItem.value?.hint || '运维控制台'
))

const isStandaloneRoute = computed(() => route.meta?.hideShell === true)
const isScreenRoute = computed(() => route.meta?.visualMode === 'screen')
const getAdminViewKey = (viewRoute = {}) => {
  const matched = Array.isArray(viewRoute.matched) ? viewRoute.matched : []
  const routePath = matched[matched.length - 1]?.path || viewRoute.path || ''
  const params = Object.entries(viewRoute.params || {})
    .sort(([leftKey], [rightKey]) => leftKey.localeCompare(rightKey))
    .map(([key, value]) => `${key}:${Array.isArray(value) ? value.join(',') : value}`)
    .join('|')

  return params ? `${routePath}?${params}` : routePath
}
const resetWindowScroll = () => {
  if (typeof window !== 'undefined' && typeof window.scrollTo === 'function') {
    window.scrollTo(0, 0)
  }
}
const rootRouteTransition = computed(() => (
  screenLaunchActive.value ? 'screen-warp' : 'route-fade'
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
    const actor = authStore.displayName || authStore.currentOperatorName
    return {
      tone: 'green',
      text: actor ? `可写：${actor}` : '可写模式',
    }
  }

  if (authStore.authenticated) {
    const actor = authStore.displayName || authStore.username || '审计员'
    return { tone: 'blue', text: `只读：${actor}` }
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
  if (refreshing.value) {
    return
  }

  refreshing.value = true
  try {
    await authStore.refreshStatus().catch(() => null)
    await Promise.allSettled([
      elevatorStore.fetchElevators(),
      alarmStore.fetchAlarms(),
      loadDeploymentReadiness(),
    ])
  } finally {
    refreshing.value = false
  }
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

const toggleQuickSearch = () => {
  showQuickSearch.value = !showQuickSearch.value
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

const handleGlobalKeydown = (event) => {
  if (event.altKey && String(event.key || '').toLowerCase() === 'a') {
    if (isStandaloneRoute.value || isScreenRoute.value) {
      return
    }
    event.preventDefault()
    showAiAssistant.value = !showAiAssistant.value
    return
  }

  if ((event.ctrlKey || event.metaKey) && String(event.key || '').toLowerCase() === 'k') {
    if (isStandaloneRoute.value || isScreenRoute.value) {
      return
    }
    event.preventDefault()
    showQuickSearch.value = !showQuickSearch.value
    return
  }

  if (event.key === 'Escape' && showQuickSearch.value) {
    showQuickSearch.value = false
  }
}

const handleDocumentMousedown = (event) => {
  if (!showQuickSearch.value) {
    return
  }
  if (quickSearchRef.value && !quickSearchRef.value.contains(event.target)) {
    showQuickSearch.value = false
  }
}

const handleFullscreenChange = () => {
  isFullscreen.value = Boolean(document.fullscreenElement)
}

watch(showQuickSearch, (visible) => {
  if (visible) {
    void nextTick(() => {
      quickInputRef.value?.focus?.()
    })
  }
})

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
  screenLaunchTimer = window.setTimeout(finishScreenLaunch, 420)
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

onMounted(() => {
  window.addEventListener('keydown', handleGlobalKeydown)
  document.addEventListener('mousedown', handleDocumentMousedown)
  document.addEventListener('fullscreenchange', handleFullscreenChange)
})

onUnmounted(() => {
  deactivateRealtime()
  window.removeEventListener('keydown', handleGlobalKeydown)
  document.removeEventListener('mousedown', handleDocumentMousedown)
  document.removeEventListener('fullscreenchange', handleFullscreenChange)
  if (screenLaunchTimer) {
    clearTimeout(screenLaunchTimer)
  }
  document.documentElement.classList.remove('screen-launching')
})
</script>

<style scoped>
.wechat-guidance-card {
  --notice-tone: var(--admin-amber, #d97706);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px 16px;
  padding: 12px 16px;
  margin-bottom: 14px;
  border: 1px solid color-mix(in srgb, var(--notice-tone) 26%, var(--admin-line, #e2e8f0));
  border-radius: 10px;
  background: color-mix(in srgb, var(--notice-tone) 6%, var(--admin-surface, #ffffff));
  box-shadow: var(--admin-shadow-xs);
}

.wechat-guidance-card.is-info {
  --notice-tone: var(--admin-blue, #2563eb);
}

.wechat-guidance-card.is-success {
  --notice-tone: var(--admin-green, #0f9b6e);
}

.wechat-guidance-card.is-error,
.wechat-guidance-card.is-danger {
  --notice-tone: var(--admin-red, #dc2626);
}

.wechat-guidance-card__main {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
  flex: 1 1 320px;
}

.wechat-guidance-card__icon {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 8px;
  border: 1px solid color-mix(in srgb, var(--notice-tone) 28%, transparent);
  color: var(--notice-tone);
  background: color-mix(in srgb, var(--notice-tone) 12%, transparent);
}

.wechat-guidance-card__body {
  display: grid;
  gap: 2px;
  min-width: 0;
}

.wechat-guidance-card__body strong {
  color: var(--admin-text);
  font-size: 13.5px;
  font-weight: 650;
  line-height: 1.35;
}

.wechat-guidance-card__body p {
  margin: 0;
  color: var(--admin-text-soft);
  font-size: 12.5px;
  line-height: 1.45;
}
</style>
