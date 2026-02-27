import { ref, onUnmounted } from 'vue'
import { Terminal } from 'xterm'
import { FitAddon } from 'xterm-addon-fit'
import { WebLinksAddon } from 'xterm-addon-web-links'
import { wsUrl } from '@/api/client'

export function useTerminal() {
  const term = ref<Terminal | null>(null)
  const ws = ref<WebSocket | null>(null)
  const fitAddon = ref<FitAddon | null>(null)

  function open(container: HTMLElement, sandboxId: number) {
    term.value = new Terminal({
      cursorBlink: true,
      fontSize: 14,
      fontFamily: "'JetBrains Mono', monospace",
      theme: {
        background: '#0f172a',
        foreground: '#e2e8f0',
        cursor: '#6366f1',
        selectionBackground: '#334155',
        black: '#1e293b',
        red: '#f87171',
        green: '#4ade80',
        yellow: '#facc15',
        blue: '#60a5fa',
        magenta: '#c084fc',
        cyan: '#22d3ee',
        white: '#f1f5f9',
      },
    })

    fitAddon.value = new FitAddon()
    term.value.loadAddon(fitAddon.value)
    term.value.loadAddon(new WebLinksAddon())
    term.value.open(container)
    fitAddon.value.fit()

    ws.value = new WebSocket(wsUrl(`/ws/terminal/${sandboxId}`))
    ws.value.binaryType = 'arraybuffer'

    ws.value.onopen = () => {
      const { cols, rows } = term.value!
      ws.value!.send(JSON.stringify({ type: 'resize', cols, rows }))
    }

    ws.value.onmessage = (event) => {
      if (event.data instanceof ArrayBuffer) {
        term.value!.write(new Uint8Array(event.data))
      } else {
        term.value!.write(event.data)
      }
    }

    ws.value.onclose = () => {
      term.value?.write('\r\n\x1b[33mDisconnected.\x1b[0m\r\n')
    }

    term.value.onData((data) => {
      if (ws.value?.readyState === WebSocket.OPEN) {
        ws.value.send(new TextEncoder().encode(data))
      }
    })

    const resizeHandler = () => {
      fitAddon.value?.fit()
      if (ws.value?.readyState === WebSocket.OPEN && term.value) {
        const { cols, rows } = term.value
        ws.value.send(JSON.stringify({ type: 'resize', cols, rows }))
      }
    }
    window.addEventListener('resize', resizeHandler)

    return () => {
      window.removeEventListener('resize', resizeHandler)
      close()
    }
  }

  function fit() {
    fitAddon.value?.fit()
  }

  function close() {
    ws.value?.close()
    ws.value = null
    term.value?.dispose()
    term.value = null
  }

  onUnmounted(close)

  return { term, open, fit, close }
}
