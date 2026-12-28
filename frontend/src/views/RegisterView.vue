<script setup lang="ts">
import { onBeforeUnmount, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ApiError, errorMessage } from '@/api/http'
import { useAuthStore } from '@/stores/auth'
import { safeNextPath } from '@/utils/format'
import AuthShell from '@/components/AuthShell.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const EMAIL_RE = /^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$/

const email = ref('')
const password = ref('')
const confirmPassword = ref('')
const error = ref('')
const submitting = ref(false)
const retrySeconds = ref(0)
const fieldErrors = reactive({ email: '', password: '', confirm: '' })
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

function validateEmail(value: string): string {
  const normalized = value.trim()
  if (!normalized) return '请输入邮箱'
  if (normalized.length > 320 || !EMAIL_RE.test(normalized)) return '邮箱格式不合法'
  return ''
}

function validatePassword(value: string): string {
  if (!value) return '请输入密码'
  if (value.length < 12) return '密码长度至少 12 位'
  if (value.length > 512) return '密码长度不能超过 512 位'
  if (!value.trim()) return '密码不能全为空白字符'
  if (value.toLowerCase().includes('change-me')) return '密码不能包含占位符 change-me'
  return ''
}

function applyDetails(details: unknown) {
  if (!Array.isArray(details)) return
  for (const raw of details) {
    const detail = raw as { field?: string; message?: string }
    const field = String(detail.field || '')
    const message = String(detail.message || '字段不合法')
    if (field === 'email') fieldErrors.email = message
    else if (field === 'password') fieldErrors.password = message
  }
}

async function submit() {
  fieldErrors.email = ''
  fieldErrors.password = ''
  fieldErrors.confirm = ''
  error.value = ''

  const normalizedEmail = email.value.trim().toLowerCase()
  const emailError = validateEmail(email.value)
  const passwordError = validatePassword(password.value)
  let confirmError = ''
  if (!confirmPassword.value) confirmError = '请再次输入密码'
  else if (confirmPassword.value !== password.value) confirmError = '两次输入的密码不一致'

  if (emailError) fieldErrors.email = emailError
  if (passwordError) fieldErrors.password = passwordError
  if (confirmError) fieldErrors.confirm = confirmError
  if (emailError || passwordError || confirmError) {
    error.value = emailError || passwordError || confirmError
    return
  }

  submitting.value = true
  try {
    const session = await auth.register(normalizedEmail, password.value)
    password.value = ''
    confirmPassword.value = ''
    auth.applySession(session)
    await router.replace(safeNextPath(route.query.next, '/'))
  } catch (err) {
    if (err instanceof ApiError) {
      if (err.status === 422) applyDetails(err.details)
      if (err.status === 429 && err.retryAfter) startCountdown(err.retryAfter)
      error.value = err.status === 409 ? '该邮箱已注册' : errorMessage(err)
    } else {
      error.value = errorMessage(err)
    }
  } finally {
    submitting.value = false
  }
}

function goLogin() {
  void router.push('/login')
}

onBeforeUnmount(() => {
  if (countdownTimer) window.clearInterval(countdownTimer)
})
</script>

<template>
  <AuthShell title="注册新账号" subtitle="使用邮箱和密码自助注册，注册成功后直接登录">
    <el-alert
      type="info"
      :closable="false"
      show-icon
      class="auth-note"
      title="密码至少 12 位，至多 512 位，不能使用 change-me 占位符。"
    />
    <el-form label-position="top" @submit.prevent="submit">
      <el-form-item label="邮箱" :error="fieldErrors.email">
        <el-input
          v-model="email"
          type="email"
          name="email"
          autocomplete="username"
          placeholder="user@example.com"
          data-testid="register-email"
          @keyup.enter="submit"
        />
        <div v-if="fieldErrors.email" class="field-error" data-testid="register-email-error">{{ fieldErrors.email }}</div>
      </el-form-item>
      <el-form-item label="密码" :error="fieldErrors.password">
        <el-input
          v-model="password"
          type="password"
          name="new-password"
          show-password
          autocomplete="new-password"
          placeholder="至少 12 位，至多 512 位"
          data-testid="register-password"
          @keyup.enter="submit"
        />
        <div v-if="fieldErrors.password" class="field-error" data-testid="register-password-error">{{ fieldErrors.password }}</div>
        <p class="hint">至少 12 位，至多 512 位，不能使用 change-me 占位符。</p>
      </el-form-item>
      <el-form-item label="确认密码" :error="fieldErrors.confirm">
        <el-input
          v-model="confirmPassword"
          type="password"
          name="confirm-password"
          show-password
          autocomplete="new-password"
          data-testid="register-confirm"
          @keyup.enter="submit"
        />
        <div v-if="fieldErrors.confirm" class="field-error" data-testid="register-confirm-error">{{ fieldErrors.confirm }}</div>
      </el-form-item>
      <el-alert
        v-if="error"
        type="error"
        :closable="false"
        :title="error"
        class="mb"
        data-testid="register-error"
      />
      <el-button
        type="primary"
        class="full-button"
        :loading="submitting"
        :disabled="retrySeconds > 0"
        data-testid="register-submit"
        @click="submit"
      >
        {{ retrySeconds > 0 ? `请等待 ${retrySeconds} 秒` : '注册' }}
      </el-button>
      <div class="auth-switch">
        <button type="button" class="text-link" data-testid="register-login-link" @click="goLogin">已有账号？去登录</button>
      </div>
    </el-form>
  </AuthShell>
</template>
