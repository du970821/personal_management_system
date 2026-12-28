<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useNotificationsStore } from '@/stores/notifications'
import { useDashboardStore } from '@/stores/dashboard'
import AppNav, { type NavGroup } from '@/components/AppNav.vue'
import AccountMenu from '@/components/AccountMenu.vue'
import QuickAddMenu from '@/components/QuickAddMenu.vue'
import ThemeToggle from '@/components/ThemeToggle.vue'
import AppIcon from '@/components/AppIcon.vue'
import { resolveSearchNavigation } from '@/utils/searchRoute'

const route = useRoute()
const router = useRouter()
const notifications = useNotificationsStore()
const dashboard = useDashboardStore()

const drawerOpen = ref(false)
const searchText = ref(typeof route.query.q === 'string' ? route.query.q : '')
let searchTimer: number | null = null

const navGroups = computed<NavGroup[]>(() => [
  {
    title: '总览',
    items: [
      { path: '/', label: '仪表盘', icon: 'grid' },
      {
        path: '/subscriptions',
        label: '订阅与续费',
        icon: 'calendar',
        badge: dashboard.badges.subscriptions,
        badgeLabel: `7 天内到期 ${dashboard.badges.subscriptions} 项`,
      },
    ],
  },
  {
    title: '资产',
    items: [
      { path: '/assets', label: '物品资产', icon: 'box' },
      {
        path: '/documents',
        label: '文档证件',
        icon: 'file',
        badge: dashboard.badges.documents,
        badgeLabel: `30 天内到期 ${dashboard.badges.documents} 项`,
      },
      { path: '/insurance', label: '保险保单', icon: 'shield' },
    ],
  },
  {
    title: '日常',
    items: [
      {
        path: '/todos',
        label: '待办清单',
        icon: 'checklist',
        badge: dashboard.badges.todos,
        badgeLabel: `未完成待办 ${dashboard.badges.todos} 项`,
      },
      { path: '/vault', label: '密钥保险库', icon: 'lock' },
      { path: '/settings', label: '设置', icon: 'gear' },
    ],
  },
  {
    title: '更多',
    items: [
      { path: '/wardrobe', label: '品牌与尺码', icon: 'hanger' },
      { path: '/purchases', label: '购买记录', icon: 'bag' },
      { path: '/wishlist', label: '愿望单', icon: 'bookmark' },
      { path: '/favorites', label: '收藏', icon: 'star' },
      { path: '/notifications', label: '通知与提醒', icon: 'bell' },
      { path: '/search', label: '全局搜索', icon: 'search' },
    ],
  },
])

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
  if (searchTimer) window.clearTimeout(searchTimer)
  if (!value.trim() && route.path !== '/search') return
  searchTimer = window.setTimeout(() => {
    searchTimer = null
    const nav = resolveSearchNavigation(route.path, route.query, value)
    if (!nav) return
    if (nav.mode === 'replace') void router.replace({ path: nav.path, query: nav.query })
    else void router.push({ path: nav.path, query: nav.query })
  }, 300)
})

watch(
  () => route.query.q,
  (q) => {
    if (route.path !== '/search') return
    searchText.value = typeof q === 'string' ? q : ''
  },
)

watch(
  () => route.fullPath,
  () => {
    drawerOpen.value = false
  },
)

function onFocus() {
  void notifications.refreshUnread()
  void dashboard.ensureFresh()
}

onMounted(() => {
  notifications.startPolling()
  void dashboard.ensureFresh()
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
        <span class="brand-copy">
          <span class="brand-name">个人管理</span>
          <span class="brand-caption">PERSONAL OS</span>
        </span>
      </div>
      <div class="sidebar-nav">
        <AppNav :groups="navGroups" :active-path="activePath" @select="navigate" />
      </div>
      <div class="sidebar-account">
        <AccountMenu />
      </div>
    </aside>

    <div class="main">
      <header class="topbar">
        <button
          type="button"
          class="sidebar-toggle icon-button"
          aria-label="打开导航菜单"
          title="打开导航菜单"
          @click="drawerOpen = true"
        >
          <AppIcon name="menu" :size="20" />
        </button>
        <h1 class="topbar-title">{{ pageTitle }}</h1>
        <form class="topbar-search" role="search" @submit.prevent="submitSearch">
          <span class="search-field">
            <AppIcon name="search" :size="18" />
            <input
              v-model="searchText"
              type="search"
              placeholder="搜索订阅、资产、文档…"
              aria-label="全局搜索"
              autocomplete="off"
            />
          </span>
          <button type="submit" class="icon-button search-submit" aria-label="搜索" title="搜索">
            <AppIcon name="search" :size="18" />
          </button>
        </form>
        <div class="topbar-actions">
          <button
            type="button"
            class="notify-button icon-button"
            data-testid="notify-bell"
            :aria-label="unreadLabel"
            :title="unreadLabel"
            @click="navigate('/notifications')"
          >
            <AppIcon name="bell" :size="20" />
            <span v-if="notifications.unreadCount > 0" class="notify-dot" aria-hidden="true"></span>
          </button>
          <ThemeToggle />
          <QuickAddMenu />
        </div>
      </header>

      <main id="main-content" class="content" tabindex="-1">
        <div class="content-inner">
          <router-view />
        </div>
      </main>
    </div>

    <el-drawer v-model="drawerOpen" direction="ltr" size="280px" title="导航" append-to-body class="nav-drawer">
      <div class="drawer-nav">
        <AppNav :groups="navGroups" :active-path="activePath" @select="navigate" />
      </div>
      <div class="drawer-account">
        <AccountMenu />
      </div>
    </el-drawer>
  </div>
</template>
