<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorMessage, queryString } from '@/api/http'
import type { Brand, PageResult, Tag } from '@/api/types'
import PageHeader from '@/components/PageHeader.vue'
import PageError from '@/components/PageError.vue'
import EmptyState from '@/components/EmptyState.vue'
import ListSkeleton from '@/components/ListSkeleton.vue'
import FilterBar from '@/components/FilterBar.vue'
import TagChip from '@/components/TagChip.vue'
import FavoriteButton from '@/components/FavoriteButton.vue'
import TagAssignDialog from '@/components/TagAssignDialog.vue'
import { CATEGORY_LABELS, FIT_LABELS, formatMoney, isHttpUrl } from '@/utils/format'

const items = ref<Brand[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const loaded = ref(false)
const error = ref('')
const tags = ref<Tag[]>([])
const query = reactive({ q: '', favorite: false, tag_id: '' })

const dialogVisible = ref(false)
const editingId = ref<string | null>(null)
const form = reactive({
  name: '',
  notes: '',
  price_min: '',
  price_max: '',
  currency: 'CNY',
})
const saving = ref(false)

const detailVisible = ref(false)
const detail = ref<Brand | null>(null)
const storeForm = reactive({ label: '', url: '', sort_order: 0 })
const sizeForm = reactive({ category: 'top', size_label: '', fit: 'true_to_size', note: '' })

const tagDialogVisible = ref(false)
const tagTarget = ref<Brand | null>(null)

const hasFilters = computed(() => !!query.q.trim() || !!query.tag_id || query.favorite)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await api<PageResult<Brand>>(
      '/brands' +
        queryString({
          q: query.q,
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
    const data = await api<{ items: Tag[] }>('/tags')
    tags.value = data.items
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
  query.tag_id = ''
  query.favorite = false
  search()
}

function openCreate() {
  editingId.value = null
  Object.assign(form, { name: '', notes: '', price_min: '', price_max: '', currency: 'CNY' })
  dialogVisible.value = true
}

function openEdit(brand: Brand) {
  editingId.value = brand.id
  Object.assign(form, {
    name: brand.name,
    notes: brand.notes || '',
    price_min: brand.price_min || '',
    price_max: brand.price_max || '',
    currency: brand.currency,
  })
  dialogVisible.value = true
}

async function saveBrand() {
  if (!form.name.trim()) {
    ElMessage.warning('请输入品牌名称')
    return
  }
  saving.value = true
  try {
    const body: Record<string, unknown> = {
      name: form.name.trim(),
      notes: form.notes || null,
      price_min: form.price_min === '' ? null : form.price_min,
      price_max: form.price_max === '' ? null : form.price_max,
      currency: form.currency,
    }
    if (editingId.value) {
      await api(`/brands/${editingId.value}`, { method: 'PATCH', body })
      ElMessage.success('品牌已更新')
    } else {
      await api('/brands', { method: 'POST', body })
      ElMessage.success('品牌已创建')
    }
    dialogVisible.value = false
    await load()
    if (detail.value && editingId.value === detail.value.id) await openDetail(detail.value)
  } catch (err) {
    ElMessage.error(errorMessage(err))
  } finally {
    saving.value = false
  }
}

async function removeBrand(brand: Brand) {
  try {
    await ElMessageBox.confirm(
      `确认删除品牌“${brand.name}”？` +
        (brand.size_profiles.length ? '删除后尺码档案一并移除，历史购买不受影响。' : ''),
      '删除确认',
      { type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await api(`/brands/${brand.id}`, { method: 'DELETE' })
    ElMessage.success('品牌已删除')
    await load()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

async function openDetail(brand: Brand) {
  try {
    detail.value = await api<Brand>(`/brands/${brand.id}`)
    detailVisible.value = true
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

async function refreshDetail() {
  if (!detail.value) return
  detail.value = await api<Brand>(`/brands/${detail.value.id}`)
  await load()
}

async function addStore() {
  if (!detail.value) return
  if (!storeForm.label.trim() || !isHttpUrl(storeForm.url)) {
    ElMessage.warning('请输入店铺标签和 http/https 链接')
    return
  }
  try {
    await api(`/brands/${detail.value.id}/stores`, {
      method: 'POST',
      body: { label: storeForm.label.trim(), url: storeForm.url.trim(), sort_order: storeForm.sort_order },
    })
    storeForm.label = ''
    storeForm.url = ''
    await refreshDetail()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

async function removeStore(storeId: string) {
  if (!detail.value) return
  try {
    await api(`/brands/${detail.value.id}/stores/${storeId}`, { method: 'DELETE' })
    await refreshDetail()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

async function saveSize() {
  if (!detail.value) return
  if (!sizeForm.size_label.trim()) {
    ElMessage.warning('请输入尺码')
    return
  }
  try {
    await api(`/brands/${detail.value.id}/sizes/${sizeForm.category}`, {
      method: 'PUT',
      body: { size_label: sizeForm.size_label.trim(), fit: sizeForm.fit || null, note: sizeForm.note || null },
    })
    ElMessage.success('尺码已保存（仅影响未来购买预填）')
    sizeForm.size_label = ''
    sizeForm.note = ''
    await refreshDetail()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

async function removeSize(category: string) {
  if (!detail.value) return
  try {
    await api(`/brands/${detail.value.id}/sizes/${category}`, { method: 'DELETE' })
    await refreshDetail()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

function editSize(category: string) {
  const size = detail.value?.size_profiles.find((s) => s.category === category)
  if (!size) return
  sizeForm.category = category
  sizeForm.size_label = size.size_label
  sizeForm.fit = size.fit || 'true_to_size'
  sizeForm.note = size.note || ''
}

function openTagDialog(brand: Brand) {
  tagTarget.value = brand
  tagDialogVisible.value = true
}

function onTagSaved() {
  if (tagTarget.value) {
    const idx = items.value.findIndex((b) => b.id === tagTarget.value?.id)
    if (idx >= 0) void load()
  }
}

function onFavoriteChanged(brand: Brand, value: boolean) {
  brand.is_favorite = value
}

onMounted(async () => {
  await Promise.all([load(), loadTags()])
})
</script>

<template>
  <div class="page">
    <PageHeader title="品牌与尺码" description="管理品牌、店铺链接与常穿尺码">
      <el-button class="btn--tonal" @click="openCreate">新增品牌</el-button>
    </PageHeader>
    <p class="hint">常穿尺码用于以后购买时预填，<strong>不会改动任何历史购买记录的尺码</strong>。</p>
    <FilterBar label="筛选品牌">
      <el-input v-model="query.q" placeholder="搜索品牌名称/备注" clearable aria-label="搜索品牌" @keyup.enter="search" />
      <el-select v-model="query.tag_id" placeholder="标签筛选" clearable aria-label="标签筛选">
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
            <el-table-column label="品牌" min-width="150">
              <template #default="{ row }">
                <strong>{{ row.name }}</strong>
                <div class="hint">{{ row.notes }}</div>
              </template>
            </el-table-column>
            <el-table-column label="价格带" width="160">
              <template #default="{ row }">{{ formatMoney(row.price_min, row.currency) }} ~ {{ formatMoney(row.price_max, row.currency) }}</template>
            </el-table-column>
            <el-table-column label="常穿尺码" min-width="180">
              <template #default="{ row }">
                <el-tag v-for="s in row.size_profiles" :key="s.category" size="small" class="size-tag">
                  {{ CATEGORY_LABELS[s.category] || s.category }}: {{ s.size_label }}
                </el-tag>
                <span v-if="!row.size_profiles.length" class="hint">暂无</span>
              </template>
            </el-table-column>
            <el-table-column label="店铺" min-width="160">
              <template #default="{ row }">
                <template v-for="store in row.stores" :key="store.id">
                  <a v-if="isHttpUrl(store.url)" :href="store.url" target="_blank" rel="noopener noreferrer">{{ store.label }}</a>
                </template>
                <span v-if="!row.stores.length" class="hint">暂无</span>
              </template>
            </el-table-column>
            <el-table-column label="标签" min-width="120">
              <template #default="{ row }">
                <TagChip v-for="tag in row.tags" :key="tag.id" :name="tag.name" :color="tag.color" />
              </template>
            </el-table-column>
            <el-table-column label="操作" width="290">
              <template #default="{ row }">
                <div class="row-actions">
                  <FavoriteButton :entity-type="'brand'" :entity-id="row.id" :favorite="row.is_favorite" @changed="(v) => onFavoriteChanged(row, v)" />
                  <el-button size="small" @click="openDetail(row)">尺码/店铺</el-button>
                  <el-button size="small" @click="openEdit(row)">编辑</el-button>
                  <el-button size="small" @click="openTagDialog(row)">标签</el-button>
                  <el-button size="small" type="danger" @click="removeBrand(row)">删除</el-button>
                </div>
              </template>
            </el-table-column>
            <template #empty>
              <EmptyState
                :title="hasFilters ? '没有符合条件的记录' : '还没有品牌'"
                :description="hasFilters ? '试试调整筛选条件或清空筛选。' : '新增品牌后，可记录店铺链接与各品类常穿尺码。'"
                icon="hanger"
              >
                <el-button v-if="hasFilters" @click="resetFilters">清空筛选</el-button>
                <el-button v-else class="btn--tonal" @click="openCreate">添加第一个品牌</el-button>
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

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑品牌' : '新增品牌'" width="520px">
      <el-form label-position="top">
        <section class="form-section">
          <h4 class="form-section-title">基本信息</h4>
          <el-form-item label="名称"><el-input v-model="form.name" maxlength="80" /></el-form-item>
          <el-form-item label="备注"><el-input v-model="form.notes" type="textarea" maxlength="5000" /></el-form-item>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">价格带</h4>
          <el-form-item label="价格带">
            <div class="row-gap">
              <el-input v-model="form.price_min" placeholder="最低价" />
              <el-input v-model="form.price_max" placeholder="最高价" />
              <el-input v-model="form.currency" placeholder="CNY" maxlength="3" style="width: 90px" />
            </div>
          </el-form-item>
        </section>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveBrand">保存</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="detailVisible" :title="detail ? `品牌详情：${detail.name}` : '品牌详情'" size="560px">
      <template v-if="detail">
        <p class="hint">修改常穿尺码只会影响未来购买预填，不会更新任何历史购买记录。</p>
        <h4 class="form-section-title" style="margin-top: 16px">店铺链接</h4>
        <div v-for="store in detail.stores" :key="store.id" class="detail-row">
          <span>{{ store.label }} · <a v-if="isHttpUrl(store.url)" :href="store.url" target="_blank" rel="noopener noreferrer">{{ store.url }}</a></span>
          <el-button size="small" type="danger" @click="removeStore(store.id)">删除</el-button>
        </div>
        <div class="row-gap">
          <el-input v-model="storeForm.label" placeholder="店铺标签" />
          <el-input v-model="storeForm.url" placeholder="https://..." />
          <el-button @click="addStore">添加</el-button>
        </div>
        <h4 class="form-section-title" style="margin-top: 16px">常穿尺码（按品牌 + 品类）</h4>
        <div v-for="size in detail.size_profiles" :key="size.category" class="detail-row">
          <span>{{ CATEGORY_LABELS[size.category] || size.category }}：{{ size.size_label }}（{{ FIT_LABELS[size.fit || ''] || '未填写' }}）{{ size.note ? ` · ${size.note}` : '' }}</span>
          <span class="row-actions">
            <el-button size="small" @click="editSize(size.category)">编辑</el-button>
            <el-button size="small" type="danger" @click="removeSize(size.category)">删除</el-button>
          </span>
        </div>
        <div class="row-gap">
          <el-select v-model="sizeForm.category" style="width: 120px">
            <el-option v-for="(label, key) in CATEGORY_LABELS" :key="key" :label="label" :value="key" />
          </el-select>
          <el-input v-model="sizeForm.size_label" placeholder="尺码，如 M" maxlength="50" />
          <el-select v-model="sizeForm.fit" style="width: 120px">
            <el-option v-for="(label, key) in FIT_LABELS" :key="key" :label="label" :value="key" />
          </el-select>
          <el-button type="primary" @click="saveSize">保存尺码</el-button>
        </div>
        <el-input v-model="sizeForm.note" placeholder="尺码备注（可选）" class="mt" />
      </template>
    </el-drawer>

    <TagAssignDialog v-model="tagDialogVisible" entity-type="brand" :entity-id="tagTarget?.id || ''" :current="tagTarget?.tags || []" @saved="onTagSaved" />
  </div>
</template>

<style scoped>
.row-gap {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
  margin: 8px 0;
}

.row-gap .el-input {
  flex: 1;
  min-width: 120px;
}

.detail-row {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid var(--pms-line);
  flex-wrap: wrap;
}

.size-tag {
  margin: 2px;
}
</style>
