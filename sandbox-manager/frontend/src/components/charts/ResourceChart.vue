<script setup lang="ts">
import { computed } from 'vue'
import { NProgress } from 'naive-ui'

const props = defineProps<{
  label: string
  value: number
  max?: number
  suffix?: string
}>()

const percentage = computed(() => {
  const max = props.max || 100
  return Math.min(100, (props.value / max) * 100)
})

const status = computed(() => {
  if (percentage.value > 80) return 'error'
  if (percentage.value > 60) return 'warning'
  return 'success'
})
</script>

<template>
  <div style="margin-bottom: 12px;">
    <div style="display: flex; justify-content: space-between; margin-bottom: 4px;">
      <n-text depth="3" style="font-size: 12px;">{{ label }}</n-text>
      <n-text style="font-size: 12px;">{{ value.toFixed(1) }}{{ suffix || '%' }}</n-text>
    </div>
    <n-progress
      type="line"
      :percentage="percentage"
      :status="status"
      :show-indicator="false"
      :height="6"
    />
  </div>
</template>
