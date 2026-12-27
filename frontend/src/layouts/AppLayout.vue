<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { useNotificationsStore } from '@/stores/notifications'
import { errorMessage } from '@/api/http'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const notifications = useNotificationsStore()

const drawerOpen = ref(false)
const searchText = ref(typeof route.query.q === 'string' ? route.query.q : '')
let searchTimer: number | null = null

const navItems = [
  { path: '/', label: '仪表盘' },
  { path: '/wardrobe', label: '品牌与尺码' },
  { path: '/purchases', label: '购买记录' },
  { path: '/wishlist', label: '愿望单' },
  { path: '/subscriptions', label: '订阅与续费' },
  { path: '/assets', label: '设备与保修' },
  { path: '/documents', label: '证件' },
  { path: '/insurance', label: '保险' },
  { path: '/vault', label: '密钥保险库' },
  { path: '/todos', label: '待办' },
  { path: '/search', label: '全局搜索' },
  { path: '/favorites', label: '收藏' },
  { path: '/notifications', label: '通知与提醒' },
  { path: '/settings', label: '设置' },
]

const activePath = computed(() => {
  if (route.path.startsWith('/search')) return '/search'
  return route.path
})

function navigate(path: string) {
  drawerOpen.value = false
  void router.push(path)
}

function submitSearch() {
  const q = searchText.value.trim()
  if (!q) {
    ElMessage.warning('请输入搜索关键词')
    return
  }
  drawerOpen.value = false
  void router.push({ path: '/search', query: { q } })
}

watch(searchText, (value) => {
  if (route.path === '/search') return
  if (searchTimer) window.clearTimeout(searchTimer)
  const q = value.trim()
  if (!q) return
  searchTimer = window.setTimeout(() => {
    void router.push({ path: '/search', query: { q } })
  }, 300)
})

watch(
  () => route.query.q,
  (q) => {
    if (route.path === '/search' && typeof q === 'string') searchText.value = q
  },
)

async function logout() {
  try {
    await auth.logout()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  } finally {
    notifications.stopPolling()
    await router.push('/login')
  }
}

function onFocus() {
  void notifications.refreshUnread()
}

onMounted(() => {
  notifications.startPolling()
  window.addEventListener('focus', onFocus)
})

onBeforeUnmount(() => {
  notifications.stopPolling()
  window.removeEventListener('focus', onFocus)
  if (searchTimer) window.clearTimeout(searchTimer)
})
</script>

<template>
  <div class="layout">
    <aside class="sidebar" aria-label="主导航">
      <div class="brand">个人管理系统</div>
      <el-menu :default-active="activePath" background-color="#1f2d3d" text-color="#d8dee9" active-text-color="#409eff" @select="navigate">
        <el-menu-item v-for="item in navItems" :key="item.path" :index="item.path">{{ item.label }}</el-menu-item>
      </el-menu>
    </aside>

    <div class="main">
      <header class="topbar">
        <el-button class="menu-button" @click="drawerOpen = true">菜单</el-button>
        <div class="search-box">
          <el-input
            v-model="searchText"
            placeholder="全局搜索（按回车）"
            clearable
            aria-label="全局搜索"
            @keyup.enter="submitSearch"
          />
          <el-button @click="submitSearch">搜索</el-button>
        </div>
        <div class="top-actions">
          <el-badge :value="notifications.unreadCount" :hidden="notifications.unreadCount === 0" :max="99">
            <el-button @click="navigate('/notifications')">通知</el-button>
          </el-badge>
          <el-dropdown>
            <el-button>{{ auth.user?.email || '账户' }}</el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item @click="navigate('/settings')">设置</el-dropdown-item>
                <el-dropdown-item divided @click="logout">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </header>

      <main class="content">
        <router-view />
      </main>
    </div>

    <el-drawer v-model="drawerOpen" direction="ltr" size="260px" title="导航">
      <el-menu :default-active="activePath" @select="navigate">
        <el-menu-item v-for="item in navItems" :key="item.path" :index="item.path">{{ item.label }}</el-menu-item>
      </el-menu>
    </el-drawer>
  </div>
</template>

<style scoped>
.layout {
  display: flex;
  min-height: 100vh;
  width: 100%;
}
.sidebar {
  width: 220px;
  flex: 0 0 220px;
  background: #1f2d3d;
  min-height: 100vh;
}
.sidebar :deep(.el-menu) {
  border-right: none;
}
.brand {
  color: #fff;
  font-weight: 600;
  font-size: 18px;
  padding: 20px 16px;
  white-space: nowrap;
}
.main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}
.topbar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  background: #fff;
  border-bottom: 1px solid #e4e7ed;
  flex-wrap: wrap;
}
.search-box {
  flex: 1;
  min-width: 160px;
  display: flex;
  gap: 8px;
}
.top-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}
.menu-button {
  display: none;
}
.content {
  padding: 16px;
  flex: 1;
  min-width: 0;
}
@media (max-width: 900px) {
  .sidebar {
    display: none;
  }
  .menu-button {
    display: inline-flex;
  }
}
@media (max-width: 520px) {
  .top-actions {
    width: 100%;
    justify-content: space-between;
  }
}
</style>
