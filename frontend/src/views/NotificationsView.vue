<script setup lang="ts">
import PageHeader from '@/components/PageHeader.vue'
import PageError from '@/components/PageError.vue'
import { useIsMobile } from '@/composables/useIsMobile'
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api, errorMessage, queryString } from '@/api/http'
import type { NotificationItem, PageResult, ReminderJob } from '@/api/types'
import { useNotificationsStore } from '@/stores/notifications'
import {
  CHANNEL_LABELS,
  REMINDER_STATUS_LABELS,
  formatDateTime,
} from '@/utils/format'

const { isMobile } = useIsMobile()

const router = useRouter()
const notificationsStore = useNotificationsStore()
const activeTab = ref('notifications')
const notifications = ref<NotificationItem[]>([])
const nTotal = ref(0)
const nPage = ref(1)
const nUnreadOnly = ref(false)
const nLoading = ref(false)
const nError = ref('')

const jobs = ref<ReminderJob[]>([])
const jTotal = ref(0)
const jPage = ref(1)
const jLoading = ref(false)
const jError = ref('')
const jQuery = reactive({ status: '', channel: '' })
const pageSize = 20

async function loadNotifications() {
  nLoading.value = true
  nError.value = ''
  try {
    const data = await api<PageResult<NotificationItem>>(
      '/notifications' +
        queryString({ unread: nUnreadOnly.value ? 'true' : '', page: nPage.value, page_size: pageSize }),
    )
    notifications.value = data.items
    nTotal.value = data.total
  } catch (err) {
    nError.value = errorMessage(err)
  } finally {
    nLoading.value = false
  }
}

async function loadJobs() {
  jLoading.value = true
  jError.value = ''
  try {
    const data = await api<PageResult<ReminderJob>>(
      '/reminders' +
        queryString({ status: jQuery.status, channel: jQuery.channel, page: jPage.value, page_size: pageSize }),
    )
    jobs.value = data.items
    jTotal.value = data.total
  } catch (err) {
    jError.value = errorMessage(err)
  } finally {
    jLoading.value = false
  }
}

async function markRead(n: NotificationItem) {
  if (n.read_at) return
  try {
    await api(`/notifications/${n.id}/read`, { method: 'POST' })
    n.read_at = new Date().toISOString()
    await notificationsStore.refreshUnread()
    await loadNotifications()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

async function readAll() {
  try {
    await api('/notifications/read-all', { method: 'POST' })
    ElMessage.success('已全部标为已读')
    await notificationsStore.refreshUnread()
    await loadNotifications()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

async function openNotification(n: NotificationItem) {
  await markRead(n)
  if (n.link) router.push(n.link)
}

async function retryJob(job: ReminderJob) {
  try {
    await api(`/reminders/${job.id}/retry`, { method: 'POST' })
    ElMessage.success('已重新加入发送队列')
    await loadJobs()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

onMounted(async () => {
  await Promise.all([loadNotifications(), loadJobs()])
})
</script>

<template>
  <div class="page">
    <PageHeader title="通知与提醒" description="查看站内通知与提醒发送记录" />
    <el-tabs v-model="activeTab">
      <el-tab-pane label="站内通知" name="notifications">
        <div class="toolbar">
          <el-checkbox v-model="nUnreadOnly" @change="nPage = 1; loadNotifications()">仅未读</el-checkbox>
          <el-button @click="readAll">全部标为已读</el-button>
          <el-button @click="loadNotifications">刷新</el-button>
        </div>
        <PageError :message="nError" @retry="loadNotifications" />
        <el-card v-loading="nLoading">
          <el-empty v-if="!nLoading && notifications.length === 0" description="暂无通知" />
          <div
            v-for="n in notifications"
            :key="n.id"
            class="notice-row"
            :class="{ unread: !n.read_at }"
            @click="openNotification(n)"
          >
            <div>
              <div class="notice-title">
                <el-tag v-if="!n.read_at" type="warning" size="small">未读</el-tag>
                <strong>{{ n.title }}</strong>
              </div>
              <div class="hint">{{ n.body }}</div>
              <div class="hint">{{ formatDateTime(n.created_at) }}</div>
            </div>
            <el-button v-if="!n.read_at" size="small" @click.stop="markRead(n)">标为已读</el-button>
          </div>
          <div class="pagination-row">
            <el-pagination layout="prev, pager, next" :total="nTotal" :page-size="pageSize" :current-page="nPage" @current-change="(p:number) => { nPage = p; loadNotifications() }" />
          </div>
        </el-card>
      </el-tab-pane>
      <el-tab-pane label="提醒记录" name="jobs">
        <el-alert type="info" :closable="false" show-icon class="mb"
          title="外发提醒为至少一次投递；超时可能重复。仅“失败”状态可手动重试；提醒内容不包含保险库密钥。" />
        <div class="toolbar">
          <el-select v-model="jQuery.status" placeholder="状态" clearable @change="jPage = 1; loadJobs()">
            <el-option v-for="(label, key) in REMINDER_STATUS_LABELS" :key="key" :label="label" :value="key" />
          </el-select>
          <el-select v-model="jQuery.channel" placeholder="渠道" clearable @change="jPage = 1; loadJobs()">
            <el-option v-for="(label, key) in CHANNEL_LABELS" :key="key" :label="label" :value="key" />
          </el-select>
          <el-button @click="loadJobs">刷新</el-button>
        </div>
        <PageError :message="jError" @retry="loadJobs" />
        <el-card>
          <div class="table-wrap">
            <el-table v-loading="jLoading" :data="jobs" stripe>
              <el-table-column prop="title" label="标题" min-width="170" />
              <el-table-column label="渠道" width="90"><template #default="{ row }">{{ CHANNEL_LABELS[row.channel] || row.channel }}</template></el-table-column>
              <el-table-column label="来源" width="100"><template #default="{ row }">{{ row.source_type }}</template></el-table-column>
              <el-table-column label="计划时间" width="160"><template #default="{ row }">{{ formatDateTime(row.scheduled_at) }}</template></el-table-column>
              <el-table-column label="状态" width="90"><template #default="{ row }">{{ REMINDER_STATUS_LABELS[row.status] || row.status }}</template></el-table-column>
              <el-table-column label="尝试" width="80"><template #default="{ row }">{{ row.attempts }} / {{ row.max_attempts }}</template></el-table-column>
              <el-table-column label="最后错误" min-width="150"><template #default="{ row }"><span class="danger-text">{{ row.last_error || '' }}</span></template></el-table-column>
              <el-table-column label="操作" width="100" :fixed="isMobile ? false : 'right'">
                <template #default="{ row }">
                  <el-button v-if="row.status === 'failed'" size="small" type="primary" @click="retryJob(row)">重试</el-button>
                </template>
              </el-table-column>
                      <template #empty><el-empty description="暂无提醒记录" :image-size="72" /></template>
        </el-table>
          </div>
          <div class="table-scroll-hint">左右滑动查看全部列</div>
          <div class="pagination-row">
            <el-pagination layout="prev, pager, next" :total="jTotal" :page-size="pageSize" :current-page="jPage" @current-change="(p:number) => { jPage = p; loadJobs() }" />
          </div>
        </el-card>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<style scoped>
.notice-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 12px;
  border-bottom: 1px solid var(--pms-border);
  cursor: pointer;
  flex-wrap: wrap;
  border-radius: var(--pms-radius-control);
}

.notice-row:last-of-type {
  border-bottom: 0;
}

.notice-row.unread {
  background: var(--pms-primary-soft);
}

.notice-title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
</style>