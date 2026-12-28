<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorMessage, queryString } from '@/api/http'
import type { Asset, PageResult, Tag } from '@/api/types'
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
import { ASSET_STATUS_LABELS, daysUntilDate, dueText, dueTone, parseRemindDays } from '@/utils/format'

const dashboard = useDashboardStore()
const items = ref<Asset[]>([])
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
  name: '',
  category: '',
  manufacturer: '',
  model: '',
  purchase_date: '',
  purchase_price: '',
  currency: 'CNY',
  warranty_expires_on: '',
  warranty_provider: '',
  location: '',
  status: 'in_use',
  note: '',
  reminders_enabled: true,
  remind_days: '7,1,0',
})
const tagDialogVisible = ref(false)
const tagTarget = ref<Asset | null>(null)

const hasFilters = computed(
  () => !!query.q.trim() || !!query.status || !!query.tag_id || query.favorite,
)

function statusTone(status: string): 'ok' | 'info' | 'neutral' | 'warn' {
  if (status === 'in_use') return 'ok'
  if (status === 'stored') return 'info'
  if (status === 'sold') return 'warn'
  return 'neutral'
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await api<PageResult<Asset>>(
      '/assets' +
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
    name: '',
    category: '',
    manufacturer: '',
    model: '',
    purchase_date: '',
    purchase_price: '',
    currency: 'CNY',
    warranty_expires_on: '',
    warranty_provider: '',
    location: '',
    status: 'in_use',
    note: '',
    reminders_enabled: true,
    remind_days: '7,1,0',
  })
  dialogVisible.value = true
}

function openEdit(a: Asset) {
  editingId.value = a.id
  Object.assign(form, {
    name: a.name,
    category: a.category || '',
    manufacturer: a.manufacturer || '',
    model: a.model || '',
    purchase_date: a.purchase_date || '',
    purchase_price: a.purchase_price || '',
    currency: a.currency,
    warranty_expires_on: a.warranty_expires_on || '',
    warranty_provider: a.warranty_provider || '',
    location: a.location || '',
    status: a.status,
    note: a.note || '',
    reminders_enabled: a.reminders_enabled,
    remind_days: (a.remind_days || []).join(','),
  })
  dialogVisible.value = true
}

async function save() {
  if (!form.name.trim()) {
    ElMessage.warning('请输入物品资产名称')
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
    const body = {
      name: form.name.trim(),
      category: form.category || null,
      manufacturer: form.manufacturer || null,
      model: form.model || null,
      purchase_date: form.purchase_date || null,
      purchase_price: form.purchase_price === '' ? null : form.purchase_price,
      currency: form.currency,
      warranty_expires_on: form.warranty_expires_on || null,
      warranty_provider: form.warranty_provider || null,
      location: form.location || null,
      status: form.status,
      note: form.note || null,
      reminders_enabled: form.reminders_enabled,
      remind_days: remindDays,
    }
    if (editingId.value) {
      await api(`/assets/${editingId.value}`, { method: 'PATCH', body })
      ElMessage.success('资产已更新')
    } else {
      await api('/assets', { method: 'POST', body })
      ElMessage.success('资产已创建')
    }
    dialogVisible.value = false
    await load()
    void dashboard.refresh(true)
  } catch (err) {
    ElMessage.error(errorMessage(err))
  } finally {
    saving.value = false
  }
}

