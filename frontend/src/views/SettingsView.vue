<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ApiError, api, downloadFile, errorMessage } from '@/api/http'
import { useAuthStore } from '@/stores/auth'
import { useNotificationsStore } from '@/stores/notifications'
import { useDashboardStore } from '@/stores/dashboard'
import { useThemeStore } from '@/stores/theme'
import type { Settings, Tag } from '@/api/types'
import type { ThemePreference } from '@/utils/theme'
import PageError from '@/components/PageError.vue'
import PageHeader from '@/components/PageHeader.vue'
import ListSkeleton from '@/components/ListSkeleton.vue'
import EmptyState from '@/components/EmptyState.vue'
import StatusPill from '@/components/StatusPill.vue'
import TagChip from '@/components/TagChip.vue'
import AppearanceSelector from '@/components/AppearanceSelector.vue'
import { formatDateTime, parseRemindDays } from '@/utils/format'

const router = useRouter()
const auth = useAuthStore()
const notificationsStore = useNotificationsStore()
const dashboardStore = useDashboardStore()
const theme = useThemeStore()
const settings = ref<Settings | null>(null)
const loading = ref(false)
const error = ref('')
const saving = ref(false)
const testing = ref('')
const form = reactive({
  timezone: 'Asia/Shanghai',
  notification_email: '',
  email_enabled: false,
  feishu_enabled: false,
  webhook_enabled: false,
  default_remind_days: '7,1,0',
})
const exportVisible = ref(false)
const includeVaultMetadata = ref(false)

const passwordForm = reactive({ current: '', next: '', confirm: '' })
const passwordFieldErrors = reactive({ current: '', next: '', confirm: '' })
const changePasswordError = ref('')
const changePasswordSuccess = ref('')
const passwordSaving = ref(false)
const passwordRetrySeconds = ref(0)
let passwordTimer: number | null = null

const currentThemeLabel = computed(() => {
  const resolved = theme.resolved === 'dark' ? '深色' : '浅色'
  const pref =
    theme.preference === 'system' ? '跟随系统' : theme.preference === 'dark' ? '手动' : '手动'
  return `当前：${resolved}（${pref}）`
})

function selectTheme(pref: ThemePreference) {
  theme.setPreference(pref)
}

function startPasswordCountdown(seconds: number) {
  passwordRetrySeconds.value = Math.max(1, Math.ceil(seconds))
  if (passwordTimer) window.clearInterval(passwordTimer)
  passwordTimer = window.setInterval(() => {
    passwordRetrySeconds.value -= 1
    if (passwordRetrySeconds.value <= 0 && passwordTimer) {
      window.clearInterval(passwordTimer)
      passwordTimer = null
    }
  }, 1000)
}

function validateNewPassword(value: string): string {
  if (!value) return '请输入新密码'
  if (value.length < 12) return '密码长度至少 12 位'
  if (value.length > 512) return '密码长度不能超过 512 位'
  if (!value.trim()) return '密码不能全为空白字符'
  if (value.toLowerCase().includes('change-me')) return '密码不能包含占位符 change-me'
  return ''
}

function validatePasswordForm(): boolean {
  passwordFieldErrors.current = ''
  passwordFieldErrors.next = ''
  passwordFieldErrors.confirm = ''
  if (!passwordForm.current) passwordFieldErrors.current = '请输入当前密码'
  const newError = validateNewPassword(passwordForm.next)
  if (newError) passwordFieldErrors.next = newError
  else if (passwordForm.next === passwordForm.current) {
    passwordFieldErrors.next = '新密码不能与当前密码相同'
  }
  if (!passwordForm.confirm) passwordFieldErrors.confirm = '请再次输入新密码'
  else if (passwordForm.confirm !== passwordForm.next) {
    passwordFieldErrors.confirm = '两次输入的新密码不一致'
  }
  return !passwordFieldErrors.current && !passwordFieldErrors.next && !passwordFieldErrors.confirm
}

