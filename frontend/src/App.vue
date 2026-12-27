<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { setStepUpHandler, setUnauthorizedHandler } from '@/api/http'
import { useAuthStore } from '@/stores/auth'
import StepUpDialog from '@/components/StepUpDialog.vue'

const router = useRouter()
const auth = useAuthStore()
const stepUpVisible = ref(false)
let resolver: ((ok: boolean) => void) | null = null

setStepUpHandler(
  () =>
    new Promise<boolean>((resolve) => {
      resolver = resolve
      stepUpVisible.value = true
    }),
)

setUnauthorizedHandler(() => {
  auth.clear()
  const current = router.currentRoute.value
  if (current.path !== '/login') {
    void router.push({ path: '/login', query: { next: current.fullPath } })
  }
})

function onStepUpUpdate(value: boolean) {
  stepUpVisible.value = value
  if (!value && resolver) {
    resolver(false)
    resolver = null
  }
}

function onStepUpSuccess() {
  if (resolver) {
    resolver(true)
    resolver = null
  }
}
</script>

<template>
  <router-view />
  <StepUpDialog
    :model-value="stepUpVisible"
    @update:model-value="onStepUpUpdate"
    @success="onStepUpSuccess"
  />
</template>

<style>
@import './styles/main.css';
</style>
