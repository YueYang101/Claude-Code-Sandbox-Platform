import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { VpnNode, VpnCredentials } from '@/api/vpn'
import { vpnApi } from '@/api/vpn'

export const useVpnStore = defineStore('vpn', () => {
  const nodes = ref<VpnNode[]>([])
  const credentials = ref<VpnCredentials>({ has_key: false, expiry: '', provider: 'tailscale' })
  const loading = ref(false)
  const lastRefreshed = ref<Date | null>(null)
  const refreshIntervalMs = ref(10000)

  let pollTimer: ReturnType<typeof setInterval> | null = null

  const connected = computed(() =>
    nodes.value.filter(n => n.state === 'Running')
  )

  const notSetUp = computed(() =>
    nodes.value.filter(n => n.state !== 'Running')
  )

  async function loadCredentials() {
    try {
      credentials.value = await vpnApi.getCredentials()
    } catch {
      // silent
    }
  }

  async function loadStatus() {
    loading.value = true
    try {
      nodes.value = await vpnApi.getStatus()
      lastRefreshed.value = new Date()
    } catch {
      // silent
    } finally {
      loading.value = false
    }
  }

  async function load() {
    await Promise.all([loadCredentials(), loadStatus()])
  }

  function startPolling() {
    stopPolling()
    pollTimer = setInterval(loadStatus, refreshIntervalMs.value)
  }

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer)
      pollTimer = null
    }
  }

  function setRefreshInterval(ms: number) {
    refreshIntervalMs.value = ms
    if (pollTimer) {
      startPolling()
    }
  }

  return {
    nodes,
    credentials,
    loading,
    lastRefreshed,
    refreshIntervalMs,
    connected,
    notSetUp,
    load,
    loadStatus,
    loadCredentials,
    startPolling,
    stopPolling,
    setRefreshInterval,
  }
})
