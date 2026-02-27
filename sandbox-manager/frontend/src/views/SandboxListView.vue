<script setup lang="ts">
import { h, ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { NButton, NSpace, useMessage } from 'naive-ui'
import type { DataTableColumns, SelectOption } from 'naive-ui'
import { useSandboxesStore } from '@/stores/sandboxes'
import { useRemotesStore } from '@/stores/remotes'
import { sandboxesApi } from '@/api/sandboxes'
import { remotesApi } from '@/api/remotes'
import { systemApi } from '@/api/system'
import { wsUrl } from '@/api/client'
import StatusBadge from '@/components/common/StatusBadge.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import type { Sandbox } from '@/types/api'

const router = useRouter()
const message = useMessage()
const sandboxesStore = useSandboxesStore()
const remotesStore = useRemotesStore()

const searchQuery = ref('')
const statusFilter = ref<string | null>(null)
const activeTab = ref('sandboxes')

const statusOptions: SelectOption[] = [
  { label: 'All Statuses', value: '' },
  { label: 'Running', value: 'running' },
  { label: 'Stopped', value: 'stopped' },
  { label: 'Exited', value: 'exited' },
  { label: 'Error', value: 'error' },
]

const filteredSandboxes = computed(() => {
  let result = sandboxesStore.sandboxes

  if (searchQuery.value) {
    const query = searchQuery.value.toLowerCase()
    result = result.filter(
      (s) =>
        s.name.toLowerCase().includes(query) ||
        (s.remote_name && s.remote_name.toLowerCase().includes(query)) ||
        (s.remote_host && s.remote_host.toLowerCase().includes(query))
    )
  }

  if (statusFilter.value) {
    result = result.filter((s) => s.status === statusFilter.value)
  }

  return result
})

// --- Sandboxes tab actions ---

async function handleStart(sandbox: Sandbox) {
  try {
    message.info(`Starting ${sandbox.name}...`)
    await sandboxesApi.start(sandbox.id)
    message.success(`${sandbox.name} started`)
    await sandboxesStore.load()
    sandboxesStore.loadStats(sandbox.id)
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
    delete sandboxesStore.statsCache[sandbox.id]
  } catch (e: any) {
    message.error(`Failed to stop ${sandbox.name}: ${e.message}`)
  }
}

function handleTerminal(sandbox: Sandbox) {
  router.push({ name: 'terminal', params: { id: String(sandbox.id) } })
}

const columns = computed<DataTableColumns<Sandbox>>(() => [
  {
    title: 'Name',
    key: 'name',
    ellipsis: { tooltip: true },
  },
  {
    title: 'Client',
    key: 'remote_name',
    render(row) {
      return row.remote_name ?? row.remote_host ?? 'Local'
    },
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
    title: 'Container User',
    key: 'container_user',
    width: 140,
  },
  {
    title: 'CPU',
    key: 'cpu',
    width: 80,
    render(row) {
      const stats = sandboxesStore.statsCache[row.id]
      if (!stats || row.status !== 'running') return '--'
      return `${stats.cpu_percent.toFixed(1)}%`
    },
  },
  {
    title: 'Memory',
    key: 'memory',
    width: 120,
    render(row) {
      const stats = sandboxesStore.statsCache[row.id]
      if (!stats || row.status !== 'running') return '--'
      return stats.mem_usage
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
                  handleTerminal(row)
                },
              },
              () => 'Terminal'
            )
          : null,
      ])
    },
  },
])

function handleRowClick(row: Sandbox) {
  router.push({ name: 'sandbox-detail', params: { id: String(row.id) } })
}

const rowProps = (row: Sandbox) => ({
  style: 'cursor: pointer',
  onClick: () => handleRowClick(row),
})

// --- Danger Zone: Create ---
const createRemoteId = ref<number | null>(null)
const createName = ref('')
const createSshPort = ref<number | null>(null)
const createUser = ref('root')
const createSandboxesDir = ref('')
const creating = ref(false)

