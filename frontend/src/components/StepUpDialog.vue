<script setup lang="ts">
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { errorMessage } from '@/api/http'
import { useIsMobile } from '@/composables/useIsMobile'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'success'): void
}>()

const auth = useAuthStore()
const { isMobile } = useIsMobile()
const password = ref('')
const loading = ref(false)
const error = ref('')

watch(
  () => props.modelValue,
  (visible) => {
    if (!visible) reset()
  },
)

function reset() {
  password.value = ''
  error.value = ''
}

async function submit() {
  error.value = ''
  if (!password.value) {
    error.value = '请输入当前密码'
    return
  }
  loading.value = true
  try {
    await auth.stepUp(password.value)
    ElMessage.success('当前密码验证成功，5 分钟内有效')
    reset()
    emit('success')
    emit('update:modelValue', false)
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    loading.value = false
  }
}

function close() {
  reset()
  emit('update:modelValue', false)
}
</script>

<template>
  <el-dialog
    :model-value="props.modelValue"
    title="敏感操作重新验证"
    :width="isMobile ? 'calc(100vw - 24px)' : '420px'"
    append-to-body
    :close-on-click-modal="false"
    @update:model-value="(v: boolean) => { if (!v) close() }"
  >
    <el-alert
      type="info"
      :closable="false"
      show-icon
      title="需要重新输入当前密码，授权 5 分钟内有效。"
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
      <el-alert v-if="error" type="error" :closable="false" :title="error" data-testid="stepup-error" />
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
