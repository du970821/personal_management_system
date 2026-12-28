<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ApiError, api, errorMessage, queryString } from '@/api/http'
import type { PageResult, Subscription, Tag } from '@/api/types'
import { useDashboardStore } from '@/stores/dashboard'
import { useNewQuery } from '@/composables/useNewQuery'
import PageHeader from '@/components/PageHeader.vue'
import PageError from '@/components/PageError.vue'
import EmptyState from '@/components/EmptyState.vue'
import ListSkeleton from '@/components/ListSkeleton.vue'
import FilterBar from '@/components/FilterBar.vue'
import StatusPill from '@/components/StatusPill.vue'
import TagChip from '@/components/TagChip.vue'
import FavoriteButton from '@/components/FavoriteButton.vue'
import TagAssignDialog from '@/components/TagAssignDialog.vue'
import {
  CYCLE_LABELS,
  SUBSCRIPTION_STATUS_LABELS,
  daysLabel,
  formatMoney,
  isHttpUrl,
  parseRemindDays,
} from '@/utils/format'

const dashboard = useDashboardStore()
const items = ref<Subscription[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const loaded = ref(false)
const error = ref('')
const tags = ref<Tag[]>([])
const query = reactive({ q: '', status: '', favorite: false, tag_id: '' })
const dialogVisible = ref(false)
const editingId = ref<string | null>(null)
const saving = ref(false)
const form = reactive({
  service_name: '',
  plan: '',
  amount: '',
  currency: 'CNY',
  billing_cycle: 'monthly',
  cycle_days: 30,
  next_renewal_date: '',
  auto_renew: false,
  cancel_url: '',
  account_label: '',
  status: 'active',
  note: '',
  reminders_enabled: true,
  remind_days: '7,1,0',
})
const detailVisible = ref(false)
const detail = ref<Subscription | null>(null)
const tagDialogVisible = ref(false)
const tagTarget = ref<Subscription | null>(null)

const hasFilters = computed(
  () => !!query.q.trim() || !!query.status || !!query.tag_id || query.favorite,
)

function statusTone(status: string): 'ok' | 'warn' | 'neutral' {
  if (status === 'active') return 'ok'
  if (status === 'paused') return 'warn'
  return 'neutral'
}

function dueTone(days: number): 'danger' | 'warn' | 'ok' {
  if (days < 0) return 'danger'
  if (days <= 7) return 'warn'
  return 'ok'
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await api<PageResult<Subscription>>(
      '/subscriptions' +
        queryString({
          q: query.q,
          status: query.status,
          favorite: query.favorite ? 'true' : '',
          tag_id: query.tag_id,
          page: page.value,
          page_size: pageSize,
        }),
    )
    items.value = data.items
    total.value = data.total
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    loading.value = false
    loaded.value = true
  }
}

async function loadTags() {
  try {
    tags.value = (await api<{ items: Tag[] }>('/tags')).items
  } catch {
    tags.value = []
  }
}

function search() {
  page.value = 1
  void load()
}

function resetFilters() {
  query.q = ''
  query.status = ''
  query.tag_id = ''
  query.favorite = false
  search()
}

function openCreate() {
  editingId.value = null
  Object.assign(form, {
    service_name: '',
    plan: '',
    amount: '',
    currency: 'CNY',
    billing_cycle: 'monthly',
    cycle_days: 30,
    next_renewal_date: new Date(Date.now() + 7 * 86400000).toISOString().slice(0, 10),
    auto_renew: false,
    cancel_url: '',
    account_label: '',
    status: 'active',
    note: '',
    reminders_enabled: true,
    remind_days: '7,1,0',
  })
  dialogVisible.value = true
}

function openEdit(sub: Subscription) {
  editingId.value = sub.id
  Object.assign(form, {
    service_name: sub.service_name,
    plan: sub.plan || '',
    amount: sub.amount,
    currency: sub.currency,
    billing_cycle: sub.billing_cycle,
    cycle_days: sub.cycle_days || 30,
    next_renewal_date: sub.next_renewal_date,
    auto_renew: sub.auto_renew,
    cancel_url: sub.cancel_url || '',
    account_label: sub.account_label || '',
    status: sub.status,
    note: sub.note || '',
    reminders_enabled: sub.reminders_enabled,
    remind_days: (sub.remind_days || []).join(','),
  })
  dialogVisible.value = true
}

