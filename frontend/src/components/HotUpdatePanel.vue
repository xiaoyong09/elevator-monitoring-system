<template>
  <div class="hot-update-panel">
    <section class="hu-card">
      <header class="hu-card__head">
        <div>
          <h3>运行数据目录与当前版本</h3>
        </div>
        <div class="hu-card__head-actions">
          <el-tag :type="status?.frontend_hot_update_active ? 'warning' : 'info'" effect="plain">
            {{ status?.frontend_hot_update_active ? '前端热更新生效中' : '安装包内置版本' }}
          </el-tag>
          <el-button size="small" :loading="loading" @click="loadStatus">刷新状态</el-button>
        </div>
      </header>

      <div class="hu-meta-grid">
        <div class="hu-meta-item">
          <span>持久数据目录 (ELEVATOR_MONITOR_DATA_DIR)</span>
          <code>{{ status?.runtime_root || '加载中...' }}</code>
        </div>
        <div class="hu-meta-item">
          <span>当前前端版本 / 目录</span>
          <code>
            {{ status?.active_frontend?.version || 'bundled' }}
            <template v-if="status?.active_frontend?.sha256">
              · {{ status.active_frontend.sha256.slice(0, 12) }}
            </template>
          </code>
        </div>
        <div class="hu-meta-item">
          <span>配置文件路径</span>
          <code>{{ status?.config_path || '-' }}</code>
        </div>
        <div class="hu-meta-item">
          <span>最近自动备份</span>
          <code>{{ status?.last_backup_path || '导入新配置时将自动备份当前现场配置' }}</code>
        </div>
      </div>
    </section>

    <section class="hu-card">
      <header class="hu-card__head">
        <div>
          <h3>现场配置与 ROI 一键备份 / 恢复</h3>
        </div>
      </header>

      <div class="hu-action-row">
        <el-button type="primary" :loading="exporting" @click="handleExportProfile">
          导出配置与 ROI (.json)
        </el-button>
        <el-button :loading="importing" @click="triggerProfileImport">
          导入恢复配置与 ROI
        </el-button>
        <input
          ref="profileInputRef"
          type="file"
          accept=".json,application/json"
          class="hu-hidden-input"
          @change="handleProfileFileSelected"
        />
      </div>

      <p v-if="importSummary" class="hu-notice">
        已恢复 {{ importSummary.imported_elevators }} 台电梯（含 {{ importSummary.imported_rois }} 个 ROI 区域）、
        {{ importSummary.imported_assignees }} 位责任人，并同步 {{ importSummary.updated_config_keys?.length || 0 }} 项系统配置。
        导入前已自动备份至：<code>{{ importSummary.backup_path }}</code>
      </p>
    </section>

    <section class="hu-card">
      <header class="hu-card__head">
        <div>
          <h3>前端 UI 零中断热更新</h3>
        </div>
      </header>

      <div class="hu-upload-box">
        <div class="hu-upload-controls">
          <el-button @click="triggerPatchPick">选择前端补丁 (.zip)</el-button>
          <input
            ref="patchInputRef"
            type="file"
            accept=".zip,application/zip"
            class="hu-hidden-input"
            @change="handlePatchSelected"
          />
          <span class="hu-file-name">{{ selectedPatchFile ? selectedPatchFile.name : '未选择文件' }}</span>
        </div>

        <el-input
          v-model="expectedSha256"
          size="small"
          placeholder="可选：预期 SHA256 校验值（留空则仅校验 ZIP 结构与完整性）"
          clearable
        />

        <div class="hu-action-row">
          <el-button
            type="primary"
            :disabled="!selectedPatchFile"
            :loading="applyingPatch"
            @click="handleApplyPatch"
          >
            立即应用热更新（无需重启）
          </el-button>
          <el-button
            :disabled="!status?.frontend_hot_update_active"
            :loading="rollingBack"
            @click="handleRollback('bundled')"
          >
            恢复内置版本
          </el-button>
        </div>
      </div>

      <div v-if="patchAppliedVersion" class="hu-notice hu-notice--success">
        <span>新版本 <strong>{{ patchAppliedVersion }}</strong> 已激活，刷新浏览器即可查看最新界面。</span>
        <el-button type="primary" size="small" @click="reloadBrowser">立即刷新页面</el-button>
      </div>

      <div v-if="status?.frontend_history?.length" class="hu-history">
        <h4>历史热更新版本</h4>
        <div v-for="item in status.frontend_history" :key="item.version" class="hu-history-row">
          <div>
            <strong>{{ item.version }}</strong>
            <small>{{ item.applied_at || '' }} · {{ item.source_filename || 'frontend-patch.zip' }}</small>
          </div>
          <el-button size="small" :loading="rollingBack" @click="handleRollback(item.version)">
            回滚此版本
          </el-button>
        </div>
      </div>

      <p class="hu-cli-hint">
        实机热更新开发命令：<code>python scripts/hot_update.py build-frontend</code> 生成补丁，或使用
        <code>python scripts/hot_update.py push build/hot-updates/frontend-patch-*.zip --url http://现场IP:8000</code> 直接推送。
      </p>
    </section>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { apiClient as api } from '../utils/api'
