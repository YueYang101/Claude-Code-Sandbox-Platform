import { ref, onUnmounted } from 'vue'
import { wsUrl } from '@/api/client'
import type { SystemStats, SandboxStats } from '@/types/api'

export function useMonitor(remoteId: number) {
  const ws = ref<WebSocket | null>(null)
  const systemStats = ref<SystemStats | null>(null)
  const containerStats = ref<Record<string, SandboxStats>>({})
  const connected = ref(false)

  function connect() {
    ws.value = new WebSocket(wsUrl(`/ws/monitor/${remoteId}`))

    ws.value.onopen = () => {
      connected.value = true
    }

    ws.value.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data)
        if (data.type === 'monitor') {
          systemStats.value = data.system
          containerStats.value = data.containers || {}
        }
      } catch {
        // ignore parse errors
      }
    }

    ws.value.onclose = () => {
      connected.value = false
    }
  }

  function close() {
    ws.value?.close()
    ws.value = null
  }

  onUnmounted(close)

  return { systemStats, containerStats, connected, connect, close }
}
