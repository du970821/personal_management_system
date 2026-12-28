<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Menu, Search } from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'
import { useNotificationsStore } from '@/stores/notifications'
import { errorMessage } from '@/api/http'
import AppNav, { type NavGroup } from '@/components/AppNav.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const notifications = useNotificationsStore()

const drawerOpen = ref(false)
const searchText = ref(typeof route.query.q === 'string' ? route.query.q : '')
let searchTimer: number | null = null

const navGroups: NavGroup[] = [
  { title: '概览', items: [{ path: '/', label: '仪表盘' }] },
  {
    title: '衣橱',
    items: [
      { path: '/wardrobe', label: '品牌与尺码' },
      { path: '/purchases', label: '购买记录' },
      { path: '/wishlist', label: '愿望单' },
    ],
  },
  {
    title: '订阅与资产',
    items: [
      { path: '/subscriptions', label: '订阅与续费' },
      { path: '/assets', label: '设备与保修' },
      { path: '/documents', label: '证件' },
      { path: '/insurance', label: '保险' },
    ],
  },
  { title: '安全', items: [{ path: '/vault', label: '密钥保险库' }] },
  {
    title: '效率',
    items: [
      { path: '/todos', label: '待办' },
      { path: '/search', label: '全局搜索' },
      { path: '/favorites', label: '收藏' },
      { path: '/notifications', label: '通知与提醒' },
    ],
  },
  { title: '系统', items: [{ path: '/settings', label: '设置' }] },
]

const activePath = computed(() => (route.path.startsWith('/search') ? '/search' : route.path))
const pageTitle = computed(() => (route.meta.title as string | undefined) || '个人管理系统')
const unreadLabel = computed(() =>
  notifications.unreadCount > 0 ? `通知，${notifications.unreadCount} 条未读` : '通知，无未读',
)

function navigate(path: string) {
  drawerOpen.value = false
  if (route.path !== path) void router.push(path)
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

watch(
  () => route.fullPath,
  () => {
    drawerOpen.value = false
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
    <a class="skip-link" href="#main-content">跳到主要内容</a>
    <aside class="sidebar" aria-label="侧边导航">
      <div class="brand">
        <span class="brand-mark" aria-hidden="true">P</span>
        <span>个人管理系统</span>
      </div>
      <AppNav :groups="navGroups" :active-path="activePath" @select="navigate" />
    </aside>

    <div class="main">
      <header class="topbar">
        <el-button
          class="sidebar-toggle"
          circle
          :icon="Menu"
          aria-label="打开导航菜单"
          title="打开导航菜单"
          @click="drawerOpen = true"
        />
        <span class="mobile-brand">{{ pageTitle }}</span>
        <form class="topbar-search" role="search" @submit.prevent="submitSearch">
          <el-input
            v-model="searchText"
            placeholder="全局搜索（按回车）"
            clearable
            aria-label="全局搜索"
          />
          <el-button type="primary" :icon="Search" native-type="submit" aria-label="搜索">搜索</el-button>
        </form>
        <div class="topbar-actions">
          <el-badge :value="notifications.unreadCount" :hidden="notifications.unreadCount === 0" :max="99">
            <el-button
              class="notify-button"
              :aria-label="unreadLabel"
              :title="unreadLabel"
              @click="navigate('/notifications')"
            >
              通知
            </el-button>
          </el-badge>
          <el-dropdown>
            <el-button class="account-button" :aria-label="`账户：${auth.user?.email || '未登录'}`">
              <span class="account-email">{{ auth.user?.email || '账户' }}</span>
              <span aria-hidden="true" class="account-caret">▾</span>
            </el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item @click="navigate('/settings')">设置</el-dropdown-item>
                <el-dropdown-item divided @click="logout">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </header>

      <main id="main-content" class="content" tabindex="-1">
        <div class="content-inner">
          <router-view />
        </div>
      </main>
    </div>

    <el-drawer v-model="drawerOpen" direction="ltr" size="280px" title="导航" append-to-body>
      <AppNav :groups="navGroups" :active-path="activePath" @select="navigate" />
    </el-drawer>
  </div>
</template>

<style scoped>
.account-caret {
  margin-left: 6px;
  font-size: 11px;
  color: var(--pms-text-muted);
}
</style>
