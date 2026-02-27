import { defineStore } from 'pinia'
import { ref } from 'vue'
import { wsUrl } from '@/api/client'
import type { SystemStats, SandboxStats } from '@/types/api'
import { useRemotesStore } from './remotes'

interface StatsEntry {
  system: SystemStats | null
  containers: Record<string, SandboxStats | { cpu_percent: number; mem_usage: string; mem_percent: number }>
  received: boolean
}

interface WsEntry {
  ws: WebSocket | null
  reconnectTimer: ReturnType<typeof setTimeout> | null
}

export const useStatsStore = defineStore('stats', () => {
  const cache = ref<Record<number, StatsEntry>>({})
  const connections = ref<Record<number, WsEntry>>({})

  function getStats(remoteId: number): StatsEntry | null {
    return cache.value[remoteId] ?? null
  }

  function hasReceivedData(remoteId: number): boolean {
    return cache.value[remoteId]?.received ?? false
  }

  function connectOne(remoteId: number) {
    // Close existing connection if any
    disconnectOne(remoteId)

    const ws = new WebSocket(wsUrl(`/ws/monitor/${remoteId}`))
    connections.value[remoteId] = { ws, reconnectTimer: null }

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data)
        if (data.type === 'monitor') {
          cache.value[remoteId] = {
            system: data.system ?? null,
            containers: data.containers ?? {},
            received: true,
          }
        }
      } catch {
        // ignore parse errors
      }
    }

    ws.onclose = () => {
      // Auto-reconnect after 5s
      const entry = connections.value[remoteId]
      if (entry) {
        entry.ws = null
        entry.reconnectTimer = setTimeout(() => {
          // Only reconnect if the store still wants this connection
          if (connections.value[remoteId]) {
            connectOne(remoteId)
          }
        }, 5000)
      }
    }

    ws.onerror = () => {
      // onclose will fire after onerror, reconnect handled there
    }
  }

  function disconnectOne(remoteId: number) {
    const entry = connections.value[remoteId]
    if (entry) {
      if (entry.reconnectTimer) clearTimeout(entry.reconnectTimer)
      if (entry.ws && entry.ws.readyState <= WebSocket.OPEN) {
        entry.ws.close()
      }
      delete connections.value[remoteId]
    }
  }

  function connectAll() {
    const remotesStore = useRemotesStore()
    for (const remote of remotesStore.remotes) {
      if (!connections.value[remote.id]) {
        connectOne(remote.id)
      }
    }
    // Disconnect any that no longer exist
    const activeIds = new Set(remotesStore.remotes.map(r => r.id))
    for (const id of Object.keys(connections.value).map(Number)) {
      if (!activeIds.has(id)) {
        disconnectOne(id)
      }
    }
  }

  function disconnectAll() {
    for (const id of Object.keys(connections.value).map(Number)) {
      disconnectOne(id)
    }
  }

  return { cache, getStats, hasReceivedData, connectOne, disconnectOne, connectAll, disconnectAll }
})
