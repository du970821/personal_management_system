<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api, errorMessage, queryString } from '@/api/http'
import type { FavoriteItem, PageResult } from '@/api/types'
import PageHeader from '@/components/PageHeader.vue'
import PageError from '@/components/PageError.vue'
import EmptyState from '@/components/EmptyState.vue'
import ListSkeleton from '@/components/ListSkeleton.vue'
import FilterBar from '@/components/FilterBar.vue'
import StatusPill from '@/components/StatusPill.vue'
import { ENTITY_TYPE_LABELS, formatDateTime } from '@/utils/format'

const router = useRouter()
const items = ref<FavoriteItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const loaded = ref(false)
const error = ref('')
const entityType = ref('')

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await api<PageResult<FavoriteItem>>(
      '/favorites' + queryString({ entity_type: entityType.value, page: page.value, page_size: pageSize }),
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

async function remove(item: FavoriteItem) {
  try {
    await api<void>(`/favorites/${item.entity_type}/${item.entity_id}`, { method: 'DELETE' })
    ElMessage.success('已取消收藏')
    await load()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <PageHeader title="收藏" description="在各业务类型中收藏的条目" />
    <FilterBar label="筛选收藏">
      <el-select v-model="entityType" placeholder="类型" clearable @change="page = 1; load()">
        <el-option v-for="(label, key) in ENTITY_TYPE_LABELS" :key="key" :label="label" :value="key" />
      </el-select>
    </FilterBar>
    <PageError :message="error" @retry="load" />
    <el-card>
      <ListSkeleton v-if="loading && !loaded" :rows="4" />
      <template v-else>
        <EmptyState
          v-if="items.length === 0"
          title="暂无收藏"
          description="在任意业务页面点击星标即可收藏，方便快速访问。"
          icon="star"
        >
          <el-button class="btn--tonal" @click="router.push('/search')">去搜索</el-button>
          <el-button @click="router.push('/')">返回首页</el-button>
        </EmptyState>
        <div v-for="item in items" :key="item.entity_type + item.entity_id" class="fav-row">
          <div class="fav-main">
            <StatusPill tone="info" :label="ENTITY_TYPE_LABELS[item.entity_type] || item.entity_type" />
            <router-link :to="item.link" class="fav-title">{{ item.title }}</router-link>
            <span class="hint">{{ item.subtitle }}</span>
            <div class="hint">{{ formatDateTime(item.created_at) }}</div>
          </div>
          <div class="row-actions">
            <el-button size="small" @click="router.push(item.link)">查看</el-button>
            <el-button size="small" type="danger" @click="remove(item)">取消收藏</el-button>
          </div>
        </div>
        <div class="pagination-row">
          <el-pagination layout="prev, pager, next" :total="total" :page-size="pageSize" :current-page="page" @current-change="(p:number) => { page = p; load() }" />
        </div>
      </template>
    </el-card>
  </div>
</template>

<style scoped>
.fav-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px solid var(--pms-line);
  flex-wrap: wrap;
}

.fav-row:last-of-type {
  border-bottom: 0;
}

.fav-main {
  min-width: 0;
  flex: 1 1 240px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.fav-title {
  font-weight: 600;
  color: var(--pms-text);
  text-decoration: none;
}

.fav-title:hover {
  color: var(--pms-action-ink);
}
</style>
