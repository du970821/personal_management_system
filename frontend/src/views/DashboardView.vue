<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { downloadFile, errorMessage, api, queryString } from '@/api/http'
import type { PageResult, ReminderJob, Subscription } from '@/api/types'
import { useAuthStore } from '@/stores/auth'
import { useDashboardStore } from '@/stores/dashboard'
import {
  buildMonthlyTrend,
  buildReminderRows,
  buildSummaryText,
  buildTodayTodos,
  buildUpcomingRows,
  formatDateSummary,
  greetingFor,
  nearestInsuranceLabel,
  summarizeSubscriptions,
} from '@/utils/dashboard'
import PageError from '@/components/PageError.vue'
import SectionError from '@/components/SectionError.vue'
import ListSkeleton from '@/components/ListSkeleton.vue'
import HeroSpendCard from '@/components/dashboard/HeroSpendCard.vue'
import MiniStatCard from '@/components/dashboard/MiniStatCard.vue'
import UpcomingCard from '@/components/dashboard/UpcomingCard.vue'
import TodayTodosCard from '@/components/dashboard/TodayTodosCard.vue'
import SpendTrendCard from '@/components/dashboard/SpendTrendCard.vue'
import RecentRemindersCard from '@/components/dashboard/RecentRemindersCard.vue'
import UpcomingDrawer from '@/components/dashboard/UpcomingDrawer.vue'

const auth = useAuthStore()
const dashboard = useDashboardStore()

const now = ref(new Date())
const ready = ref(false)
const exporting = ref(false)

const subs = ref<Subscription[]>([])
const subsLoading = ref(false)
const subsError = ref('')
const subsLoaded = ref(false)
const truncated = ref(false)
let subsSeq = 0

const reminders = ref<ReminderJob[]>([])
const remindersLoading = ref(false)
const remindersError = ref('')
const remindersLoaded = ref(false)
let reminderSeq = 0

const pendingTodoIds = ref<string[]>([])
const drawerVisible = ref(false)
let unmounted = false

const summary = computed(() => summarizeSubscriptions(subs.value))
const trend = computed(() => buildMonthlyTrend(subs.value, now.value))
const hasTrendData = computed(() => trend.value.some((point) => point.value > 0))
const allUpcoming = computed(() => buildUpcomingRows(dashboard.data?.upcoming || [], summary.value.byId))
const upcomingRows = computed(() => allUpcoming.value.slice(0, 5))
const todayTodos = computed(() => buildTodayTodos(dashboard.data?.upcoming || []))
const reminderRows = computed(() => buildReminderRows(reminders.value, now.value))
const greeting = computed(() => greetingFor(now.value.getHours(), auth.user?.email))
const dateSummary = computed(() => formatDateSummary(now.value))
const summaryText = computed(() => {
  if (subsError.value) return `订阅数据暂不可用，${todayTodos.value.todayCount} 个待办今天截止`
  return buildSummaryText(summary.value.due7, todayTodos.value.todayCount)
})
const policyHint = computed(() => nearestInsuranceLabel(dashboard.data?.upcoming || []))
const vaultCount = computed(() => dashboard.data?.counts?.vault_items ?? 0)
const policyCount = computed(() => dashboard.data?.counts?.insurance_policies ?? 0)
const dueHint = computed(() => {
  const nearest = summary.value.nearest
  if (!nearest) return '暂无 7 天内到期'
  const match = /^\d{4}-(\d{2})-(\d{2})/.exec(nearest.next_renewal_date)
  return `最近：${nearest.service_name} ${match ? `${match[1]}-${match[2]}` : nearest.next_renewal_date}`
})
const showSkeleton = computed(
  () => !dashboard.data && !dashboard.error && (dashboard.loading || !ready.value),
)

async function loadSubscriptions() {
  const seq = ++subsSeq
  subsLoading.value = true
  subsError.value = ''
  try {
    const collected: Subscription[] = []
    let pageNo = 1
    let totalPages = 1
    let wasTruncated = false
    for (;;) {
      const data = await api<PageResult<Subscription>>(
        '/subscriptions' +
          queryString({
            status: 'active',
            sort: 'next_renewal_date',
            page: pageNo,
            page_size: 100,
          }),
      )
      if (seq !== subsSeq || unmounted) return
      collected.push(...(data.items || []))
      totalPages = data.total_pages || 1
      if (collected.length >= 10000) {
        wasTruncated = totalPages > pageNo
        collected.splice(10000)
        break
      }
      if (pageNo >= totalPages) break
      if (pageNo >= 100) {
        wasTruncated = true
        break
      }
      pageNo += 1
    }
    if (seq !== subsSeq || unmounted) return
    subs.value = collected
    truncated.value = wasTruncated
    subsLoaded.value = true
  } catch (err) {
    if (seq !== subsSeq || unmounted) return
    subsError.value = errorMessage(err)
    subsLoaded.value = false
  } finally {
    if (seq === subsSeq) subsLoading.value = false
  }
}

async function loadReminders() {
  const seq = ++reminderSeq
  remindersLoading.value = true
  remindersError.value = ''
  try {
    const data = await api<PageResult<ReminderJob>>('/reminders' + queryString({ page_size: 5 }))
    if (seq !== reminderSeq || unmounted) return
    reminders.value = data.items || []
    remindersLoaded.value = true
  } catch (err) {
    if (seq !== reminderSeq || unmounted) return
    remindersError.value = errorMessage(err)
    remindersLoaded.value = false
  } finally {
    if (seq === reminderSeq) remindersLoading.value = false
  }
}

