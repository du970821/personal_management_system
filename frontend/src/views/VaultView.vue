<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorMessage, queryString } from '@/api/http'
import type { PageResult, Tag, VaultItemPublic, VaultReveal } from '@/api/types'
import { useDashboardStore } from '@/stores/dashboard'
import { useNewQuery } from '@/composables/useNewQuery'
import FavoriteButton from '@/components/FavoriteButton.vue'
import PageError from '@/components/PageError.vue'
import PageHeader from '@/components/PageHeader.vue'
import EmptyState from '@/components/EmptyState.vue'
import ListSkeleton from '@/components/ListSkeleton.vue'
import FilterBar from '@/components/FilterBar.vue'
import StatusPill from '@/components/StatusPill.vue'
import TagChip from '@/components/TagChip.vue'
import TagAssignDialog from '@/components/TagAssignDialog.vue'
import { useIsMobile } from '@/composables/useIsMobile'
import { copyText } from '@/utils/clipboard'
import { ITEM_TYPE_LABELS, formatDateTime } from '@/utils/format'

const dashboard = useDashboardStore()
const { isMobile } = useIsMobile()

const items = ref<VaultItemPublic[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const loaded = ref(false)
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
const copyFailed = ref(false)
const countdown = ref(30)
const secretTextarea = ref<HTMLTextAreaElement | null>(null)
let countdownTimer: number | null = null

const tagDialogVisible = ref(false)
const tagTarget = ref<VaultItemPublic | null>(null)

const hasFilters = computed(
  () => !!query.q.trim() || !!query.item_type || !!query.tag_id || query.favorite,
)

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
  query.item_type = ''
  query.tag_id = ''
  query.favorite = false
  search()
}

