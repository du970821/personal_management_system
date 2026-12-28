<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { useNotificationsStore } from '@/stores/notifications'
import { useDashboardStore } from '@/stores/dashboard'
import { errorMessage } from '@/api/http'
import AppIcon from '@/components/AppIcon.vue'

const router = useRouter()
const auth = useAuthStore()
const notifications = useNotificationsStore()
const dashboard = useDashboardStore()

const email = computed(() => auth.user?.email || '未登录')
const initial = computed(() => (email.value.trim()[0] || 'P').toUpperCase())

async function logout() {
  try {
    await auth.logout()
  } catch (err) {
    ElMessage.error(errorMessage(err))
  } finally {
    notifications.reset()
    dashboard.reset()
    await router.push('/login')
  }
}

function handleCommand(command: string) {
  if (command === 'settings') void router.push('/settings')
  else if (command === 'logout') void logout()
}
</script>

<template>
  <el-dropdown class="account-dropdown" trigger="click" placement="top-start" @command="handleCommand">
    <button type="button" class="account-trigger" :aria-label="`账户：${email}`" :title="email">
      <span class="account-avatar" aria-hidden="true">{{ initial }}</span>
      <span class="account-meta">
        <span class="account-email">{{ email }}</span>
        <span class="account-caption">个人账号</span>
      </span>
      <AppIcon name="chevron" :size="16" />
    </button>
    <template #dropdown>
      <el-dropdown-menu>
        <el-dropdown-item command="settings">设置</el-dropdown-item>
        <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
      </el-dropdown-menu>
    </template>
  </el-dropdown>
</template>
