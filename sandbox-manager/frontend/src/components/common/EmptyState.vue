<script setup lang="ts">
defineProps<{
  title: string
  description?: string
}>()
</script>

<template>
  <n-empty :description="title" style="padding: 60px 0;">
    <template #extra>
      <n-text depth="3" v-if="description">{{ description }}</n-text>
      <slot name="action" />
    </template>
  </n-empty>
</template>
