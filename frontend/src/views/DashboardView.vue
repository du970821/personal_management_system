<script setup lang="ts">
import PageHeader from '@/components/PageHeader.vue'
import PageError from '@/components/PageError.vue'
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
    <PageHeader title="仪表盘" description="近期概览与即将到期事项">
      <el-button @click="router.push('/purchases')">新增购买</el-button>
      <el-button @click="router.push('/subscriptions')">新增订阅</el-button>
      <el-button @click="router.push('/todos')">新增待办</el-button>
      <el-button type="primary" @click="router.push('/vault')">保险库</el-button>
    </PageHeader>
    <PageError :message="error" @retry="load" />
    <el-skeleton v-if="loading && !data" :rows="6" animated />
    <template v-else-if="data">
      <div class="cards">
        <router-link v-for="card in countCards" :key="card.key" :to="card.link" class="count-card">
          <span class="count-value">{{ data.counts[card.key] ?? 0 }}</span>
          <span class="count-label">{{ card.label }}</span>
        </router-link>
      </div>
      <el-card class="section-card">
        <template #header><span class="section-title">即将到来（30 天内及逾期）</span></template>
        <el-empty v-if="data.upcoming.length === 0" description="暂无即将到期或待办事项" :image-size="80">
          <div class="empty-actions">
            <el-button type="primary" @click="router.push('/subscriptions')">新增订阅</el-button>
            <el-button @click="router.push('/todos')">新增待办</el-button>
          </div>
        </el-empty>
        <div v-else class="table-wrap">
          <el-table :data="data.upcoming" stripe>
            <el-table-column prop="title" label="事项" min-width="180" />
            <el-table-column prop="date" label="日期" class-name="numeric-cell" width="120" />
            <el-table-column label="剩余" class-name="numeric-cell" width="120">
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
        <div v-if="data.upcoming.length" class="table-scroll-hint">左右滑动查看全部列</div>
      </el-card>
      <el-card class="section-card">
        <template #header><span class="section-title">最近动态</span></template>
        <el-empty v-if="data.recent.length === 0" description="暂无最近记录" :image-size="80">
          <div class="empty-actions">
            <el-button type="primary" @click="router.push('/purchases')">记录第一笔购买</el-button>
            <el-button @click="router.push('/vault')">打开保险库</el-button>
          </div>
        </el-empty>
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
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 16px;
}

.count-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 18px 20px;
  background: var(--pms-surface);
  border: 1px solid var(--pms-border);
  border-radius: var(--pms-radius-card);
  box-shadow: var(--pms-shadow-sm);
  color: var(--pms-text);
  text-decoration: none;
  transition: box-shadow 0.15s ease, border-color 0.15s ease;
}

.count-card:hover {
  border-color: var(--pms-primary);
  box-shadow: var(--pms-shadow-md);
  color: var(--pms-text);
  text-decoration: none;
}

.count-value {
  font-size: 28px;
  line-height: 1.2;
  font-weight: 600;
  color: var(--pms-primary);
  font-variant-numeric: tabular-nums;
}

.count-label {
  color: var(--pms-text-secondary);
}

.section-card {
  margin-bottom: 0;
}

.recent-item {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 0;
  border-bottom: 1px solid var(--pms-border);
  cursor: pointer;
  flex-wrap: wrap;
}

.recent-item:hover {
  color: var(--pms-primary);
}
</style>
