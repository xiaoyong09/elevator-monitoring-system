<template>
  <div class="access-admin">
    <AdminPageHeader title="项目与员工">
      <template #actions>
        <a href="/m" target="_blank" rel="noopener" class="pa-link-btn">
          打开员工手机端 ↗
        </a>
        <el-button type="primary" :loading="busy" @click="load">
          刷新
        </el-button>
      </template>
    </AdminPageHeader>

    <AdminStatStrip :items="statItems" />

    <p v-if="error" role="alert" class="pa-banner is-error">{{ error }}</p>
    <p v-if="message" role="status" class="pa-banner is-success">{{ message }}</p>

    <section class="pa-context-bar" aria-label="当前项目与手机端入口">
      <div class="pa-context-bar__left">
        <label class="pa-context-select">
          <span>当前管理项目</span>
          <select v-model="projectId" :disabled="busy" @change="syncRoute">
            <option v-for="p in snapshot.projects" :key="p.id" :value="p.id">
              {{ p.name }}{{ p.is_test ? '（办公室测试）' : '' }}
            </option>
          </select>
        </label>
        <span class="pa-pill" :class="snapshot.isolation_enabled ? 'is-green' : 'is-amber'">
          {{ snapshot.isolation_enabled ? '项目隔离已启用' : '创建员工后自动启用隔离' }}
        </span>
      </div>

      <div class="pa-context-bar__right">
        <span class="pa-mobile-url" :title="mobileUrl">
          <b>手机端</b>
          <code>{{ mobileUrl }}</code>
        </span>
        <button type="button" class="pa-btn-ghost" @click="copyMobileUrl">
          {{ copiedUrl ? '已复制' : '复制链接' }}
        </button>
      </div>
    </section>

    <nav class="pa-tabs" role="tablist" aria-label="项目与员工配置分区">
      <button
        v-for="tab in tabs"
        :key="tab.key"
        type="button"
        role="tab"
        :aria-selected="activeTab === tab.key"
        class="pa-tab"
        :class="{ 'is-active': activeTab === tab.key }"
        @click="activeTab = tab.key"
      >
        <span>{{ tab.label }}</span>
        <em v-if="tab.count !== undefined" class="pa-tab__count">{{ tab.count }}</em>
      </button>
    </nav>

    <!-- 1. 项目与电梯 -->
    <div v-show="activeTab === 'projects'" class="pa-workspace">
      <section class="pa-card">
        <div class="pa-card__head">
          <div>
            <h2>项目列表</h2>
          </div>
          <button
            type="button"
            :class="showCreateProject ? 'pa-btn-ghost pa-btn-sm' : 'pa-btn-primary pa-btn-sm'"
            @click="showCreateProject = !showCreateProject"
          >
            {{ showCreateProject ? '收起新建' : '+ 新建项目' }}
          </button>
        </div>

        <Transition name="panel-swap">
          <div v-if="showCreateProject" class="pa-create-drawer">
            <form class="pa-inline-form" @submit.prevent="createProject">
              <label class="pa-field pa-field--md">
                <span>项目名称</span>
                <input v-model.trim="projectName" required maxlength="100" placeholder="如：滨江花园" />
              </label>
              <label class="pa-check">
                <input v-model="newProjectIsTest" type="checkbox" />
                <span>办公室测试项目</span>
              </label>
              <button type="submit" class="pa-btn-primary" :disabled="busy">创建项目</button>
              <button type="button" class="pa-btn-ghost" @click="showCreateProject = false">取消</button>
            </form>
          </div>
        </Transition>

        <div class="pa-table-wrap">
          <table>
            <thead>
              <tr>
                <th>项目名称</th>
                <th>类型</th>
                <th>下属电梯</th>
                <th>项目成员</th>
                <th>企微通知</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="p in projectRows"
                :key="p.id"
                class="pa-project-row"
                :class="{ 'is-selected-row': p.isCurrent }"
                @click="selectProject(p.id)"
              >
                <td class="pa-cell-strong">
                  <div class="pa-project-name">
                    <span>{{ p.name }}</span>
                    <span v-if="p.isCurrent" class="pa-pill is-accent">当前管理</span>
                  </div>
                </td>
                <td>
                  <span class="pa-pill" :class="p.typeTone">{{ p.typeLabel }}</span>
                </td>
                <td class="mono">{{ p.elevatorCount }} 台</td>
                <td class="mono">{{ p.memberCount }} 人</td>
                <td>
                  <span class="pa-pill" :class="p.routeEnabled ? 'is-green' : 'is-neutral'">
                    {{ p.routeEnabled ? '已开启' : '未开启' }}
                  </span>
                </td>
                <td class="pa-actions-cell" @click.stop>
                  <button
                    v-if="!p.isCurrent"
                    type="button"
                    class="pa-btn-ghost pa-btn-sm"
                    @click="selectProject(p.id)"
                  >
                    设为当前管理
                  </button>
                  <button
                    type="button"
                    class="pa-btn-ghost pa-btn-sm"
                    @click="selectProject(p.id); activeTab = 'staff'"
                  >
                    管理成员
                  </button>
                </td>
              </tr>
              <tr v-if="!projectRows.length">
                <td colspan="6" class="pa-table-empty">暂无项目，请点击右上角「+ 新建项目」创建</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section class="pa-card">
        <div class="pa-card__head">
          <div>
            <h2>电梯项目归属</h2>
          </div>
          <div class="pa-filter-group" role="group" aria-label="筛选电梯归属范围">
            <button
              type="button"
              class="pa-filter-btn"
              :class="{ 'is-active': elevatorScope === 'all' }"
              @click="elevatorScope = 'all'"
            >
              全部电梯 ({{ snapshot.elevators.length }})
            </button>
            <button
              type="button"
              class="pa-filter-btn"
              :class="{ 'is-active': elevatorScope === 'current' }"
              @click="elevatorScope = 'current'"
            >
              当前项目 ({{ currentProjectElevatorCount }})
            </button>
          </div>
        </div>
        <div class="pa-table-wrap">
          <table>
            <thead>
              <tr>
                <th>电梯</th>
                <th>当前项目</th>
                <th>调整归属</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="e in filteredElevators" :key="e.id">
                <td class="pa-cell-strong">{{ e.name }}</td>
                <td>
                  <span class="pa-pill is-neutral">{{ projectNameFor(e.project_id) }}</span>
                </td>
                <td>
                  <div class="pa-assign-cell">
                    <select
                      class="pa-select-compact"
                      :value="e.project_id"
                      :disabled="busy"
                      :aria-label="`${e.name}所属项目`"
                      @change="assign(e.id, $event.target.value)"
                    >
                      <option v-for="p in snapshot.projects" :key="p.id" :value="p.id">{{ p.name }}</option>
                    </select>
                    <button
                      v-if="snapshot.projects.length <= 1"
                      type="button"
                      class="pa-btn-ghost pa-btn-sm"
                      @click="showCreateProject = true"
                    >
                      新建片区以分组
                    </button>
                  </div>
                </td>
              </tr>
              <tr v-if="!filteredElevators.length">
                <td colspan="3" class="pa-table-empty">
                  {{ snapshot.elevators.length ? '当前项目下暂未分配电梯，可切换为「全部电梯」调整归属' : '暂无已接入电梯，请先在「电梯台账」中添加设备' }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>

    <!-- 2. 员工与权限 -->
    <div v-show="activeTab === 'staff'" class="pa-workspace pa-workspace--grid">
      <section class="pa-card">
        <div class="pa-card__head">
          <div>
            <h2>员工账号</h2>
          </div>
          <span class="pa-pill is-neutral">{{ snapshot.users.length }} 人</span>
        </div>

        <form class="pa-grid-form" @submit.prevent="createUser">
          <label class="pa-field">
            <span>登录账号</span>
            <input
              v-model.trim="employee.username"
              required
              pattern="[a-zA-Z0-9][a-zA-Z0-9_.\-]{2,63}"
              placeholder="英文或数字，3至64位"
              autocomplete="off"
            />
          </label>
          <label class="pa-field">
            <span>姓名</span>
            <input v-model.trim="employee.display_name" required maxlength="80" placeholder="员工真实姓名" />
          </label>
          <label class="pa-field">
            <span>初始密码</span>
            <input
              v-model="employee.password"
              required
              minlength="12"
              maxlength="128"
              type="password"
              autocomplete="new-password"
              placeholder="至少 12 位"
            />
          </label>
          <div class="pa-form-action">
            <button type="submit" class="pa-btn-primary" :disabled="busy">创建员工</button>
          </div>
        </form>

        <div class="pa-table-wrap">
          <table>
            <thead>
              <tr>
                <th>员工</th>
                <th>账号</th>
                <th>状态</th>
                <th>账号管理</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="u in snapshot.users" :key="u.id">
                <td class="pa-cell-strong">{{ u.display_name }}{{ u.is_admin ? '（平台管理员）' : '' }}</td>
                <td class="mono">{{ u.username }}</td>
                <td>
                  <span class="pa-pill" :class="u.is_active ? 'is-green' : 'is-red'">
                    {{ u.is_active ? '启用' : '停用' }}
                  </span>
                </td>
                <td class="pa-actions-cell">
                  <button type="button" class="pa-btn-ghost pa-btn-sm" :disabled="busy" @click="toggleUser(u)">
                    {{ u.is_active ? '停用' : '启用' }}
                  </button>
                  <button
                    type="button"
                    class="pa-btn-ghost pa-btn-sm"
                    @click="resetUser = u.id; resetPassword = ''"
                  >
                    重置密码
                  </button>
                </td>
              </tr>
              <tr v-if="!snapshot.users.length">
                <td colspan="4" class="pa-table-empty">尚未创建员工账号，请在上方填写信息创建</td>
              </tr>
            </tbody>
          </table>
        </div>

        <form v-if="resetUser" class="pa-reset-bar" @submit.prevent="savePassword">
          <label class="pa-field pa-field--md">
            <span>新密码</span>
            <input
              v-model="resetPassword"
              type="password"
              required
              minlength="12"
              maxlength="128"
              autocomplete="new-password"
              placeholder="输入 12 位以上新密码"
            />
          </label>
          <button type="submit" class="pa-btn-primary" :disabled="busy">保存并注销现有登录</button>
          <button type="button" class="pa-btn-ghost" @click="resetUser = ''">取消</button>
        </form>
      </section>

      <section class="pa-card">
        <div class="pa-card__head">
          <div>
            <h2>当前项目权限与值班</h2>
          </div>
          <span class="pa-pill is-neutral">{{ members.length }} 名成员</span>
        </div>

        <form class="pa-grid-form" @submit.prevent="saveMembership">
          <label class="pa-field">
            <span>员工</span>
            <select v-model="member.user_id" required>
              <option value="">请选择</option>
              <option v-for="u in snapshot.users" :key="u.id" :value="u.id">
                {{ u.display_name }}（{{ u.username }}）
              </option>
            </select>
          </label>
          <label class="pa-field">
            <span>项目角色</span>
            <select v-model="member.role">
              <option value="staff">处置人员</option>
              <option value="manager">项目主管</option>
              <option value="viewer">查看人员</option>
            </select>
          </label>
          <div class="pa-check-group">
            <label class="pa-check">
              <input v-model="member.on_duty" type="checkbox" />
              <span>当班</span>
            </label>
            <label class="pa-check">
              <input v-model="member.notify_enabled" type="checkbox" />
              <span>接收通知</span>
            </label>
          </div>
          <div class="pa-form-action">
            <button type="submit" class="pa-btn-primary" :disabled="busy || !projectId">保存到当前项目</button>
          </div>
        </form>

        <div class="pa-table-wrap">
          <table>
            <thead>
              <tr>
                <th>员工</th>
                <th>角色</th>
                <th>当班 / 通知</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="m in members" :key="m.user_id">
                <td class="pa-cell-strong">{{ userName(m.user_id) }}</td>
                <td>
                  <span class="pa-pill" :class="m.role === 'manager' ? 'is-accent' : 'is-neutral'">
                    {{ roles[m.role] }}
                  </span>
                </td>
                <td>
                  <div class="pa-pill-row">
                    <span class="pa-pill" :class="m.on_duty ? 'is-green' : 'is-neutral'">
                      {{ m.on_duty ? '当班' : '非当班' }}
                    </span>
                    <span class="pa-pill" :class="m.notify_enabled ? 'is-accent' : 'is-neutral'">
                      {{ m.notify_enabled ? '接收通知' : '静音' }}
                    </span>
                  </div>
                </td>
                <td class="pa-actions-cell">
                  <button type="button" class="pa-btn-ghost pa-btn-sm" @click="Object.assign(member, m)">编辑</button>
                  <button type="button" class="pa-btn-ghost pa-btn-sm is-danger" :disabled="busy" @click="removeMember(m)">
                    移除授权
                  </button>
                </td>
              </tr>
              <tr v-if="!members.length">
                <td colspan="4" class="pa-table-empty">当前项目暂未分配成员，请从左侧选择员工并保存</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>

    <!-- 3. 报警跟进 -->
    <div v-show="activeTab === 'followups'" class="pa-workspace">
      <ProjectFollowUps v-if="projectId" :project-id="projectId" desktop />
    </div>

    <!-- 4. 企微通知与策略 -->
    <div v-show="activeTab === 'notifications'" class="pa-workspace">
      <section class="pa-card">
        <div class="pa-card__head">
          <div>
            <h2>企业微信应用通知</h2>
          </div>
          <span class="pa-pill" :class="channel.enabled ? 'is-green' : 'is-neutral'">
            {{ channel.enabled ? '本项目已启用' : '未启用' }}
          </span>
        </div>

        <form class="pa-grid-form pa-grid-form--4" @submit.prevent="saveRoute">
          <label class="pa-field">
            <span>企业 ID</span>
            <input v-model.trim="channel.corp_id" required maxlength="100" placeholder="ww..." />
          </label>
          <label class="pa-field">
            <span>应用 AgentId</span>
            <input v-model.trim="channel.agent_id" required pattern="\d{1,12}" inputmode="numeric" placeholder="数字 ID" />
          </label>
          <label class="pa-field">
            <span>密钥环境变量名</span>
            <input v-model.trim="channel.secret_env" required pattern="[A-Z][A-Z0-9_]{2,100}" placeholder="ELEVATOR_WECOM_SECRET" />
          </label>
          <label class="pa-field">
            <span>手机访问地址</span>
            <input v-model.trim="channel.public_base_url" required type="url" placeholder="https://lift.example.com" />
          </label>
          <label class="pa-check">
            <input v-model="channel.enabled" type="checkbox" />
            <span>启用本项目通知</span>
          </label>
          <div class="pa-form-action">
            <button type="submit" class="pa-btn-primary" :disabled="busy || !projectId">保存通知配置</button>
          </div>
        </form>

        <div class="pa-divider"></div>

        <div class="pa-subhead">
          <h3>绑定企业微信成员</h3>
        </div>

        <form class="pa-inline-form" @submit.prevent="saveBinding">
          <label class="pa-field pa-field--md">
            <span>绑定本项目员工</span>
            <select v-model="binding.user_id" required>
              <option value="">请选择</option>
              <option v-for="m in members" :key="m.user_id" :value="m.user_id">{{ userName(m.user_id) }}</option>
            </select>
          </label>
          <label class="pa-field pa-field--md">
            <span>企业微信成员 UserID</span>
            <input v-model.trim="binding.provider_user_id" required maxlength="64" placeholder="企业微信通讯录成员账号" />
          </label>
          <button type="submit" class="pa-btn-primary" :disabled="busy || !channel.corp_id">保存成员绑定</button>
        </form>

        <div v-if="bindings.length" class="pa-binding-list">
          <span v-for="b in bindings" :key="b.user_id" class="pa-binding-chip">
            <strong>{{ userName(b.user_id) }}</strong>
            <span>→</span>
            <code>{{ b.provider_user_id }}</code>
            <small>{{ b.corp_id }}</small>
          </span>
        </div>
      </section>

      <section class="pa-card">
        <div class="pa-card__head">
          <div>
            <h2>接收确认、超时提醒与优先级</h2>
          </div>
        </div>

        <form class="pa-policy-form" @submit.prevent="saveReceiptPolicy">
          <label class="pa-field pa-field--md">
            <span>确认方式</span>
            <select v-model="receiptPolicy.ack_mode">
              <option value="any">任意一人确认后停止催确认</option>
              <option value="all">全部接收人确认后停止催确认</option>
            </select>
          </label>

          <div class="pa-table-wrap">
            <table>
              <thead>
                <tr>
                  <th>优先级</th>
                  <th>场景说明</th>
                  <th>首次确认超时（秒）</th>
                  <th>再次提醒间隔（秒）</th>
                  <th>每人最多提醒次数</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(rule, priority) in receiptPolicy.rules" :key="priority">
                  <td class="pa-cell-strong">{{ priorityLabels[priority] }}</td>
                  <td>{{ priority === 'p1' ? '困人、紧急异常' : priority === 'p2' ? '挡门、反复开关门、严重异常' : '离线等一般异常' }}</td>
                  <td>
                    <input
                      v-model.number="rule.ack_timeout_seconds"
                      class="pa-num-input"
                      :aria-label="`${priority}首次确认超时`"
                      type="number"
                      min="10"
                      max="3600"
                      required
                    />
                  </td>
                  <td>
                    <input
                      v-model.number="rule.repeat_interval_seconds"
                      class="pa-num-input"
                      :aria-label="`${priority}再次提醒间隔`"
                      type="number"
                      min="10"
                      max="86400"
                      required
                    />
                  </td>
                  <td>
                    <input
                      v-model.number="rule.max_repeats"
                      class="pa-num-input"
                      :aria-label="`${priority}最多提醒次数`"
                      type="number"
                      min="0"
                      max="10"
                      required
                    />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="pa-policy-foot">
            <small>紧急报警优先进入发送队列；满足确认规则或已接单处理后停止后续催确认。</small>
            <button type="submit" class="pa-btn-primary" :disabled="busy || policyLoading || !projectId">
              保存确认与提醒规则
            </button>
          </div>
        </form>
      </section>
    </div>

    <!-- 5. 诊断与流程测试 -->
    <div v-show="activeTab === 'diagnostics'" class="pa-workspace">
      <section class="pa-card">
        <div class="pa-card__head">
          <div>
            <h2>通知预检与发送诊断</h2>
            <p>{{ notificationReadiness(deliveryStatus) }}（预检仅检查本地配置，不代表企业微信已接受配置）。</p>
          </div>
          <button type="button" class="pa-btn-ghost" :disabled="diagnosticsLoading" @click="loadDiagnostics()">
            {{ diagnosticsLoading ? '检查中...' : '刷新预检与诊断' }}
          </button>
        </div>

        <template v-if="deliveryStatus">
          <div class="pa-check-grid">
            <div v-for="check in deliveryStatus.checks" :key="check.code" class="pa-check-item" :class="{ 'is-ok': check.ok }">
              <i>{{ check.ok ? '✓' : '○' }}</i>
              <span>{{ check.label }}</span>
            </div>
          </div>

          <div class="pa-diag-meta">
            <span>
              发送线程：<strong>{{ workerLabels[deliveryStatus.worker.status] || '待核查' }}</strong>
              （{{ deliveryStatus.worker.live_workers }}/{{ deliveryStatus.worker.worker_count }}）
            </span>
            <span>异常累计：<strong>{{ deliveryStatus.worker.error_count || 0 }} 次</strong></span>
            <span v-if="deliveryStatus.oldest_due_age_seconds != null">
              最早到期等待：<strong>{{ deliveryStatus.oldest_due_age_seconds }} 秒</strong>
            </span>
          </div>

          <div v-if="deliveryStatus.recipients?.length" class="pa-binding-list">
            <span
              v-for="recipient in deliveryStatus.recipients"
              :key="recipient.user_id"
              class="pa-pill"
              :class="recipient.binding_ready ? 'is-green' : 'is-amber'"
            >
              {{ recipient.display_name }}：{{ recipient.binding_ready ? '成员绑定就绪' : '成员绑定缺失或企业不一致' }}
            </span>
          </div>
        </template>

        <div class="pa-table-wrap">
          <table>
            <thead>
              <tr>
                <th>报警 / 接收人</th>
                <th>状态</th>
                <th>诊断原因</th>
                <th>排队 / 最近尝试 / 平台接收耗时</th>
                <th>次数</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="n in notifications" :key="n.id">
                <td>
                  <a :href="`/m?alarm=${encodeURIComponent(n.alarm_id)}`" target="_blank" rel="noopener">
                    {{ n.alarm_id.slice(0, 12) }}
                  </a>
                  <br />
                  <small>{{ n.user_id ? userName(n.user_id) : '未配置当班人员' }}</small>
                </td>
                <td>
                  <span class="pa-pill is-neutral">{{ notificationLabels[n.status] || n.status }}</span>
                </td>
                <td>{{ reasons[n.reason] || n.reason || '—' }}</td>
                <td class="mono">
                  {{ notificationDuration(n.queue_wait_ms) }} /
                  {{ notificationDuration(n.finished_at && n.started_at ? n.duration_ms : null) }} /
                  {{ notificationDuration(n.platform_latency_ms) }}
                </td>
                <td class="mono">{{ n.attempts }}</td>
                <td class="pa-actions-cell">
                  <button type="button" class="pa-btn-ghost pa-btn-sm" @click="showAttempts(n.id)">查看过程</button>
                  <button
                    v-if="['blocked', 'failed', 'uncertain'].includes(n.status)"
                    type="button"
                    class="pa-btn-ghost pa-btn-sm"
                    :disabled="busy"
                    @click="retry(n)"
                  >
                    {{ n.user_id ? '人工重试' : '重新分派' }}
                  </button>
                </td>
              </tr>
              <tr v-if="!notifications.length">
                <td colspan="6" class="pa-table-empty">当前项目暂无通知发送记录</td>
              </tr>
            </tbody>
          </table>
        </div>

        <button v-if="notificationCursor" type="button" class="pa-btn-ghost" :disabled="diagnosticsLoading" @click="loadDiagnostics(true)">
          加载更早通知
        </button>

        <div v-if="attemptDetail" class="pa-attempt-box">
          <div class="pa-attempt-box__head">
            <strong>通知过程 {{ attemptDetail.notification.id }}</strong>
            <button type="button" class="pa-btn-ghost pa-btn-sm" @click="attemptDetail = null; selectedNotification = ''">
              收起过程
            </button>
          </div>
          <template v-if="attemptDetail.receipt">
            <p>
              {{ attemptDetail.receipt.priority_label }} ·
              {{ attemptDetail.receipt.complete ? '已满足接收确认要求' : '仍有人未确认收到' }}
            </p>
            <p v-for="r in attemptDetail.receipt.confirmations" :key="r.user_id">
              {{ r.actor_name }} · {{ notificationTime(r.confirmed_at) }} · 已确认收到
            </p>
          </template>
          <p v-if="!attemptDetail.attempts.length">暂无发送尝试记录。</p>
          <ol>
            <li v-for="a in attemptDetail.attempts" :key="a.id">
              {{ notificationTime(a.started_at) }} → {{ notificationTime(a.finished_at) }} ·
              {{ notificationLabels[a.status] || a.status }} ·
              {{ notificationDuration(a.finished_at ? a.duration_ms : null) }}
              <br />
              {{ reasons[a.reason] || a.reason || '—' }}
            </li>
          </ol>
        </div>
      </section>

      <section class="pa-card">
        <div class="pa-card__head">
          <div>
            <h2>办公室手机端流程测试</h2>
          </div>
          <span v-if="!currentProject?.is_test" class="pa-pill is-amber">请先选择「办公室测试项目」</span>
        </div>

        <form class="pa-inline-form" @submit.prevent="createSimulation">
          <label class="pa-field pa-field--md">
            <span>模拟场景</span>
            <select v-model="simulationType">
              <option value="trap">疑似困人</option>
              <option value="door_block">疑似挡门</option>
              <option value="door_cycle">门异常</option>
            </select>
          </label>
          <button type="submit" class="pa-btn-primary" :disabled="busy || !currentProject?.is_test">
            创建模拟报警
          </button>
        </form>

        <p v-if="simulationId" class="pa-sim-result">
          <a :href="`/m?alarm=${simulationId}`" target="_blank" rel="noopener">打开本次模拟报警 →</a>
          <span>请使用该测试项目的员工账号验证接单与主管复核。</span>
        </p>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import AdminPageHeader from '../components/AdminPageHeader.vue'
import AdminStatStrip from '../components/AdminStatStrip.vue'
import ProjectFollowUps from '../components/ProjectFollowUps.vue'
import { apiClient } from '../utils/api'
import { notificationLabels, priorityLabels, staffError, createScopeGate } from '../utils/mobileApi'
import { notificationDuration, notificationTime, notificationReadiness, workerLabels } from '../utils/projectNotifications'

const snapshot = ref({ projects: [], users: [], memberships: [], elevators: [], routes: [], bindings: [], notifications: [] })
const projectId = ref(''), projectName = ref(''), error = ref(''), message = ref(''), busy = ref(false), resetUser = ref(''), resetPassword = ref('')
const activeTab = ref('projects')
const showCreateProject = ref(false)
const elevatorScope = ref('all')
const copiedUrl = ref(false)
const employee = reactive({ username: '', display_name: '', password: '', is_admin: false })
const member = reactive({ user_id: '', role: 'staff', on_duty: false, notify_enabled: true })
const channel = reactive({ enabled: false, corp_id: '', agent_id: '', secret_env: 'ELEVATOR_WECOM_SECRET', public_base_url: '' })
const binding = reactive({ user_id: '', provider_user_id: '' })
const newProjectIsTest = ref(false), simulationType = ref('trap'), simulationId = ref('')
const deliveryStatus = ref(null), notifications = ref([]), notificationCursor = ref(''), diagnosticsLoading = ref(false), attemptDetail = ref(null), selectedNotification = ref('')
const deliveryGate = createScopeGate()
const defaultReceiptPolicy = () => ({ ack_mode: 'any', rules: { p1: { ack_timeout_seconds: 30, repeat_interval_seconds: 60, max_repeats: 3 }, p2: { ack_timeout_seconds: 120, repeat_interval_seconds: 120, max_repeats: 3 }, p3: { ack_timeout_seconds: 300, repeat_interval_seconds: 300, max_repeats: 2 } } })
const receiptPolicy = ref(defaultReceiptPolicy()), policyLoading = ref(false)
let policyVersion = 0, copyTimer = null
const mobileUrl = `${window.location.origin}/m`
const members = computed(() => snapshot.value.memberships.filter(m => m.project_id === projectId.value))
const bindings = computed(() => snapshot.value.bindings.filter(b => b.project_id === projectId.value))
const currentProject = computed(() => snapshot.value.projects.find(p => p.id === projectId.value))
const projectRows = computed(() => snapshot.value.projects.map((p) => {
  const elevatorCount = snapshot.value.elevators.filter(e => e.project_id === p.id).length
  const memberCount = snapshot.value.memberships.filter(m => m.project_id === p.id).length
  const routeEnabled = Boolean(snapshot.value.routes.find(r => r.project_id === p.id)?.enabled)
  const isDefault = p.id === 'default' || String(p.name || '').includes('默认')
  return {
    ...p,
    elevatorCount,
    memberCount,
    routeEnabled,
    isCurrent: p.id === projectId.value,
    typeLabel: p.is_test ? '办公室测试' : (isDefault ? '默认待分配' : '正式片区'),
    typeTone: p.is_test ? 'is-amber' : (isDefault ? 'is-neutral' : 'is-green'),
  }
}))
const currentProjectElevatorCount = computed(() => (
  snapshot.value.elevators.filter(e => e.project_id === projectId.value).length
))
const filteredElevators = computed(() => (
  elevatorScope.value === 'current'
    ? snapshot.value.elevators.filter(e => e.project_id === projectId.value)
    : snapshot.value.elevators
))

const statItems = computed(() => [
  { label: '项目总数', value: snapshot.value.projects.length, tone: 'blue', hint: '已创建的管理项目数' },
  { label: '已接入电梯', value: snapshot.value.elevators.length, tone: 'green', hint: '可分配归属的设备总数' },
  { label: '员工账号', value: snapshot.value.users.length, tone: 'blue', hint: '已建档的手机端员工账号' },
  { label: '当前项目成员', value: members.value.length, tone: members.value.length ? 'amber' : 'blue', hint: '当前选中项目下的授权员工' },
])

const tabs = computed(() => [
  { key: 'projects', label: '项目与电梯', count: `${snapshot.value.projects.length}项目 · ${snapshot.value.elevators.length}梯` },
  { key: 'staff', label: '员工与权限', count: snapshot.value.users.length },
  { key: 'followups', label: '报警跟进' },
  { key: 'notifications', label: '企微通知与策略' },
  { key: 'diagnostics', label: '诊断与流程测试' },
])

const roles = { viewer: '查看人员', staff: '处置人员', manager: '项目主管' }
const reasons = { receipt_confirmed: '已满足接收确认要求', recipient_already_confirmed: '该员工已确认收到', no_on_duty_recipient: '没有当班接收人员', project_channel_not_enabled: '本项目尚未启用通知', project_user_binding_missing: '缺少本项目企业微信成员绑定', wecom_secret_not_configured: '服务器未设置密钥环境变量', human_acknowledgement_pending: '待员工确认收到/接单', recipient_permission_revoked: '权限或值班设置已变更', alarm_already_handled: '报警已开始处理', wecom_token_rejected: '企业微信拒绝访问令牌，请核查应用配置', wecom_token_unavailable: '暂时无法获取企业微信令牌', wecom_send_response_unknown: '发送响应未知，请先核查后重试', wecom_message_rejected: '企业微信拒绝消息', wecom_recipient_rejected: '成员无效或不在应用可见范围', wecom_token_expired: '访问令牌失效，等待重新获取', wecom_rate_limited: '接口限流，等待重试', worker_interrupted_review_required: '发送时进程中断，请人工核查', retry_limit_reached: '已达到自动重试上限', wecom_message_id_missing: '未获得消息编号，请人工核查', escalation_manager_missing: '未配置当班主管，无法升级提醒' }

function selectProject(id) {
  if (!id || projectId.value === id) return
  projectId.value = id
  syncRoute()
}
function userName(id) { return snapshot.value.users.find(u => u.id === id)?.display_name || '已移除员工' }
function projectNameFor(id) { return snapshot.value.projects.find(p => p.id === id)?.name || '待分配' }

async function copyMobileUrl() {
  try {
    await navigator.clipboard?.writeText(mobileUrl)
    copiedUrl.value = true
    clearTimeout(copyTimer)
    copyTimer = setTimeout(() => { copiedUrl.value = false }, 1800)
  } catch {
    copiedUrl.value = false
  }
}

function syncRoute() { const value = snapshot.value.routes.find(r => r.project_id === projectId.value); Object.assign(channel, value || { enabled: false, corp_id: '', agent_id: '', secret_env: 'ELEVATOR_WECOM_SECRET', public_base_url: '' }); channel.enabled = Boolean(channel.enabled); member.user_id = ''; binding.user_id = ''; binding.provider_user_id = ''; simulationId.value = ''; deliveryGate.reset(); deliveryStatus.value = null; notifications.value = []; notificationCursor.value = ''; attemptDetail.value = null; selectedNotification.value = ''; loadReceiptPolicy(); loadDiagnostics() }
async function loadReceiptPolicy() {
  const version = ++policyVersion, id = projectId.value
  receiptPolicy.value = defaultReceiptPolicy(); policyLoading.value = true
  try { const { data } = await apiClient.get(`/access/admin/projects/${id}/notification-policy`); if (version === policyVersion && id === projectId.value) receiptPolicy.value = data }
  catch (e) { if (version === policyVersion) error.value = staffError(e) }
  finally { if (version === policyVersion) policyLoading.value = false }
}
async function loadDiagnostics(append = false) {
  if (!projectId.value) return
  const epoch = deliveryGate.reset(), id = projectId.value
  diagnosticsLoading.value = true
  try {
    const [status, jobs] = await Promise.all([apiClient.get(`/access/admin/projects/${id}/notification-status`), apiClient.get(`/access/admin/projects/${id}/notifications`, { params: { before: append === true ? notificationCursor.value : '' } })])
    if (!deliveryGate.matches(epoch)) return
    deliveryStatus.value = status.data; notifications.value = append === true ? [...notifications.value, ...jobs.data.items] : jobs.data.items; notificationCursor.value = jobs.data.next_cursor
  } catch (e) { if (deliveryGate.matches(epoch)) error.value = staffError(e) }
  finally { if (deliveryGate.matches(epoch)) diagnosticsLoading.value = false }
}
async function showAttempts(id) {
  const project = projectId.value; selectedNotification.value = id; attemptDetail.value = null
  try { const { data } = await apiClient.get(`/access/admin/notifications/${id}`); if (projectId.value === project && selectedNotification.value === id) attemptDetail.value = data }
  catch (e) { if (projectId.value === project) error.value = staffError(e) }
}
async function load() { try { const { data } = await apiClient.get('/access/admin'); snapshot.value = data; if (!projectId.value) projectId.value = data.projects[0]?.id || ''; syncRoute() } catch (e) { error.value = staffError(e) } }
async function mutate(call, text = '已保存') { if (busy.value) return false; busy.value = true; error.value = ''; message.value = ''; try { await call(); message.value = text; await load(); return true } catch (e) { error.value = staffError(e); return false } finally { busy.value = false } }
async function createProject() { const name = projectName.value; if (await mutate(async () => { const { data } = await apiClient.post('/access/admin/projects', { name, is_test: newProjectIsTest.value }); projectId.value = data.id })) { projectName.value = ''; newProjectIsTest.value = false; showCreateProject.value = false } }
async function createSimulation() { let id = ''; if (await mutate(async () => { const { data } = await apiClient.post(`/access/admin/projects/${projectId.value}/simulations`, { alarm_type: simulationType.value }); id = data.alarm_id }, '模拟报警已创建，未触发语音或真实推送')) simulationId.value = id }
async function createUser() { if (await mutate(() => apiClient.post('/access/admin/users', employee), '员工已创建，请分配项目和角色')) Object.assign(employee, { username: '', display_name: '', password: '' }) }
function assign(id, project_id) { mutate(() => apiClient.put(`/access/admin/elevators/${id}/project`, { project_id })) }
function toggleUser(user) { mutate(() => apiClient.put(`/access/admin/users/${user.id}`, { is_active: !user.is_active }), '账号已更新，现有登录已注销') }
async function savePassword() { const user = snapshot.value.users.find(u => u.id === resetUser.value); if (await mutate(() => apiClient.put(`/access/admin/users/${user.id}`, { is_active: Boolean(user.is_active), password: resetPassword.value }))) { resetUser.value = ''; resetPassword.value = '' } }
function saveMembership() { mutate(() => apiClient.put('/access/admin/memberships', { ...member, project_id: projectId.value, on_duty: Boolean(member.on_duty), notify_enabled: Boolean(member.notify_enabled) })) }
function removeMember(m) { mutate(() => apiClient.delete(`/access/admin/memberships/${m.project_id}/${m.user_id}`)) }
function saveRoute() { mutate(() => apiClient.put(`/access/admin/projects/${projectId.value}/notification-route`, channel)) }
function saveReceiptPolicy() { if (policyLoading.value) return; mutate(() => apiClient.put(`/access/admin/projects/${projectId.value}/notification-policy`, receiptPolicy.value), '确认与提醒规则已保存，将用于新报警') }
function saveBinding() { mutate(() => apiClient.put(`/access/admin/projects/${projectId.value}/notification-bindings`, { ...binding, corp_id: channel.corp_id })) }
function retry(n) { if (n.status === 'uncertain' && !window.confirm('请确认已核查企业微信发送结果。继续重试可能重复提醒。')) return; mutate(() => apiClient.post(`/access/admin/notifications/${n.id}/retry`), '通知已进入发送队列') }
onMounted(load)
onUnmounted(() => { deliveryGate.reset(); policyVersion++; clearTimeout(copyTimer) })
</script>

<style scoped>
.access-admin {
  display: grid;
  gap: 16px;
  width: 100%;
  min-width: 0;
  color: var(--admin-text);
  font-family: var(--admin-font-sans);
}

.pa-link-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 32px;
  padding: 0 12px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base, 8px);
  background: var(--admin-surface);
  color: var(--admin-text-soft);
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  transition: border-color 140ms ease, color 140ms ease, background-color 140ms ease;
}