async function save() {
  if (!form.service_name.trim() || form.amount === '') {
    ElMessage.warning('请填写服务名和金额')
    return
  }
  let remindDays: number[]
  try {
    remindDays = parseRemindDays(form.remind_days)
  } catch (e) {
    ElMessage.warning((e as Error).message)
    return
  }
  saving.value = true
  try {
    const body: Record<string, unknown> = {
      service_name: form.service_name.trim(),
      plan: form.plan || null,
      amount: form.amount,
      currency: form.currency,
      billing_cycle: form.billing_cycle,
      cycle_days: form.billing_cycle === 'custom' ? Number(form.cycle_days) : null,
      next_renewal_date: form.next_renewal_date,
      auto_renew: form.auto_renew,
      cancel_url: form.cancel_url || null,
      account_label: form.account_label || null,
      status: form.status,
      note: form.note || null,
      reminders_enabled: form.reminders_enabled,
      remind_days: remindDays,
    }
    if (editingId.value) {
      await api(`/subscriptions/${editingId.value}`, { method: 'PATCH', body })
      ElMessage.success('订阅已更新')
    } else {
      await api('/subscriptions', { method: 'POST', body })
      ElMessage.success('订阅已创建')
    }
    dialogVisible.value = false
    await load()
    void dashboard.refresh(true)
    if (detail.value && detail.value.id === editingId.value) await openDetail(detail.value)
  } catch (err) {
    ElMessage.error(errorMessage(err))
  } finally {
    saving.value = false
  }
}