const remoteOptions = computed(() =>
  remotesStore.remotes.map((r) => ({ label: r.name, value: r.id }))
)

async function handleRemoteChange(remoteId: number) {
  createRemoteId.value = remoteId
  if (!remoteId) return
  // Pre-populate sandboxes_dir from selected client
  const remote = remotesStore.getById(remoteId)
  if (remote) {
    createSandboxesDir.value = remote.sandboxes_dir || remote.projects_dir || ''
  }
  try {
    const { port } = await remotesApi.availablePort(remoteId)
    createSshPort.value = port
  } catch {
    createSshPort.value = 2222
  }
}

async function handleCreate() {
  if (!createRemoteId.value || !createName.value) {
    message.warning('Please select a client and provide a name')
    return
  }
  creating.value = true
  try {
    // Update client's sandboxes_dir if user changed it ("last used = new default")
    const remote = remotesStore.getById(createRemoteId.value)
    if (remote && createSandboxesDir.value) {
      const currentDir = remote.sandboxes_dir || remote.projects_dir || ''
      if (createSandboxesDir.value !== currentDir) {
        await remotesApi.update(createRemoteId.value, { sandboxes_dir: createSandboxesDir.value })
        await remotesStore.load()
      }
    }
    const sandbox = await sandboxesApi.create(createRemoteId.value, {
      name: createName.value,
      ssh_port: createSshPort.value ?? undefined,
      container_user: createUser.value || undefined,
    })
    message.success(`Sandbox "${createName.value}" created — building...`)
    createName.value = ''
    createSshPort.value = null
    createUser.value = 'root'
    createSandboxesDir.value = ''
    createRemoteId.value = null
    await sandboxesStore.load()
    // Automatically trigger the build
    startBuild(sandbox.id, false)
  } catch (e: any) {
    message.error(`Failed to create sandbox: ${e.message}`)
  } finally {
    creating.value = false
  }
}

// --- Shared build logic ---
const building = ref(false)
const buildProgress = ref(0)
const buildStep = ref('')
const buildMessages = ref<string[]>([])
const buildComplete = ref(false)
const buildSuccess = ref(false)

function startBuild(sandboxId: number, rebuild: boolean) {
  building.value = true
  buildComplete.value = false
  buildSuccess.value = false
  buildProgress.value = 0
  buildStep.value = ''
  buildMessages.value = []

  const url = wsUrl(`/ws/build/${sandboxId}?rebuild=${rebuild}`)
  const ws = new WebSocket(url)

  ws.onmessage = (event) => {
    const data = JSON.parse(event.data)
    if (data.type === 'build_progress') {
      buildProgress.value = data.progress
      buildStep.value = data.step
      buildMessages.value.push(data.message)
    } else if (data.type === 'build_complete') {
      buildComplete.value = true
      buildSuccess.value = data.success
      buildMessages.value.push(data.message)
      building.value = false
      sandboxesStore.load()
    }
  }

  ws.onerror = () => {
    buildComplete.value = true
    buildSuccess.value = false
    buildMessages.value.push('WebSocket connection error')
    building.value = false
  }

  ws.onclose = () => {
    if (!buildComplete.value) {
      buildComplete.value = true
      buildSuccess.value = false
      buildMessages.value.push('Connection closed unexpectedly')
      building.value = false
    }
  }
}

// --- Danger Zone: Rebuild ---
const rebuildSandboxId = ref<number | null>(null)
const showRebuildConfirm = ref(false)

const sandboxOptions = computed(() =>
  sandboxesStore.sandboxes
    .filter((s) => ['running', 'stopped', 'error'].includes(s.status))
    .map((s) => ({ label: `${s.name} (${s.status})`, value: s.id }))
)

function handleRebuild() {
  if (!rebuildSandboxId.value) {
    message.warning('Please select a sandbox to rebuild')
    return
  }
  showRebuildConfirm.value = true
}

function confirmRebuild() {
  showRebuildConfirm.value = false
  startBuild(rebuildSandboxId.value!, true)
}