.pa-link-btn:hover {
  border-color: var(--admin-accent);
  color: var(--admin-accent);
  background: var(--admin-accent-soft);
  text-decoration: none;
}

.pa-banner {
  margin: 0;
  padding: 11px 16px;
  border-radius: var(--radius-base, 8px);
  font-size: 13px;
  font-weight: 600;
}

.pa-banner.is-error {
  background: var(--admin-red-soft);
  border: 1px solid color-mix(in srgb, var(--admin-red) 40%, transparent);
  color: var(--admin-red);
}

.pa-banner.is-success {
  background: var(--admin-green-soft);
  border: 1px solid color-mix(in srgb, var(--admin-green) 40%, transparent);
  color: var(--admin-green);
}

/* ---------- Project Context Bar ---------- */
.pa-context-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px 20px;
  padding: 12px 18px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md, 12px);
  background: var(--admin-surface);
  box-shadow: var(--admin-shadow-xs);
}

.pa-context-bar__left,
.pa-context-bar__right {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 12px;
}

.pa-context-select {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
  color: var(--admin-muted);
}

.pa-context-select span {
  white-space: nowrap;
  font-weight: 500;
}

.pa-context-select select {
  width: 240px;
}

.pa-mobile-url {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 34px;
  padding: 0 12px;
  border: 1px solid var(--admin-line-soft);
  border-radius: var(--radius-base, 8px);
  background: var(--admin-inset);
  font-size: 12px;
  color: var(--admin-muted);
}

