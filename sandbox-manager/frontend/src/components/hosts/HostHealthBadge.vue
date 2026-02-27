<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  status: 'pass' | 'warn' | 'fail' | 'skip'
}>()

const color = computed(() => {
  switch (props.status) {
    case 'pass': return '#4ade80'
    case 'warn': return '#facc15'
    case 'fail': return '#f87171'
    default: return '#94a3b8'
  }
})
</script>

<template>
  <span :style="{ color: color, fontWeight: 600 }">
    {{ status === 'pass' ? 'Healthy' : status === 'warn' ? 'Warning' : status === 'fail' ? 'Error' : 'Unknown' }}
  </span>
</template>
