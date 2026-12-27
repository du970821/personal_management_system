<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, errorMessage } from '@/api/http'
import type { Dashboard } from '@/api/types'
import { daysLabel, formatDateTime } from '@/utils/format'

const router = useRouter()
const data = ref<Dashboard | null>(null)
const loading = ref(false)
const error = ref('')

const countCards = [
  { key: 'brands', label: '品牌数', link: '/wardrobe' },
  { key: 'purchases', label: '购买数', link: '/purchases' },
  { key: 'wishlist', label: '愿望单', link: '/wishlist' },
  { key: 'active_subscriptions', label: '活跃订阅', link: '/subscriptions' },
  { key: 'assets', label: '设备', link: '/assets' },
  { key: 'documents', label: '证件', link: '/documents' },
  { key: 'insurance_policies', label: '保险', link: '/insurance' },
  { key: 'vault_items', label: '保险库条目', link: '/vault' },
  { key: 'open_todos', label: '开放待办', link: '/todos' },
  { key: 'unread_notifications', label: '未读通知', link: '/notifications' },
]

async function load() {
  loading.value = true
  error.value = ''
  try {
    data.value = await api<Dashboard>('/dashboard?days=30')
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h2>仪表盘</h2>
      <div>
        <el-button @click="router.push('/purchases')">新增购买</el-button>
        <el-button @click="router.push('/subscriptions')">新增订阅</el-button>
        <el-button @click="router.push('/todos')">新增待办</el-button>
        <el-button @click="router.push('/vault')">保险库</el-button>
      </div>
    </div>
    <el-alert v-if="error" type="error" :title="error" show-icon class="mb">
      <template #default><el-button size="small" @click="load">重试</el-button></template>
    </el-alert>
    <el-skeleton v-if="loading && !data" :rows="6" animated />
    <template v-else-if="data">
      <div class="cards">
        <el-card v-for="card in countCards" :key="card.key" shadow="hover" class="count-card" @click="router.push(card.link)">
          <div class="count-value">{{ data.counts[card.key] ?? 0 }}</div>
          <div class="count-label">{{ card.label }}</div>
        </el-card>
      </div>
      <el-card class="section-card">
        <template #header><strong>即将到来（30 天内及逾期）</strong></template>
        <el-empty v-if="data.upcoming.length === 0" description="暂无即将到期或待办事项" />
        <div v-else class="table-wrap">
          <el-table :data="data.upcoming" stripe>
            <el-table-column prop="title" label="事项" min-width="180" />
            <el-table-column prop="date" label="日期" width="120" />
            <el-table-column label="剩余" width="120">
              <template #default="{ row }">
                <span :class="row.days_until < 0 ? 'danger-text' : row.days_until <= 3 ? 'warn-text' : 'ok-text'">
                  {{ daysLabel(row.days_until) }}
                </span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="100">
              <template #default="{ row }">
                <el-button size="small" @click="router.push(row.link)">查看</el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </el-card>
      <el-card class="section-card">
        <template #header><strong>最近动态</strong></template>
        <el-empty v-if="data.recent.length === 0" description="暂无最近记录" />
        <el-list v-else>
          <div v-for="item in data.recent" :key="item.type + item.id" class="recent-item" @click="router.push(item.link)">
            <span>{{ item.type === 'purchase' ? '购买' : '通知' }} · {{ item.title }}</span>
            <span class="hint">{{ formatDateTime(item.date) }}</span>
          </div>
        </el-list>
      </el-card>
    </template>
  </div>
</template>

<style scoped>
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}
.count-card {
  cursor: pointer;
}
.count-value {
  font-size: 26px;
  font-weight: 600;
  color: #409eff;
}
.count-label {
  color: #606266;
  margin-top: 4px;
}
.section-card {
  margin-bottom: 16px;
}
.recent-item {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 0;
  border-bottom: 1px solid #f0f2f5;
  cursor: pointer;
  flex-wrap: wrap;
}
.mb {
  margin-bottom: 12px;
}
</style>