.pa-mobile-url b {
  font-weight: 600;
  color: var(--admin-text-soft);
}

.pa-mobile-url code {
  color: var(--admin-text);
  font-size: 12px;
}

/* ---------- Workspace Segmented Tabs ---------- */
.pa-tabs {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  width: fit-content;
  max-width: 100%;
  padding: 4px;
  border: 1px solid var(--admin-line-soft);
  border-radius: 10px;
  background: var(--admin-inset);
}

.pa-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 14px;
  border: 1px solid transparent;
  border-radius: 7px;
  background: transparent;
  color: var(--admin-muted);
  font-family: inherit;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease, box-shadow 140ms ease;
}

.pa-tab:hover {
  color: var(--admin-text);
}

.pa-tab.is-active {
  background: var(--admin-surface);
  border-color: var(--admin-line);
  color: var(--admin-accent);
  font-weight: 600;
  box-shadow: var(--admin-shadow-xs);
}

.pa-tab__count {
  font-style: normal;
  font-family: var(--admin-font-mono);
  font-size: 11px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  padding: 1px 6px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--admin-muted) 14%, transparent);
  color: var(--admin-text-soft);
}

.pa-tab.is-active .pa-tab__count {
  background: var(--admin-accent-soft);
  color: var(--admin-accent);
}

