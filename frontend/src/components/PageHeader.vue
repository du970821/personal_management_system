<script setup lang="ts">
withDefaults(
  defineProps<{
    title: string
    description?: string
    level?: 'h1' | 'h2'
  }>(),
  { description: '', level: 'h2' },
)
</script>

<template>
  <header class="page-header">
    <div class="page-heading">
      <component :is="level" class="page-title">{{ title }}</component>
      <p v-if="description" class="page-description">{{ description }}</p>
      <slot name="description" />
    </div>
    <div v-if="$slots.default" class="page-actions">
      <slot />
    </div>
  </header>
</template>
