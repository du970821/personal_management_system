<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorMessage, queryString } from '@/api/http'
import type { DocumentItem, PageResult, Tag } from '@/api/types'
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
import { DOC_TYPE_LABELS, daysUntilDate, dueText, dueTone, parseRemindDays } from '@/utils/format'

const dashboard = useDashboardStore()
const items = ref<DocumentItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const loaded = ref(false)
const error = ref('')
const tags = ref<Tag[]>([])
const query = reactive({ q: '', doc_type: '', favorite: false, tag_id: '' })
const dialogVisible = ref(false)
const editingId = ref<string | null>(null)
const saving = ref(false)
const form = reactive({
  name: '',
  doc_type: 'passport',
  expires_on: '',
  location: '',
  note: '',
  reminders_enabled: true,
  remind_days: '7,1,0',
})
const tagDialogVisible = ref(false)
const tagTarget = ref<DocumentItem | null>(null)

const hasFilters = computed(
  () => !!query.q.trim() || !!query.doc_type || !!query.tag_id || query.favorite,
)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await api<PageResult<DocumentItem>>(
      '/documents' +
        queryString({
          q: query.q,
          doc_type: query.doc_type,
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
  query.doc_type = ''
  query.tag_id = ''
  query.favorite = false
  search()
}

function openCreate() {
  editingId.value = null
  Object.assign(form, {
    name: '',
    doc_type: 'passport',
    expires_on: '',
    location: '',
    note: '',
    reminders_enabled: true,
    remind_days: '7,1,0',
  })
  dialogVisible.value = true
}

function openEdit(d: DocumentItem) {
  editingId.value = d.id
  Object.assign(form, {
    name: d.name,
    doc_type: d.doc_type,
    expires_on: d.expires_on || '',
    location: d.location || '',
    note: d.note || '',
    reminders_enabled: d.reminders_enabled,
    remind_days: (d.remind_days || []).join(','),
  })
  dialogVisible.value = true
}

async function save() {
  if (!form.name.trim()) {
    ElMessage.warning('请输入证件名称')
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
      doc_type: form.doc_type,
      expires_on: form.expires_on || null,
      location: form.location || null,
      note: form.note || null,
      reminders_enabled: form.reminders_enabled,
      remind_days: remindDays,
    }
    if (editingId.value) {
      await api(`/documents/${editingId.value}`, { method: 'PATCH', body })
      ElMessage.success('证件已更新')
    } else {
      await api('/documents', { method: 'POST', body })
      ElMessage.success('证件已创建')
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

async function remove(d: DocumentItem) {
  try {
    await ElMessageBox.confirm(`确认删除证件“${d.name}”？`, '删除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    await api(`/documents/${d.id}`, { method: 'DELETE' })
    ElMessage.success('已删除')
    await load()
    void dashboard.refresh(true)
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

function openTag(d: DocumentItem) {
  tagTarget.value = d
  tagDialogVisible.value = true
}

useNewQuery(openCreate)

onMounted(async () => {
  await Promise.all([load(), loadTags()])
})
</script>

<template>
  <div class="page">
    <PageHeader title="文档证件" description="记录证件类型、到期日与存放位置">
      <el-button class="btn--tonal" @click="openCreate">新增证件</el-button>
    </PageHeader>
    <p class="hint">不上传扫描件、不保存证件号码；如需保存证件号码等敏感信息，请使用密钥保险库。</p>
    <FilterBar label="筛选文档证件">
      <el-input v-model="query.q" placeholder="搜索名称/位置/备注" clearable aria-label="搜索证件" @keyup.enter="search" />
      <el-select v-model="query.doc_type" placeholder="证件类型" clearable aria-label="证件类型筛选">
        <el-option v-for="(label, key) in DOC_TYPE_LABELS" :key="key" :label="label" :value="key" />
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
            <el-table-column prop="name" label="名称" min-width="150" />
            <el-table-column label="类型" width="100">
              <template #default="{ row }">{{ DOC_TYPE_LABELS[row.doc_type] || row.doc_type }}</template>
            </el-table-column>
            <el-table-column label="到期日" width="160">
              <template #default="{ row }">
                <template v-if="row.expires_on">
                  <div>{{ row.expires_on }}</div>
                  <StatusPill :tone="dueTone(daysUntilDate(row.expires_on))" :label="dueText(daysUntilDate(row.expires_on))" />
                </template>
                <span v-else class="hint">未设置</span>
              </template>
            </el-table-column>
            <el-table-column prop="location" label="存放位置" width="120" />
            <el-table-column label="提醒" width="80">
              <template #default="{ row }">{{ row.reminders_enabled ? '开启' : '关闭' }}</template>
            </el-table-column>
            <el-table-column label="标签" min-width="110">
              <template #default="{ row }">
                <TagChip v-for="tag in row.tags" :key="tag.id" :name="tag.name" :color="tag.color" />
              </template>
            </el-table-column>
            <el-table-column label="操作" width="240">
              <template #default="{ row }">
                <div class="row-actions">
                  <FavoriteButton entity-type="document" :entity-id="row.id" :favorite="row.is_favorite" @changed="(v) => (row.is_favorite = v)" />
                  <el-button size="small" @click="openEdit(row)">编辑</el-button>
                  <el-button size="small" @click="openTag(row)">标签</el-button>
                  <el-button size="small" type="danger" @click="remove(row)">删除</el-button>
                </div>
              </template>
            </el-table-column>
            <template #empty>
              <EmptyState
                :title="hasFilters ? '没有符合条件的记录' : '还没有证件'"
                :description="hasFilters ? '试试调整筛选条件或清空筛选。' : '记录证件类型、到期日和存放位置。'"
                icon="file"
              >
                <el-button v-if="hasFilters" @click="resetFilters">清空筛选</el-button>
                <el-button v-else class="btn--tonal" @click="openCreate">添加第一个证件</el-button>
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

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑证件' : '新增证件'" width="520px">
      <el-form label-position="top">
        <section class="form-section">
          <h4 class="form-section-title">基本信息</h4>
          <div class="form-grid">
            <el-form-item label="名称"><el-input v-model="form.name" maxlength="120" /></el-form-item>
            <el-form-item label="类型">
              <el-select v-model="form.doc_type" style="width: 100%">
                <el-option v-for="(label, key) in DOC_TYPE_LABELS" :key="key" :label="label" :value="key" />
              </el-select>
            </el-form-item>
          </div>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">到期与存放</h4>
          <div class="form-grid">
            <el-form-item label="到期日"><el-date-picker v-model="form.expires_on" type="date" value-format="YYYY-MM-DD" style="width: 100%" /></el-form-item>
            <el-form-item label="存放位置"><el-input v-model="form.location" maxlength="200" /></el-form-item>
          </div>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">备注</h4>
          <el-form-item label="备注"><el-input v-model="form.note" type="textarea" maxlength="5000" /></el-form-item>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">提醒</h4>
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

    <TagAssignDialog v-model="tagDialogVisible" entity-type="document" :entity-id="tagTarget?.id || ''" :current="tagTarget?.tags || []" @saved="load" />
  </div>
</template>
