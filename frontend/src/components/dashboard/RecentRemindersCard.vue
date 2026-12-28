<script setup lang="ts">
import { useRouter } from 'vue-router'
import type { ReminderRow } from '@/utils/dashboard'
import MonogramBadge from '@/components/MonogramBadge.vue'
import StatusPill from '@/components/StatusPill.vue'
import EmptyState from '@/components/EmptyState.vue'
import SectionError from '@/components/SectionError.vue'

const props = withDefaults(
  defineProps<{
    rows: ReminderRow[]
    error?: string
  }>(),
  { error: '' },
)
const emit = defineEmits<{ (e: 'retry'): void }>()
const router = useRouter()
</script>

<template>
  <section class="card-shell" aria-label="最近提醒">
    <div class="card-shell__head">
      <h3 class="card-shell__title">最近提醒</h3>
      <button type="button" class="card-link" @click="router.push('/settings')">设置 →</button>
    </div>
    <SectionError v-if="props.error" :message="props.error" @retry="emit('retry')" />
    <EmptyState
      v-else-if="props.rows.length === 0"
      title="暂无提醒记录"
      description="在设置中启用提醒渠道后，提醒发送记录会显示在这里。"
      icon="bell"
    >
      <el-button class="btn--tonal" @click="router.push('/settings')">前往设置</el-button>
    </EmptyState>
    <div v-else>
      <div v-for="row in props.rows" :key="row.id" class="reminder-row">
        <MonogramBadge :name="row.channel" :channel="row.channel" size="md" />
        <span class="reminder-row__main">
          <span class="reminder-row__title">{{ row.title }}</span>
          <span class="reminder-row__sub">{{ row.subtitle }}</span>
        </span>
        <StatusPill :tone="row.statusTone" :label="row.statusLabel" />
      </div>
    </div>
  </section>
</template>