async function remove(a: Asset) {
  try {
    await ElMessageBox.confirm(`确认删除物品资产“${a.name}”？`, '删除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    await api(`/assets/${a.id}`, { method: 'DELETE' })
    ElMessage.success('已删除')
    await load()
    void dashboard.refresh(true)
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

function openTag(a: Asset) {
  tagTarget.value = a
  tagDialogVisible.value = true
}

useNewQuery(openCreate)

onMounted(async () => {
  await Promise.all([load(), loadTags()])
})
</script>

<template>
  <div class="page">
    <PageHeader title="物品资产" description="记录物品、购买与保修信息">
      <el-button class="btn--tonal" @click="openCreate">新增资产</el-button>
    </PageHeader>
    <p class="hint">不保存序列号和附件；敏感标识（如序列号）请存入密钥保险库。到期日为空时不生成到期提醒。</p>
    <FilterBar label="筛选物品资产">
      <el-input v-model="query.q" placeholder="搜索名称/厂商/型号/位置" clearable aria-label="搜索资产" @keyup.enter="search" />
      <el-select v-model="query.status" placeholder="状态" clearable aria-label="状态筛选">
        <el-option v-for="(label, key) in ASSET_STATUS_LABELS" :key="key" :label="label" :value="key" />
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
            <el-table-column label="资产" min-width="170">
              <template #default="{ row }">
                <strong>{{ row.name }}</strong>
                <div class="hint">{{ row.manufacturer }} {{ row.model }}</div>
              </template>
            </el-table-column>
            <el-table-column label="购买日期" width="110">
              <template #default="{ row }">{{ row.purchase_date || '-' }}</template>
            </el-table-column>
            <el-table-column label="购买价格" class-name="numeric-cell" width="120">
              <template #default="{ row }">{{ row.purchase_price ? `${row.currency} ${row.purchase_price}` : '-' }}</template>
            </el-table-column>
            <el-table-column label="保修到期" width="160">
              <template #default="{ row }">
                <template v-if="row.warranty_expires_on">
                  <div>{{ row.warranty_expires_on }}</div>
                  <StatusPill
                    :tone="dueTone(daysUntilDate(row.warranty_expires_on))"
                    :label="dueText(daysUntilDate(row.warranty_expires_on))"
                  />
                </template>
                <span v-else class="hint">无</span>
              </template>
            </el-table-column>
            <el-table-column label="存放位置" width="110">
              <template #default="{ row }">{{ row.location || '-' }}</template>
            </el-table-column>
            <el-table-column label="状态" width="100">
              <template #default="{ row }">
                <StatusPill :tone="statusTone(row.status)" :label="ASSET_STATUS_LABELS[row.status] || row.status" />
              </template>
            </el-table-column>
            <el-table-column label="标签" min-width="110">
              <template #default="{ row }">
                <TagChip v-for="tag in row.tags" :key="tag.id" :name="tag.name" :color="tag.color" />
              </template>
            </el-table-column>
            <el-table-column label="提醒" width="80">
              <template #default="{ row }">{{ row.reminders_enabled ? '开启' : '关闭' }}</template>
            </el-table-column>
            <el-table-column label="操作" width="240">
              <template #default="{ row }">
                <div class="row-actions">
                  <FavoriteButton entity-type="asset" :entity-id="row.id" :favorite="row.is_favorite" @changed="(v) => (row.is_favorite = v)" />
                  <el-button size="small" @click="openEdit(row)">编辑</el-button>
                  <el-button size="small" @click="openTag(row)">标签</el-button>
                  <el-button size="small" type="danger" @click="remove(row)">删除</el-button>
                </div>
              </template>
            </el-table-column>
            <template #empty>
              <EmptyState
                :title="hasFilters ? '没有符合条件的记录' : '还没有物品资产'"
                :description="hasFilters ? '试试调整筛选条件或清空筛选。' : '记录物品、购买信息与保修到期日。'"
                icon="box"
              >
                <el-button v-if="hasFilters" @click="resetFilters">清空筛选</el-button>
                <el-button v-else class="btn--tonal" @click="openCreate">添加第一个资产</el-button>
              </EmptyState>
            </template>
          </el-table>
        </div>
        <div class="table-scroll-hint">左右滑动查看全部列</div>
        <div class="pagination-row">
          <el-pagination layout="prev, pager, next" :total="total" :page-size="pageSize" :current-page="page" @current-change="(p:number) => { page = p; load() }" />
        </div>
      </template>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑资产' : '新增资产'" width="580px">
      <el-form label-position="top">
        <section class="form-section">
          <h4 class="form-section-title">基本信息</h4>
          <div class="form-grid">
            <el-form-item label="名称"><el-input v-model="form.name" maxlength="120" /></el-form-item>
            <el-form-item label="品类"><el-input v-model="form.category" maxlength="80" /></el-form-item>
            <el-form-item label="厂商"><el-input v-model="form.manufacturer" maxlength="120" /></el-form-item>
            <el-form-item label="型号"><el-input v-model="form.model" maxlength="120" /></el-form-item>
          </div>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">购买与保修</h4>
          <div class="form-grid">
            <el-form-item label="购买日期"><el-date-picker v-model="form.purchase_date" type="date" value-format="YYYY-MM-DD" style="width: 100%" /></el-form-item>
            <el-form-item label="购买价格"><el-input v-model="form.purchase_price" /></el-form-item>
            <el-form-item label="币种"><el-input v-model="form.currency" maxlength="3" /></el-form-item>
            <el-form-item label="保修到期日"><el-date-picker v-model="form.warranty_expires_on" type="date" value-format="YYYY-MM-DD" style="width: 100%" /></el-form-item>
            <el-form-item label="保修服务方"><el-input v-model="form.warranty_provider" maxlength="200" /></el-form-item>
            <el-form-item label="状态">
              <el-select v-model="form.status" style="width: 100%">
                <el-option v-for="(label, key) in ASSET_STATUS_LABELS" :key="key" :label="label" :value="key" />
              </el-select>
            </el-form-item>
          </div>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">位置与备注</h4>
          <el-form-item label="存放位置"><el-input v-model="form.location" maxlength="200" /></el-form-item>
          <el-form-item label="备注"><el-input v-model="form.note" type="textarea" maxlength="5000" /></el-form-item>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">提醒</h4>
          <p class="form-section-help">关闭提醒或到期日为空时不会生成保修到期提醒。</p>
          <div class="form-grid">
            <el-form-item label="启用到期提醒"><el-switch v-model="form.reminders_enabled" /></el-form-item>
            <el-form-item label="提前天数"><el-input v-model="form.remind_days" placeholder="7,1,0" /></el-form-item>
          </div>
        </section>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <TagAssignDialog v-model="tagDialogVisible" entity-type="asset" :entity-id="tagTarget?.id || ''" :current="tagTarget?.tags || []" @saved="load" />
  </div>
</template>
