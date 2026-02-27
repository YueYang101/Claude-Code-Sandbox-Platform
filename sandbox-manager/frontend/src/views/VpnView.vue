<script setup lang="ts">
import { ref, computed, onMounted } from "vue"
import { useMessage } from "naive-ui"
import { vpnApi } from "@/api/vpn"
import { useVpnStore } from "@/stores/vpn"

const message = useMessage()
const vpnStore = useVpnStore()

// ── Local form state ──
const authKeyInput = ref("")
const expiryInput = ref("")
const savingKey = ref(false)
const actionInProgress = ref<Record<string, boolean>>({})

// ── Refresh interval options ──
const intervalOptions = [
  { label: "5s", value: 5000 },
  { label: "10s", value: 10000 },
  { label: "15s", value: 15000 },
  { label: "30s", value: 30000 },
  { label: "60s", value: 60000 },
]

const selectedInterval = computed({
  get: () => vpnStore.refreshIntervalMs,
  set: (val: number) => vpnStore.setRefreshInterval(val),
})

const intervalLabel = computed(() => {
  const ms = vpnStore.refreshIntervalMs
  return `every ${ms / 1000}s`
})

const statusDotColor = computed(() => vpnStore.loading ? "#eab308" : "#22c55e")

// ── Credentials actions ──

async function saveKey() {
  if (!authKeyInput.value.trim()) {
    message.warning("Please enter an auth key")
    return
  }
  savingKey.value = true
  try {
    vpnStore.credentials = await vpnApi.saveCredentials({
      auth_key: authKeyInput.value.trim(),
      expiry: expiryInput.value,
    })
    authKeyInput.value = ""
    message.success("Auth key saved")
  } catch (e: any) {
    message.error(`Failed to save key: ${e.message}`)
  } finally {
    savingKey.value = false
  }
}

// ── Node actions ──

async function handleSetup(nodeId: string, nodeType: string, remoteId: number, sandboxId: number | null) {
  if (!vpnStore.credentials.has_key) {
    message.warning("Save an auth key first")
    return
  }
  actionInProgress.value[nodeId] = true
  try {
    const result = nodeType === "sandbox" && sandboxId != null
      ? await vpnApi.setupSandbox(sandboxId)
      : await vpnApi.setupRemote(remoteId)
    if (result.success) {
      message.success(result.ip ? `Connected \u2014 IP: ${result.ip}` : "Setup complete")
    } else {
      message.error(result.message)
    }
    await vpnStore.loadStatus()
  } catch (e: any) {
    message.error(`Setup failed: ${e.message}`)
  } finally {
    actionInProgress.value[nodeId] = false
  }
}

async function handleDisconnect(nodeId: string, nodeType: string, remoteId: number, sandboxId: number | null) {
  actionInProgress.value[nodeId] = true
  try {
    const result = nodeType === "sandbox" && sandboxId != null
      ? await vpnApi.disconnectSandbox(sandboxId)
      : await vpnApi.disconnectRemote(remoteId)
    if (result.success) {
      message.success("Disconnected")
    } else {
      message.error(result.message)
    }
    await vpnStore.loadStatus()
  } catch (e: any) {
    message.error(`Disconnect failed: ${e.message}`)
  } finally {
    actionInProgress.value[nodeId] = false
  }
}

// ── Helpers ──

function stateType(state: string): "success" | "warning" | "error" | "info" | "default" {
  switch (state) {
    case "Running": return "success"
    case "Stopped": return "warning"
    case "NeedsLogin": return "warning"
    case "NotInstalled": return "default"
    case "Error": return "error"
    default: return "info"
  }
}

function stateLabel(state: string): string {
  switch (state) {
    case "Running": return "Connected"
    case "Stopped": return "Stopped"
    case "NeedsLogin": return "Needs Login"
    case "NotInstalled": return "Not Set Up"
    case "Error": return "Error"
    default: return state
  }
}

function typeBadgeLabel(node: { node_type: string; is_local: boolean }): string {
  if (node.is_local && node.node_type === "remote") return "Local"
  if (node.node_type === "sandbox") return "Container"
  return "Server"
}

function typeBadgeType(node: { node_type: string; is_local: boolean }): "info" | "warning" | "success" {
  if (node.is_local && node.node_type === "remote") return "warning"
  if (node.node_type === "sandbox") return "info"
  return "success"
}

// ── Lifecycle ──

onMounted(() => {
  expiryInput.value = vpnStore.credentials.expiry
})
</script>

