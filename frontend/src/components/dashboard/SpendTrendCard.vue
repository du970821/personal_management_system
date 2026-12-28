<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { formatCny, type MonthlyPoint } from '@/utils/dashboard'
import EmptyState from '@/components/EmptyState.vue'

const props = defineProps<{
  points: MonthlyPoint[]
  hasData: boolean
}>()
const router = useRouter()

const max = computed(() => Math.max(1, ...props.points.map((p) => p.value)))
function height(point: MonthlyPoint): string {
  if (!point.value) return '0%'
  return `${Math.max(4, (point.value / max.value) * 100)}%`
}
</script>

<template>
  <section class="card-shell" aria-label="每月支出趋势">
    <div class="card-shell__head">
      <div>
        <h3 class="card-shell__title">每月支出趋势</h3>
        <p class="card-shell__sub">按生效订阅月化估算，非历史实际扣款</p>
      </div>
      <button type="button" class="card-link" @click="router.push('/subscriptions')">明细 →</button>
    </div>
    <EmptyState
      v-if="!props.hasData"
      title="暂无订阅支出"
      description="添加生效中的 CNY 订阅后，将按创建时间回溯展示近 6 个月月化估算。"
      icon="spark"
    />
    <div v-else class="trend-bars" role="img" aria-label="近 6 个月月化支出柱状图">
      <div
        v-for="point in props.points"
        :key="point.key"
        class="trend-bar"
        :class="{ 'trend-bar--current': point.isCurrent }"
        :aria-label="`${point.label}：${formatCny(point.value)}`"
        :title="`${point.label}：${formatCny(point.value)}`"
      >
        <span v-if="point.isCurrent" class="trend-bar__value">{{ formatCny(point.value) }}</span>
        <div class="trend-bar__track">
          <div class="trend-bar__fill" :style="{ height: height(point) }"></div>
        </div>
        <span class="trend-bar__label">{{ point.label }}</span>
      </div>
    </div>
  </section>
</template>
