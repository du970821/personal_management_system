<script setup lang="ts">
import { useRouter } from 'vue-router'
import type { TodayTodoItem } from '@/utils/dashboard'
import EmptyState from '@/components/EmptyState.vue'
import AppIcon from '@/components/AppIcon.vue'

const props = withDefaults(
  defineProps<{
    items: TodayTodoItem[]
    pendingIds?: string[]
  }>(),
  { pendingIds: () => [] },
)
const emit = defineEmits<{ (e: 'complete', item: TodayTodoItem): void }>()
const router = useRouter()
</script>

<template>
  <section class="card-shell" aria-label="今日待办">
    <div class="card-shell__head">
      <h3 class="card-shell__title">今日待办</h3>
      <button type="button" class="card-link" @click="router.push('/todos')">全部 →</button>
    </div>
    <EmptyState
      v-if="props.items.length === 0"
      title="今日没有待办"
      description="可以添加新的待办，或到待办清单查看全部。"
      icon="checklist"
    >
      <el-button class="btn--tonal" @click="router.push({ path: '/todos', query: { new: '1' } })">新增待办</el-button>
    </EmptyState>
    <div v-else>
      <div v-for="item in props.items" :key="item.id" class="todo-row">
        <button
          type="button"
          class="todo-row__check"
          role="checkbox"
          :aria-checked="false"
          :aria-label="`完成待办：${item.title}`"
          :disabled="props.pendingIds.includes(item.id)"
          @click="emit('complete', item)"
        >
          <AppIcon name="check" :size="18" />
        </button>
        <span class="todo-row__title">{{ item.title }}</span>
        <span class="todo-row__due" :class="{ 'danger-text': item.daysUntil < 0 }">{{ item.overdueLabel }}</span>
      </div>
    </div>
  </section>
</template>