// --- Danger Zone: Delete ---
const deleteSandboxId = ref<number | null>(null)
const removeFiles = ref(false)
const showRemoveConfirm = ref(false)
const removeLoading = ref(false)

const deleteSandboxOptions = computed(() =>
  sandboxesStore.sandboxes.map((s) => ({ label: `${s.name} (${s.status})`, value: s.id }))
)

function handleDelete() {
  if (!deleteSandboxId.value) {
    message.warning('Please select a sandbox to delete')
    return
  }
  removeFiles.value = false
  showRemoveConfirm.value = true
}

async function confirmRemove() {
  showRemoveConfirm.value = false
  removeLoading.value = true
  try {
    const sandbox = sandboxesStore.getById(deleteSandboxId.value!)
    message.info('Deleting sandbox...')
    await sandboxesApi.delete(deleteSandboxId.value!, removeFiles.value)
    message.success(`${sandbox?.name ?? 'Sandbox'} deleted`)
    deleteSandboxId.value = null
    await sandboxesStore.load()
  } catch (e: any) {
    message.error(`Failed to remove: ${e.message}`)
  } finally {
    removeLoading.value = false
  }
}

// --- Init ---
onMounted(async () => {
  if (!sandboxesStore.sandboxes.length) await sandboxesStore.load()
  remotesStore.load()
  const running = sandboxesStore.sandboxes.filter(s => s.status === 'running')
  await Promise.allSettled(running.map(s => sandboxesStore.loadStats(s.id)))
  // Background: refresh all sandbox statuses then reload store + stats
  systemApi.refresh().then(async () => {
    await sandboxesStore.load()
    const nowRunning = sandboxesStore.sandboxes.filter(s => s.status === 'running')
    await Promise.allSettled(nowRunning.map(s => sandboxesStore.loadStats(s.id)))
  }).catch(() => {})
})
</script>