/* ---------- Workspace Cards ---------- */
.pa-workspace {
  display: grid;
  gap: 16px;
}

.pa-workspace--grid {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-items: start;
}

.pa-card {
  padding: 20px 24px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-md, 12px);
  background: var(--admin-surface);
  box-shadow: var(--admin-shadow-sm);
  min-width: 0;
}

.pa-card__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 14px;
  margin-bottom: 16px;
  border-bottom: 1px solid var(--admin-line-soft);
}

.pa-card__head h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--admin-text);
}

.pa-card__head p {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--admin-muted);
  line-height: 1.5;
}

.pa-subhead h3 {
  margin: 0;
  font-size: 14.5px;
  font-weight: 600;
  color: var(--admin-text);
}

.pa-subhead p {
  margin: 4px 0 12px;
  font-size: 12.5px;
  color: var(--admin-muted);
}

.pa-divider {
  height: 1px;
  margin: 20px 0 18px;
  background: var(--admin-line-soft);
}

/* ---------- Constrained Forms & Controls ---------- */
.pa-inline-form {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 12px 16px;
}

.pa-grid-form {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  align-items: end;
  gap: 12px 14px;
  margin-bottom: 16px;
}

.pa-grid-form--4 {
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
}

.pa-field {
  display: grid;
  gap: 6px;
  min-width: 0;
}