function openCreate() {
  editingId.value = null
  Object.assign(form, {
    name: '',
    item_type: 'api_key',
    account_label: '',
    url: '',
    secret: '',
    note: '',
  })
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
    void dashboard.refresh(true)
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
    void dashboard.refresh(true)
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

function stopCountdown() {
  if (countdownTimer) {
    window.clearInterval(countdownTimer)
    countdownTimer = null
  }
}

function clearRevealPlaintext() {
  if (revealData.value) revealData.value = { ...revealData.value, secret: '', note: null }
  revealSecretVisible.value = false
  copyFailed.value = false
  stopCountdown()
}

function closeReveal() {
  clearRevealPlaintext()
  revealData.value = null
  revealVisible.value = false
}

function startCountdown(seconds: number) {
  stopCountdown()
  countdown.value = seconds
  countdownTimer = window.setInterval(() => {
    countdown.value -= 1
    if (countdown.value <= 0) {
      ElMessage.info('密钥已自动隐藏')
      closeReveal()
    }
  }, 1000)
}

async function showManualPlaintext() {
  revealSecretVisible.value = true
  await nextTick()
  secretTextarea.value?.focus()
  secretTextarea.value?.select()
}

async function openRevealWithData(data: VaultReveal, manual: boolean) {
  clearRevealPlaintext()
  revealData.value = data
  revealSecretVisible.value = false
  copyFailed.value = manual
  revealVisible.value = true
  startCountdown(data.auto_hide_seconds || 30)
  if (manual) await showManualPlaintext()
}

async function reveal(item: VaultItemPublic) {
  try {
    const data = await api<VaultReveal>(`/vault/items/${item.id}/reveal`, { method: 'POST' })
    await openRevealWithData(data, false)
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

async function copySecret(item: VaultItemPublic) {
  try {
    const data = await api<VaultReveal>(`/vault/items/${item.id}/reveal`, { method: 'POST' })
    const ok = await copyText(data.secret)
    if (ok) {
      data.secret = ''
      ElMessage.success('已复制，注意剪贴板安全')
      return
    }
    await openRevealWithData(data, true)
    ElMessage.warning('复制失败，请选择上方明文手动复制')
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

async function copyRevealed() {
  if (!revealData.value?.secret) {
    ElMessage.warning('明文已隐藏，请重新查看')
    return
  }
  const ok = await copyText(revealData.value.secret)
  if (ok) {
    ElMessage.success('已复制，注意剪贴板安全')
    closeReveal()
  } else {
    copyFailed.value = true
    await showManualPlaintext()
    ElMessage.warning('复制失败，请选择上方明文手动复制')
  }
}

function handleVisibility() {
  if (document.hidden) {
    closeReveal()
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

useNewQuery(openCreate)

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
    <PageHeader title="密钥保险库" description="查看或复制密钥需要重新输入当前密码，授权 5 分钟内有效；明文仅内存展示并 30 秒自动隐藏。">
      <el-button class="btn--tonal" @click="openCreate">新增密钥</el-button>
    </PageHeader>
    <el-alert
      type="warning"
      :closable="false"
      show-icon
      title="名称、账号标签、URL 为公开元数据，请勿把密钥写在这些字段。密钥本体与加密备注使用 AES-256-GCM 信封加密存储。"
    />
    <FilterBar label="筛选保险库">
      <el-input v-model="query.q" placeholder="搜索名称/账号/URL（不含密钥）" clearable aria-label="搜索保险库" @keyup.enter="search" />
      <el-select v-model="query.item_type" placeholder="类型" clearable aria-label="类型筛选">
        <el-option v-for="(label, key) in ITEM_TYPE_LABELS" :key="key" :label="label" :value="key" />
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
            <el-table-column prop="name" label="名称" min-width="130" />
            <el-table-column label="类型" width="100">
              <template #default="{ row }">
                <StatusPill tone="info" :label="ITEM_TYPE_LABELS[row.item_type] || row.item_type" />
              </template>
            </el-table-column>
            <el-table-column prop="account_label" label="账号标签" min-width="120" />
            <el-table-column label="URL" min-width="110">
              <template #default="{ row }"><span class="hint">{{ row.url || '-' }}</span></template>
            </el-table-column>
            <el-table-column label="备注" width="64">
              <template #default="{ row }">{{ row.has_note ? '有' : '无' }}</template>
            </el-table-column>
            <el-table-column prop="key_version" label="密钥版本" class-name="numeric-cell" width="88" />
            <el-table-column label="最近查看" class-name="numeric-cell" width="150">
              <template #default="{ row }">{{ formatDateTime(row.last_revealed_at) }}</template>
            </el-table-column>
            <el-table-column label="标签" min-width="110">
              <template #default="{ row }">
                <TagChip v-for="tag in row.tags" :key="tag.id" :name="tag.name" :color="tag.color" />
              </template>
            </el-table-column>
            <el-table-column label="操作" width="350">
              <template #default="{ row }">
                <div class="row-actions">
                  <FavoriteButton entity-type="vault_item" :entity-id="row.id" :favorite="row.is_favorite" @changed="(v) => (row.is_favorite = v)" />
                  <el-button size="small" @click="reveal(row)">查看</el-button>
                  <el-button size="small" @click="copySecret(row)">复制</el-button>
                  <el-button size="small" @click="openEdit(row)">编辑</el-button>
                  <el-button size="small" @click="openTag(row)">标签</el-button>
                  <el-button size="small" type="danger" @click="remove(row)">删除</el-button>
                </div>
              </template>
            </el-table-column>
            <template #empty>
              <EmptyState
                :title="hasFilters ? '没有符合条件的记录' : '还没有保险库条目'"
                :description="hasFilters ? '试试调整筛选条件或清空筛选。' : '安全保存 API Key、账号密码、SSH 私钥与恢复码。'"
                icon="lock"
              >
                <el-button v-if="hasFilters" @click="resetFilters">清空筛选</el-button>
                <el-button v-else class="btn--tonal" @click="openCreate">添加第一个密钥</el-button>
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

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑保险库条目' : '新增保险库条目'" width="560px" @closed="onFormClosed">
      <el-form label-position="top" autocomplete="off">
        <section class="form-section">
          <h4 class="form-section-title">公开元数据</h4>
          <p class="form-section-help">名称、账号标签、URL 会以明文保存，请勿填写密钥。</p>
          <div class="form-grid">
            <el-form-item label="名称"><el-input v-model="form.name" maxlength="120" autocomplete="off" /></el-form-item>
            <el-form-item label="类型">
              <el-select v-model="form.item_type" class="w-100">
                <el-option v-for="(label, key) in ITEM_TYPE_LABELS" :key="key" :label="label" :value="key" />
              </el-select>
            </el-form-item>
            <el-form-item label="账号标签（公开元数据）"><el-input v-model="form.account_label" maxlength="200" autocomplete="off" /></el-form-item>
            <el-form-item label="URL（公开元数据）"><el-input v-model="form.url" placeholder="https://..." autocomplete="off" /></el-form-item>
          </div>
        </section>
        <section class="form-section">
          <h4 class="form-section-title">加密内容</h4>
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
          <p class="hint">密钥本体和备注将加密入库；保存/修改密钥或删除时需要重新输入当前密码。</p>
        </section>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog
      :model-value="revealVisible"
      title="密钥明文（仅内存显示）"
      :width="isMobile ? 'calc(100vw - 24px)' : '580px'"
      :close-on-click-modal="false"
      @update:model-value="onRevealDialogVisible"
    >
      <template v-if="revealData">
        <el-alert type="warning" :closable="false" show-icon :title="`将在 ${countdown} 秒后自动隐藏；关闭弹窗、切换页面或隐藏窗口会立即清空。`" class="mb" />
        <el-alert v-if="copyFailed" type="error" :closable="false" show-icon class="mb" title="复制失败，请选择上方明文手动复制。" />
        <textarea
          v-if="revealSecretVisible"
          ref="secretTextarea"
          class="secret-box mono"
          :value="revealData.secret"
          readonly
          spellcheck="false"
          aria-label="密钥明文"
          data-testid="reveal-secret"
        ></textarea>
        <div v-else class="secret-box mono" data-testid="reveal-secret" aria-label="密钥明文（已掩码）">••••••••••••••••</div>
        <p v-if="revealData.note" class="hint">加密备注：{{ revealData.note }}</p>
        <div class="row-actions reveal-actions">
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
.secret-box {
  display: block;
  width: 100%;
  min-height: 150px;
  max-height: 260px;
  resize: vertical;
  background: var(--pms-secret-bg);
  border: 1px solid var(--pms-control-border);
  border-radius: var(--pms-radius-control);
  padding: 12px;
  white-space: pre-wrap;
  word-break: break-all;
  overflow: auto;
  color: var(--pms-text);
  font-size: var(--pms-fs-13);
  line-height: 1.6;
}

.reveal-actions {
  margin: 12px 0;
}
</style>
