<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ApiError, errorMessage } from '@/api/http'
import { useAuthStore } from '@/stores/auth'
import { safeNextPath } from '@/utils/format'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const step = ref<'password' | 'totp'>('password')
const email = ref('')
const password = ref('')
const code = ref('')
const loading = ref(false)
const error = ref('')
const retrySeconds = ref(0)
const registeredSuccess = ref(false)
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
    const result = await auth.login(email.value.trim(), password.value)
    password.value = ''
    code.value = ''
    if (result.mfa_required) {
      step.value = 'totp'
    } else {
      auth.applySession(result)
      await router.replace(safeNextPath(route.query.next, '/'))
    }
  } catch (err) {
    error.value = errorMessage(err)
    if (err instanceof ApiError && err.retryAfter) startCountdown(err.retryAfter)
  } finally {
    loading.value = false
  }
}

async function submitTotp() {
  error.value = ''
  if (!/^\d{6}$/.test(code.value)) {
    error.value = '请输入 6 位动态码'
    return
  }
  loading.value = true
  try {
    await auth.verifyTotp(code.value)
    code.value = ''
    await router.replace(safeNextPath(route.query.next, '/'))
  } catch (err) {
    error.value = errorMessage(err)
    if (err instanceof ApiError && err.status === 429 && err.retryAfter) startCountdown(err.retryAfter)
  } finally {
    loading.value = false
  }
}

function backToPassword() {
  step.value = 'password'
  code.value = ''
  error.value = ''
}

function goRegister() {
  void router.push('/register')
}

onMounted(() => {
  if (typeof route.query.email === 'string' && route.query.email.length <= 320) {
    email.value = route.query.email
  }
  registeredSuccess.value = route.query.registered === '1'
})

onBeforeUnmount(() => {
  if (countdownTimer) window.clearInterval(countdownTimer)
})
</script>

<template>
  <div class="login-page">
    <el-card class="login-card">
      <template #header>
        <div class="login-title">个人管理系统</div>
      </template>
      <el-alert type="info" :closable="false" show-icon class="login-note"
        title="首次使用可注册新账号；管理员仍使用密码 + 动态码登录。" />
      <el-alert v-if="registeredSuccess" type="success" :closable="false" show-icon class="login-note"
        title="注册成功，请使用新账号登录" data-testid="login-success" />
      <template v-if="step === 'password'">
        <el-form label-position="top" @submit.prevent="submitPassword">
          <el-form-item label="邮箱">
            <el-input v-model="email" type="email" autocomplete="username" placeholder="owner@example.invalid" data-testid="login-email" />
          </el-form-item>
          <el-form-item label="密码">
            <el-input v-model="password" type="password" show-password autocomplete="current-password" data-testid="login-password" @keyup.enter="submitPassword" />
          </el-form-item>
          <el-alert v-if="error" type="error" :closable="false" :title="error" class="login-error" />
          <el-button type="primary" class="full-button" :loading="loading" :disabled="retrySeconds > 0" data-testid="login-submit" @click="submitPassword">
            {{ retrySeconds > 0 ? `请等待 ${retrySeconds} 秒` : '登录' }}
          </el-button>
          <div class="register-entry">
            <el-button link type="primary" data-testid="register-link" @click="goRegister">还没有账号？注册</el-button>
          </div>
        </el-form>
      </template>
      <template v-else>
        <el-form label-position="top" @submit.prevent="submitTotp">
          <el-form-item label="动态码（6 位）">
            <el-input
              v-model="code"
              maxlength="6"
              inputmode="numeric"
              autocomplete="one-time-code"
              autofocus
              data-testid="login-code"
              @keyup.enter="submitTotp"
            />
          </el-form-item>
          <el-alert v-if="error" type="error" :closable="false" :title="error" class="login-error" />
          <el-button type="primary" class="full-button" :loading="loading" :disabled="retrySeconds > 0" data-testid="login-verify" @click="submitTotp">
            {{ retrySeconds > 0 ? `请等待 ${retrySeconds} 秒` : '验证并登录' }}
          </el-button>
          <el-button class="full-button" @click="backToPassword">返回重新输入密码</el-button>
        </el-form>
      </template>
      <p class="hint">动态码（TOTP）仅管理员使用；丢失验证器请联系运维人员重置。密码可在登录后到“设置”中自行修改。</p>
    </el-card>
  </div>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  background: linear-gradient(160deg, #eef3fb 0%, #f5f7fa 100%);
}
.login-card {
  width: min(420px, 100%);
}
.login-title {
  font-size: 20px;
  font-weight: 600;
  text-align: center;
}
.login-note {
  margin-bottom: 16px;
}
.login-error {
  margin-bottom: 12px;
}
.full-button {
  width: 100%;
  margin: 8px 0 0;
}
.register-entry {
  margin-top: 8px;
  text-align: center;
}
</style>
