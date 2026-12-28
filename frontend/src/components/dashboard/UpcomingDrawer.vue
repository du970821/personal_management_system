<script setup lang="ts">
import { useRouter } from 'vue-router'
import type { UpcomingRow } from '@/utils/dashboard'
import MonogramBadge from '@/components/MonogramBadge.vue'
import StatusPill from '@/components/StatusPill.vue'
import EmptyState from '@/components/EmptyState.vue'

const props = defineProps<{
  modelValue: boolean
  rows: UpcomingRow[]
}>()
const emit = defineEmits<{ (e: 'update:modelValue', value: boolean): void }>()
const router = useRouter()

function openRow(row: UpcomingRow) {
  emit('update:modelValue', false)
  void router.push(row.link)
}
</script>

<template>
  <el-drawer
    :model-value="props.modelValue"
    title="全部即将到期"
    size="460px"
    append-to-body
    @update:model-value="(v: boolean) => emit('update:modelValue', v)"
  >
    <EmptyState
      v-if="props.rows.length === 0"
      title="暂无即将到期事项"
      description="30 天内及已逾期的订阅、保修、证件、保险与待办会显示在这里。"
      icon="calendar"
    />
    <div v-else>
      <button
        v-for="row in props.rows"
        :key="row.key"
        type="button"
        class="upcoming-row"
        :aria-label="`查看 ${row.title}`"
        @click="openRow(row)"
      >
        <MonogramBadge :name="row.title" :type="row.type" size="md" />
        <span class="upcoming-row__main">
          <span class="upcoming-row__title">{{ row.title }}<template v-if="row.plan"> · {{ row.plan }}</template></span>
          <span class="upcoming-row__sub">{{ row.subtitle }}</span>
        </span>
        <span class="upcoming-row__side">
          <span v-if="row.amountText" class="upcoming-row__amount">{{ row.amountText }}</span>
          <StatusPill :tone="row.pillTone" :label="row.pillLabel" />
        </span>
      </button>
    </div>
  </el-drawer>
</template>
