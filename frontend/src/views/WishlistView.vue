<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorMessage, queryString } from '@/api/http'
import type { Brand, PageResult, Tag, WishlistItem } from '@/api/types'
import PageHeader from '@/components/PageHeader.vue'
import PageError from '@/components/PageError.vue'
import EmptyState from '@/components/EmptyState.vue'
import ListSkeleton from '@/components/ListSkeleton.vue'
import FilterBar from '@/components/FilterBar.vue'
import TagChip from '@/components/TagChip.vue'
import StatusPill from '@/components/StatusPill.vue'
import FavoriteButton from '@/components/FavoriteButton.vue'
import TagAssignDialog from '@/components/TagAssignDialog.vue'
import { CATEGORY_LABELS, WISHLIST_STATUS_LABELS, formatMoney, isHttpUrl } from '@/utils/format'

const items = ref<WishlistItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const loaded = ref(false)
const error = ref('')
const brands = ref<Brand[]>([])
const tags = ref<Tag[]>([])
const query = reactive({ q: '', status: '', brand_id: '', favorite: false, tag_id: '' })

const dialogVisible = ref(false)
const editingId = ref<string | null>(null)
const form = reactive({
  brand_id: '',
  name: '',
  category: 'top',
  size_label: '',
  target_price: '',
  currency: 'CNY',
  url: '',
  priority: 3,
  status: 'wanted',
  note: '',
})
const saving = ref(false)
const tagDialogVisible = ref(false)
const tagTarget = ref<WishlistItem | null>(null)
const convertVisible = ref(false)
const convertTarget = ref<WishlistItem | null>(null)
const convertForm = reactive({
  brand_id: '',
  purchased_at: new Date().toISOString().slice(0, 10),
  price: '',
  size_label: '',
  fit_rating: 3,
  fit_note: '',
})

const hasFilters = computed(
  () => !!query.q.trim() || !!query.status || !!query.brand_id || !!query.tag_id || query.favorite,
)