.pa-field--md {
  width: min(100%, 260px);
}

.pa-field > span {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--admin-text-soft);
}

.access-admin input:not([type='checkbox']),
.access-admin select {
  font: inherit;
  height: 36px;
  padding: 0 12px;
  border: 1px solid var(--admin-line);
  border-radius: var(--radius-base, 8px);
  background-color: var(--admin-surface);
  color: var(--admin-text);
  font-size: 13px;
  box-sizing: border-box;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}

html[data-theme='dark'] .access-admin input:not([type='checkbox']),
html[data-theme='dark'] .access-admin select {
  background-color: var(--admin-inset);
}

.access-admin select {
  padding-right: 32px;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 16 16' fill='none'%3E%3Cpath d='M4 6l4 4 4-4' stroke='%2364748b' stroke-width='1.75' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E");
  background-repeat: no-repeat;
  background-position: right 10px center;
  appearance: none;
  cursor: pointer;
}

.access-admin input:not([type='checkbox']):hover,
.access-admin select:hover {
  border-color: var(--admin-line-strong);
}

.access-admin input:not([type='checkbox']):focus,
.access-admin select:focus {
  outline: none;
  border-color: var(--admin-accent);
  box-shadow: var(--admin-shadow-glow);
}

.pa-select-compact {
  width: min(100%, 200px);
  height: 32px !important;
}

