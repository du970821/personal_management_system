<script setup lang="ts">
import { formatBadgeCount } from '@/utils/dashboard'
import AppIcon from '@/components/AppIcon.vue'

export interface NavItem {
  path: string
  label: string
  icon?: string
  badge?: number
  badgeLabel?: string
}
export interface NavGroup {
  title: string
  items: NavItem[]
}

defineProps<{
  groups: NavGroup[]
  activePath: string
}>()
const emit = defineEmits<{ (e: 'select', path: string): void }>()
</script>

<template>
  <nav class="app-nav" aria-label="主导航">
    <section v-for="group in groups" :key="group.title" class="app-nav-group" :aria-label="group.title">
      <div class="app-nav-group-title">{{ group.title }}</div>
      <ul class="app-nav-list">
        <li v-for="item in group.items" :key="item.path">
          <button
            type="button"
            class="app-nav-item"
            :class="{ active: activePath === item.path }"
            :aria-current="activePath === item.path ? 'page' : undefined"
            @click="emit('select', item.path)"
          >
            <AppIcon :name="item.icon || 'grid'" :size="18" />
            <span class="app-nav-label">{{ item.label }}</span>
            <span
              v-if="formatBadgeCount(item.badge || 0)"
              class="app-nav-badge"
              :aria-label="item.badgeLabel || `角标 ${item.badge}`"
            >{{ formatBadgeCount(item.badge || 0) }}</span>
          </button>
        </li>
      </ul>
    </section>
  </nav>
</template>
