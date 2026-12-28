<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api, errorMessage, queryString } from '@/api/http'
import type { NotificationItem, PageResult, ReminderJob } from '@/api/types'
import { useNotificationsStore } from '@/stores/notifications'
import PageHeader from '@/components/PageHeader.vue'
import PageError from '@/components/PageError.vue'
import EmptyState from '@/components/EmptyState.vue'
import ListSkeleton from '@/components/ListSkeleton.vue'
import FilterBar from '@/components/FilterBar.vue'
import StatusPill from '@/components/StatusPill.vue'
import MonogramBadge from '@/components/MonogramBadge.vue'
import {
  CHANNEL_LABELS,
  REMINDER_STATUS_LABELS,
  formatDateTime,
} from '@/utils/format'
import { reminderStatusMeta } from '@/utils/dashboard'

const router = useRouter()
const notificationsStore = useNotificationsStore()
const activeTab = ref('notifications')
const notifications = ref<NotificationItem[]>([])
const nTotal = ref(0)
const nPage = ref(1)
const nUnreadOnly = ref(false)
const nLoading = ref(false)
const nLoaded = ref(false)
const nError = ref('')

const jobs = ref<ReminderJob[]>([])
const jTotal = ref(0)
const jPage = ref(1)
const jLoading = ref(false)
const jLoaded = ref(false)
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
    nLoaded.value = true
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
    jLoaded.value = true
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
  if (n.link) void router.push(n.link)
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
        <FilterBar label="筛站内通知">
          <el-checkbox v-model="nUnreadOnly" @change="nPage = 1; loadNotifications()">仅未读</el-checkbox>
          <el-button @click="readAll">全部标为已读</el-button>
          <el-button @click="loadNotifications">刷新</el-button>
        </FilterBar>
        <PageError class="mt" :message="nError" @retry="loadNotifications" />
        <el-card class="mt">
          <ListSkeleton v-if="nLoading && !nLoaded" :rows="4" />
          <template v-else>
            <EmptyState
              v-if="notifications.length === 0"
              title="暂无通知"
              description="当提醒触发或系统产生通知时，会显示在这里。"
              icon="bell"
            />
            <div
              v-for="n in notifications"
              :key="n.id"
              class="notice-row"
              :class="{ unread: !n.read_at }"
              role="button"
              tabindex="0"
              @click="openNotification(n)"
              @keydown.enter="openNotification(n)"
            >
              <div class="notice-main">
                <div class="notice-title">
                  <StatusPill v-if="!n.read_at" tone="warn" label="未读" />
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
          </template>
        </el-card>
      </el-tab-pane>
      <el-tab-pane label="提醒记录" name="jobs">
        <el-alert
          type="info"
          :closable="false"
          show-icon
          class="mb"
          title="外发提醒为至少一次投递；超时可能重复。仅“失败”状态可手动重试；提醒内容不包含保险库密钥。"
        />
        <FilterBar label="筛选提醒记录">
          <el-select v-model="jQuery.status" placeholder="状态" clearable @change="jPage = 1; loadJobs()">
            <el-option v-for="(label, key) in REMINDER_STATUS_LABELS" :key="key" :label="label" :value="key" />
          </el-select>
          <el-select v-model="jQuery.channel" placeholder="渠道" clearable @change="jPage = 1; loadJobs()">
            <el-option v-for="(label, key) in CHANNEL_LABELS" :key="key" :label="label" :value="key" />
          </el-select>
          <el-button @click="loadJobs">刷新</el-button>
        </FilterBar>
        <PageError class="mt" :message="jError" @retry="loadJobs" />
        <el-card class="mt">
          <ListSkeleton v-if="jLoading && !jLoaded" :rows="4" />
          <template v-else>
            <div class="table-wrap">
              <el-table v-loading="jLoading" :data="jobs" stripe>
                <el-table-column label="标题" min-width="180">
                  <template #default="{ row }">
                    <div class="notice-title">
                      <MonogramBadge :name="row.channel" :channel="row.channel" size="sm" />
                      <span>{{ row.title }}</span>
                    </div>
                  </template>
                </el-table-column>
                <el-table-column label="渠道" width="100">
                  <template #default="{ row }">{{ CHANNEL_LABELS[row.channel] || row.channel }}</template>
                </el-table-column>
                <el-table-column label="来源" width="100">
                  <template #default="{ row }">{{ row.source_type }}</template>
                </el-table-column>
                <el-table-column label="计划时间" width="170">
                  <template #default="{ row }">{{ formatDateTime(row.scheduled_at) }}</template>
                </el-table-column>
                <el-table-column label="状态" width="100">
                  <template #default="{ row }">
                    <StatusPill
                      :tone="reminderStatusMeta(row.status, row.attempts).tone"
                      :label="reminderStatusMeta(row.status, row.attempts).label"
                    />
                  </template>
                </el-table-column>
                <el-table-column label="尝试" width="80">
                  <template #default="{ row }">{{ row.attempts }} / {{ row.max_attempts }}</template>
                </el-table-column>
                <el-table-column label="最后错误" min-width="140">
                  <template #default="{ row }"><span class="danger-text">{{ row.last_error || '' }}</span></template>
                </el-table-column>
                <el-table-column label="操作" width="100">
                  <template #default="{ row }">
                    <el-button v-if="row.status === 'failed'" size="small" @click="retryJob(row)">重试</el-button>
                  </template>
                </el-table-column>
                <template #empty>
                  <EmptyState
                    title="暂无提醒记录"
                    description="在设置中启用提醒渠道后，发送记录会显示在这里。"
                    icon="bell"
                  />
                </template>
              </el-table>
            </div>
            <div class="table-scroll-hint">左右滑动查看全部列</div>
            <div class="pagination-row">
              <el-pagination layout="prev, pager, next" :total="jTotal" :page-size="pageSize" :current-page="jPage" @current-change="(p:number) => { jPage = p; loadJobs() }" />
            </div>
          </template>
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
  border-bottom: 1px solid var(--pms-line);
  cursor: pointer;
  flex-wrap: wrap;
  border-radius: var(--pms-radius-control);
  min-height: 44px;
}

.notice-row:last-of-type {
  border-bottom: 0;
}

.notice-row.unread {
  background: var(--pms-action-soft);
}

.notice-main {
  min-width: 0;
  flex: 1 1 220px;
}

.notice-title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  min-width: 0;
}

.notice-title .hint,
.notice-row .hint {
  overflow-wrap: anywhere;
}
</style>
