<script setup lang="ts">
import { computed } from 'vue'
import { hashIndex } from '@/utils/color'
import AppIcon from '@/components/AppIcon.vue'

const props = withDefaults(
  defineProps<{
    name: string
    type?: string
    size?: 'sm' | 'md' | 'lg'
    channel?: string
  }>(),
  { type: '', size: 'md', channel: '' },
)

const CHANNEL_ICONS: Record<string, string> = {
  in_app: 'bell',
  email: 'mail',
  feishu: 'send',
  webhook: 'webhook',
}

const letter = computed(() => {
  const text = String(props.name || '').trim()
  if (!text) return '?'
  return (Array.from(text)[0] || '?').toUpperCase()
})

const toneIndex = computed(() => hashIndex(`${props.type}:${props.name}`, 5))
const channelIcon = computed(() => CHANNEL_ICONS[props.channel] || 'bell')
</script>

<template>
  <span
    class="monogram"
    :class="[`monogram--${props.size}`, props.channel ? 'monogram--channel' : `monogram--tone-${toneIndex}`]"
    aria-hidden="true"
  >
    <AppIcon v-if="props.channel" :name="channelIcon" :size="16" />
    <template v-else>{{ letter }}</template>
  </span>
</template>
