<script setup lang="ts">
import { useRouter } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'

const router = useRouter()

const items = [
  { label: '新增订阅', path: '/subscriptions' },
  { label: '新增待办', path: '/todos' },
  { label: '新增密钥', path: '/vault' },
  { label: '新增资产', path: '/assets' },
  { label: '新增证件', path: '/documents' },
  { label: '新增保单', path: '/insurance' },
]

function go(path: string) {
  void router.push({ path, query: { new: '1' } })
}
</script>

<template>
  <el-dropdown trigger="click" placement="bottom-end" @command="go">
    <button type="button" class="quick-add btn btn--primary" data-testid="quick-add" aria-label="快速新增" title="快速新增">
      <AppIcon name="plus" :size="18" />
      <span class="quick-add__label">快速新增</span>
    </button>
    <template #dropdown>
      <el-dropdown-menu>
        <el-dropdown-item v-for="item in items" :key="item.path" :command="item.path">{{ item.label }}</el-dropdown-item>
      </el-dropdown-menu>
    </template>
  </el-dropdown>
</template>
