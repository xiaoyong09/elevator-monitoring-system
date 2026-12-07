<template>
  <div class="commercial-ops-panel">
    <nav class="cop-tabs" role="tablist" aria-label="商用运维能力分区">
      <button
        v-for="tab in sections"
        :key="tab.key"
        type="button"
        role="tab"
        :aria-selected="activeSection === tab.key"
        class="cop-tab"
        :class="{ 'is-active': activeSection === tab.key }"
        @click="activeSection = tab.key"
      >
        {{ tab.label }}
      </button>
    </nav>

    <!-- 1. 存储清理与定时备份 (Phase 1) -->
    <div v-show="activeSection === 'storage'" class="cop-section">
      <section class="cop-card">
        <header class="cop-card__head">
          <div>
            <h3>磁盘容量与自动清理策略</h3>
          </div>
          <div class="cop-actions">
            <el-tag :type="diskTagType">{{ diskHealthLabel }}</el-tag>
            <el-button size="small" :loading="busy.storage" @click="loadStorage({ notifyError: true })">刷新</el-button>
          </div>
        </header>

        <div class="cop-meta-grid">
          <div class="cop-meta-item">
            <span>磁盘占用（{{ storageStatus.disk?.used_percent ?? 0 }}%）</span>
            <strong>{{ formatBytes(storageStatus.disk?.used_bytes) }} / {{ formatBytes(storageStatus.disk?.total_bytes) }}</strong>
            <small>剩余 {{ formatBytes(storageStatus.disk?.free_bytes) }}</small>
          </div>
          <div class="cop-meta-item">
            <span>证据与抓拍占用</span>
            <strong>{{ formatBytes(storageStatus.directories?.evidence?.bytes) }}</strong>
            <small>{{ storageStatus.directories?.evidence?.files ?? 0 }} 个文件</small>
          </div>
          <div class="cop-meta-item">
            <span>数据库与备份占用</span>
            <strong>{{ formatBytes(storageStatus.directories?.backups?.bytes) }}</strong>
            <small>{{ storageStatus.directories?.backups?.files ?? 0 }} 份热备份</small>
          </div>
          <div class="cop-meta-item">
            <span>上次清理 / 备份</span>
            <strong>{{ storageStatus.last_backup?.created_at || '尚未执行' }}</strong>
            <small>上次清理移除 {{ storageStatus.last_cleanup?.removed_files ?? 0 }} 项</small>
          </div>
        </div>

        <div class="cop-form-grid">
          <label class="cop-check">
            <el-switch v-model="storagePolicy.auto_cleanup_enabled" />
            <span>启用自动清理</span>
          </label>
          <label class="cop-check">
            <el-switch v-model="storagePolicy.scheduled_backup_enabled" />
            <span>启用定时热备份</span>
          </label>
          <label class="cop-field">
            <span>证据保留天数</span>
            <el-input-number v-model="storagePolicy.evidence_retention_days" :min="1" :max="3650" />
          </label>
          <label class="cop-field">
            <span>日志保留天数</span>
            <el-input-number v-model="storagePolicy.log_retention_days" :min="1" :max="365" />
          </label>
          <label class="cop-field">
            <span>备份保留份数</span>
            <el-input-number v-model="storagePolicy.backup_retention_count" :min="1" :max="200" />
          </label>
          <label class="cop-field">
            <span>自动备份间隔（小时）</span>
            <el-input-number v-model="storagePolicy.backup_interval_hours" :min="1" :max="720" />
          </label>
          <label class="cop-field">
            <span>磁盘警告阈值（%）</span>
            <el-input-number v-model="storagePolicy.disk_warning_percent" :min="50" :max="95" />
          </label>
          <label class="cop-field">
            <span>危急自动清理阈值（%）</span>
            <el-input-number v-model="storagePolicy.disk_critical_percent" :min="55" :max="98" />
          </label>
        </div>

        <div class="cop-actions">
          <el-button type="primary" :loading="busy.storageSave" @click="saveStoragePolicy">保存存储策略</el-button>
          <el-button :loading="busy.cleanup" @click="runCleanupNow">立即执行清理</el-button>
          <el-button :loading="busy.backup" @click="runBackupNow">立即生成 SQLite 热备份</el-button>
        </div>

        <el-table :data="storageStatus.backups || []" size="small" class="cop-table" empty-text="暂无备份文件">
          <el-table-column prop="filename" label="备份文件名" min-width="220" />
          <el-table-column label="大小" width="120">
            <template #default="{ row }">{{ formatBytes(row.size_bytes) }}</template>
          </el-table-column>
          <el-table-column prop="created_at" label="创建时间" width="180" />
        </el-table>
      </section>
    </div>

    <!-- 2. 多管理员 RBAC 与防爆破 (Phase 2) -->
    <div v-show="activeSection === 'rbac'" class="cop-section">
      <section class="cop-card">
        <header class="cop-card__head">
          <div>
            <h3>多管理员账号与角色权限（RBAC）</h3>
          </div>
          <el-button size="small" :loading="busy.rbac" @click="loadRbacAccounts({ notifyError: true })">刷新</el-button>
        </header>

        <div class="cop-inline-grid">
          <label class="cop-field">
            <span>登录账号</span>
            <el-input v-model="newAccount.username" placeholder="如 ops_zhang" />
          </label>
          <label class="cop-field">
            <span>姓名 / 称呼</span>
            <el-input v-model="newAccount.display_name" placeholder="如 张运维" />
          </label>
          <label class="cop-field">
            <span>角色权限</span>
            <el-select v-model="newAccount.role">
              <el-option label="超级管理员 (super_admin)" value="super_admin" />
              <el-option label="运维操作员 (operator)" value="operator" />
              <el-option label="只读审计员 (auditor)" value="auditor" />
            </el-select>
          </label>
          <label class="cop-field">
            <span>登录密码（至少 8 位）</span>
            <el-input v-model="newAccount.password" type="password" show-password placeholder="至少 8 位字符" />
          </label>
          <div class="cop-inline-action">
            <el-button type="primary" :loading="busy.rbacCreate" @click="createRbacAccount">创建管理员</el-button>
          </div>
        </div>

        <el-table :data="rbacAccounts" size="small" class="cop-table" empty-text="暂未创建独立管理员（仍可使用共享操作令牌登录）">
          <el-table-column prop="username" label="账号" min-width="130" />
          <el-table-column prop="display_name" label="姓名" min-width="120" />
          <el-table-column label="角色" width="170">
            <template #default="{ row }">{{ roleLabels[row.role] || row.role }}</template>
          </el-table-column>
          <el-table-column label="状态" width="90">
            <template #default="{ row }">
              <el-tag :type="row.is_active ? 'success' : 'info'" size="small">
                {{ row.is_active ? '启用' : '停用' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="last_login_at" label="最近登录" min-width="160" />
          <el-table-column label="操作" width="120">
            <template #default="{ row }">
              <el-button size="small" @click="toggleRbacActive(row)">
                {{ row.is_active ? '停用' : '启用' }}
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </section>
    </div>

    <!-- 3. 电动车入梯阻梯 & 硬件加速推理引擎 (Phase 2) -->
    <div v-show="activeSection === 'ebike'" class="cop-section">
      <section class="cop-card">
        <header class="cop-card__head">
          <div>
            <h3>ONNX Runtime 多路硬件加速探测</h3>
          </div>
          <el-button size="small" @click="loadAiAccelerators({ notifyError: true })">重新探测</el-button>
        </header>

        <div class="cop-meta-grid">
          <div class="cop-meta-item">
            <span>推荐推理后端</span>
            <strong>{{ accelerators.recommended_provider || '-' }}</strong>
            <small>ONNX Runtime：{{ accelerators.onnxruntime_installed ? `已安装 (${accelerators.onnxruntime_version})` : '未安装，自动回退 OpenCV DNN' }}</small>
          </div>
          <div class="cop-meta-item">
            <span>硬件加速状态</span>
            <strong>{{ accelerators.hardware_accelerated ? 'GPU / NPU 可用' : 'CPU 软件推理' }}</strong>
            <small>OpenCV {{ accelerators.opencv_version || '-' }}</small>
          </div>
          <div class="cop-meta-item">
            <span>建议最大并发路数</span>
            <strong>{{ accelerators.suggested_max_streams ?? 4 }} 路</strong>
            <small>支持多路 Batch 共享队列：{{ accelerators.batch_inference_supported ? '支持' : '未激活' }}</small>
          </div>
        </div>
      </section>

      <section class="cop-card">
        <header class="cop-card__head">
          <div>
            <h3>电动车 / 电瓶车入梯识别与阻梯联动</h3>
          </div>
          <el-tag :type="ebikeConfig.enabled ? 'success' : 'info'">
            {{ ebikeConfig.enabled ? '检测已启用' : '已关闭' }}
          </el-tag>
        </header>

        <div class="cop-form-grid">
          <label class="cop-check">
            <el-switch v-model="ebikeConfig.enabled" />
            <span>开启电动车入梯识别</span>
          </label>
          <label class="cop-check">
            <el-switch v-model="ebikeConfig.voice_deterrence_enabled" />
            <span>联动语音劝离播报</span>
          </label>
          <label class="cop-field">
            <span>识别置信度阈值</span>
            <el-input-number v-model="ebikeConfig.confidence_threshold" :min="0.15" :max="0.95" :step="0.05" />
          </label>
          <label class="cop-field">
            <span>连续确认帧数</span>
            <el-input-number v-model="ebikeConfig.min_confirm_frames" :min="1" :max="20" />
          </label>
          <label class="cop-field">
            <span>阻梯触发冷却（秒）</span>
            <el-input-number v-model="ebikeConfig.cooldown_seconds" :min="5" :max="3600" />
          </label>
          <label class="cop-field">
            <span>继电器保持开门时长（秒）</span>
            <el-input-number v-model="ebikeConfig.relay_hold_seconds" :min="3" :max="120" />
          </label>
        </div>

        <div class="cop-stack-fields">
          <label class="cop-field">
            <span>语音劝离播报文案</span>
            <el-input v-model="ebikeConfig.voice_message" />
          </label>
          <label class="cop-field">
            <span>干接点继电器 Webhook URL（可选，触发保持开门）</span>
            <el-input v-model="ebikeConfig.relay_webhook_url" placeholder="例如 http://192.168.1.50/relay/hold" />
          </label>
        </div>

        <div class="cop-actions">
          <el-button type="primary" :loading="busy.ebikeSave" @click="saveEbikeConfig">保存电动车检测配置</el-button>
          <el-button :loading="busy.ebikeTest" @click="testEbikeTrigger">模拟多帧识别验证</el-button>
        </div>
      </section>
    </div>

    <!-- 4. 语音电话与短信升级通道 (Phase 2) -->
    <div v-show="activeSection === 'escalation'" class="cop-section">
      <section class="cop-card">
        <header class="cop-card__head">
          <div>
            <h3>AI 语音外呼与短信应急升级通道</h3>
          </div>
          <el-button size="small" @click="loadEscalation({ notifyError: true })">刷新</el-button>
        </header>

        <div class="cop-form-grid">
          <label class="cop-check">
            <el-switch v-model="escalationConfig.enabled" />
            <span>启用应急升级通道总开关</span>
          </label>
          <label class="cop-check">
            <el-switch v-model="escalationConfig.voice_call_enabled" />
            <span>启用语音电话外呼</span>
          </label>
          <label class="cop-check">
            <el-switch v-model="escalationConfig.sms_enabled" />
            <span>启用短信通知</span>
          </label>
          <label class="cop-field">
            <span>请求超时（秒）</span>
            <el-input-number v-model="escalationConfig.timeout_seconds" :min="1" :max="30" />
          </label>
        </div>

        <div class="cop-stack-fields">
          <label class="cop-field">
            <span>默认接收手机号（逗号分隔）</span>
            <el-input v-model="escalationRecipientsText" placeholder="例如 13800138000, 13900139000" />
          </label>
          <label class="cop-field">
            <span>语音外呼 Webhook 地址</span>
            <el-input v-model="escalationConfig.voice_call_webhook_url" placeholder="https://api.example.com/voice/call" />
          </label>
          <label class="cop-field">
            <span>语音外呼 API Key（本地加密存储）</span>
            <el-input v-model="escalationConfig.voice_call_api_key" placeholder="留空或保留掩码则不覆盖已保存密钥" />
          </label>
          <label class="cop-field">
            <span>短信网关 Webhook 地址</span>
            <el-input v-model="escalationConfig.sms_webhook_url" placeholder="https://api.example.com/sms/send" />
          </label>
          <label class="cop-field">
            <span>短信网关 API Key（本地加密存储）</span>
            <el-input v-model="escalationConfig.sms_api_key" placeholder="留空或保留掩码则不覆盖已保存密钥" />
          </label>
        </div>

        <div class="cop-actions">
          <el-button type="primary" :loading="busy.escSave" @click="saveEscalationConfig">保存升级通道配置</el-button>
          <el-button :loading="busy.escTest" @click="runEscalationDryTest">模拟升级演练 (Dry-Run)</el-button>
        </div>
      </section>
    </div>

    <!-- 5. License 授权与主机心跳 (Phase 2) -->
    <div v-show="activeSection === 'license'" class="cop-section">
      <section class="cop-card">
        <header class="cop-card__head">
          <div>
            <h3>离线商业授权（License）与路数配额</h3>
          </div>
          <el-tag :type="licenseStatus.valid ? 'success' : 'danger'">
            {{ licenseStatus.status }}
          </el-tag>
        </header>

        <div class="cop-meta-grid">
          <div class="cop-meta-item">
            <span>本机硬件指纹 (Machine ID)</span>
            <code>{{ licenseStatus.machine_id || '-' }}</code>
          </div>
          <div class="cop-meta-item">
            <span>授权版本 / 客户名称</span>
            <strong>{{ licenseStatus.tier || 'community_trial' }}</strong>
            <small>{{ licenseStatus.customer_name || '未绑定正式客户' }}</small>
          </div>
          <div class="cop-meta-item">
            <span>最大接入梯数配额</span>
            <strong>{{ licenseStatus.max_elevators ?? '不限（试点模式）' }}</strong>
            <small>有效期：{{ licenseStatus.expires_at || '长期试点' }}</small>
          </div>
        </div>

        <div class="cop-inline-grid">
          <label class="cop-field cop-field--wide">
            <span>输入离线签名授权码 (ELV1....)</span>
            <el-input v-model="licenseKeyInput" type="textarea" :rows="2" placeholder="粘贴管理员签发的 ELV1.xxx.xxx 授权密钥" />
          </label>
          <div class="cop-inline-action">
            <el-button type="primary" :loading="busy.licActivate" @click="activateLicenseKey">激活授权</el-button>
          </div>
        </div>
      </section>

      <section class="cop-card">
        <header class="cop-card__head">
          <div>
            <h3>主机看门狗与失联心跳上报</h3>
          </div>
          <el-button size="small" @click="loadWatchdog({ notifyError: true })">刷新遥测</el-button>
        </header>

        <div class="cop-meta-grid">
          <div class="cop-meta-item">
            <span>主机名与系统</span>
            <strong>{{ watchdogStatus.telemetry?.hostname || '-' }}</strong>
            <small>{{ watchdogStatus.telemetry?.platform || '-' }} · {{ watchdogStatus.telemetry?.cpu_count ?? 1 }} 核</small>
          </div>
          <div class="cop-meta-item">
            <span>内存使用率</span>
            <strong>{{ watchdogStatus.telemetry?.memory?.percent ?? 0 }}%</strong>
            <small>{{ formatBytes(watchdogStatus.telemetry?.memory?.used_bytes) }} / {{ formatBytes(watchdogStatus.telemetry?.memory?.total_bytes) }}</small>
          </div>
          <div class="cop-meta-item">
            <span>在线监控路数 / 运行时长</span>
            <strong>{{ watchdogStatus.telemetry?.active_monitors ?? 0 }} 路</strong>
            <small>已运行 {{ watchdogStatus.telemetry?.uptime_seconds ?? 0 }} 秒</small>
          </div>
        </div>

        <div class="cop-form-grid">
          <label class="cop-check">
            <el-switch v-model="watchdogConfig.enabled" />
            <span>开启定时外发心跳</span>
          </label>
          <label class="cop-field">
            <span>站点标识 (Site ID)</span>
            <el-input v-model="watchdogConfig.site_id" placeholder="如：滨江花园1号主机" />
          </label>
          <label class="cop-field">
            <span>心跳间隔（秒）</span>
            <el-input-number v-model="watchdogConfig.interval_seconds" :min="15" :max="3600" />
          </label>
          <label class="cop-field">
            <span>心跳接收 Webhook URL</span>
            <el-input v-model="watchdogConfig.heartbeat_url" placeholder="https://ops.example.com/heartbeat" />
          </label>
          <label class="cop-field">
            <span>心跳鉴权令牌 (Bearer Secret Token)</span>
            <el-input
              v-model="watchdogConfig.secret_token"
              type="password"
              show-password
              placeholder="留空或保留 *** 则不覆盖已保存令牌"
            />
          </label>
        </div>

        <div class="cop-actions">
          <el-button type="primary" :loading="busy.wdSave" @click="saveWatchdogConfig">保存心跳配置</el-button>
          <el-button :loading="busy.wdSend" @click="sendHeartbeatNow">立即上报一次</el-button>
        </div>
      </section>
    </div>

    <!-- 6. 局域网摄像机发现与多厂商 RTSP 模板 (Phase 3) -->
    <div v-show="activeSection === 'cameras'" class="cop-section">
      <section class="cop-card">
        <header class="cop-card__head">
          <div>
            <h3>ONVIF 局域网摄像机自动发现</h3>
          </div>
          <el-button type="primary" size="small" :loading="busy.camDiscover" @click="discoverLanCameras">
            扫描局域网摄像机
          </el-button>
        </header>

        <el-table :data="discoveredCameras" size="small" class="cop-table" empty-text="点击右上角按钮扫描局域网摄像机">
          <el-table-column prop="ip" label="IP 地址" width="150" />
          <el-table-column prop="vendor" label="识别厂商" width="130" />
          <el-table-column prop="onvif_port" label="ONVIF 端口" width="110" />
          <el-table-column label="推荐主码流地址" min-width="260">
            <template #default="{ row }">
              <code>{{ row.suggested_rtsp_templates?.[0]?.url || '-' }}</code>
            </template>
          </el-table-column>
        </el-table>
      </section>

      <section class="cop-card">
        <header class="cop-card__head">
          <div>
            <h3>多厂商标准 RTSP 地址生成器</h3>
          </div>
        </header>

        <div class="cop-form-grid">
          <label class="cop-field">
            <span>摄像机 IP</span>
            <el-input v-model="rtspForm.ip" placeholder="192.168.1.64" />
          </label>
          <label class="cop-field">
            <span>厂商协议</span>
            <el-select v-model="rtspForm.vendor">
              <el-option label="海康威视 (Hikvision)" value="hikvision" />
              <el-option label="大华股份 (Dahua)" value="dahua" />
              <el-option label="宇视科技 (Uniview)" value="uniview" />
              <el-option label="萤石 (Ezviz)" value="ezviz" />
              <el-option label="天地伟业 (Tiandy)" value="tiandy" />
              <el-option label="通用 ONVIF" value="onvif_generic" />
            </el-select>
          </label>
          <label class="cop-field">
            <span>账号</span>
            <el-input v-model="rtspForm.username" />
          </label>
          <label class="cop-field">
            <span>密码</span>
            <el-input v-model="rtspForm.password" type="password" show-password />
          </label>
        </div>

        <div class="cop-actions">
          <el-button type="primary" :loading="busy.rtspGen" @click="generateRtspList">生成 RTSP 模板</el-button>
        </div>

        <div v-if="rtspTemplates.length" class="cop-stack-fields">
          <div v-for="tpl in rtspTemplates" :key="tpl.url" class="cop-meta-item">
            <span>{{ tpl.label }}</span>
            <code>{{ tpl.url }}</code>
          </div>
        </div>
      </section>
    </div>

    <!-- 7. 集团多站点总览、SLA 报表与 96333 对接 (Phase 3) -->
    <div v-show="activeSection === 'fleet'" class="cop-section">
      <section class="cop-card">
        <header class="cop-card__head">
          <div>
            <h3>集团多小区边端汇总与 30 天运维 SLA 报表</h3>
          </div>
          <div class="cop-actions">
            <el-button size="small" :loading="busy.fleetLoad" @click="loadFleetAndSla({ notifyError: true })">刷新汇总</el-button>
            <el-button size="small" type="primary" :loading="busy.slaDownload" @click="downloadSlaCsv">导出 SLA 报表 (.csv)</el-button>
            <el-button size="small" :loading="busy.preview96333" @click="preview96333">查看 96333 报文样本</el-button>
          </div>
        </header>

        <div class="cop-meta-grid">
          <div class="cop-meta-item">
            <span>在线站点 / 总站点数</span>
            <strong>{{ fleetOverview.online_sites ?? 0 }} / {{ fleetOverview.total_sites ?? 0 }}</strong>
            <small>汇总监控路数：{{ fleetOverview.total_active_monitors ?? 0 }} 路</small>
          </div>
          <div class="cop-meta-item">
            <span>30 天告警总数 / 闭环率</span>
            <strong>{{ slaReport.total_alarms ?? 0 }} · {{ slaReport.closure_rate_percent ?? 100 }}%</strong>
            <small>已闭环 {{ slaReport.closed_alarms ?? 0 }} 条</small>
          </div>
          <div class="cop-meta-item">
            <span>平均处置耗时 (MTTR)</span>
            <strong>{{ slaReport.avg_response_seconds ?? 0 }} 秒</strong>
            <small>统计电梯 {{ slaReport.total_elevators ?? 0 }} 台</small>
          </div>
        </div>

        <el-table :data="fleetOverview.sites || []" size="small" class="cop-table" empty-text="暂无跨站点边端心跳上报记录">
          <el-table-column prop="site_id" label="站点 ID" min-width="140" />
          <el-table-column prop="hostname" label="主机名" min-width="130" />
          <el-table-column label="在线状态" width="100">
            <template #default="{ row }">
              <el-tag :type="row.status === 'online' ? 'success' : 'warning'" size="small">{{ row.status }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="active_monitors" label="运行路数" width="90" />
          <el-table-column prop="disk_used_percent" label="磁盘%" width="90" />
          <el-table-column prop="last_seen_at" label="最近心跳" min-width="160" />
        </el-table>

        <pre v-if="sample96333Text" class="cop-code-box">{{ sample96333Text }}</pre>
      </section>
    </div>

    <!-- 8. AI ONNX 模型签名热更新与回滚 (Phase 3) -->
    <div v-show="activeSection === 'models'" class="cop-section">
      <section class="cop-card">
        <header class="cop-card__head">
          <div>
            <h3>AI 识别模型（.onnx）在线校验热更新与回滚</h3>
          </div>
          <el-button size="small" @click="loadModelsStatus({ notifyError: true })">刷新模型状态</el-button>
        </header>

        <el-table :data="modelSlots" size="small" class="cop-table">
          <el-table-column prop="slot" label="模型槽位" width="110" />
          <el-table-column prop="version" label="当前版本" width="140" />
          <el-table-column label="来源" width="110">
            <template #default="{ row }">
              <el-tag :type="row.source === 'hot_updated' ? 'warning' : 'info'" size="small">
                {{ row.source === 'hot_updated' ? '热更新模型' : '内置模型' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="大小" width="110">
            <template #default="{ row }">{{ formatBytes(row.size_bytes) }}</template>
          </el-table-column>
          <el-table-column label="SHA256" min-width="180">
            <template #default="{ row }">
              <code>{{ row.sha256 ? row.sha256.slice(0, 16) + '...' : '-' }}</code>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="110">
            <template #default="{ row }">
              <el-button v-if="row.can_rollback" size="small" :loading="busy.modelRollback" @click="rollbackModelSlot(row.slot)">回滚内置</el-button>
            </template>
          </el-table-column>
        </el-table>

        <div class="cop-inline-grid">
          <label class="cop-field">
            <span>目标模型槽位</span>
            <el-select v-model="modelUpload.slot">
              <el-option label="person (人员困人检测)" value="person" />
              <el-option label="smoking (轿厢吸烟检测)" value="smoking" />
              <el-option label="ebike (电动车入梯识别)" value="ebike" />
            </el-select>
          </label>
          <label class="cop-field">
            <span>预期 SHA256（可选）</span>
            <el-input v-model="modelUpload.expectedSha256" placeholder="留空仅检查 .onnx 文件非空" />
          </label>
          <div class="cop-inline-action">
            <input ref="modelFileInput" type="file" accept=".onnx" style="display:none" @change="onModelFilePicked" />
            <el-button @click="pickModelFile">{{ modelUpload.file ? modelUpload.file.name : '选择 .onnx 文件' }}</el-button>
            <el-button type="primary" :loading="busy.modelUpload" :disabled="!modelUpload.file" @click="uploadModelFile">
              上传并激活模型
            </el-button>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElInputNumber, ElMessage, ElTable, ElTableColumn } from 'element-plus'
import { apiClient } from '../utils/api'
import { triggerBlobDownload } from '../utils/fileDownload'

const sections = [
  { key: 'storage', label: '存储清理与备份' },
  { key: 'rbac', label: '多管理员权限' },
  { key: 'ebike', label: '电动车入梯 & 加速' },
  { key: 'escalation', label: '电话与短信升级' },
  { key: 'license', label: 'License 与主机心跳' },
  { key: 'cameras', label: '摄像机发现' },
  { key: 'fleet', label: '集团与 SLA 报表' },
  { key: 'models', label: 'AI 模型热更新' },
]

const roleLabels = {
  super_admin: '超级管理员',
  operator: '运维操作员',
  auditor: '只读审计员',
}

const activeSection = ref('storage')
const storageStatus = ref({})
const storagePolicy = reactive({
  auto_cleanup_enabled: true,
  scheduled_backup_enabled: true,
  evidence_retention_days: 30,
  log_retention_days: 14,
  backup_retention_count: 14,
  backup_interval_hours: 24,
  disk_warning_percent: 82,
  disk_critical_percent: 92,
})

const rbacAccounts = ref([])
const newAccount = reactive({ username: '', display_name: '', role: 'operator', password: '' })

const accelerators = ref({})
const ebikeConfig = reactive({
  enabled: true,
  voice_deterrence_enabled: true,
  confidence_threshold: 0.45,
  min_confirm_frames: 3,
  cooldown_seconds: 60,
  relay_hold_seconds: 15,
  voice_message: '',
  relay_webhook_url: '',
})

const escalationConfig = reactive({
  enabled: false,
  voice_call_enabled: false,
  sms_enabled: false,
  timeout_seconds: 5,
  voice_call_webhook_url: '',
  voice_call_api_key: '',
  sms_webhook_url: '',
  sms_api_key: '',
})
const escalationRecipientsText = ref('')

const licenseStatus = ref({})
const licenseKeyInput = ref('')
const watchdogStatus = ref({})
const watchdogConfig = reactive({
  enabled: false,
  site_id: '',
  heartbeat_url: '',
  interval_seconds: 120,
  secret_token: '',
})

const discoveredCameras = ref([])
const rtspForm = reactive({ ip: '192.168.1.64', vendor: 'hikvision', username: 'admin', password: '' })
const rtspTemplates = ref([])
const fleetOverview = ref({})
const slaReport = ref({})
const sample96333Text = ref('')
const modelSlots = ref([])
const modelFileInput = ref(null)
const modelUpload = reactive({ slot: 'ebike', expectedSha256: '', file: null })

const busy = reactive({
  storage: false,
  storageSave: false,
  cleanup: false,
  backup: false,
  rbac: false,
  rbacCreate: false,
  ebikeSave: false,
  ebikeTest: false,
  escSave: false,
  escTest: false,
  licActivate: false,
  wdSave: false,
  wdSend: false,
  camDiscover: false,
  rtspGen: false,
  fleetLoad: false,
  slaDownload: false,
  preview96333: false,
  modelUpload: false,
  modelRollback: false,
})

function formatApiError(e, fallback = '操作失败') {
  const detail = e?.response?.data?.detail
  if (Array.isArray(detail)) {
    const first = detail[0]
    const msg = first?.msg || first?.message || ''
    return msg ? `参数校验失败：${msg}` : '请求参数格式有误，请检查输入长度与范围'
  }
  if (typeof detail === 'string' && detail.trim()) {
    const map = {
      super_admin_required: '仅超级管理员可执行该操作',
      insufficient_role: '当前只读审计角色无权执行修改操作',
      invalid_admin_session: '管理员会话已过期，请重新登录',
      invalid_operator_token: '操作令牌无效',
      username_already_exists: '该管理员账号已存在',
      invalid_username: '账号长度至少为 2 个字符',
      password_too_short_min_8: '密码长度至少为 8 位',
      model_too_large_max_128mb: '模型文件超过 128MB 限制',
      invalid_model_extension_must_be_onnx: '仅支持上传 .onnx 格式模型文件',
      empty_model_file: '上传的模型文件为空',
    }
    if (map[detail]) return map[detail]
    if (detail.startsWith('license_invalid:')) return `授权码无效：${detail.slice('license_invalid:'.length)}`
    if (detail.startsWith('sha256_mismatch:')) return '模型 SHA256 校验不匹配，请核对文件摘要'
    return detail
  }
  return fallback
}

const diskHealthLabel = computed(() => {
  const h = storageStatus.value.disk?.health
  if (h === 'critical') return '磁盘水位危急'
  if (h === 'warning') return '磁盘水位偏高'
  return '磁盘空间健康'
})

const diskTagType = computed(() => {
  const h = storageStatus.value.disk?.health
  if (h === 'critical') return 'danger'
  if (h === 'warning') return 'warning'
  return 'success'
})

function formatBytes(bytes) {
  const val = Number(bytes || 0)
  if (val < 1024) return `${val} B`
  if (val < 1024 * 1024) return `${(val / 1024).toFixed(1)} KB`
  if (val < 1024 * 1024 * 1024) return `${(val / (1024 * 1024)).toFixed(1)} MB`
  return `${(val / (1024 * 1024 * 1024)).toFixed(2)} GB`
}

async function loadStorage({ notifyError = false } = {}) {
  busy.storage = true
  try {
    const { data } = await apiClient.get('/commercial/storage/status')
    storageStatus.value = data
    if (data.policy) Object.assign(storagePolicy, data.policy)
  } catch (e) {
    if (notifyError) {
      ElMessage.error(formatApiError(e, '加载存储状态失败'))
    } else {
      storageStatus.value = {}
    }
  } finally {
    busy.storage = false
  }
}

async function saveStoragePolicy() {
  busy.storageSave = true
  try {
    await apiClient.put('/commercial/storage/policy', storagePolicy)
    ElMessage.success('存储与备份策略已保存')
    await loadStorage()
  } catch (e) {
    ElMessage.error(formatApiError(e, '保存失败'))
  } finally {
    busy.storageSave = false
  }
}

async function runCleanupNow() {
  busy.cleanup = true
  try {
    const { data } = await apiClient.post('/commercial/storage/cleanup', { force_critical: false })
    ElMessage.success(`清理完成：移除 ${data.removed_files} 项，释放 ${formatBytes(data.freed_bytes)}`)
    await loadStorage()
  } catch (e) {
    ElMessage.error(formatApiError(e, '清理失败'))
  } finally {
    busy.cleanup = false
  }
}

async function runBackupNow() {
  busy.backup = true
  try {
    const { data } = await apiClient.post('/commercial/storage/backup')
    ElMessage.success(`备份已生成：${data.filename}`)
    await loadStorage()
  } catch (e) {
    ElMessage.error(formatApiError(e, '备份失败'))
  } finally {
    busy.backup = false
  }
}

async function loadRbacAccounts({ notifyError = false } = {}) {
  busy.rbac = true
  try {
    const { data } = await apiClient.get('/commercial/rbac/accounts')
    rbacAccounts.value = data.items || []
  } catch (e) {
    if (notifyError) {
      ElMessage.error(formatApiError(e, '加载管理员列表失败'))
    } else {
      rbacAccounts.value = []
    }
  } finally {
    busy.rbac = false
  }
}

async function createRbacAccount() {
  if (newAccount.username.trim().length < 2 || newAccount.password.length < 8) {
    ElMessage.warning('登录账号至少 2 个字符，密码至少 8 位')
    return
  }
  busy.rbacCreate = true
  try {
    await apiClient.post('/commercial/rbac/accounts', {
      ...newAccount,
      username: newAccount.username.trim(),
    })
    ElMessage.success('管理员账号已创建')
    Object.assign(newAccount, { username: '', display_name: '', role: 'operator', password: '' })
    await loadRbacAccounts()
  } catch (e) {
    ElMessage.error(formatApiError(e, '创建失败'))
  } finally {
    busy.rbacCreate = false
  }
}

async function toggleRbacActive(row) {
  if (busy.rbac) return
  busy.rbac = true
  try {
    await apiClient.put(`/commercial/rbac/accounts/${row.id}`, { is_active: !row.is_active })
    ElMessage.success('账号状态已更新')
    await loadRbacAccounts()
  } catch (e) {
    ElMessage.error(formatApiError(e, '更新失败'))
  } finally {
    busy.rbac = false
  }
}

async function loadAiAccelerators({ notifyError = false } = {}) {
  try {
    const { data } = await apiClient.get('/commercial/ai/accelerators')
    accelerators.value = data
  } catch (e) {
    if (notifyError) {
      ElMessage.error(formatApiError(e, '探测硬件加速后端失败'))
    } else {
      accelerators.value = {}
    }
  }
}

async function loadEbikeConfig() {
  try {
    const { data } = await apiClient.get('/commercial/ebike/config')
    if (data.settings) Object.assign(ebikeConfig, data.settings)
  } catch {
    // Ignore read failure when unauthenticated
  }
}

async function saveEbikeConfig() {
  busy.ebikeSave = true
  try {
    const { data } = await apiClient.put('/commercial/ebike/config', ebikeConfig)
    if (data?.settings) Object.assign(ebikeConfig, data.settings)
    ElMessage.success('电动车入梯识别配置已保存')
  } catch (e) {
    ElMessage.error(formatApiError(e, '保存失败'))
  } finally {
    busy.ebikeSave = false
  }
}

async function testEbikeTrigger() {
  busy.ebikeTest = true
  try {
    let last = {}
    for (let i = 0; i < (ebikeConfig.min_confirm_frames || 3); i += 1) {
      const res = await apiClient.post('/commercial/ebike/test-detect', {
        elevator_id: 'office-test-1',
        elevator_name: '办公室测试梯',
        detections: [{ class_id: 3, label: 'motorcycle', confidence: 0.9 }],
      })
      last = res.data
    }
    if (last.enabled === false) {
      ElMessage.warning('电动车入梯识别当前未开启，请先启用并保存后再测试')
    } else if (last.triggered) {
      ElMessage.success('已触发电动车确认告警与语音劝离')
    } else {
      ElMessage.info(`已累计命中 ${last.hit_count || 1} 帧（可能处于冷却窗口）`)
    }
  } catch (e) {
    ElMessage.error(formatApiError(e, '测试失败'))
  } finally {
    busy.ebikeTest = false
  }
}

async function loadEscalation({ notifyError = false } = {}) {
  try {
    const { data } = await apiClient.get('/commercial/escalation/config')
    Object.assign(escalationConfig, data)
    escalationRecipientsText.value = Array.isArray(data.default_recipients) ? data.default_recipients.join(', ') : ''
  } catch (e) {
    if (notifyError) {
      ElMessage.error(formatApiError(e, '加载升级通道配置失败'))
    }
  }
}

async function saveEscalationConfig() {
  busy.escSave = true
  try {
    await apiClient.put('/commercial/escalation/config', {
      ...escalationConfig,
      default_recipients: escalationRecipientsText.value,
    })
    ElMessage.success('升级通道配置已加密保存')
    await loadEscalation()
  } catch (e) {
    ElMessage.error(formatApiError(e, '保存失败'))
  } finally {
    busy.escSave = false
  }
}

async function runEscalationDryTest() {
  busy.escTest = true
  try {
    const { data } = await apiClient.post('/commercial/escalation/test', { dry_run: true })
    ElMessage.info(`演练完成：${JSON.stringify(data.channels)}`)
  } catch (e) {
    ElMessage.error(formatApiError(e, '演练失败'))
  } finally {
    busy.escTest = false
  }
}

async function loadLicense({ notifyError = false } = {}) {
  try {
    const { data } = await apiClient.get('/commercial/license/status')
    licenseStatus.value = data
  } catch (e) {
    if (notifyError) {
      ElMessage.error(formatApiError(e, '加载授权状态失败'))
    } else {
      licenseStatus.value = {}
    }
  }
}

async function activateLicenseKey() {
  const key = licenseKeyInput.value.trim()
  if (key.length < 10) {
    ElMessage.warning('请粘贴完整的授权密钥（至少 10 个字符）')
    return
  }
  busy.licActivate = true
  try {
    const { data } = await apiClient.post('/commercial/license/activate', {
      license_key: key,
    })
    licenseStatus.value = data
    licenseKeyInput.value = ''
    ElMessage.success('商业授权已激活')
  } catch (e) {
    ElMessage.error(formatApiError(e, '授权验证失败'))
  } finally {
    busy.licActivate = false
  }
}

async function loadWatchdog({ notifyError = false } = {}) {
  try {
    const { data } = await apiClient.get('/commercial/watchdog/status')
    watchdogStatus.value = data
    if (data.config) Object.assign(watchdogConfig, data.config)
  } catch (e) {
    if (notifyError) {
      ElMessage.error(formatApiError(e, '加载主机遥测失败'))
    } else {
      watchdogStatus.value = {}
    }
  }
}

async function saveWatchdogConfig() {
  busy.wdSave = true
  try {
    await apiClient.put('/commercial/watchdog/config', watchdogConfig)
    ElMessage.success('主机心跳配置已保存')
    await loadWatchdog()
  } catch (e) {
    ElMessage.error(formatApiError(e, '保存失败'))
  } finally {
    busy.wdSave = false
  }
}

async function sendHeartbeatNow() {
  busy.wdSend = true
  try {
    const { data } = await apiClient.post('/commercial/watchdog/heartbeat-now')
    if (data.sent) ElMessage.success(`心跳上报成功 (HTTP ${data.http_status})`)
    else ElMessage.warning(`心跳未发送：${data.reason || data.error || '请检查地址'}`)
    await loadWatchdog()
  } catch (e) {
    ElMessage.error(formatApiError(e, '上报失败'))
  } finally {
    busy.wdSend = false
  }
}

async function discoverLanCameras() {
  busy.camDiscover = true
  try {
    const { data } = await apiClient.post('/commercial/cameras/discover', { timeout_seconds: 1.5 })
    discoveredCameras.value = data.cameras || []
    ElMessage.info(`扫描完成，发现 ${data.discovered_count || 0} 台在线 ONVIF 摄像机`)
  } catch (e) {
    ElMessage.error(formatApiError(e, '扫描失败'))
  } finally {
    busy.camDiscover = false
  }
}

async function generateRtspList() {
  if (!rtspForm.ip.trim() || rtspForm.ip.trim().length < 3) {
    ElMessage.warning('请填写有效的摄像机 IP 或主机名')
    return
  }
  busy.rtspGen = true
  try {
    const { data } = await apiClient.post('/commercial/cameras/rtsp-templates', rtspForm)
    rtspTemplates.value = data.templates || []
  } catch (e) {
    ElMessage.error(formatApiError(e, '生成失败'))
  } finally {
    busy.rtspGen = false
  }
}

async function loadFleetAndSla({ notifyError = false } = {}) {
  busy.fleetLoad = true
  try {
    const [ov, sla] = await Promise.all([
      apiClient.get('/commercial/fleet/overview'),
      apiClient.get('/commercial/fleet/sla-report?days=30'),
    ])
    fleetOverview.value = ov.data || {}
    slaReport.value = sla.data || {}
  } catch (e) {
    if (notifyError) {
      ElMessage.error(formatApiError(e, '加载集团运维汇总失败'))
    } else {
      fleetOverview.value = {}
      slaReport.value = {}
    }
  } finally {
    busy.fleetLoad = false
  }
}

async function parseBlobError(err, fallback) {
  const blob = err?.response?.data
  if (blob instanceof Blob) {
    try {
      const text = await blob.text()
      const parsed = JSON.parse(text)
      if (parsed?.detail) return formatApiError({ response: { data: parsed } }, fallback)
    } catch {
      // fall through to default formatter
    }
  }
  return formatApiError(err, fallback)
}

async function downloadSlaCsv() {
  busy.slaDownload = true
  try {
    const res = await apiClient.get('/commercial/fleet/sla-report.csv', {
      params: { days: 30 },
      responseType: 'blob',
    })
    const contentType = String(res.headers?.['content-type'] || res.data?.type || '').toLowerCase()
    if (contentType.includes('text/html') || contentType.includes('application/json')) {
      throw new Error('unexpected_csv_content_type')
    }
    if (!res.data || res.data.size === 0) {
      throw new Error('empty_csv_blob')
    }
    const blob = new Blob([res.data], { type: 'text/csv;charset=utf-8' })
    triggerBlobDownload({ blob, filename: 'elevator-sla-30d.csv' })
  } catch (e) {
    ElMessage.error(await parseBlobError(e, '导出 SLA 报表失败'))
  } finally {
    busy.slaDownload = false
  }
}

async function preview96333() {
  busy.preview96333 = true
  try {
    const { data } = await apiClient.get('/commercial/fleet/96333-export?limit=5')
    sample96333Text.value = JSON.stringify(data, null, 2)
  } catch (e) {
    ElMessage.error(formatApiError(e, '预览 96333 报文失败'))
  } finally {
    busy.preview96333 = false
  }
}

async function loadModelsStatus({ notifyError = false } = {}) {
  try {
    const { data } = await apiClient.get('/commercial/models/status')
    modelSlots.value = data.slots || []
  } catch (e) {
    if (notifyError) {
      ElMessage.error(formatApiError(e, '加载模型状态失败'))
    } else {
      modelSlots.value = []
    }
  }
}

function pickModelFile() {
  modelFileInput.value?.click()
}

function onModelFilePicked(evt) {
  const f = evt.target?.files?.[0]
  if (f) modelUpload.file = f
  if (evt.target) evt.target.value = ''
}

async function uploadModelFile() {
  if (!modelUpload.file) return
  busy.modelUpload = true
  try {
    const rawBytes = await modelUpload.file.arrayBuffer()
    await apiClient.post('/commercial/models/upload', rawBytes, {
      params: {
        slot: modelUpload.slot,
        filename: modelUpload.file.name || 'model.onnx',
        expected_sha256: modelUpload.expectedSha256 || '',
      },
      headers: { 'Content-Type': 'application/octet-stream' },
      timeout: 60000,
    })
    ElMessage.success('模型热更新已完成并激活')
    modelUpload.file = null
    modelUpload.expectedSha256 = ''
    if (modelFileInput.value) modelFileInput.value.value = ''
    await loadModelsStatus()
  } catch (e) {
    ElMessage.error(formatApiError(e, '上传失败'))
  } finally {
    busy.modelUpload = false
  }
}

async function rollbackModelSlot(slot) {
  busy.modelRollback = true
  try {
    await apiClient.post('/commercial/models/rollback', { slot })
    ElMessage.success(`已恢复 ${slot} 内置模型`)
    await loadModelsStatus()
  } catch (e) {
    ElMessage.error(formatApiError(e, '回滚失败'))
  } finally {
    busy.modelRollback = false
  }
}

onMounted(() => {
  loadStorage()
  loadRbacAccounts()
  loadAiAccelerators()
  loadEbikeConfig()
  loadEscalation()
  loadLicense()
  loadWatchdog()
  loadFleetAndSla()
  loadModelsStatus()
})
</script>

<style scoped>
.commercial-ops-panel {
  display: grid;
  gap: 16px;
}

.cop-tabs {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 4px;
  width: fit-content;
  max-width: 100%;
  border: 1px solid var(--admin-line-soft);
  border-radius: 10px;
  background: var(--admin-inset);
}

.cop-tab {
  height: 32px;
  padding: 0 14px;
  border: 1px solid transparent;
  border-radius: 7px;
  background: transparent;
  color: var(--admin-muted);
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 140ms ease;
}

.cop-tab:hover {
  color: var(--admin-text);
}

.cop-tab.is-active {
  background: var(--admin-surface);
  border-color: var(--admin-line);
  color: var(--admin-accent);
  font-weight: 600;
  box-shadow: var(--admin-shadow-xs);
}

.cop-section {
  display: grid;
  gap: 16px;
}

.cop-card {
  padding: 20px 22px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md, 12px);
  background: var(--admin-surface-raised);
  display: grid;
  gap: 16px;
}

.cop-card__head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--admin-line-soft);
}

.cop-card__head h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--admin-text);
}

