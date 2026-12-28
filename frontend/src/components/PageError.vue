<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'

defineProps<{
  message: string
  retryLabel?: string
}>()
const emit = defineEmits<{ (e: 'retry'): void }>()
</script>

<template>
  <div v-if="message" class="error-card" role="alert">
    <span class="error-card__icon" aria-hidden="true"><AppIcon name="alert" :size="20" /></span>
    <p class="error-card__message">{{ message }}</p>
    <button type="button" class="btn btn--default" @click="emit('retry')">{{ retryLabel || '重试' }}</button>
  </div>
</template>
