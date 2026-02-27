<script setup lang="ts">
import { ref, onMounted, onUnmounted, computed } from 'vue'
import { useRouter } from 'vue-router'
import { useSandboxesStore } from '@/stores/sandboxes'
import { useTerminal } from '@/composables/useTerminal'
import 'xterm/css/xterm.css'

const props = defineProps<{ id: string }>()

const router = useRouter()
const sandboxesStore = useSandboxesStore()
const terminal = useTerminal()

const sandboxId = computed(() => Number(props.id))
const sandbox = computed(() => sandboxesStore.getById(sandboxId.value))

const terminalRef = ref<HTMLElement | null>(null)
let cleanup: (() => void) | null = null

onMounted(async () => {
  await sandboxesStore.load()
  if (terminalRef.value) {
    cleanup = terminal.open(terminalRef.value, sandboxId.value) ?? null
  }
})

onUnmounted(() => {
  if (cleanup) {
    cleanup()
    cleanup = null
  }
  terminal.close()
})
</script>

<template>
  <div>
    <div style="
      display: flex;
      align-items: center;
      gap: 12px;
      margin-bottom: 8px;
      padding: 4px 0;
    ">
      <n-button size="small" secondary @click="router.back()">Back</n-button>
      <span style="color: #e2e8f0; font-weight: 500; font-size: 14px">
        Terminal: {{ sandbox?.name ?? 'Sandbox' }}
      </span>
    </div>
    <div
      ref="terminalRef"
      style="
        width: 100%;
        height: calc(100vh - 76px);
        background: #0f172a;
        border-radius: 6px;
        padding: 4px;
      "
    />
  </div>
</template>
