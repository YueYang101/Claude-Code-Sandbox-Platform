<script setup lang="ts">
import { ref, watch, nextTick } from 'vue'

const props = defineProps<{
  logs: string
  loading?: boolean
}>()

const emit = defineEmits<{
  (e: 'refresh'): void
}>()

const logContainer = ref<HTMLElement>()

watch(() => props.logs, async () => {
  await nextTick()
  if (logContainer.value) {
    logContainer.value.scrollTop = logContainer.value.scrollHeight
  }
})
</script>

<template>
  <div>
    <div style="margin-bottom: 8px; display: flex; justify-content: flex-end;">
      <n-button size="small" :loading="loading" @click="emit('refresh')">Refresh Logs</n-button>
    </div>
    <div
      ref="logContainer"
      style="background: #0f172a; border: 1px solid #334155; border-radius: 6px; padding: 12px; max-height: 500px; overflow: auto;"
    >
      <pre class="mono" style="font-size: 12px; line-height: 1.6; color: #94a3b8; margin: 0; white-space: pre-wrap; word-break: break-all;">{{ logs || 'No logs available' }}</pre>
    </div>
  </div>
</template>
