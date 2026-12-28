<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorMessage, queryString } from '@/api/http'
import type { Brand, PageResult, Purchase, Tag } from '@/api/types'
import PageHeader from '@/components/PageHeader.vue'
import PageError from '@/components/PageError.vue'
import EmptyState from '@/components/EmptyState.vue'
import ListSkeleton from '@/components/ListSkeleton.vue'
import FilterBar from '@/components/FilterBar.vue'
import TagChip from '@/components/TagChip.vue'
import FavoriteButton from '@/components/FavoriteButton.vue'
import TagAssignDialog from '@/components/TagAssignDialog.vue'
import { CATEGORY_LABELS, formatMoney, isHttpUrl } from '@/utils/format'

const items = ref<Purchase[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const loaded = ref(false)
const error = ref('')
const brands = ref<Brand[]>([])
const tags = ref<Tag[]>([])
const query = reactive({ q: '', brand_id: '', category: '', favorite: false, tag_id: '', purchased_from: '', purchased_to: '' })

const dialogVisible = ref(false)
const editingId = ref<string | null>(null)
const form = reactive({
  brand_id: '',
  item_name: '',
  category: 'top',
  size_label: '',
  price: '',
  currency: 'CNY',
  purchased_at: new Date().toISOString().slice(0, 10),
  source_url: '',
  fit_rating: 3 as number | undefined,
  fit_note: '',
  note: '',
})
const saving = ref(false)
const tagDialogVisible = ref(false)
const tagTarget = ref<Purchase | null>(null)

const hasFilters = computed(
  () =>
    !!query.q.trim() ||
    !!query.brand_id ||
    !!query.category ||
    !!query.tag_id ||
    query.favorite ||
    !!query.purchased_from ||
    !!query.purchased_to,
)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await api<PageResult<Purchase>>(
      '/purchases' +
        queryString({
          q: query.q,
          brand_id: query.brand_id,
          category: query.category,
          favorite: query.favorite ? 'true' : '',
          tag_id: query.tag_id,
          purchased_from: query.purchased_from || undefined,
          purchased_to: query.purchased_to || undefined,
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

async function loadRefs() {
  try {
    const [b, t] = await Promise.all([
      api<PageResult<Brand>>('/brands?page_size=100&sort=name'),
      api<{ items: Tag[] }>('/tags'),
    ])
    brands.value = b.items
    tags.value = t.items
  } catch {
    // non-fatal
  }
}

function search() {
  page.value = 1
  void load()
}

function resetFilters() {
  Object.assign(query, {
    q: '',
    brand_id: '',
    category: '',
    favorite: false,
    tag_id: '',
    purchased_from: '',
    purchased_to: '',
  })
  search()
}

function openCreate() {
  editingId.value = null
  Object.assign(form, {
    brand_id: brands.value[0]?.id || '',
    item_name: '',
    category: 'top',
    size_label: '',
    price: '',
    currency: 'CNY',
    purchased_at: new Date().toISOString().slice(0, 10),
    source_url: '',
    fit_rating: 3,
    fit_note: '',
    note: '',
  })
  dialogVisible.value = true
  void prefillSize()
}

function openEdit(p: Purchase) {
  editingId.value = p.id
  Object.assign(form, {
    brand_id: p.brand_id,
    item_name: p.item_name,
    category: p.category,
    size_label: p.size_label,
    price: p.price || '',
    currency: p.currency,
    purchased_at: p.purchased_at,
    source_url: p.source_url || '',
    fit_rating: p.fit_rating ?? undefined,
    fit_note: p.fit_note || '',
    note: p.note || '',
  })
  dialogVisible.value = true
}

async function prefillSize() {
  if (editingId.value || !form.brand_id) return
  try {
    const brand = await api<Brand>(`/brands/${form.brand_id}`)
    const size = brand.size_profiles.find((s) => s.category === form.category)
    if (size) form.size_label = size.size_label
  } catch {
    // prefill is best-effort
  }
}

async function save() {
  if (!form.brand_id || !form.item_name.trim() || !form.size_label.trim()) {
    ElMessage.warning('请选择品牌并填写商品名与购买尺码')
    return
  }
  saving.value = true
  try {
    const body: Record<string, unknown> = {
      brand_id: form.brand_id,
      item_name: form.item_name.trim(),
      category: form.category,
      size_label: form.size_label.trim(),
      price: form.price === '' ? null : form.price,
      currency: form.currency,
      purchased_at: form.purchased_at,
      source_url: form.source_url || null,
      fit_rating: form.fit_rating ?? null,
      fit_note: form.fit_note || null,
      note: form.note || null,
    }
    if (editingId.value) {
      await api(`/purchases/${editingId.value}`, { method: 'PATCH', body })
      ElMessage.success('购买记录已更新')
    } else {
      await api('/purchases', { method: 'POST', body })
      ElMessage.success('购买记录已创建（尺码已保存为历史快照）')
    }
    dialogVisible.value = false
    await load()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  } finally {
    saving.value = false
  }
}

async function remove(p: Purchase) {
  try {
    await ElMessageBox.confirm(`确认删除购买记录“${p.item_name}”？`, '删除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    await api(`/purchases/${p.id}`, { method: 'DELETE' })
    ElMessage.success('已删除')
    await load()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

function openTag(p: Purchase) {
  tagTarget.value = p
  tagDialogVisible.value = true
}

onMounted(async () => {
  await Promise.all([load(), loadRefs()])
})
</script>

<template>
  <div class="page">
    <PageHeader title="购买记录" description="记录每次购买、尺码与合身评价">
      <el-button class="btn--tonal" @click="openCreate">新增购买</el-button>
    </PageHeader>
    <p class="hint">购买尺码保存为历史快照；之后修改品牌常穿尺码不会影响已有购买记录。</p>
    <FilterBar label="筛选购买记录">
      <el-input v-model="query.q" placeholder="搜索商品/备注" clearable aria-label="搜索购买记录" @keyup.enter="search" />
      <el-select v-model="query.brand_id" placeholder="品牌" clearable filterable aria-label="品牌筛选">
        <el-option v-for="b in brands" :key="b.id" :label="b.name" :value="b.id" />
      </el-select>
      <el-select v-model="query.category" placeholder="品类" clearable aria-label="品类筛选">
        <el-option v-for="(label, key) in CATEGORY_LABELS" :key="key" :label="label" :value="key" />
      </el-select>
      <el-date-picker v-model="query.purchased_from" type="date" placeholder="起始日期" value-format="YYYY-MM-DD" />
      <el-date-picker v-model="query.purchased_to" type="date" placeholder="结束日期" value-format="YYYY-MM-DD" />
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
            <el-table-column label="商品" min-width="150">
              <template #default="{ row }">
                <strong>{{ row.item_name }}</strong>
                <div class="hint">{{ row.brand_name }} · {{ CATEGORY_LABELS[row.category] || row.category }}</div>
              </template>
            </el-table-column>
            <el-table-column prop="size_label" label="购买尺码" width="100" />
            <el-table-column label="价格" class-name="numeric-cell" width="120">
              <template #default="{ row }">{{ formatMoney(row.price, row.currency) }}</template>
            </el-table-column>
            <el-table-column prop="purchased_at" label="购买日期" width="120" />
            <el-table-column label="合身评价" width="120">
              <template #default="{ row }">{{ row.fit_rating ? `${row.fit_rating} / 5` : '-' }}</template>
            </el-table-column>
            <el-table-column label="标签" min-width="120">
              <template #default="{ row }">
                <TagChip v-for="tag in row.tags" :key="tag.id" :name="tag.name" :color="tag.color" />
              </template>
            </el-table-column>
            <el-table-column label="操作" width="260">
              <template #default="{ row }">
                <div class="row-actions">
                  <FavoriteButton entity-type="purchase" :entity-id="row.id" :favorite="row.is_favorite" @changed="(v) => (row.is_favorite = v)" />
                  <a v-if="isHttpUrl(row.source_url)" :href="row.source_url" target="_blank" rel="noopener noreferrer" class="link-btn">链接</a>
                  <el-button size="small" @click="openEdit(row)">编辑</el-button>
                  <el-button size="small" @click="openTag(row)">标签</el-button>
                  <el-button size="small" type="danger" @click="remove(row)">删除</el-button>
                </div>
              </template>
            </el-table-column>
            <template #empty>
              <EmptyState
                :title="hasFilters ? '没有符合条件的记录' : '还没有购买记录'"
                :description="hasFilters ? '试试调整筛选条件或清空筛选。' : '记录每次购买、尺码快照与合身评价。'"
                icon="bag"
              >
                <el-button v-if="hasFilters" @click="resetFilters">清空筛选</el-button>
                <el-button v-else class="btn--tonal" @click="openCreate">添加第一条购买</el-button>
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

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑购买记录' : '新增购买记录'" width="580px">
      <el-form label-position="top">
        <section class="form-section">
          <h4 class="form-section-title">商品信息</h4>
          <el-form-item label="品牌">
            <el-select v-model="form.brand_id" filterable placeholder="选择品牌" style="width: 100%" @change="prefillSize">
              <el-option v-for="b in brands" :key="b.id" :label="b.name" :value="b.id" />
            </el-select>
          </el-form-item>
          <el-form-item label="商品名称"><el-input v-model="form.item_name" maxlength="120" /></el-form-item>
          <el-form-item label="品类">
            <el-select v-model="form.category" style="width: 100%" @change="prefillSize">
              <el-option v-for="(label, key) in CATEGORY_LABELS" :key="key" :label="label" :value="key" />
            </el-select>
          </el-form-item>
          <el-form-item label="购买尺码（独立历史快照）">
            <el-input v-model="form.size_label" maxlength="50" placeholder="如 M / 42 / L" />
            <div class="hint">新增时会按品牌当前常穿尺码预填，你可修改；保存后仅代表本次购买。</div>
          </el-form-item>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">价格与日期</h4>
          <div class="form-grid">
            <el-form-item label="价格"><el-input v-model="form.price" placeholder="0.00" /></el-form-item>
            <el-form-item label="币种"><el-input v-model="form.currency" maxlength="3" /></el-form-item>
            <el-form-item label="购买日期"><el-date-picker v-model="form.purchased_at" type="date" value-format="YYYY-MM-DD" style="width: 100%" /></el-form-item>
          </div>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">合身与备注</h4>
          <div class="form-grid">
            <el-form-item label="合身评分（1-5）"><el-input-number v-model="form.fit_rating" :min="1" :max="5" /></el-form-item>
            <el-form-item label="来源链接"><el-input v-model="form.source_url" placeholder="https://..." /></el-form-item>
          </div>
          <el-form-item label="合身备注"><el-input v-model="form.fit_note" type="textarea" maxlength="5000" /></el-form-item>
          <el-form-item label="备注"><el-input v-model="form.note" type="textarea" maxlength="5000" /></el-form-item>
        </section>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <TagAssignDialog v-model="tagDialogVisible" entity-type="purchase" :entity-id="tagTarget?.id || ''" :current="tagTarget?.tags || []" @saved="load" />
  </div>
</template>

<style scoped>
.link-btn {
  margin: 0 4px;
  color: var(--pms-action-ink);
  display: inline-flex;
  align-items: center;
  min-height: 40px;
}
</style>
