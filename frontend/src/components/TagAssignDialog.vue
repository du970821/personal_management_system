<script setup lang="ts">
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api, errorMessage } from '@/api/http'
import type { Tag } from '@/api/types'

const props = defineProps<{
  modelValue: boolean
  entityType: string
  entityId: string
  current: Tag[]
}>()
const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'saved', tags: Tag[]): void
}>()

const allTags = ref<Tag[]>([])
const selected = ref<string[]>([])
const loading = ref(false)

async function load() {
  selected.value = props.current.map((t) => t.id)
  try {
    const data = await api<{ items: Tag[] }>('/tags')
    allTags.value = data.items
  } catch (err) {
    ElMessage.error(errorMessage(err))
  }
}

watch(
  () => props.modelValue,
  (visible) => {
    if (visible) void load()
  },
)

async function save() {
  loading.value = true
  try {
    const res = await api<{ tags: Tag[] }>('/tags/links', {
      method: 'PUT',
      body: {
        entity_type: props.entityType,
        entity_id: props.entityId,
        tag_ids: selected.value,
      },
    })
    ElMessage.success('标签已更新')
    emit('saved', res.tags)
    emit('update:modelValue', false)
  } catch (err) {
    ElMessage.error(errorMessage(err))
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <el-dialog
    :model-value="props.modelValue"
    title="设置标签"
    width="420px"
    @update:model-value="(v: boolean) => emit('update:modelValue', v)"
  >
    <el-select v-model="selected" multiple filterable placeholder="选择标签" style="width: 100%">
      <el-option v-for="tag in allTags" :key="tag.id" :label="tag.name" :value="tag.id">
        <span :style="{ color: tag.color }">●</span> {{ tag.name }}
      </el-option>
    </el-select>
    <p class="hint">可在“设置 → 标签管理”中创建、编辑或删除标签。</p>
    <template #footer>
      <el-button @click="emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :loading="loading" @click="save">保存</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.hint {
  color: #909399;
  font-size: 12px;
  margin-top: 10px;
}
</style>