async function loadAll() {
  ready.value = false
  now.value = new Date()
  await Promise.allSettled([dashboard.ensureFresh(0), loadSubscriptions(), loadReminders()])
  if (!unmounted) ready.value = true
}

async function retryDashboard() {
  await dashboard.refresh(true)
}

async function completeTodo(item: { id: string; title: string }) {
  if (pendingTodoIds.value.includes(item.id)) return
  pendingTodoIds.value = [...pendingTodoIds.value, item.id]
  try {
    await api(`/todos/${item.id}`, { method: 'PATCH', body: { status: 'done' } })
    dashboard.removeUpcoming('todo', item.id)
    dashboard.decrementOpenTodos()
    ElMessage.success('待办已完成')
  } catch (err) {
    ElMessage.error(errorMessage(err))
  } finally {
    pendingTodoIds.value = pendingTodoIds.value.filter((id) => id !== item.id)
  }
}

async function exportData() {
  if (exporting.value) return
  exporting.value = true
  try {
    const filename = await downloadFile('/export', { include_vault_metadata: false })
    ElMessage.success(`导出已下载：${filename}（请自行妥善保管）`)
  } catch (err) {
    ElMessage.error(errorMessage(err))
  } finally {
    exporting.value = false
  }
}

onMounted(() => {
  void loadAll()
})
</script>

<template>
  <div class="page">
    <div class="dash-greeting">
      <div>
        <h2>{{ greeting }}</h2>
        <p class="dash-greeting__meta">{{ dateSummary }} · {{ summaryText }}</p>
      </div>
      <div class="page-actions">
        <el-button :loading="exporting" @click="exportData">导出数据</el-button>
      </div>
    </div>

    <ListSkeleton v-if="showSkeleton" variant="dashboard" aria-busy="true" />

    <template v-else>
      <PageError v-if="dashboard.error && !dashboard.data" :message="dashboard.error" @retry="retryDashboard" />
      <SectionError
        v-else-if="dashboard.error && dashboard.data"
        :message="dashboard.error"
        @retry="retryDashboard"
      />

      <template v-if="dashboard.data">
        <div class="dash-hero-row">
          <section v-if="subsError" class="card-shell" aria-label="本月订阅支出">
            <div class="card-shell__head">
              <h3 class="card-shell__title">本月订阅支出</h3>
            </div>
            <SectionError :message="subsError" @retry="loadSubscriptions" />
          </section>
          <HeroSpendCard
            v-else
            :monthly-total="summary.monthlyTotal"
            :included-count="summary.includedCount"
            :non-cny-count="summary.nonCnyCount"
            :due7="summary.due7"
            :nearest="summary.nearest"
            :trend="trend"
            :truncated="truncated"
          />

          <div class="dash-mini-grid">
            <section v-if="subsError" class="mini-card" aria-label="7 天内到期">
              <div class="mini-card__label">7 天内到期</div>
              <SectionError :message="subsError" @retry="loadSubscriptions" />
            </section>
            <MiniStatCard
              v-else
              icon="calendar"
              tone="warn"
              label="7 天内到期"
              :value="summary.due7"
              unit="项"
              :hint="dueHint"
            />
            <MiniStatCard
              icon="checklist"
              label="今日待办"
              :value="todayTodos.todayCount"
              unit="项"
              :hint="todayTodos.overdueCount > 0 ? `另有 ${todayTodos.overdueCount} 项逾期` : '今日截止'"
            />
            <MiniStatCard
              icon="lock"
              tone="info"
              label="保险库条目"
              :value="vaultCount"
              unit="条"
              hint="AES-256-GCM 加密"
            />
            <MiniStatCard
              icon="shield"
              label="保险保单"
              :value="policyCount"
              unit="份"
              :hint="policyHint"
            />
          </div>
        </div>

        <div class="dash-two-col">
          <UpcomingCard
            :rows="upcomingRows"
            :error="subsError"
            @retry="loadSubscriptions"
            @open-all="drawerVisible = true"
          />
          <TodayTodosCard :items="todayTodos.items" :pending-ids="pendingTodoIds" @complete="completeTodo" />
        </div>

        <div class="dash-two-col">
          <SpendTrendCard v-if="!subsLoading || subsLoaded" :points="trend" :has-data="hasTrendData" />
          <section v-else class="card-shell" aria-label="每月支出趋势">
            <div class="card-shell__head"><h3 class="card-shell__title">每月支出趋势</h3></div>
            <ListSkeleton :rows="3" />
          </section>
          <RecentRemindersCard
            v-if="!remindersLoading || remindersLoaded || remindersError"
            :rows="reminderRows"
            :error="remindersError"
            @retry="loadReminders"
          />
          <section v-else class="card-shell" aria-label="最近提醒">
            <div class="card-shell__head"><h3 class="card-shell__title">最近提醒</h3></div>
            <ListSkeleton :rows="3" />
          </section>
        </div>
      </template>
    </template>

    <UpcomingDrawer v-model="drawerVisible" :rows="allUpcoming" />
  </div>
</template>
