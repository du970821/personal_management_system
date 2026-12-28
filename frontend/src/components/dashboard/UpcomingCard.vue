<script setup lang="ts">
import { useRouter } from 'vue-router'
import type { UpcomingRow } from '@/utils/dashboard'
import MonogramBadge from '@/components/MonogramBadge.vue'
import StatusPill from '@/components/StatusPill.vue'
import EmptyState from '@/components/EmptyState.vue'
import SectionError from '@/components/SectionError.vue'

const props = withDefaults(
  defineProps<{
    rows: UpcomingRow[]
    error?: string
  }>(),
  { error: '' },
)
const emit = defineEmits<{ (e: 'retry'): void; (e: 'openAll'): void }>()
const router = useRouter()

function openRow(row: UpcomingRow) {
  void router.push(row.link)
}
</script>

<template>
  <section class="card-shell" aria-label="即将到期">
    <div class="card-shell__head">
      <h3 class="card-shell__title">即将到期</h3>
      <button v-if="props.rows.length" type="button" class="card-link" @click="emit('openAll')">查看全部 →</button>
    </div>
    <SectionError v-if="props.error" :message="props.error" @retry="emit('retry')" />
    <template v-else>
      <EmptyState
        v-if="props.rows.length === 0"
        title="暂无即将到期事项"
        description="添加订阅、资产、证件、保单或待办后，这里会汇总 30 天内及已逾期的项目。"
        icon="calendar"
      >
        <el-button class="btn--tonal" @click="router.push({ path: '/subscriptions', query: { new: '1' } })">新增订阅</el-button>
        <el-button @click="router.push({ path: '/todos', query: { new: '1' } })">新增待办</el-button>
      </EmptyState>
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
    </template>
  </section>
</template>
