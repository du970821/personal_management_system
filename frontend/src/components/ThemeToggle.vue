<script setup lang="ts">
import { computed } from 'vue'
import { useThemeStore } from '@/stores/theme'
import AppIcon from '@/components/AppIcon.vue'

const theme = useThemeStore()
const label = computed(() => (theme.resolved === 'dark' ? '切换到浅色主题' : '切换到深色主题'))
</script>

<template>
  <button
    type="button"
    class="theme-toggle icon-button"
    data-testid="theme-toggle"
    :aria-label="label"
    :title="label"
    @click="theme.toggle()"
  >
    <AppIcon :name="theme.resolved === 'dark' ? 'moon' : 'sun'" :size="20" />
  </button>
</template>