.cop-card__head p {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: var(--admin-muted);
  line-height: 1.5;
}

.cop-meta-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 12px;
}

.cop-meta-item {
  padding: 12px 14px;
  border: 1px solid var(--admin-line-soft);
  border-radius: 10px;
  background: var(--admin-surface);
  display: grid;
  gap: 4px;
}

.cop-meta-item span {
  font-size: 12px;
  color: var(--admin-muted);
}

.cop-meta-item strong,
.cop-meta-item code {
  font-family: var(--admin-font-mono);
  font-size: 14px;
  font-weight: 600;
  color: var(--admin-text);
  overflow-wrap: anywhere;
}

.cop-meta-item small {
  font-size: 12px;
  color: var(--admin-muted);
}

.cop-form-grid,
.cop-inline-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 12px 16px;
  align-items: end;
}

.cop-stack-fields {
  display: grid;
  gap: 12px;
  max-width: 680px;
}

.cop-field {
  display: grid;
  gap: 6px;
}

.cop-field--wide {
  grid-column: 1 / -1;
}

.cop-field > span {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--admin-text-soft);
}

.cop-check {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  min-height: 36px;
  font-size: 13px;
  color: var(--admin-text-soft);
}

.cop-actions,
.cop-inline-action {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.cop-table {
  margin-top: 4px;
}

.cop-code-box {
  margin: 0;
  padding: 12px 14px;
  border: 1px solid var(--admin-line);
  border-radius: 10px;
  background: var(--admin-inset);
  color: var(--admin-text);
  font-family: var(--admin-font-mono);
  font-size: 12px;
  overflow-x: auto;
  max-height: 260px;
}
</style>
