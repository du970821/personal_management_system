<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { errorMessage } from '@/api/http'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'success'): void
}>()

const auth = useAuthStore()
const password = ref('')
const code = ref('')
const loading = ref(false)
const error = ref('')
const requiresTotp = computed(() => auth.user?.totp_enabled !== false)

async function submit() {
  error.value = ''
  if (!password.value) {
    error.value = '请输入当前密码'
    return
  }
  if (requiresTotp.value && !/^\d{6}$/.test(code.value)) {
    error.value = '请输入当前密码和 6 位动态码'
    return
  }
  loading.value = true
  try {
    await auth.stepUp(password.value, requiresTotp.value ? code.value : undefined)
    password.value = ''
    code.value = ''
    ElMessage.success(requiresTotp.value ? '验证成功，5 分钟内有效' : '当前密码验证成功，5 分钟内有效')
    emit('success')
    emit('update:modelValue', false)
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    loading.value = false
  }
}

function close() {
  password.value = ''
  code.value = ''
  error.value = ''
  emit('update:modelValue', false)
}
</script>

<template>
  <el-dialog
    :model-value="props.modelValue"
    title="敏感操作重新验证"
    width="420px"
    :close-on-click-modal="false"
    @update:model-value="(v: boolean) => { if (!v) close() }"
  >
    <el-alert
      type="info"
      :closable="false"
      show-icon
      :title="requiresTotp ? '需要再次输入当前密码与动态码，授权 5 分钟内有效。' : '需要再次输入当前密码，授权 5 分钟内有效。'"
    />
    <el-form label-position="top" class="step-up-form" @submit.prevent="submit">
      <el-form-item label="当前密码">
        <el-input
          v-model="password"
          type="password"
          show-password
          autocomplete="current-password"
          data-testid="stepup-password"
          @keyup.enter="submit"
        />
      </el-form-item>
      <el-form-item v-if="requiresTotp" label="动态码（6 位）">
        <el-input
          v-model="code"
          maxlength="6"
          inputmode="numeric"
          autocomplete="one-time-code"
          data-testid="stepup-code"
          @keyup.enter="submit"
        />
      </el-form-item>
      <el-alert v-if="error" type="error" :closable="false" :title="error" />
    </el-form>
    <template #footer>
      <el-button @click="close">取消</el-button>
      <el-button type="primary" :loading="loading" data-testid="stepup-submit" @click="submit">验证</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.step-up-form {
  margin-top: 16px;
}
</style>
