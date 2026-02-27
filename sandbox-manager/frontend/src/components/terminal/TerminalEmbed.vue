<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { useTerminal } from '@/composables/useTerminal'
import 'xterm/css/xterm.css'

const props = defineProps<{
  sandboxId: number
  height?: string
}>()

const containerRef = ref<HTMLElement>()
const terminal = useTerminal()
let cleanup: (() => void) | undefined

onMounted(() => {
  if (containerRef.value) {
    cleanup = terminal.open(containerRef.value, props.sandboxId)
  }
})

onUnmounted(() => {
  cleanup?.()
})

defineExpose({ fit: terminal.fit })
</script>

<template>
  <div
    ref="containerRef"
    :style="{ height: height || '100%', background: '#0f172a', borderRadius: '6px', padding: '4px' }"
  />
</template>