function applyPasswordDetails(details: unknown) {
  if (!Array.isArray(details)) return
  for (const raw of details) {
    const detail = raw as { field?: string; message?: string }
    const field = String(detail.field || '')
    const message = String(detail.message || '字段不合法')
    if (field === 'current_password') passwordFieldErrors.current = message
    else if (field === 'new_password') passwordFieldErrors.next = message
  }
}

async function changePassword() {
  changePasswordError.value = ''
  changePasswordSuccess.value = ''
  if (!validatePasswordForm()) {
    changePasswordError.value = passwordFieldErrors.current || passwordFieldErrors.next || passwordFieldErrors.confirm
    return
  }
  passwordSaving.value = true
  try {
    await auth.changePassword(passwordForm.current, passwordForm.next)
    passwordForm.current = ''
    passwordForm.next = ''
    passwordForm.confirm = ''
    changePasswordSuccess.value = '密码已修改'
    ElMessage.success('密码已修改')
  } catch (err) {
    if (err instanceof ApiError) {
      if (err.status === 400 && err.code === 'INVALID_CURRENT_PASSWORD') {
        changePasswordError.value = '当前密码不正确'
        passwordFieldErrors.current = '当前密码不正确'
      } else if (err.status === 400 && err.code === 'PASSWORD_UNCHANGED') {
        changePasswordError.value = '新密码不能与当前密码相同'
        passwordFieldErrors.next = '新密码不能与当前密码相同'
      } else if (err.status === 422) {
        applyPasswordDetails(err.details)
        changePasswordError.value = errorMessage(err)
      } else {
        changePasswordError.value = errorMessage(err)
        if (err.status === 429 && err.retryAfter) startPasswordCountdown(err.retryAfter)
      }
    } else {
      changePasswordError.value = errorMessage(err)
    }
  } finally {
    passwordSaving.value = false
  }
}

const tags = ref<Tag[]>([])
const tagDialogVisible = ref(false)
const tagEditingId = ref<string | null>(null)
const tagForm = reactive({ name: '', color: '#4F46E5' })

async function load() {
  loading.value = true
  error.value = ''
  try {
    settings.value = await api<Settings>('/settings')
    Object.assign(form, {
      timezone: settings.value.timezone,
      notification_email: settings.value.notification_email || '',
      email_enabled: settings.value.email_enabled,
      feishu_enabled: settings.value.feishu_enabled,
      webhook_enabled: settings.value.webhook_enabled,
      default_remind_days: (settings.value.default_remind_days || []).join(','),
    })
    tags.value = (await api<{ items: Tag[] }>('/tags')).items
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    loading.value = false
  }
}

async function save() {
  let remindDays: number[]
  try {
    remindDays = parseRemindDays(form.default_remind_days)
  } catch (e) {
    ElMessage.warning((e as Error).message)
    return
  }
  saving.value = true
  try {
    settings.value = await api<Settings>('/settings', {
      method: 'PATCH',
      body: {
        timezone: form.timezone,
        notification_email: form.notification_email || null,
        email_enabled: form.email_enabled,
        feishu_enabled: form.feishu_enabled,
        webhook_enabled: form.webhook_enabled,
        default_remind_days: remindDays,
      },
    })
    ElMessage.success('设置已保存')
  } catch (err) {
    ElMessage.error(errorMessage(err))
  } finally {
    saving.value = false
  }
}

async function testChannel(channel: string) {
  testing.value = channel
  try {
    const res = await api<{ ok: boolean; tested_at: string; provider_code?: string }>('/reminders/test', {
      method: 'POST',
      body: { channel },
    })
    ElMessage.success(`${channel} 测试消息已发送（${formatDateTime(res.tested_at)}）`)
  } catch (err) {
    ElMessage.error(errorMessage(err))
  } finally {
    testing.value = ''
  }
}