import { triggerBlobDownload } from '../utils/fileDownload'
import { useAssigneeStore } from '../stores/assignee'
import { useElevatorStore } from '../stores/elevator'

const assigneeStore = useAssigneeStore()
const elevatorStore = useElevatorStore()

const status = ref(null)
const loading = ref(false)
const exporting = ref(false)
const importing = ref(false)
const applyingPatch = ref(false)
const rollingBack = ref(false)

const profileInputRef = ref(null)
const patchInputRef = ref(null)
const selectedPatchFile = ref(null)
const expectedSha256 = ref('')
const patchAppliedVersion = ref('')
const importSummary = ref(null)

async function loadStatus() {
  loading.value = true
  try {
    const { data } = await api.get('/system/hot-update/status')
    status.value = data
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || '获取热更新状态失败')
  } finally {
    loading.value = false
  }
}

async function handleExportProfile() {
  exporting.value = true
  try {
    const { data } = await api.get('/system/field-profile/export')
    const jsonText = JSON.stringify(data, null, 2)
    const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19)
    triggerBlobDownload({
      blob: new Blob([jsonText], { type: 'application/json;charset=utf-8' }),
      filename: `elevator-field-profile-${stamp}.json`,
    })
    ElMessage.success(`已导出 ${(data.elevators || []).length} 台电梯配置与 ROI`)
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || '导出现场配置失败')
  } finally {
    exporting.value = false
  }
}

function triggerProfileImport() {
  profileInputRef.value?.click()
}

async function handleProfileFileSelected(event) {
  const file = event?.target?.files?.[0]
  if (event?.target) {
    event.target.value = ''
  }
  if (!file) {
    return
  }

  let parsed
  try {
    parsed = JSON.parse(await file.text())
  } catch {
    ElMessage.error('无法解析该 JSON 配置文件')
    return
  }

  const elevatorCount = Array.isArray(parsed?.elevators) ? parsed.elevators.length : 0
  const roiCount = Array.isArray(parsed?.elevators)
    ? parsed.elevators.reduce((sum, item) => sum + (Array.isArray(item?.rois) ? item.rois.length : 0), 0)
    : 0

  try {
    await ElMessageBox.confirm(
      `将导入 ${elevatorCount} 台电梯（含 ${roiCount} 个 ROI 区域）与系统配置，导入前会自动备份当前配置。是否继续？`,
      '确认恢复现场配置与 ROI',
      {
        type: 'warning',
        confirmButtonText: '确认导入',
        cancelButtonText: '取消',
      },
    )
  } catch {
    return
  }

  importing.value = true
  try {
    const { data } = await api.post('/system/field-profile/import', parsed)
    importSummary.value = data
    await Promise.allSettled([
      elevatorStore.fetchElevators(),
      assigneeStore.fetchAssignees(),
      loadStatus(),
    ])
    ElMessage.success(`恢复成功：已导入 ${data.imported_elevators} 台电梯与 ${data.imported_rois} 个 ROI`)
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || '导入配置失败')
  } finally {
    importing.value = false
  }
}

function triggerPatchPick() {
  patchInputRef.value?.click()
}

function handlePatchSelected(event) {
  selectedPatchFile.value = event?.target?.files?.[0] || null
  if (event?.target) {
    event.target.value = ''
  }
}

