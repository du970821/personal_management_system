<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ApiError, errorMessage } from '@/api/http'
import { useAuthStore } from '@/stores/auth'
import { safeNextPath } from '@/utils/format'
import AuthShell from '@/components/AuthShell.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const email = ref('')
const password = ref('')
const loading = ref(false)
const error = ref('')
const retrySeconds = ref(0)
let countdownTimer: number | null = null

function startCountdown(seconds: number) {
  retrySeconds.value = Math.max(1, Math.ceil(seconds))
  if (countdownTimer) window.clearInterval(countdownTimer)
  countdownTimer = window.setInterval(() => {
    retrySeconds.value -= 1
    if (retrySeconds.value <= 0 && countdownTimer) {
      window.clearInterval(countdownTimer)
      countdownTimer = null
    }
  }, 1000)
}

async function submitPassword() {
  error.value = ''
  if (!email.value.trim() || !password.value) {
    error.value = '请输入邮箱和密码'
    return
  }
  loading.value = true
  try {
    const session = await auth.login(email.value.trim(), password.value)
    password.value = ''
    auth.applySession(session)
    await router.replace(safeNextPath(route.query.next, '/'))
  } catch (err) {
    error.value = errorMessage(err)
    if (err instanceof ApiError && err.retryAfter) startCountdown(err.retryAfter)
  } finally {
    loading.value = false
  }
}

function goRegister() {
  void router.push('/register')
}

onMounted(() => {
  if (typeof route.query.email === 'string' && route.query.email.length <= 320) {
    email.value = route.query.email
  }
})

onBeforeUnmount(() => {
  if (countdownTimer) window.clearInterval(countdownTimer)
})
</script>

<template>
  <AuthShell title="欢迎回来" subtitle="使用邮箱和密码登录个人管理系统">
    <el-alert
      type="info"
      :closable="false"
      show-icon
      class="auth-note"
      title="首次使用可注册新账号；注册成功后自动登录。密码可在登录后到“设置”中自行修改。"
    />
    <el-form label-position="top" @submit.prevent="submitPassword">
      <el-form-item label="邮箱">
        <el-input
          v-model="email"
          type="email"
          name="email"
          autocomplete="username"
          placeholder="owner@example.invalid"
          data-testid="login-email"
        />
      </el-form-item>
      <el-form-item label="密码">
        <el-input
          v-model="password"
          type="password"
          name="password"
          show-password
          autocomplete="current-password"
          data-testid="login-password"
          @keyup.enter="submitPassword"
        />
      </el-form-item>
      <el-alert v-if="error" type="error" :closable="false" :title="error" class="mb" data-testid="login-error" />
      <el-button
        type="primary"
        class="full-button"
        :loading="loading"
        :disabled="retrySeconds > 0"
        data-testid="login-submit"
        @click="submitPassword"
      >
        {{ retrySeconds > 0 ? `请等待 ${retrySeconds} 秒` : '登录' }}
      </el-button>
      <div class="auth-switch">
        <button type="button" class="text-link" data-testid="register-link" @click="goRegister">还没有账号？注册</button>
      </div>
    </el-form>
  </AuthShell>
</template>
