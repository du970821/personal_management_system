<script setup lang="ts">
defineProps<{
  title: string
  subtitle?: string
}>()
</script>

<template>
  <div class="auth-page">
    <main class="auth-shell">
      <div class="auth-brand" aria-label="个人管理系统">
        <span class="auth-brand-mark" aria-hidden="true">P</span>
        <span class="auth-brand-name">个人管理系统</span>
      </div>
      <section class="auth-card">
        <header class="auth-heading">
          <h1 class="auth-title">{{ title }}</h1>
          <p v-if="subtitle" class="auth-subtitle">{{ subtitle }}</p>
        </header>
        <slot />
      </section>
      <footer v-if="$slots.footer" class="auth-footer">
        <slot name="footer" />
      </footer>
    </main>
  </div>
</template>