async function handleApplyPatch() {
  if (!selectedPatchFile.value) {
    return
  }
  applyingPatch.value = true
  patchAppliedVersion.value = ''
  try {
    const buffer = await selectedPatchFile.value.arrayBuffer()
    const { data } = await api.post('/system/hot-update/frontend', buffer, {
      headers: { 'Content-Type': 'application/zip' },
      params: {
        filename: selectedPatchFile.value.name,
        expected_sha256: expectedSha256.value.trim(),
      },
      timeout: 60000,
    })
    status.value = data
    patchAppliedVersion.value = data.applied_version || 'updated'
    selectedPatchFile.value = null
    ElMessage.success(`前端热更新已应用（${patchAppliedVersion.value}），刷新浏览器即可生效`)
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || '应用热更新失败')
  } finally {
    applyingPatch.value = false
  }
}

async function handleRollback(targetVersion) {
  rollingBack.value = true
  try {
    const { data } = await api.post('/system/hot-update/frontend/rollback', {
      target_version: targetVersion || null,
    })
    status.value = data
    patchAppliedVersion.value = data.frontend_hot_update_active
      ? (data.active_frontend?.version || 'restored')
      : 'bundled'
    ElMessage.success(targetVersion === 'bundled' ? '已恢复至安装包内置界面' : `已回滚至 ${targetVersion}`)
  } catch (error) {
    ElMessage.error(error?.response?.data?.detail || '回滚失败')
  } finally {
    rollingBack.value = false
  }
}

function reloadBrowser() {
  if (typeof window !== 'undefined') {
    window.location.reload()
  }
}

onMounted(() => {
  void loadStatus()
})
</script>

<style scoped>
.hot-update-panel {
  display: grid;
  gap: var(--space-4, 16px);
}

.hu-card {
  display: grid;
  gap: var(--space-3, 12px);
  padding: var(--space-4, 16px);
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md);
  background: var(--admin-surface-raised);
}

.hu-card__head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-3, 12px);
}

.hu-card__head h3 {
  margin: 0 0 4px;
  color: var(--admin-text);
  font-size: 15px;
  font-weight: 600;
}

.hu-card__head p {
  margin: 0;
  color: var(--admin-muted);
  font-size: 12px;
  line-height: 1.5;
}

.hu-card__head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.hu-meta-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 10px;
}

.hu-meta-item {
  display: grid;
  gap: 4px;
  padding: 10px 12px;
  border: 1px solid var(--admin-line-soft);
  border-radius: var(--radius-base);
  background: var(--admin-surface);
}

.hu-meta-item span {
  color: var(--admin-muted);
  font-size: 11px;
}

.hu-meta-item code {
  color: var(--admin-text-soft);
  font-size: 12px;
  word-break: break-all;
}

.hu-action-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.hu-upload-box {
  display: grid;
  gap: 10px;
}

.hu-upload-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.hu-file-name {
  color: var(--admin-text-soft);
  font-size: 13px;
}

.hu-hidden-input {
  display: none;
}

.hu-notice {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin: 0;
  padding: 10px 12px;
  border: 1px solid var(--admin-line);
  border-left: 3px solid var(--admin-accent);
  border-radius: var(--radius-base);
  background: var(--admin-surface);
  color: var(--admin-text-soft);
  font-size: 12px;
}

.hu-notice--success {
  border-left-color: var(--admin-green);
}

.hu-history {
  display: grid;
  gap: 8px;
  padding-top: 6px;
  border-top: 1px solid var(--admin-line-soft);
}

.hu-history h4 {
  margin: 0;
  color: var(--admin-text);
  font-size: 13px;
  font-weight: 600;
}

.hu-history-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border: 1px solid var(--admin-line-soft);
  border-radius: var(--radius-base);
  background: var(--admin-surface);
}

.hu-history-row strong {
  display: block;
  color: var(--admin-text);
  font-size: 13px;
}

.hu-history-row small {
  color: var(--admin-muted);
  font-size: 11px;
}

.hu-cli-hint {
  margin: 0;
  color: var(--admin-muted);
  font-size: 12px;
  line-height: 1.6;
}

.hu-cli-hint code {
  padding: 1px 5px;
  border-radius: var(--radius-xs);
  background: var(--admin-inset);
  color: var(--admin-text-soft);
}
</style>
