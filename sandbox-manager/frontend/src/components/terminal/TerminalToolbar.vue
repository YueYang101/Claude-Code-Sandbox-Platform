<script setup lang="ts">
defineProps<{
  sandboxName: string
}>()

const emit = defineEmits<{
  (e: 'back'): void
}>()
</script>

<template>
  <div style="display: flex; align-items: center; justify-content: space-between; padding: 8px 12px; background: #1e293b; border-radius: 6px 6px 0 0;">
    <div style="display: flex; align-items: center; gap: 8px;">
      <n-tag type="success" size="small" round>Terminal</n-tag>
      <span class="mono" style="font-size: 13px; color: #e2e8f0;">{{ sandboxName }}</span>
    </div>
    <n-button size="tiny" secondary @click="emit('back')">Back</n-button>
  </div>
</template>
