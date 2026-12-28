<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'

defineProps<{
  message: string
  retryLabel?: string
}>()
const emit = defineEmits<{ (e: 'retry'): void }>()
</script>

<template>
  <div class="section-error" role="alert">
    <AppIcon name="alert" :size="20" />
    <p class="section-error__message">{{ message }}</p>
    <button type="button" class="btn btn--default" @click="emit('retry')">{{ retryLabel || '重试' }}</button>
  </div>
</template>
