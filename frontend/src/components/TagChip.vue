<script setup lang="ts">
import { computed } from 'vue'
import { parseHexColor, readableTextColor } from '@/utils/color'

const props = defineProps<{
  name: string
  color?: string | null
}>()

const style = computed(() => {
  const color = props.color || ''
  if (!parseHexColor(color)) return undefined
  return { backgroundColor: color, color: readableTextColor(color) }
})
</script>

<template>
  <span class="tag-chip" :class="{ 'tag-chip--default': !style }" :style="style">
    <span class="tag-chip__dot" aria-hidden="true"></span>
    <span class="tag-chip__text">{{ props.name }}</span>
  </span>
</template>
