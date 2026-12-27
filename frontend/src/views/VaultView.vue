<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorMessage, queryString } from '@/api/http'
import type { PageResult, Tag, VaultItemPublic, VaultReveal } from '@/api/types'
import FavoriteButton from '@/components/FavoriteButton.vue'
import TagAssignDialog from '@/components/TagAssignDialog.vue'
import { ITEM_TYPE_LABELS, formatDateTime } from '@/utils/format'

const items = ref<VaultItemPublic[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const error = ref('')
const tags = ref<Tag[]>([])
const query = reactive({ q: '', item_type: '', favorite: false, tag_id: '' })

const dialogVisible = ref(false)
const editingId = ref<string | null>(null)
const saving = ref(false)
const form = reactive({
  name: '',
  item_type: 'api_key',
  account_label: '',
  url: '',
  secret: '',
  note: '',
})
const showSecretInput = ref(false)

const revealVisible = ref(false)
const revealData = ref<VaultReveal | null>(null)
const revealSecretVisible = ref(false)
const countdown = ref(30)
let countdownTimer: number | null = null

const tagDialogVisible = ref(false)
const tagTarget = ref<VaultItemPublic | null>(null)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await api<PageResult<VaultItemPublic>>(
      '/vault/items' +
        queryString({
          q: query.q,
          item_type: query.item_type,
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
  Object.assign(form, { name: '', item_type: 'api_key', account_label: '', url: '', secret: '', note: '' })
  showSecretInput.value = false
  dialogVisible.value = true
}

function openEdit(item: VaultItemPublic) {
  editingId.value = item.id
  Object.assign(form, {
    name: item.name,
    item_type: item.item_type,
    account_label: item.account_label || '',
    url: item.url || '',
    secret: '',
    note: '',
  })
  showSecretInput.value = false
  dialogVisible.value = true
}

async function save() {
  if (!form.name.trim()) {
    ElMessage.warning('请输入名称')
    return
  }
  if (!editingId.value && !form.secret) {
    ElMessage.warning('请输入密钥本体')
    return
  }
  saving.value = true
  try {
    if (editingId.value) {
      const body: Record<string, unknown> = {
        name: form.name.trim(),
        item_type: form.item_type,
        account_label: form.account_label || null,
        url: form.url || null,
      }
      if (form.secret) body.secret = form.secret
      if (form.note) body.note = form.note
      await api(`/vault/items/${editingId.value}`, { method: 'PATCH', body })
      ElMessage.success('保险库条目已更新')
    } else {
      await api('/vault/items', {
        method: 'POST',
        body: {
          name: form.name.trim(),
          item_type: form.item_type,
          account_label: form.account_label || null,
          url: form.url || null,
          secret: form.secret,
          note: form.note || null,
        },
      })
      ElMessage.success('保险库条目已创建')
    }
    form.secret = ''
    form.note = ''
    dialogVisible.value = false
    await load()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  } finally {
    saving.value = false
  }
}

async function remove(item: VaultItemPublic) {
  try {
    await ElMessageBox.confirm(`确认永久删除“${item.name}”？密文将被硬删除且不可恢复。`, '删除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    await api(`/vault/items/${item.id}`, { method: 'DELETE' })
    ElMessage.success('已删除')
    await load()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

function clearRevealPlaintext() {
  if (revealData.value) revealData.value = { ...revealData.value, secret: '', note: null }
  revealSecretVisible.value = false
  if (countdownTimer) {
    window.clearInterval(countdownTimer)
    countdownTimer = null
  }
}

function closeReveal() {
  clearRevealPlaintext()
  revealData.value = null
  revealVisible.value = false
}

async function reveal(item: VaultItemPublic) {
  try {
    const data = await api<VaultReveal>(`/vault/items/${item.id}/reveal`, { method: 'POST' })
    clearRevealPlaintext()
    revealData.value = data
    revealSecretVisible.value = false
    countdown.value = data.auto_hide_seconds || 30
    revealVisible.value = true
    if (countdownTimer) window.clearInterval(countdownTimer)
    countdownTimer = window.setInterval(() => {
      countdown.value -= 1
      if (countdown.value <= 0) {
        ElMessage.info('密钥已自动隐藏')
        closeReveal()
      }
    }, 1000)
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

async function copySecret(item: VaultItemPublic) {
  try {
    const data = await api<VaultReveal>(`/vault/items/${item.id}/reveal`, { method: 'POST' })
    await navigator.clipboard.writeText(data.secret)
    ElMessage.success('已复制，注意剪贴板安全')
    // Clear local reference immediately; the secret is never stored in app state.
    data.secret = ''
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

async function copyRevealed() {
  if (!revealData.value?.secret) return
  try {
    await navigator.clipboard.writeText(revealData.value.secret)
    ElMessage.success('已复制，注意剪贴板安全')
  } catch {
    ElMessage.warning('复制失败，请手动选择复制')
  }
}

function handleVisibility() {
  if (document.hidden) {
    clearRevealPlaintext()
    revealVisible.value = false
    revealData.value = null
  }
}

function onRevealDialogVisible(value: boolean) {
  if (!value) closeReveal()
}

function onFormClosed() {
  form.secret = ''
  form.note = ''
  showSecretInput.value = false
}

function openTag(item: VaultItemPublic) {
  tagTarget.value = item
  tagDialogVisible.value = true
}

onBeforeRouteLeave(() => {
  closeReveal()
})

onMounted(async () => {
  document.addEventListener('visibilitychange', handleVisibility)
  await Promise.all([load(), loadTags()])
})

onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', handleVisibility)
  closeReveal()
})
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h2>密钥保险库</h2>
      <el-button type="primary" @click="openCreate">新增密钥</el-button>
    </div>
    <el-alert type="warning" :closable="false" show-icon class="mb"
      title="名称、账号标签、URL 为公开元数据，请勿把密钥写在这些字段。查看或复制密钥需要先通过密码 + 动态码重新验证，明文仅内存展示并 30 秒自动隐藏。" />
    <div class="toolbar">
      <el-input v-model="query.q" placeholder="搜索名称/账号/URL（不含密钥）" clearable @keyup.enter="load" />
      <el-select v-model="query.item_type" placeholder="类型" clearable>
        <el-option v-for="(label, key) in ITEM_TYPE_LABELS" :key="key" :label="label" :value="key" />
      </el-select>
      <el-select v-model="query.tag_id" placeholder="标签" clearable>
        <el-option v-for="tag in tags" :key="tag.id" :label="tag.name" :value="tag.id" />
      </el-select>
      <el-checkbox v-model="query.favorite">仅收藏</el-checkbox>
      <el-button @click="page = 1; load()">查询</el-button>
    </div>
    <el-alert v-if="error" type="error" :title="error" show-icon class="mb">
      <template #default><el-button size="small" @click="load">重试</el-button></template>
    </el-alert>
    <el-card>
      <el-table v-loading="loading" :data="items" stripe>
        <el-table-column prop="name" label="名称" min-width="150" />
        <el-table-column label="类型" width="110"><template #default="{ row }">{{ ITEM_TYPE_LABELS[row.item_type] || row.item_type }}</template></el-table-column>
        <el-table-column prop="account_label" label="账号标签" width="160" />
        <el-table-column label="URL" min-width="140">
          <template #default="{ row }"><span class="hint">{{ row.url || '-' }}</span></template>
        </el-table-column>
        <el-table-column label="备注" width="80"><template #default="{ row }">{{ row.has_note ? '有' : '无' }}</template></el-table-column>
        <el-table-column prop="key_version" label="密钥版本" width="90" />
        <el-table-column label="最近查看" width="150"><template #default="{ row }">{{ formatDateTime(row.last_revealed_at) }}</template></el-table-column>
        <el-table-column label="操作" width="330" fixed="right">
          <template #default="{ row }">
            <FavoriteButton entity-type="vault_item" :entity-id="row.id" :favorite="row.is_favorite" @changed="(v) => (row.is_favorite = v)" />
            <el-button size="small" @click="reveal(row)">查看</el-button>
            <el-button size="small" @click="copySecret(row)">复制</el-button>
            <el-button size="small" @click="openEdit(row)">编辑</el-button>
            <el-button size="small" @click="openTag(row)">标签</el-button>
            <el-button size="small" type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="pagination-row">
        <el-pagination layout="prev, pager, next" :total="total" :page-size="pageSize" :current-page="page" @current-change="(p:number) => { page = p; load() }" />
      </div>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑保险库条目' : '新增保险库条目'" width="540px" @closed="onFormClosed">
      <el-form label-position="top" autocomplete="off">
        <div class="grid-row">
          <el-form-item label="名称"><el-input v-model="form.name" maxlength="120" autocomplete="off" /></el-form-item>
          <el-form-item label="类型">
            <el-select v-model="form.item_type" style="width: 100%">
              <el-option v-for="(label, key) in ITEM_TYPE_LABELS" :key="key" :label="label" :value="key" />
            </el-select>
          </el-form-item>
        </div>
        <div class="grid-row">
          <el-form-item label="账号标签（公开元数据）"><el-input v-model="form.account_label" maxlength="200" autocomplete="off" /></el-form-item>
          <el-form-item label="URL（公开元数据）"><el-input v-model="form.url" placeholder="https://..." autocomplete="off" /></el-form-item>
        </div>
        <el-form-item :label="editingId ? '密钥本体（留空表示不修改）' : '密钥本体'">
          <el-input
            v-model="form.secret"
            :type="showSecretInput ? 'text' : 'password'"
            show-password
            autocomplete="off"
            spellcheck="false"
            inputmode="text"
            :rows="4"
            :placeholder="editingId ? '留空保持不变' : 'API Key / 密码 / SSH 私钥 / 恢复码等'"
            @update:model-value="showSecretInput = false"
          />
        </el-form-item>
        <el-form-item :label="editingId ? '加密备注（留空表示不修改）' : '加密备注（可选）'">
          <el-input v-model="form.note" type="textarea" autocomplete="off" maxlength="5000" />
        </el-form-item>
        <p class="hint">密钥本体和备注将加密入库；保存/修改密钥或删除需要重新验证密码 + 动态码。</p>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog :model-value="revealVisible" title="密钥明文（仅内存显示）" width="560px" :close-on-click-modal="false" @update:model-value="onRevealDialogVisible">
      <template v-if="revealData">
        <el-alert type="warning" :closable="false" show-icon :title="`将在 ${countdown} 秒后自动隐藏；关闭弹窗、切换页面或隐藏窗口会立即清空。`" class="mb" />
        <div class="secret-box mono" data-testid="reveal-secret">
          {{ revealSecretVisible ? revealData.secret : '••••••••••••••••' }}
        </div>
        <p v-if="revealData.note" class="hint">加密备注：{{ revealData.note }}</p>
        <div class="row-gap">
          <el-button @click="revealSecretVisible = !revealSecretVisible">{{ revealSecretVisible ? '隐藏' : '显示' }}</el-button>
          <el-button type="primary" @click="copyRevealed">复制</el-button>
          <el-button @click="closeReveal">关闭并清空</el-button>
        </div>
        <p class="hint">已复制后请注意剪贴板安全，建议使用后自行清理。</p>
      </template>
    </el-dialog>

    <TagAssignDialog v-model="tagDialogVisible" entity-type="vault_item" :entity-id="tagTarget?.id || ''" :current="tagTarget?.tags || []" @saved="load" />
  </div>
</template>

<style scoped>
.mb { margin-bottom: 12px; }
.grid-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 8px; }
.secret-box {
  background: #f5f7fa;
  border: 1px solid #e4e7ed;
  border-radius: 6px;
  padding: 12px;
  white-space: pre-wrap;
  word-break: break-all;
  max-height: 240px;
  overflow: auto;
}
.row-gap { display: flex; gap: 8px; flex-wrap: wrap; margin: 10px 0; }
</style>
