<script setup lang="ts">
defineProps<{
  tone?: 'ok' | 'warn' | 'danger' | 'info' | 'neutral'
  label: string
}>()
</script>

<template>
  <span class="pms-pill" :class="`pms-pill--${tone || 'neutral'}`">{{ label }}</span>
</template>
