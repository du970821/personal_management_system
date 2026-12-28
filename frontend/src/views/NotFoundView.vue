<script setup lang="ts">
import { useRouter } from 'vue-router'
import AuthShell from '@/components/AuthShell.vue'

const router = useRouter()
</script>

<template>
  <AuthShell title="页面不存在" subtitle="你访问的页面可能已被移动或从未存在">
    <div class="not-found-body">
      <div class="not-found-code" aria-hidden="true">404</div>
      <p class="hint">请检查地址是否正确，或返回首页继续使用。</p>
      <div class="not-found-actions">
        <el-button type="primary" @click="router.push('/')">返回首页</el-button>
        <el-button @click="router.push('/login')">去登录</el-button>
      </div>
    </div>
  </AuthShell>
</template>

<style scoped>
.not-found-body {
  text-align: center;
}
.not-found-code {
  font-size: var(--pms-fs-38);
  font-weight: 700;
  line-height: 1.1;
  color: var(--pms-action-ink);
  margin-bottom: 12px;
  font-variant-numeric: tabular-nums;
}
.not-found-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: center;
  margin-top: 18px;
}
</style>
