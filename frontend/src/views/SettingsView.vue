<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, downloadFile, errorMessage } from '@/api/http'
import { useAuthStore } from '@/stores/auth'
import { useNotificationsStore } from '@/stores/notifications'
import type { Settings, Tag } from '@/api/types'
import { formatDateTime, parseRemindDays } from '@/utils/format'

const router = useRouter()
const auth = useAuthStore()
const notificationsStore = useNotificationsStore()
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

const tags = ref<Tag[]>([])
const tagDialogVisible = ref(false)
const tagEditingId = ref<string | null>(null)
const tagForm = reactive({ name: '', color: '#409EFF' })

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
  tagForm.color = '#409EFF'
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
  notificationsStore.stopPolling()
  await router.push('/login')
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h2>设置</h2>
      <el-button @click="load">刷新</el-button>
    </div>
    <el-alert v-if="error" type="error" :title="error" show-icon class="mb">
      <template #default><el-button size="small" @click="load">重试</el-button></template>
    </el-alert>
    <el-skeleton v-if="loading && !settings" :rows="6" animated />
    <template v-else-if="settings">
      <el-card class="mb">
        <template #header><strong>账户与提醒</strong></template>
        <el-form label-position="top">
          <div class="grid-row">
            <el-form-item label="登录邮箱"><el-input :model-value="auth.user?.email || ''" disabled /></el-form-item>
            <el-form-item label="时区（IANA）"><el-input v-model="form.timezone" placeholder="Asia/Shanghai" /></el-form-item>
            <el-form-item label="通知邮箱"><el-input v-model="form.notification_email" placeholder="notify@example.invalid" /></el-form-item>
          </div>
          <el-form-item label="默认提前天数（逗号分隔，0-365，最多 5 个）"><el-input v-model="form.default_remind_days" placeholder="7,1,0" /></el-form-item>
        </el-form>
        <el-divider content-position="left">提醒渠道</el-divider>
        <div class="channel-row">
          <div>
            <strong>邮件 SMTP</strong>
            <el-tag :type="settings.channels.smtp.configured ? 'success' : 'info'" size="small">
              {{ settings.channels.smtp.configured ? '已配置' : '未配置' }}
            </el-tag>
          </div>
          <el-switch v-model="form.email_enabled" :disabled="!settings.channels.smtp.configured" />
          <el-button :disabled="!settings.channels.smtp.configured" :loading="testing === 'email'" @click="testChannel('email')">发送测试邮件</el-button>
        </div>
        <div class="channel-row">
          <div>
            <strong>飞书机器人</strong>
            <el-tag :type="settings.channels.feishu.configured ? 'success' : 'info'" size="small">
              {{ settings.channels.feishu.configured ? '已配置' : '未配置' }}
            </el-tag>
          </div>
          <el-switch v-model="form.feishu_enabled" :disabled="!settings.channels.feishu.configured" />
          <el-button :disabled="!settings.channels.feishu.configured" :loading="testing === 'feishu'" @click="testChannel('feishu')">发送测试消息</el-button>
        </div>
        <div class="channel-row">
          <div>
            <strong>通用 Webhook</strong>
            <el-tag :type="settings.channels.webhook.configured ? 'success' : 'info'" size="small">
              {{ settings.channels.webhook.configured ? '已配置' : '未配置' }}
            </el-tag>
          </div>
          <el-switch v-model="form.webhook_enabled" :disabled="!settings.channels.webhook.configured" />
          <el-button :disabled="!settings.channels.webhook.configured" :loading="testing === 'webhook'" @click="testChannel('webhook')">发送测试消息</el-button>
        </div>
        <p class="hint">渠道是否已配置只显示“已配置/未配置”，不会展示主机、用户名、Webhook URL 或任何密钥。环境变量修改后需重启后端容器生效。</p>
        <el-button type="primary" :loading="saving" @click="save">保存设置</el-button>
      </el-card>

      <el-card class="mb">
        <template #header><strong>数据导出</strong></template>
        <p class="hint">导出 JSON 不包含密钥本体、密文、密码哈希、TOTP、会话、登录尝试或审计详情；恢复请使用数据库备份，不使用该 JSON。</p>
        <el-button type="primary" @click="exportVisible = true">导出数据</el-button>
      </el-card>

      <el-card class="mb">
        <template #header><strong>安全信息</strong></template>
        <p><strong>主密钥版本：</strong>{{ settings.vault.key_version }}（可用版本：{{ settings.vault.available_versions.join(', ') }}）</p>
        <p><strong>保险库条目数：</strong>{{ settings.vault.item_count }}</p>
        <p><strong>应用版本：</strong>{{ settings.app.version }} · <strong>访问地址：</strong>{{ settings.app.public_url }}</p>
        <p class="hint">丢失动态码或密码只能由运维在服务器执行脚本重置；主密钥必须离线备份，丢失后保险库与 TOTP 种子无法恢复。</p>
        <el-button @click="logout">退出登录</el-button>
      </el-card>

      <el-card>
        <template #header>
          <div class="card-header-row">
            <strong>标签管理</strong>
            <el-button size="small" type="primary" @click="openTagCreate">新增标签</el-button>
          </div>
        </template>
        <el-empty v-if="tags.length === 0" description="暂无标签" />
        <div v-for="tag in tags" :key="tag.id" class="tag-row">
          <span><el-tag :color="tag.color" effect="dark">{{ tag.name }}</el-tag></span>
          <span>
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
.mb { margin-bottom: 16px; }
.grid-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 8px; }
.channel-row { display: flex; align-items: center; gap: 16px; padding: 8px 0; flex-wrap: wrap; }
.channel-row > div { min-width: 180px; display: flex; gap: 8px; align-items: center; }
.card-header-row { display: flex; justify-content: space-between; align-items: center; }
.tag-row { display: flex; justify-content: space-between; align-items: center; padding: 6px 0; border-bottom: 1px solid #f0f2f5; }
</style>
