<script setup lang="ts">
import { h, ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { NButton, NSpace, NTag, useMessage } from 'naive-ui'
import type { DataTableColumns, SelectOption } from 'naive-ui'
import { useRemotesStore } from '@/stores/remotes'
import { useSandboxesStore } from '@/stores/sandboxes'
import { useStatsStore } from '@/stores/stats'
import { sandboxesApi } from '@/api/sandboxes'
import { remotesApi } from '@/api/remotes'
import StatusBadge from '@/components/common/StatusBadge.vue'
import type { Sandbox, Remote, RemoteHost } from '@/types/api'

const props = defineProps<{ id: string }>()

const router = useRouter()
const message = useMessage()
const remotesStore = useRemotesStore()
const sandboxesStore = useSandboxesStore()

const statsStore = useStatsStore()

const client = computed(() => remotesStore.getById(Number(props.id)))
const clientSandboxes = computed(() => sandboxesStore.byRemote(Number(props.id)))
const clientStats = computed(() => statsStore.getStats(Number(props.id))?.system ?? null)
const statsLoading = computed(() => !statsStore.hasReceivedData(Number(props.id)))
const statsError = ref(false)
const initialLoading = ref(true)

// Track previous host for auto-failover detection
const previousHost = ref('')

// --- Client switching: all remote clients ---
const allRemoteClients = computed(() => {
  if (!client.value || client.value.is_local) return []
  return remotesStore.remotes
    .filter(r => !r.is_local)
    .map(r => ({ label: `${r.name} (${r.user}@${r.host})`, value: r.id }))
})

// --- Host selector ---
const clientHosts = computed<RemoteHost[]>(() => client.value?.hosts ?? [])
const activeHostId = computed(() => {
  if (!client.value) return null
  const match = clientHosts.value.find(
    h => h.host === client.value!.host && h.user === client.value!.user
  )
  return match?.id ?? null
})

const hostOptions = computed<SelectOption[]>(() =>
  clientHosts.value.map(h => ({
    label: `${h.user}@${h.host}${h.label ? ` (${h.label})` : ''}`,
    value: h.id,
  }))
)

const testingHosts = ref(false)

// --- Latency tracking ---
const hostLatency = ref<Record<number, number>>({})  // hostId → latency_ms (-1 = unreachable)

function hostDotColor(h: RemoteHost): string {
  if (h.last_checked === null && hostLatency.value[h.id] === undefined) return '#64748b' // grey = untested
  const latency = hostLatency.value[h.id]
  if (latency !== undefined) {
    return latency >= 0 ? '#63e2b7' : '#e88080'
  }
  return h.is_reachable ? '#63e2b7' : '#e88080' // green / red
}

function hostLatencyLabel(hostId: number): string {
  const ms = hostLatency.value[hostId]
  if (ms === undefined) return ''
  if (ms < 0) return ' [timeout]'
  return ` ${Math.round(ms)}ms`
}

async function pollLatency() {
  if (!client.value || client.value.is_local) return
  try {
    const results = await remotesApi.checkLatency(client.value.id)
    for (const r of results) {
      hostLatency.value[r.id] = r.latency_ms
    }
    // Reload store so is_reachable/last_checked reflect in dots
    await remotesStore.load()
  } catch {
    // silent — latency check failure shouldn't disrupt UI
  }
}

async function handleActivateHost(hostId: number) {
  if (!client.value || hostId === activeHostId.value) return
  try {
    await remotesApi.activateHost(client.value.id, hostId)
    await remotesStore.load()
    message.success('Host switched')
  } catch (e: any) {
    message.error(`Failed to switch host: ${e.message}`)
  }
}

async function handleTestAllHosts() {
  if (!client.value) return
  testingHosts.value = true
  try {
    await remotesApi.testAllHosts(client.value.id)
    await remotesStore.load()
    message.success('Host reachability updated')
  } catch (e: any) {
    message.error(`Test failed: ${e.message}`)
  } finally {
    testingHosts.value = false
  }
}

async function handleDeleteHost(hostId: number) {
  if (!client.value) return
  try {
    await remotesApi.deleteHost(client.value.id, hostId)
    await remotesStore.load()
    message.success('Host removed')
  } catch (e: any) {
    message.error(`Failed to remove: ${e.message}`)
  }
}

// --- Add Host modal ---
const showAddHostModal = ref(false)
const addHostForm = ref({ host: '', user: '', password: '', label: '' })
const addingHost = ref(false)

function openAddHostModal() {
  addHostForm.value = { host: '', user: client.value?.user ?? '', password: '', label: '' }
  showAddHostModal.value = true
}

async function handleAddHost() {
  if (!client.value || !addHostForm.value.host) return
  addingHost.value = true
  try {
    await remotesApi.addHost(client.value.id, addHostForm.value)
    await remotesStore.load()
    message.success('Host added')
    showAddHostModal.value = false
  } catch (e: any) {
    message.error(`Failed to add host: ${e.message}`)
  } finally {
    addingHost.value = false
  }
}

// --- Inline name editing ---
const editingName = ref(false)
const editNameValue = ref('')

function startEditName() {
  editNameValue.value = client.value?.name ?? ''
  editingName.value = true
}

async function saveName() {
  if (!client.value || !editNameValue.value.trim()) return
  try {
    await remotesApi.update(client.value.id, { name: editNameValue.value.trim() })
    await remotesStore.load()
    message.success('Name updated')
  } catch (e: any) {
    message.error(`Failed to rename: ${e.message}`)
  } finally {
    editingName.value = false
  }
}

// --- Edit client connection details ---
const editingClient = ref(false)
const editForm = ref({ host: '', user: '', password: '', projects_dir: '', sandboxes_dir: '' })

function startEditClient() {
  if (!client.value) return
  editForm.value = {
    host: client.value.host ?? '',
    user: client.value.user ?? '',
    password: '',
    projects_dir: client.value.projects_dir ?? '',
    sandboxes_dir: client.value.sandboxes_dir ?? '',
  }
  editingClient.value = true
}

async function saveClient() {
  if (!client.value) return
  try {
    const updates: Record<string, any> = {}
    if (editForm.value.host !== client.value.host) updates.host = editForm.value.host
    if (editForm.value.user !== client.value.user) updates.user = editForm.value.user
    if (editForm.value.password) updates.password = editForm.value.password
    if (editForm.value.projects_dir !== client.value.projects_dir) updates.projects_dir = editForm.value.projects_dir
    const newSandboxesDir = editForm.value.sandboxes_dir || null
    if (newSandboxesDir !== (client.value.sandboxes_dir || null)) updates.sandboxes_dir = newSandboxesDir
    if (Object.keys(updates).length === 0) {
      editingClient.value = false
      return
    }
    await remotesApi.update(client.value.id, updates)
    await remotesStore.load()
    message.success('Client updated')
  } catch (e: any) {
    message.error(`Failed to update: ${e.message}`)
  } finally {
    editingClient.value = false
  }
}

// --- Add User modal ---
const showAddUserModal = ref(false)
const newUser = ref('')
const newPassword = ref('')
const newHost = ref('')
const newProjectsDir = ref('')
const addingUser = ref(false)

function openAddUserModal() {
  newUser.value = ''
  newPassword.value = ''
  newHost.value = client.value?.host ?? ''
  newProjectsDir.value = client.value?.projects_dir ?? ''
  showAddUserModal.value = true
}

async function switchClient(remoteId: number) {
  router.push({ name: 'client-detail', params: { id: String(remoteId) } })
}

async function handleAddUser() {
  if (!client.value || !newUser.value || !newHost.value) return
  addingUser.value = true
  try {
    const created = await remotesApi.create({
      name: `${newUser.value}@${newHost.value}`,
      host: newHost.value,
      user: newUser.value,
      password: newPassword.value,
      projects_dir: newProjectsDir.value || client.value.projects_dir,
    })
    await remotesStore.load()
    message.success(`User ${newUser.value} added`)
    showAddUserModal.value = false
    router.push({ name: 'client-detail', params: { id: String(created.id) } })
  } catch (e: any) {
    message.error(`Failed to add user: ${e.message}`)
  } finally {
    addingUser.value = false
  }
}

// --- Auto-failover detection: watch stats updates to detect host changes ---
watch(clientStats, async () => {
  if (previousHost.value && client.value) {
    await remotesStore.load()
    const updated = remotesStore.getById(Number(props.id))
    if (updated && updated.host !== previousHost.value) {
      message.info(`Switched to ${updated.user}@${updated.host} (previous host unreachable)`)
      previousHost.value = updated.host
    }
  }
  if (client.value) {
    previousHost.value = client.value.host
  }
})

async function handleDiscover() {
  try {
    message.info('Discovering sandboxes...')
    const result = await remotesApi.discover(Number(props.id))
    message.success(`Discovered ${result.discovered} sandbox(es), ${result.added} new`)
    await sandboxesStore.load()
  } catch (e: any) {
    message.error(`Discovery failed: ${e.message}`)
  }
}

async function handleStart(sandbox: Sandbox) {
  try {
    message.info(`Starting ${sandbox.name}...`)
    await sandboxesApi.start(sandbox.id)
    message.success(`${sandbox.name} started`)
    await sandboxesStore.load()
  } catch (e: any) {
    message.error(`Failed to start ${sandbox.name}: ${e.message}`)
  }
}

async function handleStop(sandbox: Sandbox) {
  try {
    message.info(`Stopping ${sandbox.name}...`)
    await sandboxesApi.stop(sandbox.id)
    message.success(`${sandbox.name} stopped`)
    await sandboxesStore.load()
  } catch (e: any) {
    message.error(`Failed to stop ${sandbox.name}: ${e.message}`)
  }
}

async function handleConnect(sandbox: Sandbox) {
  try {
    const info = await sandboxesApi.command(sandbox.id)
    await navigator.clipboard.writeText(info.docker_exec_command)
    message.success('Docker exec command copied to clipboard')
  } catch (e: any) {
    message.error(`Failed to get command: ${e.message}`)
  }
}

const columns: DataTableColumns<Sandbox> = [
  {
    title: 'Name',
    key: 'name',
    ellipsis: { tooltip: true },
  },
  {
    title: 'Status',
    key: 'status',
    width: 120,
    render(row) {
      return h(StatusBadge, { status: row.status })
    },
  },
  {
    title: 'SSH Port',
    key: 'ssh_port',
    width: 100,
  },
  {
    title: 'Last Seen',
    key: 'last_seen',
    render(row) {
      return row.last_seen ? new Date(row.last_seen).toLocaleString() : '--'
    },
  },
  {
    title: 'Actions',
    key: 'actions',
    width: 240,
    render(row) {
      return h(NSpace, { size: 'small' }, () => [
        row.status !== 'running'
          ? h(
              NButton,
              {
                size: 'small',
                type: 'success',
                secondary: true,
                onClick: (e: Event) => {
                  e.stopPropagation()
                  handleStart(row)
                },
              },
              () => 'Start'
            )
          : null,
        row.status === 'running'
          ? h(
              NButton,
              {
                size: 'small',
                type: 'warning',
                secondary: true,
                onClick: (e: Event) => {
                  e.stopPropagation()
                  handleStop(row)
                },
              },
              () => 'Stop'
            )
          : null,
        row.status === 'running'
          ? h(
              NButton,
              {
                size: 'small',
                type: 'info',
                secondary: true,
                onClick: (e: Event) => {
                  e.stopPropagation()
                  handleConnect(row)
                },
              },
              () => 'Connect'
            )
          : null,
      ])
    },
  },
]

function handleRowClick(row: Sandbox) {
  router.push({ name: 'sandbox-detail', params: { id: String(row.id) } })
}

const rowProps = (row: Sandbox) => ({
  style: 'cursor: pointer',
  onClick: () => handleRowClick(row),
})

async function refreshSandboxStatuses() {
  // Background: fetch live status for each sandbox on this client, update store reactively
  const sbs = clientSandboxes.value
  for (const sb of sbs) {
    try {
      const { status } = await sandboxesApi.status(sb.id)
      const idx = sandboxesStore.sandboxes.findIndex(s => s.id === sb.id)
      if (idx !== -1 && sandboxesStore.sandboxes[idx].status !== status) {
        sandboxesStore.sandboxes[idx] = { ...sandboxesStore.sandboxes[idx], status }
      }
    } catch {
      // ignore individual failures
    }
  }
}

async function initLoad() {
  initialLoading.value = true
  // Load stores in parallel for speed (stats come from WebSocket, no HTTP needed)
  await Promise.all([
    remotesStore.remotes.length ? Promise.resolve() : remotesStore.load(),
    sandboxesStore.sandboxes.length ? Promise.resolve() : sandboxesStore.load(),
  ])
  if (client.value) {
    previousHost.value = client.value.host
  }
  // Ensure this remote has a WS connection
  statsStore.connectOne(Number(props.id))
  initialLoading.value = false
  // Fire background status refresh (non-blocking)
  refreshSandboxStatuses()
  // Auto-run latency check immediately so dots + latency show on load
  pollLatency()
}

// Watch for route changes (switching between clients)
watch(() => props.id, () => {
  statsError.value = false
  editingName.value = false
  editingClient.value = false
  previousHost.value = ''
  hostLatency.value = {}
  // Stats come from store cache — switching is instant, no HTTP call needed
  // Re-run latency for the new client
  pollLatency()
})

let sandboxRefreshInterval: ReturnType<typeof setInterval> | null = null
let latencyInterval: ReturnType<typeof setInterval> | null = null

onMounted(() => {
  initLoad()
  // Refresh sandbox statuses periodically (container start/stop detection)
  sandboxRefreshInterval = setInterval(refreshSandboxStatuses, 10000)
  // Poll latency every 10 seconds
  latencyInterval = setInterval(pollLatency, 10000)
})

onUnmounted(() => {
  if (sandboxRefreshInterval) clearInterval(sandboxRefreshInterval)
  if (latencyInterval) clearInterval(latencyInterval)
})
</script>

<template>
  <div>
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px">
      <div style="display: flex; align-items: center; gap: 12px">
        <n-button text @click="router.push({ name: 'clients' })">
          &larr; Clients
        </n-button>
        <template v-if="editingName">
          <n-input
            v-model:value="editNameValue"
            size="small"
            style="width: 250px"
            @keyup.enter="saveName"
            @keyup.escape="editingName = false"
          />
          <n-button text size="small" type="primary" @click="saveName">Save</n-button>
          <n-button text size="small" @click="editingName = false">Cancel</n-button>
        </template>
        <template v-else>
          <h2 style="color: #e2e8f0; margin: 0">{{ client?.name ?? 'Client' }}</h2>
          <n-button text size="tiny" style="color: #64748b" @click="startEditName">
            Edit
          </n-button>
        </template>
      </div>
      <n-space>
        <!-- Client switcher for remote clients -->
        <template v-if="client && !client.is_local && allRemoteClients.length > 1">
          <n-select
            :value="Number(id)"
            :options="allRemoteClients"
            size="small"
            style="width: 280px"
            @update:value="switchClient"
          />
        </template>
        <n-button v-if="client && !client.is_local" secondary size="small" @click="openAddUserModal">
          Add User
        </n-button>
        <n-button type="primary" @click="handleDiscover">
          Discover Sandboxes
        </n-button>
      </n-space>
    </div>

    <n-card title="Client Information" style="margin-bottom: 24px">
      <template #header-extra>
        <n-button
          v-if="client && !editingClient"
          text size="small"
          @click="startEditClient"
        >
          Edit
        </n-button>
      </template>
      <template v-if="client && editingClient">
        <n-form label-placement="left" label-width="100px">
          <n-form-item label="Host">
            <n-input v-model:value="editForm.host" placeholder="IP or hostname" />
          </n-form-item>
          <n-form-item label="User">
            <n-input v-model:value="editForm.user" placeholder="SSH user" />
          </n-form-item>
          <n-form-item label="Password">
            <n-input
              v-model:value="editForm.password"
              type="password"
              show-password-on="click"
              placeholder="Leave blank to keep current"
            />
          </n-form-item>
          <n-form-item v-if="client.is_local" label="Platform Running At">
            <n-input v-model:value="editForm.projects_dir" placeholder="/workspace" />
          </n-form-item>
        </n-form>
        <div style="display: flex; justify-content: flex-end; gap: 8px">
          <n-button @click="editingClient = false">Cancel</n-button>
          <n-button type="primary" @click="saveClient">Save</n-button>
        </div>
      </template>
      <template v-else-if="client">
        <n-descriptions bordered :column="2" label-placement="left">
          <n-descriptions-item label="Name">
            {{ client.name }}
          </n-descriptions-item>
          <n-descriptions-item label="Connection" :span="1">
            <template v-if="client.is_local">
              localhost
            </template>
            <template v-else>
              <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap">
                <n-select
                  v-if="clientHosts.length > 0"
                  :value="activeHostId"
                  :options="hostOptions"
                  size="small"
                  style="min-width: 220px; flex: 1"
                  :render-label="(option: SelectOption) => {
                    const host = clientHosts.find(h => h.id === option.value)
                    if (!host) return option.label as string
                    const dot = hostDotColor(host)
                    const isActive = host.id === activeHostId
                    const latStr = hostLatencyLabel(host.id)
                    return h('span', { style: 'display: flex; align-items: center; gap: 6px' }, [
                      h('span', { style: `width: 8px; height: 8px; border-radius: 50%; background: ${dot}; display: inline-block; flex-shrink: 0` }),
                      h('span', null, option.label as string),
                      latStr ? h('span', { style: 'color: #94a3b8; font-size: 11px' }, latStr) : null,
                      isActive ? h(NTag, { size: 'tiny', type: 'success', bordered: false, style: 'margin-left: 4px' }, () => 'active') : null,
                    ])
                  }"
                  @update:value="handleActivateHost"
                />
                <span v-else style="color: #94a3b8">{{ client.user }}@{{ client.host }}</span>
                <n-button
                  size="tiny"
                  secondary
                  :loading="testingHosts"
                  @click="handleTestAllHosts"
                >
                  Test All
                </n-button>
                <n-button size="tiny" secondary @click="openAddHostModal">
                  + Add
                </n-button>
              </div>
              <!-- Host list with delete buttons for non-active entries -->
              <div v-if="clientHosts.length > 1" style="margin-top: 8px; display: flex; flex-wrap: wrap; gap: 4px">
                <n-tag
                  v-for="host in clientHosts"
                  :key="host.id"
                  size="small"
                  :type="host.id === activeHostId ? 'success' : 'default'"
                  :closable="host.id !== activeHostId && clientHosts.length > 1"
                  @close="handleDeleteHost(host.id)"
                >
                  <template #avatar>
                    <span :style="{ width: '6px', height: '6px', borderRadius: '50%', background: hostDotColor(host), display: 'inline-block' }" />
                  </template>
                  {{ host.user }}@{{ host.host }}{{ host.label ? ` (${host.label})` : '' }}{{ hostLatencyLabel(host.id) }}
                </n-tag>
              </div>
            </template>
          </n-descriptions-item>
          <n-descriptions-item v-if="client.is_local" label="Platform Running At">
            {{ client.projects_dir }}
          </n-descriptions-item>
          <n-descriptions-item label="Created At">
            {{ new Date(client.created_at).toLocaleString() }}
          </n-descriptions-item>
        </n-descriptions>
      </template>
      <template v-else>
        <n-skeleton text :repeat="3" />
      </template>
    </n-card>

    <!-- System Resources with loading state -->
    <n-card title="System Resources" style="margin-bottom: 24px">
      <template v-if="statsLoading && !clientStats">
        <div style="display: flex; align-items: center; gap: 8px; color: #94a3b8; padding: 20px 0">
          <n-spin :size="16" />
          <span>Loading system stats...</span>
        </div>
      </template>
      <template v-else-if="clientStats">
        <n-grid :x-gap="16" :y-gap="16" :cols="4">
          <n-gi>
            <n-statistic label="CPU Cores" :value="clientStats.cpu_count" />
          </n-gi>
          <n-gi>
            <n-statistic label="CPU Usage" :value="clientStats.cpu_percent">
              <template #suffix>%</template>
            </n-statistic>
            <n-progress
              type="line"
              :percentage="Math.min(clientStats.cpu_percent, 100)"
              :show-indicator="false"
              :color="clientStats.cpu_percent > 80 ? '#e88080' : clientStats.cpu_percent > 50 ? '#f0a020' : '#63e2b7'"
              style="margin-top: 6px"
            />
          </n-gi>
          <n-gi>
            <n-statistic label="RAM Total" :value="Math.round(clientStats.mem_total_mb / 1024)">
              <template #suffix>GB</template>
            </n-statistic>
          </n-gi>
          <n-gi>
            <n-statistic label="RAM Used" :value="Math.round(clientStats.mem_used_mb / 1024)">
              <template #suffix>GB</template>
            </n-statistic>
            <n-progress
              type="line"
              :percentage="Math.min(clientStats.mem_percent, 100)"
              :show-indicator="false"
              :color="clientStats.mem_percent > 80 ? '#e88080' : clientStats.mem_percent > 50 ? '#f0a020' : '#63e2b7'"
              style="margin-top: 6px"
            />
          </n-gi>
          <n-gi>
            <n-statistic label="Disk Total" :value="clientStats.disk_total_gb">
              <template #suffix>GB</template>
            </n-statistic>
          </n-gi>
          <n-gi>
            <n-statistic label="Disk Free" :value="clientStats.disk_total_gb - clientStats.disk_used_gb">
              <template #suffix>GB</template>
            </n-statistic>
            <n-progress
              type="line"
              :percentage="Math.min(clientStats.disk_percent, 100)"
              :show-indicator="false"
              :color="clientStats.disk_percent > 80 ? '#e88080' : clientStats.disk_percent > 50 ? '#f0a020' : '#63e2b7'"
              style="margin-top: 6px"
            />
          </n-gi>
          <n-gi>
            <n-statistic label="Memory Pressure" :value="clientStats.mem_percent">
              <template #suffix>%</template>
            </n-statistic>
          </n-gi>
          <n-gi>
            <n-statistic label="Uptime" :value="clientStats.uptime || '--'" />
          </n-gi>
        </n-grid>
        <!-- GPU Section (only shown when GPU is present) -->
        <template v-if="clientStats.gpu_name">
          <n-divider style="margin: 16px 0 12px" />
          <div style="color: #94a3b8; font-size: 13px; font-weight: 600; margin-bottom: 12px">GPU</div>
          <n-grid :x-gap="16" :y-gap="16" :cols="4">
            <n-gi>
              <n-statistic label="GPU" :value="clientStats.gpu_name" />
            </n-gi>
            <n-gi>
              <n-statistic label="GPU Utilization" :value="clientStats.gpu_utilization">
                <template #suffix>%</template>
              </n-statistic>
              <n-progress
                type="line"
                :percentage="Math.min(clientStats.gpu_utilization, 100)"
                :show-indicator="false"
                :color="clientStats.gpu_utilization > 80 ? '#e88080' : clientStats.gpu_utilization > 50 ? '#f0a020' : '#63e2b7'"
                style="margin-top: 6px"
              />
            </n-gi>
            <n-gi>
              <n-statistic label="VRAM Used" :value="clientStats.gpu_memory_used_mb">
                <template #suffix>/ {{ clientStats.gpu_memory_total_mb }} MB</template>
              </n-statistic>
              <n-progress
                type="line"
                :percentage="clientStats.gpu_memory_total_mb > 0 ? Math.min(clientStats.gpu_memory_used_mb / clientStats.gpu_memory_total_mb * 100, 100) : 0"
                :show-indicator="false"
                :color="(clientStats.gpu_memory_total_mb > 0 ? clientStats.gpu_memory_used_mb / clientStats.gpu_memory_total_mb * 100 : 0) > 80 ? '#e88080' : (clientStats.gpu_memory_total_mb > 0 ? clientStats.gpu_memory_used_mb / clientStats.gpu_memory_total_mb * 100 : 0) > 50 ? '#f0a020' : '#63e2b7'"
                style="margin-top: 6px"
              />
            </n-gi>
            <n-gi>
              <n-statistic label="GPU Temp" :value="clientStats.gpu_temp_c">
                <template #suffix>&deg;C</template>
              </n-statistic>
            </n-gi>
          </n-grid>
        </template>
      </template>
      <template v-else-if="statsError">
        <n-alert type="warning" title="Stats unavailable" style="margin-bottom: 0">
          Could not load system stats. The remote host may be unreachable or the commands failed.
          <template #action>
            <n-button size="small" @click="statsStore.connectOne(Number(props.id))">Retry</n-button>
          </template>
        </n-alert>
      </template>
      <template v-else>
        <span style="color: #94a3b8">Stats unavailable</span>
      </template>
    </n-card>

    <n-card title="Sandboxes on this Client">
      <n-data-table
        :columns="columns"
        :data="clientSandboxes"
        :loading="sandboxesStore.loading"
        :row-props="rowProps"
        :bordered="false"
        striped
      />
    </n-card>

    <!-- Add Host Modal -->
    <n-modal
      v-model:show="showAddHostModal"
      preset="card"
      title="Add Host IP"
      style="width: 460px"
    >
      <p style="color: #94a3b8; margin-bottom: 16px; font-size: 13px">
        Add an alternative IP/hostname for this remote. Each entry has its own credentials.
      </p>
      <n-form label-placement="left" label-width="110px">
        <n-form-item label="Host">
          <n-input v-model:value="addHostForm.host" placeholder="IP or hostname" />
        </n-form-item>
        <n-form-item label="User">
          <n-input v-model:value="addHostForm.user" placeholder="SSH user" />
        </n-form-item>
        <n-form-item label="Password">
          <n-input
            v-model:value="addHostForm.password"
            type="password"
            show-password-on="click"
            placeholder="SSH password"
          />
        </n-form-item>
        <n-form-item label="Label">
          <n-input v-model:value="addHostForm.label" placeholder="e.g. LAN, VPN (optional)" />
        </n-form-item>
      </n-form>
      <div style="display: flex; justify-content: flex-end; gap: 8px; margin-top: 8px">
        <n-button @click="showAddHostModal = false">Cancel</n-button>
        <n-button
          type="primary"
          :loading="addingHost"
          :disabled="!addHostForm.host"
          @click="handleAddHost"
        >
          Add Host
        </n-button>
      </div>
    </n-modal>

    <!-- Add User Modal -->
    <n-modal
      v-model:show="showAddUserModal"
      preset="card"
      title="Add Client"
      style="width: 460px"
    >
      <p style="color: #94a3b8; margin-bottom: 16px; font-size: 13px">
        Add a new SSH client. Host and projects directory are pre-filled from the current client.
      </p>
      <n-form label-placement="left" label-width="110px">
        <n-form-item label="Host">
          <n-input v-model:value="newHost" placeholder="IP or hostname" />
        </n-form-item>
        <n-form-item label="User">
          <n-input v-model:value="newUser" placeholder="e.g. root" />
        </n-form-item>
        <n-form-item label="Password">
          <n-input
            v-model:value="newPassword"
            type="password"
            show-password-on="click"
            placeholder="SSH password"
          />
        </n-form-item>
        <n-form-item label="Projects Dir">
          <n-input v-model:value="newProjectsDir" placeholder="/workspace" />
        </n-form-item>
      </n-form>
      <div style="display: flex; justify-content: flex-end; gap: 8px; margin-top: 8px">
        <n-button @click="showAddUserModal = false">Cancel</n-button>
        <n-button
          type="primary"
          :loading="addingUser"
          :disabled="!newUser || !newPassword || !newHost"
          @click="handleAddUser"
        >
          Add Client
        </n-button>
      </div>
    </n-modal>
  </div>
</template>
