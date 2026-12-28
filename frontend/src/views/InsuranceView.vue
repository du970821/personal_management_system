<script setup lang="ts">
import PageHeader from '@/components/PageHeader.vue'
import PageError from '@/components/PageError.vue'
import { useIsMobile } from '@/composables/useIsMobile'
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorMessage, queryString } from '@/api/http'
import type { InsurancePolicy, PageResult, Tag } from '@/api/types'
import FavoriteButton from '@/components/FavoriteButton.vue'
import TagAssignDialog from '@/components/TagAssignDialog.vue'
import { formatMoney, parseRemindDays } from '@/utils/format'

const { isMobile } = useIsMobile()

const items = ref<InsurancePolicy[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const error = ref('')
const tags = ref<Tag[]>([])
const query = reactive({ q: '', favorite: false, tag_id: '' })
const dialogVisible = ref(false)
const editingId = ref<string | null>(null)
const saving = ref(false)
const form = reactive({
  name: '', insurer: '', coverage_type: '', expires_on: '', location: '', note: '',
  reminders_enabled: true, remind_days: '7,1,0', premium: '', currency: 'CNY',
})
const tagDialogVisible = ref(false)
const tagTarget = ref<InsurancePolicy | null>(null)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await api<PageResult<InsurancePolicy>>(
      '/insurance-policies' +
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
  Object.assign(form, { name: '', insurer: '', coverage_type: '', expires_on: '', location: '', note: '', reminders_enabled: true, remind_days: '7,1,0', premium: '', currency: 'CNY' })
  dialogVisible.value = true
}

function openEdit(p: InsurancePolicy) {
  editingId.value = p.id
  Object.assign(form, {
    name: p.name, insurer: p.insurer || '', coverage_type: p.coverage_type || '', expires_on: p.expires_on || '',
    location: p.location || '', note: p.note || '', reminders_enabled: p.reminders_enabled,
    remind_days: (p.remind_days || []).join(','), premium: p.premium || '', currency: p.currency,
  })
  dialogVisible.value = true
}

async function save() {
  if (!form.name.trim()) {
    ElMessage.warning('请输入保险名称')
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
      insurer: form.insurer || null,
      coverage_type: form.coverage_type || null,
      expires_on: form.expires_on || null,
      location: form.location || null,
      note: form.note || null,
      reminders_enabled: form.reminders_enabled,
      remind_days: remindDays,
      premium: form.premium === '' ? null : form.premium,
      currency: form.currency,
    }
    if (editingId.value) {
      await api(`/insurance-policies/${editingId.value}`, { method: 'PATCH', body })
      ElMessage.success('保险已更新')
    } else {
      await api('/insurance-policies', { method: 'POST', body })
      ElMessage.success('保险已创建')
    }
    dialogVisible.value = false
    await load()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  } finally {
    saving.value = false
  }
}

async function remove(p: InsurancePolicy) {
  try {
    await ElMessageBox.confirm(`确认删除保险“${p.name}”？`, '删除确认', { type: 'warning' })
  } catch {
    return
  }
  try {
    await api(`/insurance-policies/${p.id}`, { method: 'DELETE' })
    await load()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

function openTag(p: InsurancePolicy) {
  tagTarget.value = p
  tagDialogVisible.value = true
}

onMounted(async () => {
  await Promise.all([load(), loadTags()])
})
</script>

<template>
  <div class="page">
    <PageHeader title="保险" description="记录保单、保费与到期信息">
  <el-button type="primary" @click="openCreate">新增保险</el-button>
    </PageHeader>
    <p class="hint">不保存保单号和扫描件；保单号等敏感信息请使用密钥保险库。</p>
    <div class="toolbar">
      <el-input v-model="query.q" placeholder="搜索名称/机构/备注" clearable @keyup.enter="load" />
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
          <el-table-column prop="name" label="名称" min-width="150" />
          <el-table-column prop="insurer" label="保险机构" width="140" />
          <el-table-column prop="coverage_type" label="险种" width="110" />
          <el-table-column prop="expires_on" label="到期日" width="120" />
          <el-table-column label="保费" class-name="numeric-cell" width="120"><template #default="{ row }">{{ formatMoney(row.premium, row.currency) }}</template></el-table-column>
          <el-table-column prop="location" label="存放位置" width="110" />
          <el-table-column label="操作" width="240" :fixed="isMobile ? false : 'right'">
            <template #default="{ row }">
              <FavoriteButton entity-type="insurance" :entity-id="row.id" :favorite="row.is_favorite" @changed="(v) => (row.is_favorite = v)" />
              <el-button size="small" @click="openEdit(row)">编辑</el-button>
              <el-button size="small" @click="openTag(row)">标签</el-button>
              <el-button size="small" type="danger" @click="remove(row)">删除</el-button>
            </template>
          </el-table-column>
                  <template #empty><el-empty description="暂无保险" :image-size="72" /></template>
        </el-table>
      </div>
      <div class="table-scroll-hint">左右滑动查看全部列</div>
      <div class="pagination-row">
        <el-pagination layout="prev, pager, next" :total="total" :page-size="pageSize" :current-page="page" @current-change="(p:number) => { page = p; load() }" />
      </div>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑保险' : '新增保险'" width="560px">
      <el-form label-position="top">
        <div class="form-grid">
          <el-form-item label="名称"><el-input v-model="form.name" maxlength="120" /></el-form-item>
          <el-form-item label="保险机构"><el-input v-model="form.insurer" maxlength="120" /></el-form-item>
          <el-form-item label="险种"><el-input v-model="form.coverage_type" maxlength="120" /></el-form-item>
        </div>
        <div class="form-grid">
          <el-form-item label="到期日"><el-date-picker v-model="form.expires_on" type="date" value-format="YYYY-MM-DD" style="width: 100%" /></el-form-item>
          <el-form-item label="保费"><el-input v-model="form.premium" /></el-form-item>
          <el-form-item label="币种"><el-input v-model="form.currency" maxlength="3" /></el-form-item>
          <el-form-item label="存放位置"><el-input v-model="form.location" maxlength="200" /></el-form-item>
        </div>
        <div class="form-grid">
          <el-form-item label="启用到期提醒"><el-switch v-model="form.reminders_enabled" /></el-form-item>
          <el-form-item label="提前天数"><el-input v-model="form.remind_days" placeholder="7,1,0" /></el-form-item>
        </div>
        <el-form-item label="备注"><el-input v-model="form.note" type="textarea" maxlength="5000" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <TagAssignDialog v-model="tagDialogVisible" entity-type="insurance" :entity-id="tagTarget?.id || ''" :current="tagTarget?.tags || []" @saved="load" />
  </div>
</template>

