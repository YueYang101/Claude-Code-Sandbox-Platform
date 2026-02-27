<script setup lang="ts">
import { computed } from 'vue'
import { NTag } from 'naive-ui'

const props = defineProps<{ status: string }>()

const type = computed(() => {
  switch (props.status) {
    case 'running': return 'success'
    case 'stopped': case 'exited': return 'default'
    case 'building': return 'warning'
    case 'error': return 'error'
    default: return 'info'
  }
})
</script>

<template>
  <n-tag :type="type" size="small" round>
    {{ status }}
  </n-tag>
</template>