<template>
  <div>
    <h2 style="margin-bottom: 20px; color: #e2e8f0">Sandboxes</h2>

    <n-tabs v-model:value="activeTab" type="line">
      <!-- Sandboxes Tab -->
      <n-tab-pane name="sandboxes" tab="Sandboxes">
        <n-card style="margin-bottom: 16px">
          <n-space align="center" :size="12">
            <n-input
              v-model:value="searchQuery"
              placeholder="Search by name or client..."
              clearable
              style="width: 300px"
            />
            <n-select
              v-model:value="statusFilter"
              :options="statusOptions"
              placeholder="Filter by status"
              clearable
              style="width: 180px"
            />
          </n-space>
        </n-card>

        <n-card>
          <n-data-table
            :columns="columns"
            :data="filteredSandboxes"
            :loading="sandboxesStore.loading"
            :row-props="rowProps"
            :bordered="false"
            striped
          />
        </n-card>
      </n-tab-pane>

      <!-- Danger Zone Tab -->
      <n-tab-pane name="danger-zone">
        <template #tab>
          <span style="color: #e88080">⚠ Danger Zone</span>
        </template>

        <!-- Create New Sandbox -->
        <n-card
          title="Create New Sandbox"
          style="margin-bottom: 16px; border-left: 3px solid #f0a020"
        >
          <n-form label-placement="left" label-width="130px" style="max-width: 520px">
            <n-form-item label="Client">
              <n-select
                :value="createRemoteId"
                :options="remoteOptions"
                placeholder="Select a client..."
                @update:value="handleRemoteChange"
              />
            </n-form-item>
            <n-form-item label="Sandbox Name">
              <n-input v-model:value="createName" placeholder="my-sandbox" />
            </n-form-item>
            <n-form-item label="SSH Port">
              <n-input-number
                v-model:value="createSshPort"
                :min="1024"
                :max="65535"
                placeholder="Auto-assigned"
                style="width: 100%"
              />
            </n-form-item>
            <n-form-item label="Sandboxes Dir">
              <n-input v-model:value="createSandboxesDir" placeholder="Same as Projects Dir" />
            </n-form-item>
            <n-form-item label="Container User">
              <n-input v-model:value="createUser" placeholder="root" />
            </n-form-item>
            <n-form-item label=" ">
              <n-button
                type="primary"
                :loading="creating"
                :disabled="!createRemoteId || !createName"
                @click="handleCreate"
              >
                Create Sandbox
              </n-button>
            </n-form-item>
          </n-form>
        </n-card>

        <!-- Rebuild Sandbox -->
        <n-card
          title="Rebuild Sandbox"
          style="margin-bottom: 16px; border-left: 3px solid #e06060"
        >
          <p style="color: #94a3b8; font-size: 13px; margin-bottom: 12px">
            Tears down the existing container and rebuilds from scratch with --no-cache.
          </p>
          <n-space align="center" :size="12" style="margin-bottom: 12px">
            <n-select
              v-model:value="rebuildSandboxId"
              :options="sandboxOptions"
              placeholder="Select a sandbox..."
              style="width: 300px"
            />
            <n-button
              type="warning"
              :loading="building"
              :disabled="!rebuildSandboxId"
              @click="handleRebuild"
            >
              Rebuild
            </n-button>
          </n-space>

        </n-card>

        <!-- Build Progress (shared by Create and Rebuild) -->
        <n-card
          v-if="building || buildComplete"
          title="Build Progress"
          style="margin-bottom: 16px; border-left: 3px solid #63e2b7"
        >
          <n-progress
            type="line"
            :percentage="buildProgress"
            :status="buildComplete ? (buildSuccess ? 'success' : 'error') : 'default'"
            indicator-placement="inside"
            style="margin-bottom: 8px"
          />
          <div v-if="buildStep" style="color: #94a3b8; font-size: 13px; margin-bottom: 8px">
            Step: {{ buildStep }}
          </div>
          <div style="
            background: #0f172a;
            color: #e2e8f0;
            padding: 12px;
            border-radius: 6px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 12px;
            line-height: 1.6;
            max-height: 300px;
            overflow-y: auto;
            border: 1px solid #334155;
          ">
            <div v-for="(msg, i) in buildMessages" :key="i">{{ msg }}</div>
          </div>
        </n-card>

        <!-- Delete Sandbox -->
        <n-card
          title="Delete Sandbox"
          style="margin-bottom: 16px; border-left: 3px solid #e06060"
        >
          <p style="color: #94a3b8; font-size: 13px; margin-bottom: 12px">
            Permanently destroys the container and its volumes. This action cannot be undone.
          </p>
          <n-space align="center" :size="12">
            <n-select
              v-model:value="deleteSandboxId"
              :options="deleteSandboxOptions"
              placeholder="Select a sandbox..."
              style="width: 300px"
            />
            <n-button
              type="error"
              :loading="removeLoading"
              :disabled="!deleteSandboxId"
              @click="handleDelete"
            >
              Delete
            </n-button>
          </n-space>
        </n-card>

        <!-- Rebuild Confirm Dialog -->
        <ConfirmDialog
          :show="showRebuildConfirm"
          title="Rebuild Container"
          content="This will tear down the existing container and rebuild from scratch with --no-cache. Continue?"
          positive-text="Rebuild"
          @confirm="confirmRebuild"
          @cancel="showRebuildConfirm = false"
          @update:show="showRebuildConfirm = $event"
        />

        <!-- Remove Confirm Modal -->
        <n-modal
          :show="showRemoveConfirm"
          preset="dialog"
          title="Remove Container"
          positive-text="Remove"
          negative-text="Cancel"
          @positive-click="confirmRemove"
          @negative-click="showRemoveConfirm = false"
          @update:show="showRemoveConfirm = $event"
        >
          <div>
            <p>This will destroy the container and its volumes. This action cannot be undone.</p>
            <n-checkbox v-model:checked="removeFiles">
              Also delete sandbox files on disk
            </n-checkbox>
          </div>
        </n-modal>
      </n-tab-pane>
    </n-tabs>
  </div>
</template>
