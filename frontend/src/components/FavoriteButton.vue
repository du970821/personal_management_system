<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, errorMessage } from '@/api/http'

const props = defineProps<{ entityType: string; entityId: string; favorite: boolean }>()
const emit = defineEmits<{ (e: 'changed', value: boolean): void }>()
const loading = ref(false)

async function toggle() {
  loading.value = true
  try {
    if (props.favorite) {
      await api<void>(`/favorites/${props.entityType}/${props.entityId}`, { method: 'DELETE' })
    } else {
      await api<void>(`/favorites/${props.entityType}/${props.entityId}`, { method: 'PUT' })
    }
    emit('changed', !props.favorite)
  } catch (err) {
    ElMessage.error(errorMessage(err))
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <el-button
    circle
    size="small"
    class="favorite-button"
    :loading="loading"
    :title="props.favorite ? '取消收藏' : '收藏'"
    :aria-label="props.favorite ? '取消收藏' : '收藏'"
    :aria-pressed="props.favorite"
    @click.stop="toggle"
  >
    <span aria-hidden="true">{{ props.favorite ? '★' : '☆' }}</span>
  </el-button>
</template>
