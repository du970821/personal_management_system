<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorMessage, queryString } from '@/api/http'
import type { PageResult, Tag, Todo } from '@/api/types'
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
import { TODO_STATUS_LABELS, formatDateTime } from '@/utils/format'

const dashboard = useDashboardStore()
const items = ref<Todo[]>([])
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
  title: '',
  note: '',
  due_at: '',
  remind_at: '',
  priority: 3,
  status: 'open',
})
const tagDialogVisible = ref(false)
const tagTarget = ref<Todo | null>(null)

const hasFilters = computed(
  () => !!query.q.trim() || !!query.status || !!query.tag_id || query.favorite,
)

function statusTone(status: string): 'ok' | 'info' | 'neutral' | 'warn' {
  if (status === 'done') return 'ok'
  if (status === 'open') return 'info'
  if (status === 'cancelled') return 'neutral'
  return 'warn'
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await api<PageResult<Todo>>(
      '/todos' +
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
  Object.assign(form, { title: '', note: '', due_at: '', remind_at: '', priority: 3, status: 'open' })
  dialogVisible.value = true
}

function openEdit(t: Todo) {
  editingId.value = t.id
  Object.assign(form, {
    title: t.title,
    note: t.note || '',
    due_at: t.due_at || '',
    remind_at: t.remind_at || '',
    priority: t.priority,
    status: t.status,
  })
  dialogVisible.value = true
}

async function save() {
  if (!form.title.trim()) {
    ElMessage.warning('请输入标题')
    return
  }
  saving.value = true
  try {
    const body = {
      title: form.title.trim(),
      note: form.note || null,
      due_at: form.due_at || null,
      remind_at: form.remind_at || null,
      priority: form.priority,
      status: form.status,
    }
    if (editingId.value) {
      await api(`/todos/${editingId.value}`, { method: 'PATCH', body })
      ElMessage.success('待办已更新')
    } else {
      await api('/todos', { method: 'POST', body })
      ElMessage.success('待办已创建')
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

async function setStatus(t: Todo, status: string) {
  try {
    await api(`/todos/${t.id}`, { method: 'PATCH', body: { status } })
    ElMessage.success('状态已更新')
    await load()
    void dashboard.refresh(true)
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

async function remove(t: Todo) {
  try {
    await ElMessageBox.confirm(`确认删除待办“${t.title}”？`, '删除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    await api(`/todos/${t.id}`, { method: 'DELETE' })
    ElMessage.success('已删除')
    await load()
    void dashboard.refresh(true)
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

function openTag(t: Todo) {
  tagTarget.value = t
  tagDialogVisible.value = true
}

useNewQuery(openCreate)

onMounted(async () => {
  await Promise.all([load(), loadTags()])
})
</script>

<template>
  <div class="page">
    <PageHeader title="待办清单" description="管理待办、优先级与提醒时间">
      <el-button class="btn--tonal" @click="openCreate">新增待办</el-button>
    </PageHeader>
    <p class="hint">设置提醒时间后，到点会生成站内通知，并按已启用的外发渠道发送提醒。</p>
    <FilterBar label="筛选待办">
      <el-input v-model="query.q" placeholder="搜索标题/备注" clearable aria-label="搜索待办" @keyup.enter="search" />
      <el-select v-model="query.status" placeholder="状态" clearable aria-label="状态筛选">
        <el-option v-for="(label, key) in TODO_STATUS_LABELS" :key="key" :label="label" :value="key" />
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
            <el-table-column label="待办" min-width="180">
              <template #default="{ row }">
                <strong :class="row.status === 'done' ? 'hint' : ''">{{ row.title }}</strong>
                <div class="hint">{{ row.note }}</div>
              </template>
            </el-table-column>
            <el-table-column label="到期时间" width="170">
              <template #default="{ row }">{{ formatDateTime(row.due_at) }}</template>
            </el-table-column>
            <el-table-column label="提醒时间" width="170">
              <template #default="{ row }">{{ formatDateTime(row.remind_at) }}</template>
            </el-table-column>
            <el-table-column prop="priority" label="优先级" width="80" />
            <el-table-column label="状态" width="100">
              <template #default="{ row }">
                <StatusPill :tone="statusTone(row.status)" :label="TODO_STATUS_LABELS[row.status] || row.status" />
              </template>
            </el-table-column>
            <el-table-column label="标签" min-width="110">
              <template #default="{ row }">
                <TagChip v-for="tag in row.tags" :key="tag.id" :name="tag.name" :color="tag.color" />
              </template>
            </el-table-column>
            <el-table-column label="操作" width="360">
              <template #default="{ row }">
                <div class="row-actions">
                  <FavoriteButton entity-type="todo" :entity-id="row.id" :favorite="row.is_favorite" @changed="(v) => (row.is_favorite = v)" />
                  <el-button v-if="row.status === 'open'" size="small" @click="setStatus(row, 'done')">完成</el-button>
                  <el-button v-else size="small" @click="setStatus(row, 'open')">重开</el-button>
                  <el-button v-if="row.status === 'open'" size="small" @click="setStatus(row, 'cancelled')">取消</el-button>
                  <el-button size="small" @click="openEdit(row)">编辑</el-button>
                  <el-button size="small" @click="openTag(row)">标签</el-button>
                  <el-button size="small" type="danger" @click="remove(row)">删除</el-button>
                </div>
              </template>
            </el-table-column>
            <template #empty>
              <EmptyState
                :title="hasFilters ? '没有符合条件的记录' : '还没有待办'"
                :description="hasFilters ? '试试调整筛选条件或清空筛选。' : '记录待办、优先级与提醒时间，到点自动通知。'"
                icon="checklist"
              >
                <el-button v-if="hasFilters" @click="resetFilters">清空筛选</el-button>
                <el-button v-else class="btn--tonal" @click="openCreate">添加第一个待办</el-button>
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

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑待办' : '新增待办'" width="520px">
      <el-form label-position="top">
        <section class="form-section">
          <h4 class="form-section-title">内容</h4>
          <el-form-item label="标题"><el-input v-model="form.title" maxlength="120" /></el-form-item>
          <el-form-item label="备注"><el-input v-model="form.note" type="textarea" maxlength="5000" /></el-form-item>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">时间</h4>
          <div class="form-grid">
            <el-form-item label="到期时间"><el-date-picker v-model="form.due_at" type="datetime" value-format="YYYY-MM-DD[T]HH:mm:ss[Z]" style="width: 100%" /></el-form-item>
            <el-form-item label="提醒时间"><el-date-picker v-model="form.remind_at" type="datetime" value-format="YYYY-MM-DD[T]HH:mm:ss[Z]" style="width: 100%" /></el-form-item>
          </div>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">优先级与状态</h4>
          <div class="form-grid">
            <el-form-item label="优先级（1-5）"><el-input-number v-model="form.priority" :min="1" :max="5" /></el-form-item>
            <el-form-item label="状态">
              <el-select v-model="form.status" style="width: 100%">
                <el-option v-for="(label, key) in TODO_STATUS_LABELS" :key="key" :label="label" :value="key" />
              </el-select>
            </el-form-item>
          </div>
        </section>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <TagAssignDialog v-model="tagDialogVisible" entity-type="todo" :entity-id="tagTarget?.id || ''" :current="tagTarget?.tags || []" @saved="load" />
  </div>
</template>