async function doExport() {
  try {
    const filename = await downloadFile('/export', { include_vault_metadata: includeVaultMetadata.value })
    ElMessage.success(`导出已下载：${filename}（请自行妥善保管）`)
    exportVisible.value = false
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

function openTagCreate() {
  tagEditingId.value = null
  tagForm.name = ''
  tagForm.color = '#4F46E5'
  tagDialogVisible.value = true
}

function openTagEdit(tag: Tag) {
  tagEditingId.value = tag.id
  tagForm.name = tag.name
  tagForm.color = tag.color
  tagDialogVisible.value = true
}

async function saveTag() {
  if (!tagForm.name.trim()) {
    ElMessage.warning('请输入标签名称')
    return
  }
  try {
    if (tagEditingId.value) {
      await api(`/tags/${tagEditingId.value}`, { method: 'PATCH', body: { name: tagForm.name.trim(), color: tagForm.color } })
    } else {
      await api('/tags', { method: 'POST', body: { name: tagForm.name.trim(), color: tagForm.color } })
    }
    tagDialogVisible.value = false
    tags.value = (await api<{ items: Tag[] }>('/tags')).items
    ElMessage.success('标签已保存')
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

async function removeTag(tag: Tag) {
  try {
    await ElMessageBox.confirm(`删除标签“${tag.name}”会从所有记录中移除，确认继续？`, '删除标签', { type: 'warning' })
  } catch {
    return
  }
  try {
    await api(`/tags/${tag.id}`, { method: 'DELETE' })
    tags.value = (await api<{ items: Tag[] }>('/tags')).items
    ElMessage.success('标签已删除')
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

async function logout() {
  try {
    await auth.logout()
  } catch {
    // ignore
  }
  notificationsStore.reset()
  dashboardStore.reset()
  await router.push('/login')
}

onMounted(load)
onBeforeUnmount(() => {
  if (passwordTimer) window.clearInterval(passwordTimer)
})
</script>

<template>
  <div class="page">
    <PageHeader title="设置" description="管理账户提醒、外观主题、修改密码、导出数据与标签。">
      <el-button :loading="loading" @click="load">刷新</el-button>
    </PageHeader>
    <PageError :message="error" @retry="load" />
    <ListSkeleton v-if="loading && !settings" variant="settings" :rows="4" />
    <template v-else-if="settings">
      <el-card class="mb">
        <template #header><span class="section-title">外观</span></template>
        <el-form label-position="top">
          <el-form-item label="主题偏好">
            <AppearanceSelector
              :preference="theme.preference"
              @select="selectTheme"
            />
          </el-form-item>
        </el-form>
        <p class="hint" data-testid="theme-current">{{ currentThemeLabel }} · 主题仅保存在本浏览器 localStorage，不同步账号或设备，即选即生效。</p>
      </el-card>

      <el-card class="mb">
        <template #header><span class="section-title">账户与提醒</span></template>
        <el-form label-position="top">
          <div class="form-grid">
            <el-form-item label="登录邮箱"><el-input :model-value="auth.user?.email || ''" disabled /></el-form-item>
            <el-form-item label="时区（IANA）"><el-input v-model="form.timezone" placeholder="Asia/Shanghai" /></el-form-item>
            <el-form-item label="通知邮箱"><el-input v-model="form.notification_email" placeholder="notify@example.invalid" /></el-form-item>
          </div>
          <el-form-item label="默认提前天数（逗号分隔，0-365，最多 5 个）">
            <el-input v-model="form.default_remind_days" placeholder="7,1,0" />
          </el-form-item>
        </el-form>
        <el-divider content-position="left">提醒渠道</el-divider>
        <div class="channel-row">
          <div class="channel-name">
            <strong>邮件 SMTP</strong>
            <StatusPill :tone="settings.channels.smtp.configured ? 'ok' : 'neutral'" :label="settings.channels.smtp.configured ? '已配置' : '未配置'" />
          </div>
          <div class="channel-actions">
            <el-switch v-model="form.email_enabled" :disabled="!settings.channels.smtp.configured" aria-label="启用邮件提醒" />
            <el-button :disabled="!settings.channels.smtp.configured" :loading="testing === 'email'" @click="testChannel('email')">发送测试邮件</el-button>
          </div>
        </div>
        <div class="channel-row">
          <div class="channel-name">
            <strong>飞书机器人</strong>
            <StatusPill :tone="settings.channels.feishu.configured ? 'ok' : 'neutral'" :label="settings.channels.feishu.configured ? '已配置' : '未配置'" />
          </div>
          <div class="channel-actions">
            <el-switch v-model="form.feishu_enabled" :disabled="!settings.channels.feishu.configured" aria-label="启用飞书提醒" />
            <el-button :disabled="!settings.channels.feishu.configured" :loading="testing === 'feishu'" @click="testChannel('feishu')">发送测试消息</el-button>
          </div>
        </div>
        <div class="channel-row">
          <div class="channel-name">
            <strong>通用 Webhook</strong>
            <StatusPill :tone="settings.channels.webhook.configured ? 'ok' : 'neutral'" :label="settings.channels.webhook.configured ? '已配置' : '未配置'" />
          </div>
          <div class="channel-actions">
            <el-switch v-model="form.webhook_enabled" :disabled="!settings.channels.webhook.configured" aria-label="启用 Webhook 提醒" />
            <el-button :disabled="!settings.channels.webhook.configured" :loading="testing === 'webhook'" @click="testChannel('webhook')">发送测试消息</el-button>
          </div>
        </div>
        <p class="hint">渠道是否已配置只显示“已配置/未配置”，不会展示主机、用户名、Webhook URL 或任何密钥。环境变量修改后需重启后端容器生效。</p>
        <el-button class="mt" :loading="saving" @click="save">保存设置</el-button>
      </el-card>

      <el-card class="mb">
        <template #header><span class="section-title">修改密码</span></template>
        <el-form label-position="top" @submit.prevent="changePassword">
          <div class="form-grid">
            <el-form-item label="当前密码" :error="passwordFieldErrors.current">
              <el-input
                v-model="passwordForm.current"
                type="password"
                show-password
                autocomplete="current-password"
                data-testid="change-password-current"
                @keyup.enter="changePassword"
              />
              <div v-if="passwordFieldErrors.current" class="field-error">{{ passwordFieldErrors.current }}</div>
            </el-form-item>
            <el-form-item label="新密码" :error="passwordFieldErrors.next">
              <el-input
                v-model="passwordForm.next"
                type="password"
                show-password
                autocomplete="new-password"
                placeholder="至少 12 位"
                data-testid="change-password-new"
                @keyup.enter="changePassword"
              />
              <div v-if="passwordFieldErrors.next" class="field-error">{{ passwordFieldErrors.next }}</div>
              <p class="hint">至少 12 位，至多 512 位，不能使用 change-me 占位符。</p>
            </el-form-item>
            <el-form-item label="确认新密码" :error="passwordFieldErrors.confirm">
              <el-input
                v-model="passwordForm.confirm"
                type="password"
                show-password
                autocomplete="new-password"
                data-testid="change-password-confirm"
                @keyup.enter="changePassword"
              />
              <div v-if="passwordFieldErrors.confirm" class="field-error">{{ passwordFieldErrors.confirm }}</div>
            </el-form-item>
          </div>
          <el-alert
            v-if="changePasswordError"
            type="error"
            :closable="false"
            :title="changePasswordError"
            class="mb"
            data-testid="change-password-error"
          />
          <el-alert
            v-if="changePasswordSuccess"
            type="success"
            :closable="false"
            :title="changePasswordSuccess"
            class="mb"
            data-testid="change-password-success"
          />
          <el-button
            :loading="passwordSaving"
            :disabled="passwordRetrySeconds > 0"
            data-testid="change-password-submit"
            @click="changePassword"
          >
            {{ passwordRetrySeconds > 0 ? `请等待 ${passwordRetrySeconds} 秒` : '修改密码' }}
          </el-button>
          <p class="hint">修改成功后，除当前会话外的其它会话将立即失效；当前页面保持登录。</p>
        </el-form>
      </el-card>

      <el-card class="mb">
        <template #header><span class="section-title">数据导出</span></template>
        <p class="hint">导出 JSON 不包含密钥本体、密文、密码哈希、会话、登录尝试或审计详情；恢复请使用数据库备份，不使用该 JSON。</p>
        <el-button class="mt" @click="exportVisible = true">导出数据</el-button>
      </el-card>

      <el-card class="mb">
        <template #header><span class="section-title">安全信息</span></template>
        <div class="security-info">
          <p><strong>主密钥版本：</strong>{{ settings.vault.key_version }}（可用版本：{{ settings.vault.available_versions.join(', ') }}）</p>
          <p><strong>保险库条目数：</strong>{{ settings.vault.item_count }}</p>
          <p><strong>应用版本：</strong>{{ settings.app.version }} · <strong>访问地址：</strong>{{ settings.app.public_url }}</p>
          <p class="hint">密码可在本页“修改密码”中自助修改，其他会话会立即失效；主密钥必须离线备份，丢失后仅保险库密文无法恢复，其他业务数据不受影响。</p>
        </div>
        <el-button @click="logout">退出登录</el-button>
      </el-card>

      <el-card>
        <template #header>
          <div class="card-header-row">
            <span class="section-title">标签管理</span>
            <el-button size="small" class="btn--tonal" @click="openTagCreate">新增标签</el-button>
          </div>
        </template>
        <EmptyState
          v-if="tags.length === 0"
          title="暂无标签"
          description="创建标签后可给订阅、资产、证件、待办等记录分类。"
          icon="bookmark"
        >
          <el-button class="btn--tonal" @click="openTagCreate">新增标签</el-button>
        </EmptyState>
        <div v-for="tag in tags" :key="tag.id" class="tag-row">
          <span><TagChip :name="tag.name" :color="tag.color" /></span>
          <span class="row-actions">
            <el-button size="small" @click="openTagEdit(tag)">编辑</el-button>
            <el-button size="small" type="danger" @click="removeTag(tag)">删除</el-button>
          </span>
        </div>
      </el-card>
    </template>

    <el-dialog v-model="exportVisible" title="导出数据" width="460px">
      <el-checkbox v-model="includeVaultMetadata">包含保险库公开元数据（名称/账号/URL 可能敏感）</el-checkbox>
      <p class="hint">默认不包含保险库信息；无论如何都不会导出密钥本体、密文或加密备注。</p>
      <template #footer>
        <el-button @click="exportVisible = false">取消</el-button>
        <el-button type="primary" @click="doExport">下载 JSON</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="tagDialogVisible" :title="tagEditingId ? '编辑标签' : '新增标签'" width="400px">
      <el-form label-position="top">
        <el-form-item label="名称"><el-input v-model="tagForm.name" maxlength="40" /></el-form-item>
        <el-form-item label="颜色（#RRGGBB）"><el-input v-model="tagForm.color" maxlength="7" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="tagDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="saveTag">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.channel-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 0;
  flex-wrap: wrap;
  border-bottom: 1px solid var(--pms-line);
}

.channel-row:last-of-type {
  border-bottom: 0;
}

.channel-name {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex-wrap: wrap;
}

.channel-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.security-info p {
  margin: 0 0 8px;
}

.tag-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 8px 0;
  border-bottom: 1px solid var(--pms-line);
  flex-wrap: wrap;
}

.tag-row:last-child {
  border-bottom: 0;
}
</style>