.pa-num-input {
  width: 108px !important;
  height: 32px !important;
  font-family: var(--admin-font-mono) !important;
  font-variant-numeric: tabular-nums;
}

.pa-check-group {
  display: inline-flex;
  align-items: center;
  gap: 14px;
  min-height: 36px;
}

.pa-check {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-height: 36px;
  font-size: 13px;
  color: var(--admin-text-soft);
  cursor: pointer;
  white-space: nowrap;
}

.pa-check input {
  width: 15px;
  height: 15px;
  margin: 0;
  accent-color: var(--admin-accent);
  cursor: pointer;
}

.pa-form-action {
  display: flex;
  align-items: flex-end;
}

/* ---------- Buttons ---------- */
.pa-btn-primary,
.pa-btn-ghost {
  font: inherit;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 36px;
  padding: 0 16px;
  border-radius: var(--radius-base, 8px);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease, box-shadow 140ms ease;
}

.pa-btn-primary {
  border: 1px solid var(--admin-accent);
  background: var(--admin-accent);
  color: var(--admin-accent-contrast);
}

.pa-btn-primary:hover:not(:disabled) {
  background: var(--admin-accent-hover);
  border-color: var(--admin-accent-hover);
  box-shadow: var(--admin-amber-glow);
}

.pa-btn-ghost {
  border: 1px solid var(--admin-line);
  background: var(--admin-surface);
  color: var(--admin-text-soft);
  font-weight: 500;
}