function wishTone(status: string): 'ok' | 'info' | 'warn' | 'neutral' {
  if (status === 'acquired') return 'ok'
  if (status === 'ordered') return 'info'
  if (status === 'wanted') return 'warn'
  return 'neutral'
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await api<PageResult<WishlistItem>>(
      '/wishlist' +
        queryString({
          q: query.q,
          status: query.status,
          brand_id: query.brand_id,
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
  Object.assign(query, { q: '', status: '', brand_id: '', favorite: false, tag_id: '' })
  search()
}

function openCreate() {
  editingId.value = null
  Object.assign(form, {
    brand_id: '',
    name: '',
    category: 'top',
    size_label: '',
    target_price: '',
    currency: 'CNY',
    url: '',
    priority: 3,
    status: 'wanted',
    note: '',
  })
  dialogVisible.value = true
}

function openEdit(item: WishlistItem) {
  editingId.value = item.id
  Object.assign(form, {
    brand_id: item.brand_id || '',
    name: item.name,
    category: item.category,
    size_label: item.size_label || '',
    target_price: item.target_price || '',
    currency: item.currency,
    url: item.url || '',
    priority: item.priority,
    status: item.status,
    note: item.note || '',
  })
  dialogVisible.value = true
}

async function save() {
  if (!form.name.trim()) {
    ElMessage.warning('请输入名称')
    return
  }
  saving.value = true
  try {
    const body: Record<string, unknown> = {
      brand_id: form.brand_id || null,
      name: form.name.trim(),
      category: form.category,
      size_label: form.size_label || null,
      target_price: form.target_price === '' ? null : form.target_price,
      currency: form.currency,
      url: form.url || null,
      priority: form.priority,
      status: form.status,
      note: form.note || null,
    }
    if (editingId.value) {
      await api(`/wishlist/${editingId.value}`, { method: 'PATCH', body })
      ElMessage.success('愿望单条目已更新')
    } else {
      await api('/wishlist', { method: 'POST', body })
      ElMessage.success('已加入愿望单')
    }
    dialogVisible.value = false
    await load()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  } finally {
    saving.value = false
  }
}

async function remove(item: WishlistItem) {
  try {
    await ElMessageBox.confirm(`确认删除“${item.name}”？`, '删除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    await api(`/wishlist/${item.id}`, { method: 'DELETE' })
    ElMessage.success('已删除')
    await load()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

function openConvert(item: WishlistItem) {
  convertTarget.value = item
  Object.assign(convertForm, {
    brand_id: item.brand_id || '',
    purchased_at: new Date().toISOString().slice(0, 10),
    price: item.target_price || '',
    size_label: item.size_label || '',
    fit_rating: 3,
    fit_note: '',
  })
  convertVisible.value = true
}

async function submitConvert() {
  if (!convertTarget.value) return
  if (!convertForm.brand_id) {
    ElMessage.warning('请选择品牌')
    return
  }
  try {
    await api(`/wishlist/${convertTarget.value.id}/convert`, {
      method: 'POST',
      body: {
        brand_id: convertForm.brand_id,
        purchased_at: convertForm.purchased_at,
        price: convertForm.price === '' ? null : convertForm.price,
        size_label: convertForm.size_label || null,
        fit_rating: convertForm.fit_rating || null,
        fit_note: convertForm.fit_note || null,
      },
    })
    ElMessage.success('已转为购买记录')
    convertVisible.value = false
    await load()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

function openTag(item: WishlistItem) {
  tagTarget.value = item
  tagDialogVisible.value = true
}

onMounted(async () => {
  await Promise.all([load(), loadRefs()])
})
</script>

<template>
  <div class="page">
    <PageHeader title="愿望单" description="记录想买的单品、优先级与状态">
      <el-button class="btn--tonal" @click="openCreate">新增愿望</el-button>
    </PageHeader>
    <FilterBar label="筛选愿望单">
      <el-input v-model="query.q" placeholder="搜索名称/备注" clearable aria-label="搜索愿望单" @keyup.enter="search" />
      <el-select v-model="query.status" placeholder="状态" clearable aria-label="状态筛选">
        <el-option v-for="(label, key) in WISHLIST_STATUS_LABELS" :key="key" :label="label" :value="key" />
      </el-select>
      <el-select v-model="query.brand_id" placeholder="品牌" clearable filterable aria-label="品牌筛选">
        <el-option v-for="b in brands" :key="b.id" :label="b.name" :value="b.id" />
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
            <el-table-column label="名称" min-width="160">
              <template #default="{ row }">
                <strong>{{ row.name }}</strong>
                <div class="hint">{{ row.brand_name || '未指定品牌' }} · {{ CATEGORY_LABELS[row.category] || row.category }}</div>
              </template>
            </el-table-column>
            <el-table-column label="目标价" class-name="numeric-cell" width="120">
              <template #default="{ row }">{{ formatMoney(row.target_price, row.currency) }}</template>
            </el-table-column>
            <el-table-column label="优先级" width="80">
              <template #default="{ row }">{{ row.priority }}</template>
            </el-table-column>
            <el-table-column label="状态" width="110">
              <template #default="{ row }">
                <StatusPill :tone="wishTone(row.status)" :label="WISHLIST_STATUS_LABELS[row.status] || row.status" />
              </template>
            </el-table-column>
            <el-table-column label="链接" width="90">
              <template #default="{ row }">
                <a v-if="isHttpUrl(row.url)" :href="row.url" target="_blank" rel="noopener noreferrer">打开</a>
                <span v-else>-</span>
              </template>
            </el-table-column>
            <el-table-column label="标签" min-width="110">
              <template #default="{ row }">
                <TagChip v-for="tag in row.tags" :key="tag.id" :name="tag.name" :color="tag.color" />
              </template>
            </el-table-column>
            <el-table-column label="操作" width="300">
              <template #default="{ row }">
                <div class="row-actions">
                  <FavoriteButton entity-type="wishlist" :entity-id="row.id" :favorite="row.is_favorite" @changed="(v) => (row.is_favorite = v)" />
                  <el-button size="small" :disabled="!['wanted', 'ordered'].includes(row.status)" @click="openConvert(row)">转为购买</el-button>
                  <el-button size="small" @click="openEdit(row)">编辑</el-button>
                  <el-button size="small" @click="openTag(row)">标签</el-button>
                  <el-button size="small" type="danger" @click="remove(row)">删除</el-button>
                </div>
              </template>
            </el-table-column>
            <template #empty>
              <EmptyState
                :title="hasFilters ? '没有符合条件的记录' : '还没有愿望单条目'"
                :description="hasFilters ? '试试调整筛选条件或清空筛选。' : '记录想买的单品、目标价与优先级，之后可转为购买记录。'"
                icon="bookmark"
              >
                <el-button v-if="hasFilters" @click="resetFilters">清空筛选</el-button>
                <el-button v-else class="btn--tonal" @click="openCreate">添加第一个愿望</el-button>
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

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑愿望' : '新增愿望'" width="540px">
      <el-form label-position="top">
        <section class="form-section">
          <h4 class="form-section-title">商品信息</h4>
          <el-form-item label="名称"><el-input v-model="form.name" maxlength="120" /></el-form-item>
          <el-form-item label="品牌（可选）">
            <el-select v-model="form.brand_id" filterable clearable style="width: 100%">
              <el-option v-for="b in brands" :key="b.id" :label="b.name" :value="b.id" />
            </el-select>
          </el-form-item>
          <div class="form-grid">
            <el-form-item label="品类">
              <el-select v-model="form.category" style="width: 100%">
                <el-option v-for="(label, key) in CATEGORY_LABELS" :key="key" :label="label" :value="key" />
              </el-select>
            </el-form-item>
            <el-form-item label="尺码"><el-input v-model="form.size_label" maxlength="50" /></el-form-item>
            <el-form-item label="状态">
              <el-select v-model="form.status" style="width: 100%">
                <el-option v-for="(label, key) in WISHLIST_STATUS_LABELS" :key="key" :label="label" :value="key" />
              </el-select>
            </el-form-item>
          </div>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">价格与优先级</h4>
          <div class="form-grid">
            <el-form-item label="目标价"><el-input v-model="form.target_price" /></el-form-item>
            <el-form-item label="币种"><el-input v-model="form.currency" maxlength="3" /></el-form-item>
            <el-form-item label="优先级（1-5）"><el-input-number v-model="form.priority" :min="1" :max="5" /></el-form-item>
          </div>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">链接与备注</h4>
          <el-form-item label="链接"><el-input v-model="form.url" placeholder="https://..." /></el-form-item>
          <el-form-item label="备注"><el-input v-model="form.note" type="textarea" maxlength="5000" /></el-form-item>
        </section>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="convertVisible" title="转为购买记录" width="500px">
      <el-form label-position="top">
        <el-form-item label="品牌（愿望单未指定品牌时必填）">
          <el-select v-model="convertForm.brand_id" filterable style="width: 100%">
            <el-option v-for="b in brands" :key="b.id" :label="b.name" :value="b.id" />
          </el-select>
        </el-form-item>
        <div class="form-grid">
          <el-form-item label="购买日期"><el-date-picker v-model="convertForm.purchased_at" type="date" value-format="YYYY-MM-DD" style="width: 100%" /></el-form-item>
          <el-form-item label="实际购买尺码"><el-input v-model="convertForm.size_label" maxlength="50" /></el-form-item>
          <el-form-item label="价格"><el-input v-model="convertForm.price" /></el-form-item>
        </div>
        <el-form-item label="合身评分（1-5）"><el-input-number v-model="convertForm.fit_rating" :min="1" :max="5" /></el-form-item>
        <el-form-item label="合身备注"><el-input v-model="convertForm.fit_note" type="textarea" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="convertVisible = false">取消</el-button>
        <el-button type="primary" @click="submitConvert">确认转换</el-button>
      </template>
    </el-dialog>

    <TagAssignDialog v-model="tagDialogVisible" entity-type="wishlist" :entity-id="tagTarget?.id || ''" :current="tagTarget?.tags || []" @saved="load" />
  </div>
</template>
