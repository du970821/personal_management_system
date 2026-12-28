import { onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

/**
 * 监听 ?new=1，打开新增弹窗后移除 new 参数（保留其它 query 参数）。
 */
export function useNewQuery(openCreate: () => void) {
  const route = useRoute()
  const router = useRouter()

  const handle = () => {
    if (route.query.new !== '1') return
    openCreate()
    const nextQuery = { ...route.query }
    delete nextQuery.new
    void router.replace({ path: route.path, query: nextQuery })
  }

  onMounted(handle)
  watch(() => route.query.new, handle)
}
