<script setup lang="ts">
import PageHeader from '@/components/PageHeader.vue'
import PageError from '@/components/PageError.vue'
import { onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, errorMessage, queryString } from '@/api/http'
import type { PageResult, SearchResult, Tag } from '@/api/types'
import FavoriteButton from '@/components/FavoriteButton.vue'
import TagAssignDialog from '@/components/TagAssignDialog.vue'
import { ENTITY_TYPE_LABELS, formatDateTime } from '@/utils/format'
import { highlightParts } from '@/utils/highlight'

const route = useRoute()
const router = useRouter()
const items = ref<SearchResult[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const error = ref('')
const tags = ref<Tag[]>([])
const filter = reactive({ q: '', types: [] as string[], tag_id: '', favorite: false })
const tagDialogVisible = ref(false)
const tagTarget = ref<SearchResult | null>(null)

const typeOptions = Object.entries(ENTITY_TYPE_LABELS).map(([key, label]) => ({ key, label }))

async function search() {
  filter.q = typeof route.query.q === 'string' ? route.query.q.trim() : ''
  if (!filter.q) {
    items.value = []
    total.value = 0
    return
  }
  loading.value = true
  error.value = ''
  try {
    const data = await api<PageResult<SearchResult>>(
      '/search' +
        queryString({
          q: filter.q,
          types: filter.types.length ? filter.types.join(',') : '',
          tag_id: filter.tag_id,
          favorite: filter.favorite ? 'true' : '',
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

watch(
  () => route.query.q,
  () => {
    page.value = 1
    void search()
  },
)

watch(
  () => [filter.types.join(','), filter.tag_id, filter.favorite],
  () => {
    page.value = 1
    void search()
  },
)

function applySearch() {
  const q = filter.q.trim()
  if (!q) return
  void router.push({ path: '/search', query: { q } })
}

function clearFilters() {
  filter.types = []
  filter.tag_id = ''
  filter.favorite = false
}

function openTag(item: SearchResult) {
  tagTarget.value = item
  tagDialogVisible.value = true
}

onMounted(async () => {
  try {
    tags.value = (await api<{ items: Tag[] }>('/tags')).items
  } catch {
    tags.value = []
  }
  await search()
})
</script>

<template>
  <div class="page">
    <PageHeader title="全局搜索" description="跨业务数据搜索（保险库仅匹配公开元数据）" />
    <div class="toolbar">
      <el-input v-model="filter.q" placeholder="搜索名称/备注（保险库仅搜索公开元数据）" clearable @keyup.enter="applySearch" />
      <el-button type="primary" @click="applySearch">搜索</el-button>
      <el-button @click="clearFilters">清除筛选</el-button>
    </div>
    <el-card class="mb">
      <div class="chips">
        <el-checkbox-group v-model="filter.types">
          <el-checkbox-button v-for="opt in typeOptions" :key="opt.key" :value="opt.key">{{ opt.label }}</el-checkbox-button>
        </el-checkbox-group>
      </div>
      <div class="toolbar">
        <el-select v-model="filter.tag_id" placeholder="标签" clearable>
          <el-option v-for="tag in tags" :key="tag.id" :label="tag.name" :value="tag.id" />
        </el-select>
        <el-checkbox v-model="filter.favorite">仅收藏</el-checkbox>
      </div>
    </el-card>
    <PageError :message="error" @retry="search" />
    <el-empty v-if="!filter.q" description="请输入关键词开始搜索" />
    <el-card v-else v-loading="loading">
      <el-empty v-if="!loading && items.length === 0" description="没有找到匹配结果">
        <el-button @click="clearFilters">清除筛选</el-button>
      </el-empty>
      <div v-for="item in items" :key="item.entity_type + item.entity_id" class="result-row">
        <div class="result-main">
          <el-tag size="small">{{ ENTITY_TYPE_LABELS[item.entity_type] || item.entity_type }}</el-tag>
          <el-tag v-if="item.entity_type === 'vault_item'" size="small" type="warning" effect="plain">仅元数据</el-tag>
          <router-link :to="item.link" class="result-title">
            <template v-for="(part, idx) in highlightParts(item.title, filter.q)" :key="idx">
              <mark v-if="part.match" class="hl">{{ part.text }}</mark>
              <span v-else>{{ part.text }}</span>
            </template>
          </router-link>
          <span class="hint">
            <template v-for="(part, idx) in highlightParts(item.subtitle, filter.q)" :key="idx">
              <mark v-if="part.match" class="hl">{{ part.text }}</mark>
              <span v-else>{{ part.text }}</span>
            </template>
          </span>
          <div class="result-meta">
            <el-tag v-for="tag in item.tags" :key="tag.id" size="small" effect="plain" :color="tag.color">{{ tag.name }}</el-tag>
            <span class="hint">{{ formatDateTime(item.updated_at) }}</span>
          </div>
        </div>
        <div class="result-actions">
          <FavoriteButton :entity-type="item.entity_type" :entity-id="item.entity_id" :favorite="item.is_favorite" @changed="(v) => (item.is_favorite = v)" />
          <el-button size="small" @click="openTag(item)">标签</el-button>
        </div>
      </div>
      <div class="pagination-row">
        <el-pagination layout="prev, pager, next" :total="total" :page-size="pageSize" :current-page="page" @current-change="(p:number) => { page = p; search() }" />
      </div>
    </el-card>
    <TagAssignDialog v-model="tagDialogVisible" :entity-type="tagTarget?.entity_type || 'brand'" :entity-id="tagTarget?.entity_id || ''" :current="tagTarget?.tags || []" @saved="search" />
  </div>
</template>

<style scoped>
.chips {
  margin-bottom: 8px;
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.chips :deep(.el-checkbox-group) {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.result-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px solid var(--pms-border);
  flex-wrap: wrap;
}

.result-row:last-of-type {
  border-bottom: 0;
}

.result-main {
  min-width: 0;
  flex: 1 1 240px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.result-title {
  font-weight: 600;
  color: var(--pms-text);
  text-decoration: none;
  overflow-wrap: anywhere;
}

.result-title:hover {
  color: var(--pms-primary);
}

.result-meta {
  width: 100%;
  display: flex;
  gap: 6px;
  align-items: center;
  flex-wrap: wrap;
}

.result-actions {
  display: flex;
  gap: 6px;
  align-items: center;
  flex-wrap: wrap;
}

.hl {
  background: var(--pms-primary-soft);
  color: var(--pms-primary-hover);
  border-radius: 4px;
  padding: 0 2px;
}
</style>