.pa-btn-ghost:hover:not(:disabled) {
  border-color: var(--admin-accent);
  color: var(--admin-accent);
  background: var(--admin-accent-soft);
}

.pa-btn-ghost.is-danger:hover:not(:disabled) {
  border-color: var(--admin-red);
  color: var(--admin-red);
  background: var(--admin-red-soft);
}

.pa-btn-sm {
  height: 28px;
  padding: 0 10px;
  font-size: 12px;
}

.pa-btn-primary:disabled,
.pa-btn-ghost:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}

/* ---------- Tables ---------- */
.pa-table-wrap {
  overflow-x: auto;
  border: 1px solid var(--admin-line-soft);
  border-radius: 10px;
  background: var(--admin-surface);
}

.access-admin table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
  text-align: left;
  font-variant-numeric: tabular-nums;
}

.access-admin thead th {
  padding: 11px 14px;
  background: var(--admin-surface-raised);
  color: var(--admin-muted);
  font-size: 12px;
  font-weight: 600;
  border-bottom: 1px solid var(--admin-line-soft);
  white-space: nowrap;
}

.access-admin td {
  padding: 11px 14px;
  border-bottom: 1px solid var(--admin-line-soft);
  color: var(--admin-text-soft);
  vertical-align: middle;
}

.access-admin tbody tr:last-child td {
  border-bottom: 0;
}

