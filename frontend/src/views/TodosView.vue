<script setup lang="ts">
import PageHeader from '@/components/PageHeader.vue'
import PageError from '@/components/PageError.vue'
import { useIsMobile } from '@/composables/useIsMobile'
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorMessage, queryString } from '@/api/http'
import type { PageResult, Tag, Todo } from '@/api/types'
import FavoriteButton from '@/components/FavoriteButton.vue'
import TagAssignDialog from '@/components/TagAssignDialog.vue'
import { TODO_STATUS_LABELS, formatDateTime } from '@/utils/format'

const { isMobile } = useIsMobile()

const items = ref<Todo[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const error = ref('')
const tags = ref<Tag[]>([])
const query = reactive({ q: '', status: '', favorite: false, tag_id: '' })
const dialogVisible = ref(false)
const editingId = ref<string | null>(null)
const saving = ref(false)
const form = reactive({
  title: '', note: '', due_at: '', remind_at: '', priority: 3, status: 'open',
})
const tagDialogVisible = ref(false)
const tagTarget = ref<Todo | null>(null)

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
  }
}

async function loadTags() {
  try {
    tags.value = (await api<{ items: Tag[] }>('/tags')).items
  } catch {
    tags.value = []
  }
}

function openCreate() {
  editingId.value = null
  Object.assign(form, { title: '', note: '', due_at: '', remind_at: '', priority: 3, status: 'open' })
  dialogVisible.value = true
}

function openEdit(t: Todo) {
  editingId.value = t.id
  Object.assign(form, {
    title: t.title, note: t.note || '', due_at: t.due_at || '', remind_at: t.remind_at || '',
    priority: t.priority, status: t.status,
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
    await load()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

function openTag(t: Todo) {
  tagTarget.value = t
  tagDialogVisible.value = true
}

onMounted(async () => {
  await Promise.all([load(), loadTags()])
})
</script>

<template>
  <div class="page">
    <PageHeader title="待办" description="管理待办、优先级与提醒时间">
  <el-button type="primary" @click="openCreate">新增待办</el-button>
    </PageHeader>
    <p class="hint">设置提醒时间后，到点会生成站内通知，并按已启用的外发渠道发送提醒。</p>
    <div class="toolbar">
      <el-input v-model="query.q" placeholder="搜索标题/备注" clearable @keyup.enter="load" />
      <el-select v-model="query.status" placeholder="状态" clearable>
        <el-option v-for="(label, key) in TODO_STATUS_LABELS" :key="key" :label="label" :value="key" />
      </el-select>
      <el-select v-model="query.tag_id" placeholder="标签" clearable>
        <el-option v-for="tag in tags" :key="tag.id" :label="tag.name" :value="tag.id" />
      </el-select>
      <el-checkbox v-model="query.favorite">仅收藏</el-checkbox>
      <el-button @click="page = 1; load()">查询</el-button>
    </div>
    <PageError :message="error" @retry="load" />
    <el-card>
      <div class="table-wrap">
        <el-table v-loading="loading" :data="items" stripe>
          <el-table-column label="待办" min-width="170">
            <template #default="{ row }">
              <strong :class="row.status === 'done' ? 'hint' : ''">{{ row.title }}</strong>
              <div class="hint">{{ row.note }}</div>
            </template>
          </el-table-column>
          <el-table-column label="到期时间" width="170"><template #default="{ row }">{{ formatDateTime(row.due_at) }}</template></el-table-column>
          <el-table-column label="提醒时间" width="170"><template #default="{ row }">{{ formatDateTime(row.remind_at) }}</template></el-table-column>
          <el-table-column prop="priority" label="优先级" width="80" />
          <el-table-column label="状态" width="90"><template #default="{ row }">{{ TODO_STATUS_LABELS[row.status] || row.status }}</template></el-table-column>
          <el-table-column label="操作" width="350" :fixed="isMobile ? false : 'right'">
            <template #default="{ row }">
              <FavoriteButton entity-type="todo" :entity-id="row.id" :favorite="row.is_favorite" @changed="(v) => (row.is_favorite = v)" />
              <el-button v-if="row.status === 'open'" size="small" type="success" @click="setStatus(row, 'done')">完成</el-button>
              <el-button v-else size="small" @click="setStatus(row, 'open')">重开</el-button>
              <el-button v-if="row.status === 'open'" size="small" @click="setStatus(row, 'cancelled')">取消</el-button>
              <el-button size="small" @click="openEdit(row)">编辑</el-button>
              <el-button size="small" @click="openTag(row)">标签</el-button>
              <el-button size="small" type="danger" @click="remove(row)">删除</el-button>
            </template>
          </el-table-column>
                  <template #empty><el-empty description="暂无待办" :image-size="72" /></template>
        </el-table>
      </div>
      <div class="table-scroll-hint">左右滑动查看全部列</div>
      <div class="pagination-row">
        <el-pagination layout="prev, pager, next" :total="total" :page-size="pageSize" :current-page="page" @current-change="(p:number) => { page = p; load() }" />
      </div>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑待办' : '新增待办'" width="520px">
      <el-form label-position="top">
        <el-form-item label="标题"><el-input v-model="form.title" maxlength="120" /></el-form-item>
        <div class="form-grid">
          <el-form-item label="到期时间"><el-date-picker v-model="form.due_at" type="datetime" value-format="YYYY-MM-DD[T]HH:mm:ss[Z]" style="width: 100%" /></el-form-item>
          <el-form-item label="提醒时间"><el-date-picker v-model="form.remind_at" type="datetime" value-format="YYYY-MM-DD[T]HH:mm:ss[Z]" style="width: 100%" /></el-form-item>
        </div>
        <div class="form-grid">
          <el-form-item label="优先级（1-5）"><el-input-number v-model="form.priority" :min="1" :max="5" /></el-form-item>
          <el-form-item label="状态">
            <el-select v-model="form.status" style="width: 100%">
              <el-option v-for="(label, key) in TODO_STATUS_LABELS" :key="key" :label="label" :value="key" />
            </el-select>
          </el-form-item>
        </div>
        <el-form-item label="备注"><el-input v-model="form.note" type="textarea" maxlength="5000" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <TagAssignDialog v-model="tagDialogVisible" entity-type="todo" :entity-id="tagTarget?.id || ''" :current="tagTarget?.tags || []" @saved="load" />
  </div>
</template>

