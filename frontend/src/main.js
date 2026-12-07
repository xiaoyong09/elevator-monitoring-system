import '@fontsource-variable/inter'
import '@fontsource-variable/noto-sans-sc'
import '@fontsource-variable/jetbrains-mono'

import { createApp } from 'vue'
import { createPinia } from 'pinia'
import {
  ElAlert,
  ElAside,
  ElBadge,
  ElButton,
  ElCard,
  ElCol,
  ElContainer,
  ElDescriptions,
  ElDescriptionsItem,
  ElDialog,
  ElDivider,
  ElDrawer,
  ElDropdown,
  ElDropdownItem,
  ElDropdownMenu,
  ElEmpty,
  ElForm,
  ElFormItem,
  ElHeader,
  ElIcon,
  ElInput,
  ElLoadingDirective,
  ElMain,
  ElMenu,
  ElMenuItem,
  ElOption,
  ElRow,
  ElSelect,
  ElSwitch,
  ElTag,
  ElTooltip,
  provideGlobalConfig,
} from 'element-plus'
import {
  Bell,
  CircleCheck,
  CircleClose,
  DataAnalysis,
  Document,
  Location,
  Monitor,
  Plus,
  Refresh,
  Setting,
  Timer,
  User,
  VideoPause,
  VideoPlay,
} from '@element-plus/icons-vue'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/es/components/alert/style/css'
import 'element-plus/es/components/aside/style/css'
import 'element-plus/es/components/badge/style/css'
import 'element-plus/es/components/button/style/css'
import 'element-plus/es/components/card/style/css'
import 'element-plus/es/components/col/style/css'
import 'element-plus/es/components/container/style/css'
import 'element-plus/es/components/descriptions/style/css'
import 'element-plus/es/components/descriptions-item/style/css'
import 'element-plus/es/components/dialog/style/css'
import 'element-plus/es/components/divider/style/css'
import 'element-plus/es/components/drawer/style/css'
import 'element-plus/es/components/dropdown/style/css'
import 'element-plus/es/components/dropdown-item/style/css'
import 'element-plus/es/components/dropdown-menu/style/css'
import 'element-plus/es/components/empty/style/css'
import 'element-plus/es/components/form/style/css'
import 'element-plus/es/components/form-item/style/css'
import 'element-plus/es/components/header/style/css'
import 'element-plus/es/components/icon/style/css'
import 'element-plus/es/components/input/style/css'
import 'element-plus/es/components/loading/style/css'
import 'element-plus/es/components/main/style/css'
import 'element-plus/es/components/menu/style/css'
import 'element-plus/es/components/menu-item/style/css'
import 'element-plus/es/components/message/style/css'
import 'element-plus/es/components/message-box/style/css'
import 'element-plus/es/components/option/style/css'
import 'element-plus/es/components/row/style/css'
import 'element-plus/es/components/select/style/css'
import 'element-plus/es/components/switch/style/css'
import 'element-plus/es/components/tag/style/css'
import 'element-plus/es/components/tooltip/style/css'

import App from './App.vue'
import router from './router'
import './styles/global.css'
import './styles/easyaiot-theme.css'
import './styles/admin-framework.css'
import './styles/admin-pages-polish.css'
import './styles/admin-dark-motion.css'

const app = createApp(App)

const elementComponents = [
  ElAlert,
  ElAside,
  ElBadge,
  ElButton,
  ElCard,
  ElCol,
  ElContainer,
  ElDescriptions,
  ElDescriptionsItem,
  ElDialog,
  ElDivider,
  ElDrawer,
  ElDropdown,
  ElDropdownItem,
  ElDropdownMenu,
  ElEmpty,
  ElForm,
  ElFormItem,
  ElHeader,
  ElIcon,
  ElInput,
  ElMain,
  ElMenu,
  ElMenuItem,
  ElOption,
  ElRow,
  ElSelect,
  ElSwitch,
  ElTag,
  ElTooltip,
]

const icons = {
  Bell,
  CircleCheck,
  CircleClose,
  DataAnalysis,
  Document,
  Location,
  Monitor,
  Plus,
  Refresh,
  Setting,
  Timer,
  User,
  VideoPause,
  VideoPlay,
}

for (const component of elementComponents) {
  app.component(component.name, component)
}

for (const [key, component] of Object.entries(icons)) {
  app.component(key, component)
}

app.directive('loading', ElLoadingDirective)
app.use(createPinia())
app.use(router)
provideGlobalConfig({ locale: zhCn }, app, true)

// Resolve the initial route before the shell starts its desktop subscriptions.
// Otherwise an anonymous /m visit briefly loads cross-project desktop APIs.
router.isReady().then(() => app.mount('#app'))