.access-admin tbody tr:hover td {
  background: var(--admin-accent-soft);
}

.pa-cell-strong {
  font-weight: 600;
  color: var(--admin-text) !important;
}

.pa-actions-cell {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.pa-table-empty {
  padding: 28px 16px !important;
  text-align: center;
  color: var(--admin-muted) !important;
  background: var(--admin-surface-raised);
}

.pa-create-drawer {
  margin-bottom: 16px;
  padding: 14px 16px;
  border: 1px solid var(--admin-line);
  border-radius: 10px;
  background: var(--admin-surface-raised);
}

.pa-project-row {
  cursor: pointer;
}

.pa-project-row.is-selected-row td {
  background: color-mix(in srgb, var(--admin-accent-soft) 68%, transparent);
}

.pa-project-name {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.pa-filter-group {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px;
  border: 1px solid var(--admin-line-soft);
  border-radius: 8px;
  background: var(--admin-inset);
}

.pa-filter-btn {
  font: inherit;
  height: 28px;
  padding: 0 11px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: var(--admin-muted);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease;
}

.pa-filter-btn:hover {
  color: var(--admin-text);
}

.pa-filter-btn.is-active {
  background: var(--admin-surface);
  border-color: var(--admin-line);
  color: var(--admin-accent);
  font-weight: 600;
}

.pa-assign-cell {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

/* ---------- Pills & Chips ---------- */
.pa-pill-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.pa-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}

.pa-pill.is-neutral {
  background: var(--admin-inset);
  color: var(--admin-text-soft);
  border: 1px solid var(--admin-line-soft);
}

.pa-pill.is-accent {
  background: var(--admin-accent-soft);
  color: var(--admin-accent);
  border: 1px solid color-mix(in srgb, var(--admin-accent) 28%, transparent);
}

.pa-pill.is-green {
  background: var(--admin-green-soft);
  color: var(--admin-green);
  border: 1px solid color-mix(in srgb, var(--admin-green) 28%, transparent);
}

.pa-pill.is-amber {
  background: var(--admin-amber-soft);
  color: var(--admin-amber);
  border: 1px solid color-mix(in srgb, var(--admin-amber) 28%, transparent);
}

.pa-pill.is-red {
  background: var(--admin-red-soft);
  color: var(--admin-red);
  border: 1px solid color-mix(in srgb, var(--admin-red) 28%, transparent);
}

.pa-reset-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 10px 12px;
  margin-top: 14px;
  padding: 14px 16px;
  border: 1px solid var(--admin-line);
  border-radius: 10px;
  background: var(--admin-surface-raised);
}

.pa-binding-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
}

.pa-binding-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px;
  border: 1px solid var(--admin-line-soft);
  border-radius: 999px;
  background: var(--admin-inset);
  font-size: 12.5px;
  color: var(--admin-text-soft);
}

.pa-binding-chip small {
  color: var(--admin-muted);
}

.pa-policy-form {
  display: grid;
  gap: 14px;
}

.pa-policy-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.pa-policy-foot small {
  font-size: 12.5px;
  color: var(--admin-muted);
}

/* ---------- Diagnostics & Simulation ---------- */
.pa-check-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 8px;
  margin-bottom: 14px;
}

.pa-check-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 12px;
  border: 1px solid var(--admin-line-soft);
  border-radius: 8px;
  background: var(--admin-inset);
  font-size: 13px;
  color: var(--admin-text-soft);
}

.pa-check-item i {
  font-style: normal;
  font-weight: 700;
  color: var(--admin-amber);
}

.pa-check-item.is-ok i {
  color: var(--admin-green);
}

.pa-diag-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 20px;
  margin-bottom: 14px;
  font-size: 13px;
  color: var(--admin-muted);
}

.pa-diag-meta strong {
  color: var(--admin-text);
}

.pa-attempt-box {
  margin-top: 14px;
  padding: 16px;
  border: 1px solid var(--admin-line);
  border-left: 3px solid var(--admin-accent);
  border-radius: 10px;
  background: var(--admin-surface-raised);
  font-size: 13px;
}

.pa-attempt-box__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 8px;
}

.pa-attempt-box p {
  margin: 4px 0;
  color: var(--admin-text-soft);
}

.pa-attempt-box ol {
  margin: 8px 0 0;
  padding-left: 18px;
  color: var(--admin-text-soft);
}

.pa-sim-result {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin: 14px 0 0;
  font-size: 13px;
  color: var(--admin-text-soft);
}

.access-admin a:not(.pa-link-btn) {
  color: var(--admin-accent);
  text-decoration: none;
  font-weight: 600;
}

.access-admin a:not(.pa-link-btn):hover {
  color: var(--admin-accent-hover);
  text-decoration: underline;
}

@media (max-width: 1120px) {
  .pa-workspace--grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 720px) {
  .pa-card {
    padding: 16px;
  }

  .pa-context-select {
    width: 100%;
    justify-content: space-between;
  }

  .pa-context-select select {
    flex: 1;
    width: auto;
  }
}
</style>