<template>
  <div>
    <h2 style="margin-bottom: 20px; color: #e2e8f0">VPN Configuration</h2>

    <!-- Auth Key Card -->
    <n-card title="Tailscale Auth Key" style="margin-bottom: 20px">
      <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 12px">
        <span style="color: #94a3b8; width: 80px; flex-shrink: 0">Provider:</span>
        <n-tag type="info" size="small">Tailscale</n-tag>
      </div>

      <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 12px">
        <span style="color: #94a3b8; width: 80px; flex-shrink: 0">Auth Key:</span>
        <n-input
          v-model:value="authKeyInput"
          type="password"
          show-password-on="click"
          :placeholder="vpnStore.credentials.has_key ? '\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022  (key saved \u2014 enter new to replace)' : 'tskey-auth-...'"
          style="flex: 1; max-width: 400px"
        />
        <n-button type="primary" :loading="savingKey" @click="saveKey">Save</n-button>
      </div>

      <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 12px">
        <span style="color: #94a3b8; width: 80px; flex-shrink: 0">Expires:</span>
        <n-input
          v-model:value="expiryInput"
          placeholder="e.g. 2025-12-31 (optional)"
          style="max-width: 200px"
        />
      </div>

      <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 16px">
        <span style="color: #94a3b8; width: 80px; flex-shrink: 0">Status:</span>
        <n-tag :type="vpnStore.credentials.has_key ? 'success' : 'default'" size="small">
          {{ vpnStore.credentials.has_key ? "Key configured" : "No key configured" }}
        </n-tag>
      </div>

      <n-alert type="info" title="Reusable Key Required" style="max-width: 600px">
        Generate a <strong>reusable</strong> auth key from
        <a href="https://login.tailscale.com/admin/settings/keys" target="_blank" style="color: #63b3ed">
          Tailscale Admin &rarr; Settings &rarr; Keys</a>.
        Enable <strong>"Reusable"</strong> before generating so the same key works across multiple machines.
      </n-alert>
    </n-card>

    <!-- Connected Nodes -->
    <n-card title="Connected" style="margin-bottom: 20px">
      <template #header-extra>
        <div style="display: flex; align-items: center; gap: 10px">
          <span
            :style="{ width: '8px', height: '8px', borderRadius: '50%', background: statusDotColor, display: 'inline-block' }"
          />
          <n-popselect
            v-model:value="selectedInterval"
            :options="intervalOptions"
            trigger="click"
            size="small"
          >
            <n-button size="tiny" quaternary style="color: #94a3b8; font-size: 12px">
              {{ intervalLabel }}
            </n-button>
          </n-popselect>
          <n-button secondary size="small" :loading="vpnStore.loading" @click="vpnStore.loadStatus()">
            Refresh
          </n-button>
        </div>
      </template>

      <n-empty v-if="vpnStore.connected.length === 0" description="No connected nodes" />

      <div v-for="node in vpnStore.connected" :key="node.node_id" class="node-row">
        <div class="node-header">
          <div class="node-info">
            <n-tag :type="typeBadgeType(node)" size="small" :bordered="false" style="margin-right: 4px">
              {{ typeBadgeLabel(node) }}
            </n-tag>
            <span class="node-name">{{ node.name }}</span>
            <n-tag type="success" size="small" :bordered="false">Connected</n-tag>
          </div>
          <n-button
            size="small"
            secondary
            type="warning"
            :loading="actionInProgress[node.node_id]"
            @click="handleDisconnect(node.node_id, node.node_type, node.remote_id, node.sandbox_id)"
          >
            Disconnect
          </n-button>
        </div>
        <div class="node-details">
          <code class="node-ip">{{ node.ip }}</code>
          <span v-if="node.latency_ms != null" class="latency">{{ node.latency_ms }}ms</span>
          <span v-if="node.hostname" class="node-hostname">{{ node.hostname }}</span>
        </div>
      </div>
    </n-card>

    <!-- Not Set Up Nodes -->
    <n-card title="Not Set Up">
      <n-empty v-if="vpnStore.notSetUp.length === 0" description="All nodes are connected" />

      <div v-for="node in vpnStore.notSetUp" :key="node.node_id" class="node-row">
        <div class="node-header">
          <div class="node-info">
            <n-tag :type="typeBadgeType(node)" size="small" :bordered="false" style="margin-right: 4px">
              {{ typeBadgeLabel(node) }}
            </n-tag>
            <span class="node-name">{{ node.name }}</span>
            <n-tag :type="stateType(node.state)" size="small" :bordered="false">
              {{ stateLabel(node.state) }}
            </n-tag>
          </div>
          <n-button
            size="small"
            type="primary"
            :loading="actionInProgress[node.node_id]"
            @click="handleSetup(node.node_id, node.node_type, node.remote_id, node.sandbox_id)"
          >
            Setup
          </n-button>
        </div>
        <div v-if="node.ip || node.hostname" class="node-details">
          <code v-if="node.ip" class="node-ip dim">{{ node.ip }}</code>
          <span v-if="node.hostname" class="node-hostname">{{ node.hostname }}</span>
        </div>
      </div>
    </n-card>
  </div>
</template>

<style scoped>
.node-row {
  padding: 12px 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}
.node-row:last-child {
  border-bottom: none;
}

.node-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.node-info {
  display: flex;
  align-items: center;
  gap: 10px;
}

.node-name {
  font-weight: 500;
  color: #e2e8f0;
  font-size: 14px;
}

.node-details {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 6px;
  font-size: 13px;
}

.node-ip {
  color: #22c55e;
}
.node-ip.dim {
  color: #64748b;
}

.latency {
  color: #94a3b8;
  font-size: 12px;
}

.node-hostname {
  color: #64748b;
}
</style>