async function remove(sub: Subscription) {
  try {
    await ElMessageBox.confirm(
      `确认删除订阅“${sub.service_name}”？续费历史将级联删除，不会自动取消外部服务。`,
      '删除确认',
      { type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await api(`/subscriptions/${sub.id}`, { method: 'DELETE' })
    ElMessage.success('已删除')
    detailVisible.value = false
    await load()
    void dashboard.refresh(true)
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

async function renew(sub: Subscription) {
  try {
    await ElMessageBox.confirm(
      `确认标记“${sub.service_name}”已续费？当前下次续费日：${sub.next_renewal_date}`,
      '标记已续费',
      { type: 'info' },
    )
  } catch {
    return
  }
  try {
    await api(`/subscriptions/${sub.id}/renew`, {
      method: 'POST',
      body: { expected_next_renewal_date: sub.next_renewal_date },
    })
    ElMessage.success('已记录续费并推进下次续费日')
    await load()
    void dashboard.refresh(true)
    if (detail.value?.id === sub.id) await openDetail(sub)
  } catch (err) {
    if (err instanceof ApiError && err.status === 409) {
      ElMessage.error('续费日已被更新，已为你刷新，请确认后重试')
      await load()
      if (detail.value?.id === sub.id) await openDetail(sub)
    } else {
      ElMessage.error(errorMessage(err))
    }
  }
}

async function openDetail(sub: Subscription) {
  try {
    detail.value = await api<Subscription>(`/subscriptions/${sub.id}`)
    detailVisible.value = true
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

function openTag(sub: Subscription) {
  tagTarget.value = sub
  tagDialogVisible.value = true
}

useNewQuery(openCreate)

onMounted(async () => {
  await Promise.all([load(), loadTags()])
})
</script>

<template>
  <div class="page">
    <PageHeader title="订阅与续费" description="管理订阅、续费日期与提醒">
      <el-button class="btn--tonal" @click="openCreate">新增订阅</el-button>
    </PageHeader>
    <p class="hint">自动续费仅作记录，系统不会自动扣费或自动取消外部服务。</p>
    <FilterBar label="筛选订阅">
      <el-input
        v-model="query.q"
        placeholder="搜索服务名/套餐/备注"
        clearable
        aria-label="搜索订阅"
        @keyup.enter="search"
      />
      <el-select v-model="query.status" placeholder="状态" clearable aria-label="状态筛选">
        <el-option v-for="(label, key) in SUBSCRIPTION_STATUS_LABELS" :key="key" :label="label" :value="key" />
      </el-select>
      <el-select v-model="query.tag_id" placeholder="标签" clearable aria-label="标签筛选">
        <el-option v-for="tag in tags" :key="tag.id" :label="tag.name" :value="tag.id" />
      </el-select>
      <el-checkbox v-model="query.favorite">仅收藏</el-checkbox>
      <el-button @click="search">查询</el-button>
      <el-button @click="resetFilters">重置</el-button>
    </FilterBar>
    <PageError :message="error" @retry="load" />
    <el-card>
      <ListSkeleton v-if="loading && !loaded" :rows="4" />
      <template v-else>
        <div class="table-wrap">
          <el-table v-loading="loading" :data="items" stripe>
            <el-table-column label="服务" min-width="150">
              <template #default="{ row }">
                <strong>{{ row.service_name }}</strong>
                <div class="hint">{{ row.plan }} {{ row.account_label }}</div>
              </template>
            </el-table-column>
            <el-table-column label="金额/周期" class-name="numeric-cell" width="150">
              <template #default="{ row }">
                {{ formatMoney(row.amount, row.currency) }} / {{ CYCLE_LABELS[row.billing_cycle] || row.billing_cycle }}
                <span v-if="row.billing_cycle === 'custom'">({{ row.cycle_days }}天)</span>
              </template>
            </el-table-column>
            <el-table-column label="下次续费" width="170">
              <template #default="{ row }">
                {{ row.next_renewal_date }}
                <div>
                  <StatusPill :tone="dueTone(row.days_until_renewal)" :label="daysLabel(row.days_until_renewal)" />
                </div>
              </template>
            </el-table-column>
            <el-table-column label="自动续费" width="110">
              <template #default="{ row }">{{ row.auto_renew ? '自动（仅标记）' : '手动' }}</template>
            </el-table-column>
            <el-table-column label="状态" width="100">
              <template #default="{ row }">
                <StatusPill :tone="statusTone(row.status)" :label="SUBSCRIPTION_STATUS_LABELS[row.status] || row.status" />
              </template>
            </el-table-column>
            <el-table-column label="取消入口" width="90">
              <template #default="{ row }">
                <a v-if="isHttpUrl(row.cancel_url)" :href="row.cancel_url" target="_blank" rel="noopener noreferrer">打开</a>
                <span v-else>-</span>
              </template>
            </el-table-column>
            <el-table-column label="标签" min-width="110">
              <template #default="{ row }">
                <TagChip v-for="tag in row.tags" :key="tag.id" :name="tag.name" :color="tag.color" />
              </template>
            </el-table-column>
            <el-table-column label="操作" width="320">
              <template #default="{ row }">
                <div class="row-actions">
                  <FavoriteButton
                    entity-type="subscription"
                    :entity-id="row.id"
                    :favorite="row.is_favorite"
                    @changed="(v) => (row.is_favorite = v)"
                  />
                  <el-button size="small" @click="openDetail(row)">详情</el-button>
                  <el-button size="small" @click="renew(row)">续费</el-button>
                  <el-button size="small" @click="openEdit(row)">编辑</el-button>
                  <el-button size="small" @click="openTag(row)">标签</el-button>
                  <el-button size="small" type="danger" @click="remove(row)">删除</el-button>
                </div>
              </template>
            </el-table-column>
            <template #empty>
              <EmptyState
                :title="hasFilters ? '没有符合条件的记录' : '还没有订阅'"
                :description="hasFilters ? '试试调整筛选条件或清空筛选。' : '记录订阅服务、续费日期和提醒，避免错过续费。'"
                icon="calendar"
              >
                <el-button v-if="hasFilters" @click="resetFilters">清空筛选</el-button>
                <el-button v-else class="btn--tonal" @click="openCreate">添加第一个订阅</el-button>
              </EmptyState>
            </template>
          </el-table>
        </div>
        <div class="table-scroll-hint">左右滑动查看全部列</div>
        <div class="pagination-row">
          <el-pagination
            layout="prev, pager, next"
            :total="total"
            :page-size="pageSize"
            :current-page="page"
            @current-change="(p:number) => { page = p; load() }"
          />
        </div>
      </template>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑订阅' : '新增订阅'" width="580px">
      <el-form label-position="top">
        <section class="form-section">
          <h4 class="form-section-title">基本信息</h4>
          <div class="form-grid">
            <el-form-item label="服务名"><el-input v-model="form.service_name" maxlength="120" /></el-form-item>
            <el-form-item label="套餐"><el-input v-model="form.plan" maxlength="120" /></el-form-item>
            <el-form-item label="账号标签"><el-input v-model="form.account_label" maxlength="200" /></el-form-item>
          </div>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">计费与续费</h4>
          <div class="form-grid">
            <el-form-item label="金额"><el-input v-model="form.amount" placeholder="0.00" /></el-form-item>
            <el-form-item label="币种"><el-input v-model="form.currency" maxlength="3" /></el-form-item>
            <el-form-item label="周期">
              <el-select v-model="form.billing_cycle" style="width: 100%">
                <el-option v-for="(label, key) in CYCLE_LABELS" :key="key" :label="label" :value="key" />
              </el-select>
            </el-form-item>
            <el-form-item v-if="form.billing_cycle === 'custom'" label="自定义天数（1-3650）">
              <el-input-number v-model="form.cycle_days" :min="1" :max="3650" />
            </el-form-item>
          </div>
          <div class="form-grid">
            <el-form-item label="下次续费日">
              <el-date-picker v-model="form.next_renewal_date" type="date" value-format="YYYY-MM-DD" style="width: 100%" />
            </el-form-item>
            <el-form-item label="状态">
              <el-select v-model="form.status" style="width: 100%">
                <el-option v-for="(label, key) in SUBSCRIPTION_STATUS_LABELS" :key="key" :label="label" :value="key" />
              </el-select>
            </el-form-item>
            <el-form-item label="自动续费（仅记录）"><el-switch v-model="form.auto_renew" /></el-form-item>
          </div>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">提醒</h4>
          <p class="form-section-help">启用后会在到期前按提前天数生成提醒；提前天数最多 5 个，取值 0-365。</p>
          <div class="form-grid">
            <el-form-item label="启用提醒"><el-switch v-model="form.reminders_enabled" /></el-form-item>
            <el-form-item label="提前天数（逗号分隔，最多5个，0-365）">
              <el-input v-model="form.remind_days" placeholder="7,1,0" />
            </el-form-item>
          </div>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">其他</h4>
          <el-form-item label="取消入口链接"><el-input v-model="form.cancel_url" placeholder="https://..." /></el-form-item>
          <el-form-item label="备注"><el-input v-model="form.note" type="textarea" maxlength="5000" /></el-form-item>
        </section>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="detailVisible" :title="detail ? `订阅详情：${detail.service_name}` : '订阅详情'" size="520px">
      <template v-if="detail">
        <p><strong>下次续费日：</strong>{{ detail.next_renewal_date }}（{{ daysLabel(detail.days_until_renewal) }}）</p>
        <p><strong>金额：</strong>{{ formatMoney(detail.amount, detail.currency) }} / {{ CYCLE_LABELS[detail.billing_cycle] }}</p>
        <p v-if="isHttpUrl(detail.cancel_url)">
          <strong>取消入口：</strong>
          <a :href="detail.cancel_url || undefined" target="_blank" rel="noopener noreferrer">{{ detail.cancel_url }}</a>
        </p>
        <el-button type="primary" @click="renew(detail)">标记已续费</el-button>
        <h4 class="form-section-title" style="margin-top: 20px">最近续费记录</h4>
        <EmptyState v-if="!detail.renewals?.length" title="暂无续费记录" description="标记已续费后会在这里留下记录。" icon="calendar" />
        <div v-else class="table-wrap">
          <el-table :data="detail.renewals" size="small">
            <el-table-column prop="previous_renewal_date" label="原续费日" width="110" />
            <el-table-column prop="next_renewal_date" label="新续费日" width="110" />
            <el-table-column prop="amount" label="金额" width="90" />
            <el-table-column prop="note" label="备注" />
          </el-table>
        </div>
        <div class="table-scroll-hint">左右滑动查看全部列</div>
      </template>
    </el-drawer>

    <TagAssignDialog
      v-model="tagDialogVisible"
      entity-type="subscription"
      :entity-id="tagTarget?.id || ''"
      :current="tagTarget?.tags || []"
      @saved="load"
    />
  </div>
</template>
