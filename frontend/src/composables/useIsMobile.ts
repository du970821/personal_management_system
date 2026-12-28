import { onBeforeUnmount, onMounted, ref } from 'vue'

const QUERY = '(max-width: 767px)'

export function useIsMobile() {
  const isMobile = ref(false)
  let media: MediaQueryList | null = null
  const update = () => {
    isMobile.value = media ? media.matches : window.innerWidth <= 767
  }

  onMounted(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return
    media = window.matchMedia(QUERY)
    update()
    media.addEventListener('change', update)
  })

  onBeforeUnmount(() => {
    if (media) {
      media.removeEventListener('change', update)
      media = null
    }
  })

  return { isMobile }
}
