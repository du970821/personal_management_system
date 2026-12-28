import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { safeNextPath } from '@/utils/format'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { public: true, title: '登录' },
    },
    {
      path: '/register',
      name: 'register',
      component: () => import('@/views/RegisterView.vue'),
      meta: { public: true, title: '注册' },
    },
    {
      path: '/',
      component: () => import('@/layouts/AppLayout.vue'),
      children: [
        { path: '', name: 'dashboard', component: () => import('@/views/DashboardView.vue'), meta: { title: '仪表盘' } },
        { path: 'wardrobe', name: 'wardrobe', component: () => import('@/views/WardrobeView.vue'), meta: { title: '品牌与尺码' } },
        { path: 'purchases', name: 'purchases', component: () => import('@/views/PurchasesView.vue'), meta: { title: '购买记录' } },
        { path: 'wishlist', name: 'wishlist', component: () => import('@/views/WishlistView.vue'), meta: { title: '愿望单' } },
        { path: 'subscriptions', name: 'subscriptions', component: () => import('@/views/SubscriptionsView.vue'), meta: { title: '订阅与续费' } },
        { path: 'assets', name: 'assets', component: () => import('@/views/AssetsView.vue'), meta: { title: '物品资产' } },
        { path: 'documents', name: 'documents', component: () => import('@/views/DocumentsView.vue'), meta: { title: '文档证件' } },
        { path: 'insurance', name: 'insurance', component: () => import('@/views/InsuranceView.vue'), meta: { title: '保险保单' } },
        { path: 'vault', name: 'vault', component: () => import('@/views/VaultView.vue'), meta: { title: '密钥保险库' } },
        { path: 'todos', name: 'todos', component: () => import('@/views/TodosView.vue'), meta: { title: '待办清单' } },
        { path: 'search', name: 'search', component: () => import('@/views/SearchView.vue'), meta: { title: '全局搜索' } },
        { path: 'favorites', name: 'favorites', component: () => import('@/views/FavoritesView.vue'), meta: { title: '收藏' } },
        { path: 'notifications', name: 'notifications', component: () => import('@/views/NotificationsView.vue'), meta: { title: '通知与提醒' } },
        { path: 'settings', name: 'settings', component: () => import('@/views/SettingsView.vue'), meta: { title: '设置' } },
      ],
    },
    {
      path: '/:pathMatch(.*)*',
      name: 'not-found',
      component: () => import('@/views/NotFoundView.vue'),
      meta: { public: true, title: '页面不存在' },
    },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  await auth.init()
  if (to.meta.public) {
    if ((to.path === '/login' || to.path === '/register') && auth.isAuthenticated) {
      return safeNextPath(to.query.next, '/')
    }
    return true
  }
  if (!auth.isAuthenticated) {
    const next = to.fullPath.startsWith('/login') ? '/' : to.fullPath
    return { path: '/login', query: { next } }
  }
  return true
})

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} - 个人管理系统` : '个人管理系统'
})

export default router
