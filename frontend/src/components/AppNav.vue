<script setup lang="ts">
export interface NavItem {
  path: string
  label: string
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
    <section v-for="group in groups" :key="group.title" class="app-nav-group">
      <h2 class="app-nav-group-title">{{ group.title }}</h2>
      <ul class="app-nav-list">
        <li v-for="item in group.items" :key="item.path">
          <button
            type="button"
            class="app-nav-item"
            :class="{ active: activePath === item.path }"
            :aria-current="activePath === item.path ? 'page' : undefined"
            @click="emit('select', item.path)"
          >
            {{ item.label }}
          </button>
        </li>
      </ul>
    </section>
  </nav>
</template>
