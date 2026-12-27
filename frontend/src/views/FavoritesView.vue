<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api, errorMessage, queryString } from '@/api/http'
import type { FavoriteItem, PageResult } from '@/api/types'
import { ENTITY_TYPE_LABELS, formatDateTime } from '@/utils/format'

const router = useRouter()
const items = ref<FavoriteItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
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
    <div class="page-header">
      <h2>收藏</h2>
    </div>
    <div class="toolbar">
      <el-select v-model="entityType" placeholder="类型" clearable @change="page = 1; load()">
        <el-option v-for="(label, key) in ENTITY_TYPE_LABELS" :key="key" :label="label" :value="key" />
      </el-select>
    </div>
    <el-alert v-if="error" type="error" :title="error" show-icon class="mb">
      <template #default><el-button size="small" @click="load">重试</el-button></template>
    </el-alert>
    <el-card>
      <el-empty v-if="!loading && items.length === 0" description="暂无收藏" />
      <div v-for="item in items" :key="item.entity_type + item.entity_id" class="fav-row">
        <div>
          <el-tag size="small">{{ ENTITY_TYPE_LABELS[item.entity_type] || item.entity_type }}</el-tag>
          <router-link :to="item.link" class="fav-title">{{ item.title }}</router-link>
          <span class="hint">{{ item.subtitle }}</span>
          <div class="hint">{{ formatDateTime(item.created_at) }}</div>
        </div>
        <div>
          <el-button size="small" @click="router.push(item.link)">查看</el-button>
          <el-button size="small" type="danger" @click="remove(item)">取消收藏</el-button>
        </div>
      </div>
      <div class="pagination-row">
        <el-pagination layout="prev, pager, next" :total="total" :page-size="pageSize" :current-page="page" @current-change="(p:number) => { page = p; load() }" />
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.mb { margin-bottom: 12px; }
.fav-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 10px 0; border-bottom: 1px solid #f0f2f5; flex-wrap: wrap; }
.fav-title { font-weight: 600; margin: 0 8px; color: #303133; text-decoration: none; }
.fav-title:hover { color: #409eff; }
</style>
