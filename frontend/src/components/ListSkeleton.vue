<script setup lang="ts">
withDefaults(
  defineProps<{
    rows?: number
    variant?: 'table' | 'cards' | 'settings' | 'dashboard'
  }>(),
  { rows: 3, variant: 'table' },
)
</script>

<template>
  <div class="list-skeleton" :class="`list-skeleton--${variant}`" aria-busy="true" role="status" aria-label="加载中">
    <template v-if="variant === 'dashboard'">
      <div class="skeleton-grid">
        <div class="skeleton-block skeleton-block--hero"></div>
        <div class="skeleton-mini-grid">
          <div v-for="n in 4" :key="n" class="skeleton-block skeleton-block--mini"></div>
        </div>
      </div>
      <div class="skeleton-grid skeleton-grid--two">
        <div v-for="n in 4" :key="`c${n}`" class="skeleton-block skeleton-block--card"></div>
      </div>
    </template>
    <template v-else-if="variant === 'cards'">
      <div class="skeleton-card-grid">
        <div v-for="n in rows" :key="n" class="skeleton-block skeleton-block--card"></div>
      </div>
    </template>
    <template v-else>
      <div v-for="n in rows" :key="n" class="skeleton-line">
        <span class="skeleton-block skeleton-block--dot"></span>
        <span class="skeleton-block skeleton-block--bar"></span>
      </div>
    </template>
  </div>
</template>
