import { copyFileSync, existsSync, mkdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { createDevBackendSupervisor } from './scripts/devBackendSupervisor.mjs'

const STATIC_SPA_ROUTES = [
  'elevators',
  'alarms',
  'work-orders',
  'lifecycle',
  'voice-lab',
  'project-access',
  'assignees',
  'settings',
  'audit',
  'm',
  'login',
]

function staticSpaFallbackPlugin() {
  return {
    name: 'static-spa-fallback',
    closeBundle() {
      const distDir = resolve(process.cwd(), 'dist')
      const indexHtml = resolve(distDir, 'index.html')
      if (!existsSync(indexHtml)) {
        return
      }
      copyFileSync(indexHtml, resolve(distDir, '404.html'))
      for (const route of STATIC_SPA_ROUTES) {
        const routeDir = resolve(distDir, route)
        mkdirSync(routeDir, { recursive: true })
        copyFileSync(indexHtml, resolve(routeDir, 'index.html'))
      }
    },
  }
}

export const BACKEND_HTTP_TARGET = 'http://127.0.0.1:8000'
export const BACKEND_WS_TARGET = 'ws://127.0.0.1:8000'
export const BACKEND_PROXY_BACKOFF_MS = 5_000

let backendProxyUnavailableUntil = 0

export function resetBackendProxyBackoff() {
  backendProxyUnavailableUntil = 0
}

export function markBackendProxyUnavailable(now = Date.now()) {
  backendProxyUnavailableUntil = now + BACKEND_PROXY_BACKOFF_MS
}

export function isBackendProxyUnavailable(now = Date.now()) {
  return now < backendProxyUnavailableUntil
}

export function isBackendProxyConnectionError(error) {
  return /ECONNREFUSED|ECONNRESET|ERR_CONNECTION_REFUSED|ETIMEDOUT/i.test(
    String(error?.code || error?.message || ''),
  )
}

export function writeBackendUnavailableResponse(req, res) {
  if (!res || res.headersSent || res.writableEnded) {
    return false
  }

  const body = JSON.stringify({
    detail: {
      code: 'backend_unavailable',
      message: '后端未就绪/不可用，请确认 127.0.0.1:8000 后端服务已启动后重试',
      path: req?.url || '',
      target: BACKEND_HTTP_TARGET,
      retry_after_ms: BACKEND_PROXY_BACKOFF_MS,
    },
  })

  res.writeHead(503, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
    'Retry-After': String(Math.ceil(BACKEND_PROXY_BACKOFF_MS / 1000)),
  })
  res.end(body)
  return true
}

function backendUnavailableGuardPlugin() {
  let supervisor

  return {
    name: 'backend-unavailable-guard',
    enforce: 'pre',
    configureServer(server) {
      supervisor = createDevBackendSupervisor()
      void supervisor.ensureOnce()
      server.httpServer?.once('close', () => supervisor?.dispose())

      server.middlewares.use((req, res, next) => {
        const url = String(req.url || '')
        if (!url.startsWith('/api') || !isBackendProxyUnavailable()) {
          next()
          return
        }

        void supervisor?.ensureOnce()
        writeBackendUnavailableResponse(req, res)
      })
    },
  }
}

function configureBackendProxy(proxy) {
  proxy.on('error', (error, req, originalRes) => {
    if (!isBackendProxyConnectionError(error)) {
      return
    }

    markBackendProxyUnavailable()
    if (originalRes && 'req' in originalRes) {
      writeBackendUnavailableResponse(req, originalRes)
    }
  })
}

export default defineConfig({
  plugins: [backendUnavailableGuardPlugin(), vue(), staticSpaFallbackPlugin()],
  test: {
    exclude: ['scripts/devBackendSupervisor.test.mjs'],
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes('node_modules')) {
            return
          }

          if (id.includes('element-plus') || id.includes('@element-plus/icons-vue')) {
            return 'element-plus'
          }

          if (id.includes('node_modules/pinia')) {
            return 'pinia'
          }

          if (id.includes('node_modules/vue-router')) {
            return 'vue-router'
          }

          if (id.includes('node_modules/axios')) {
            return 'axios'
          }

          if (id.includes('node_modules/vue') || id.includes('node_modules/@vue')) {
            return 'vue-core'
          }
        }
      }
    }
  },
  server: {
    port: 3000,
    proxy: {
      '/api': {
        target: BACKEND_HTTP_TARGET,
        changeOrigin: true,
        configure: configureBackendProxy,
      },
      '/ws': {
        target: BACKEND_WS_TARGET,
        ws: true,
        configure: configureBackendProxy,
      }
    }
  }
})

