<script setup lang="ts">
defineProps<{
  label?: string
}>()
</script>

<template>
  <div class="filter-bar" role="search" :aria-label="label || '筛选条件'">
    <slot />
  </div>
</template>
