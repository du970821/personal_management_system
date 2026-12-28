<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'

withDefaults(
  defineProps<{
    icon: string
    tone?: 'brand' | 'warn' | 'danger' | 'info'
    label: string
    value: string | number
    unit?: string
    hint?: string
  }>(),
  { tone: 'brand', unit: '', hint: '' },
)
</script>

<template>
  <div class="mini-card">
    <div class="mini-card__top">
      <span class="mini-card__icon" :class="`mini-card__icon--${tone}`" aria-hidden="true">
        <AppIcon :name="icon" :size="20" />
      </span>
    </div>
    <div class="mini-card__label">{{ label }}</div>
    <div class="mini-card__value-row">
      <span class="mini-card__value">{{ value }}</span>
      <span v-if="unit" class="mini-card__unit">{{ unit }}</span>
    </div>
    <div v-if="hint" class="mini-card__hint">{{ hint }}</div>
  </div>
</template>
