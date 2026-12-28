<script setup lang="ts">
import { computed } from 'vue'
import type { Subscription } from '@/api/types'
import { formatCny, type MonthlyPoint } from '@/utils/dashboard'

const props = withDefaults(
  defineProps<{
    monthlyTotal: number
    includedCount: number
    nonCnyCount: number
    due7: number
    nearest?: Subscription | null
    trend: MonthlyPoint[]
    truncated?: boolean
  }>(),
  { nearest: null, truncated: false },
)

const max = computed(() => Math.max(1, ...props.trend.map((p) => p.value)))
const linePoints = computed(() => {
  const count = Math.max(1, props.trend.length - 1)
  return props.trend
    .map((point, index) => {
      const x = (index / count) * 100
      const y = 100 - (point.value / max.value) * 88
      return `${x.toFixed(2)},${y.toFixed(2)}`
    })
    .join(' ')
})
const areaPoints = computed(() => `0,100 ${linePoints.value} 100,100`)
const sparkLabel = computed(() => {
  const monthly = props.trend.map((p) => `${p.label}${formatCny(p.value)}`).join('，')
  return `近 6 个月月化支出趋势：${monthly}`
})
function mmdd(value: string): string {
  const match = /^\d{4}-(\d{2})-(\d{2})/.exec(value || '')
  return match ? `${match[1]}-${match[2]}` : value
}
</script>

<template>
  <section class="hero-card" data-testid="hero-card" aria-label="本月订阅支出">
    <div class="hero-card__label">本月订阅支出</div>
    <div class="hero-card__value-row">
      <span class="hero-card__value" data-testid="hero-value">{{ formatCny(props.monthlyTotal) }}</span>
      <span class="hero-card__count">/ {{ props.includedCount }} 项生效</span>
    </div>
    <div class="hero-card__chips">
      <span class="hero-chip">{{ props.due7 > 0 ? `${props.due7} 项 7 天内到期` : '暂无 7 天内到期' }}</span>
      <span class="hero-chip">
        {{ props.nearest ? `最近：${props.nearest.service_name} ${mmdd(props.nearest.next_renewal_date)}` : '暂无 7 天内到期' }}
      </span>
      <span v-if="props.nonCnyCount > 0" class="hero-chip">另有 {{ props.nonCnyCount }} 项非 CNY 订阅未计入</span>
      <span v-if="props.truncated" class="hero-chip">仅统计前 10,000 条</span>
    </div>
    <div class="hero-card__spark">
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" :aria-label="sparkLabel">
        <polyline :points="areaPoints" fill="currentColor" opacity="0.10" stroke="none" />
        <polyline :points="linePoints" fill="none" stroke="currentColor" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
    </div>
    <div class="hero-card__chips">
      <span class="hint">按当前生效 CNY 订阅的月化金额估算</span>
      <span class="hint">·</span>
      <span class="hint">趋势见下方“每月支出趋势”</span>
    </div>
  </section>
</template>
