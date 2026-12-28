<script setup lang="ts">
defineProps<{
  message: string
  retryLabel?: string
}>()
const emit = defineEmits<{ (e: 'retry'): void }>()
</script>

<template>
  <el-alert v-if="message" type="error" :closable="false" show-icon :title="message" class="page-error">
    <template #default>
      <el-button size="small" @click="emit('retry')">{{ retryLabel || '重试' }}</el-button>
    </template>
  </el-alert>
</template>
