<script setup lang="ts">
import AppSidebar from '@/components/sidebar/AppSidebar.vue'
import { useRemotesStore } from '@/stores/remotes'
import { useSandboxesStore } from '@/stores/sandboxes'
import { useStatsStore } from '@/stores/stats'
import { useVpnStore } from '@/stores/vpn'
import { onMounted, onUnmounted } from 'vue'
import { systemApi } from '@/api/system'
import { useMessage } from 'naive-ui'

const remotesStore = useRemotesStore()
const sandboxesStore = useSandboxesStore()
const statsStore = useStatsStore()
const vpnStore = useVpnStore()
const message = useMessage()

let refreshInterval: ReturnType<typeof setInterval> | null = null

onMounted(async () => {
  await Promise.all([remotesStore.load(), sandboxesStore.load(), vpnStore.load()])
  // Connect WebSocket monitors for all remotes
  statsStore.connectAll()
  // Start VPN background polling
  vpnStore.startPolling()
  // Auto-refresh every 30s
  refreshInterval = setInterval(async () => {
    try {
      await systemApi.refresh()
      await Promise.all([remotesStore.load(), sandboxesStore.load(), vpnStore.loadStatus()])
      // Reconnect any new remotes that appeared
      statsStore.connectAll()
    } catch { /* silent */ }
  }, 30000)
})

onUnmounted(() => {
  if (refreshInterval) clearInterval(refreshInterval)
  statsStore.disconnectAll()
  vpnStore.stopPolling()
})

async function refresh() {
  message.info('Refreshing...')
  try {
    await systemApi.refresh()
    await Promise.all([remotesStore.load(), sandboxesStore.load()])
    message.success('Refreshed')
  } catch (e: any) {
    message.error('Refresh failed: ' + e.message)
  }
}
</script>

<template>
  <n-layout has-sider style="height: 100vh">
    <n-layout-sider
      bordered
      :width="260"
      :native-scrollbar="false"
      content-style="padding: 0;"
      style="background: #1e293b"
    >
      <AppSidebar />
    </n-layout-sider>
    <n-layout>
      <n-layout-header bordered style="height: 52px; padding: 0 20px; display: flex; align-items: center; justify-content: space-between; background: #1e293b">
        <div style="font-weight: 600; font-size: 15px; color: #e2e8f0">
          Claude Sandbox Manager
        </div>
        <n-button size="small" secondary @click="refresh">Refresh</n-button>
      </n-layout-header>
      <n-layout-content content-style="padding: 24px; background: #0f172a" :native-scrollbar="false">
        <slot />
      </n-layout-content>
    </n-layout>
  </n-layout>
</template>
