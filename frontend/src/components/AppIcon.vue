<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(defineProps<{ name: string; size?: number }>(), {
  size: 18,
})

const ICONS: Record<string, string[]> = {
  grid: ['M4 4h6v6H4z', 'M14 4h6v6h-6z', 'M4 14h6v6H4z', 'M14 14h6v6h-6z'],
  calendar: ['M5 6h14a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z', 'M8 3v4', 'M16 3v4', 'M3 11h18'],
  box: ['M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z', 'M4 7.5l8 4.5 8-4.5', 'M12 12v9'],
  file: ['M6 3h8l4 4v14H6z', 'M14 3v4h4', 'M9 13h6', 'M9 17h6'],
  shield: ['M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6l8-3z', 'M9 12l2 2 4-4'],
  checklist: ['M4 6h16v14H4z', 'M4 10h16', 'M8 14l1.5 1.5L12 13', 'M15 14h2'],
  lock: ['M6 11h12a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-6a2 2 0 0 1 2-2z', 'M8 11V7a4 4 0 0 1 8 0v4'],
  gear: ['M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z', 'M19 12a7 7 0 0 0-.1-1.2l2-1.5-2-3.5-2.4 1a7 7 0 0 0-2-1.2L14 3h-4l-.5 2.6a7 7 0 0 0-2 1.2l-2.4-1-2 3.5 2 1.5A7 7 0 0 0 5 12c0 .4 0 .8.1 1.2l-2 1.5 2 3.5 2.4-1a7 7 0 0 0 2 1.2L10 21h4l.5-2.6a7 7 0 0 0 2-1.2l2.4 1 2-3.5-2-1.5c.1-.4.1-.8.1-1.2z'],
  hanger: ['M12 4a2 2 0 1 1 2 2c-.8.3-1.2.8-1.2 1.5L21 14H3l8.8-6.5', 'M12 14v1'],
  bag: ['M5 8h14l1 13H4L5 8z', 'M9 8V6a3 3 0 0 1 6 0v2'],
  bookmark: ['M7 3h10v18l-5-3.5L7 21V3z'],
  star: ['M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9 6.8 19.6l1-5.8L3.5 9.7l5.9-.9L12 3.5z'],
  bell: ['M6 9a6 6 0 0 1 12 0c0 5 2 6 2 6H4s2-1 2-6z', 'M10 20a2 2 0 0 0 4 0'],
  search: ['M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14z', 'M20 20l-4-4'],
  sun: ['M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z', 'M12 2v2', 'M12 20v2', 'M4.9 4.9l1.4 1.4', 'M17.7 17.7l1.4 1.4', 'M2 12h2', 'M20 12h2', 'M4.9 19.1l1.4-1.4', 'M17.7 6.3l1.4-1.4'],
  moon: ['M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z'],
  menu: ['M4 6h16', 'M4 12h16', 'M4 18h16'],
  plus: ['M12 5v14', 'M5 12h14'],
  download: ['M12 3v12', 'M7 10l5 5 5-5', 'M4 20h16'],
  alert: ['M12 3l9 16H3l9-16z', 'M12 9v5', 'M12 17h.01'],
  inbox: ['M4 5h16v14H4z', 'M4 13h5l1 2h4l1-2h5'],
  key: ['M14 7a4 4 0 1 1-3.7 5.5L5 18v2h3v-2h2v-2h2l1.3-1.3A4 4 0 0 0 14 7z'],
  mail: ['M4 5h16v14H4z', 'M4 7l8 6 8-6'],
  send: ['M21 3L3 10.5l7 2.5 2.5 7L21 3z'],
  webhook: ['M6 17a3 3 0 1 0 0-6 3 3 0 0 0 0 6z', 'M18 9a3 3 0 1 0-2-5', 'M9 8a3 3 0 1 1 5 2', 'M7 15l5-2 4 3'],
  clock: ['M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z', 'M12 7v5l3 2'],
  chevron: ['M9 6l6 6-6 6'],
  check: ['M5 12l4 4 10-10'],
  spark: ['M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2 2-6z'],
}

const paths = computed(() => ICONS[props.name] || ICONS.grid)
</script>

<template>
  <svg
    class="app-icon"
    :width="props.size"
    :height="props.size"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.8"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
    focusable="false"
  >
    <path v-for="(d, index) in paths" :key="index" :d="d" />
  </svg>
</template>
