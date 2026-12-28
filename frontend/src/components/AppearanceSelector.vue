<script setup lang="ts">
import type { ThemePreference } from '@/utils/theme'
import AppIcon from '@/components/AppIcon.vue'

defineProps<{
  preference: ThemePreference
}>()
const emit = defineEmits<{ (e: 'select', value: ThemePreference): void }>()

const options: Array<{ value: ThemePreference; label: string; icon: string }> = [
  { value: 'system', label: '跟随系统', icon: 'spark' },
  { value: 'light', label: '浅色', icon: 'sun' },
  { value: 'dark', label: '深色', icon: 'moon' },
]
</script>

<template>
  <div class="appearance-selector" role="radiogroup" aria-label="主题偏好">
    <button
      v-for="option in options"
      :key="option.value"
      type="button"
      role="radio"
      class="appearance-option"
      :class="{ active: preference === option.value }"
      :aria-checked="preference === option.value"
      :data-testid="`theme-pref-${option.value}`"
      @click="emit('select', option.value)"
    >
      <AppIcon :name="option.icon" :size="16" />
      <span>{{ option.label }}</span>
    </button>
  </div>
</template>

<style scoped>
.appearance-selector {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 8px;
}

.appearance-option {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: var(--pms-control-height);
  padding: 0 14px;
  border-radius: var(--pms-radius-control);
  border: 1px solid var(--pms-control-border);
  background: var(--pms-card);
  color: var(--pms-text-secondary);
  font: inherit;
  font-size: var(--pms-fs-14);
  font-weight: 500;
  cursor: pointer;
}

.appearance-option:hover {
  border-color: var(--pms-action);
  color: var(--pms-text);
}

.appearance-option.active {
  background: var(--pms-action-soft);
  border-color: var(--pms-action);
  color: var(--pms-action-ink);
  font-weight: 600;
}
</style>
