import { ref, onUnmounted } from 'vue'
import { wsUrl } from '@/api/client'

export function useWebSocket(path: string) {
  const ws = ref<WebSocket | null>(null)
  const connected = ref(false)
  const lastMessage = ref<any>(null)

  function connect() {
    ws.value = new WebSocket(wsUrl(path))
    ws.value.binaryType = 'arraybuffer'

    ws.value.onopen = () => {
      connected.value = true
    }

    ws.value.onclose = () => {
      connected.value = false
    }

    ws.value.onmessage = (event) => {
      if (typeof event.data === 'string') {
        try {
          lastMessage.value = JSON.parse(event.data)
        } catch {
          lastMessage.value = event.data
        }
      } else {
        lastMessage.value = event.data
      }
    }
  }

  function send(data: string | ArrayBuffer) {
    if (ws.value?.readyState === WebSocket.OPEN) {
      ws.value.send(data)
    }
  }

  function close() {
    ws.value?.close()
    ws.value = null
    connected.value = false
  }

  onUnmounted(close)

  return { ws, connected, lastMessage, connect, send, close }
}
