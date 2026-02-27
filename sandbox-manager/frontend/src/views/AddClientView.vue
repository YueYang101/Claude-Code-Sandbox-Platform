<script setup lang="ts">
import { ref, computed, h, onMounted, onUnmounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { NTag, useMessage } from 'naive-ui'
import type { DataTableColumns, DataTableRowKey } from 'naive-ui'
import {
  CheckCircle, AlertTriangle, XCircle, MinusCircle,
  Monitor, Server, Loader2,
} from 'lucide-vue-next'
import { setupApi } from '@/api/setup'
import { remotesApi } from '@/api/remotes'
import { sandboxesApi } from '@/api/sandboxes'
import { useSetupStore } from '@/stores/setup'
import { useRemotesStore } from '@/stores/remotes'
import { useSandboxesStore } from '@/stores/sandboxes'
import { useWebSocket } from '@/composables/useWebSocket'
import type { CheckItem, LevelResult, DockerContainer } from '@/types/api'
import type { BuildProgress, BuildComplete } from '@/types/ws'

const router = useRouter()
const message = useMessage()
const setupStore = useSetupStore()
const remotesStore = useRemotesStore()
const sandboxesStore = useSandboxesStore()

// ============================================================
// Step 1: Target
// ============================================================
function selectTarget(type: 'local' | 'remote') {
  setupStore.targetType = type
  setupStore.connectionTested = false
  setupStore.selectedRemoteId = null
}

// ============================================================
// Step 2: Connection
// ============================================================
const connectionTesting = ref(false)
const connectionResult = ref<{ connected: boolean; message: string; docker_version?: string } | null>(null)
const savingHost = ref(false)

async function testConnection() {
  connectionTesting.value = true
  connectionResult.value = null
  try {
    if (setupStore.targetType === 'local') {
      connectionResult.value = await remotesApi.testConnection({ is_local: true })
    } else {
      const creds = setupStore.credentials
      connectionResult.value = await remotesApi.testConnection({
        host: creds.host,
        user: creds.user,
        password: creds.password,
      })
    }
    setupStore.connectionTested = connectionResult.value.connected
  } catch (e: any) {
    connectionResult.value = { connected: false, message: e.message }
    setupStore.connectionTested = false
  } finally {
    connectionTesting.value = false
  }
}

async function saveHostAndProceed() {
  savingHost.value = true
  try {
    if (setupStore.targetType === 'local') {
      // Check if local remote already exists
      const existing = remotesStore.remotes.find(r => r.is_local)
      if (existing) {
        setupStore.selectedRemoteId = existing.id
      } else {
        const created = await remotesApi.create({
          name: 'Local Client',
          is_local: true,
          projects_dir: setupStore.credentials.projects_dir || '~/Desktop/Projects',
          sandboxes_dir: setupStore.credentials.sandboxes_dir || null,
        })
        await remotesStore.load()
        setupStore.selectedRemoteId = created.id
      }
    } else {
      const creds = setupStore.credentials
      // Check for duplicate host+user
      const existing = remotesStore.remotes.find(
        r => r.host === creds.host && r.user === creds.user
      )
      if (existing) {
        // Update credentials if they changed
        await remotesApi.update(existing.id, {
          password: creds.password,
          projects_dir: creds.projects_dir,
          sandboxes_dir: creds.sandboxes_dir || null,
        })
        await remotesStore.load()
        setupStore.selectedRemoteId = existing.id
      } else {
        const created = await remotesApi.create({
          name: `${creds.user}@${creds.host}`,
          host: creds.host,
          user: creds.user,
          password: creds.password,
          projects_dir: creds.projects_dir,
          sandboxes_dir: creds.sandboxes_dir || null,
        })
        await remotesStore.load()
        setupStore.selectedRemoteId = created.id
      }
    }
    currentStep.value = 3
    // Auto-run system check
    runSystemCheck()
  } catch (e: any) {
    message.error(`Failed to save host: ${e.message}`)
  } finally {
    savingHost.value = false
  }
}

// ============================================================
// Step 3: System Check (L1)
// ============================================================
const l1Loading = ref(false)
const l1Result = ref<LevelResult | null>(null)

async function runSystemCheck() {
  if (!setupStore.selectedRemoteId) return
  l1Loading.value = true
  try {
    const result = await setupApi.checkSystem(setupStore.selectedRemoteId)
    l1Result.value = result
    setupStore.setResult(1, result)
  } catch (e: any) {
    message.error(`System check failed: ${e.message}`)
  } finally {
    l1Loading.value = false
  }
}

// ============================================================
// Step 4: Docker Check (L2)
// ============================================================
const l2Loading = ref(false)
const l2Result = ref<LevelResult | null>(null)
const dockerInstalling = ref(false)

async function runDockerCheck() {
  if (!setupStore.selectedRemoteId) return
  l2Loading.value = true
  try {
    const result = await setupApi.checkDocker(setupStore.selectedRemoteId)
    l2Result.value = result
    setupStore.setResult(2, result)
  } catch (e: any) {
    message.error(`Docker check failed: ${e.message}`)
  } finally {
    l2Loading.value = false
  }
}

async function installDocker() {
  if (!setupStore.selectedRemoteId) return
  dockerInstalling.value = true
  try {
    const result = await setupApi.installDocker(setupStore.selectedRemoteId)
    if (result.success) {
      message.success('Docker installed successfully')
      await runDockerCheck()
    } else {
      message.error(`Docker install failed: ${result.message}`)
    }
  } catch (e: any) {
    message.error(`Docker install failed: ${e.message}`)
  } finally {
    dockerInstalling.value = false
  }
}

// ============================================================
// Step 5: Register / Create
// ============================================================

// --- Container discovery ---
const containers = ref<DockerContainer[]>([])
const containersLoading = ref(false)
const checkedRowKeys = ref<DataTableRowKey[]>([])
const registerLoading = ref(false)
let containerPollTimer: ReturnType<typeof setInterval> | null = null

async function loadContainers() {
  if (!setupStore.selectedRemoteId) return
  containersLoading.value = true
  try {
    const result = await remotesApi.containers(setupStore.selectedRemoteId)
    containers.value = result.containers
  } catch (e: any) {
    // silently fail on polling errors
  } finally {
    containersLoading.value = false
  }
}

function startContainerPolling() {
  loadContainers()
  containerPollTimer = setInterval(loadContainers, 5000)
}

function stopContainerPolling() {
  if (containerPollTimer) {
    clearInterval(containerPollTimer)
    containerPollTimer = null
  }
}

async function registerSelected() {
  if (!setupStore.selectedRemoteId || checkedRowKeys.value.length === 0) return
  registerLoading.value = true
  let successCount = 0
  try {
    for (const containerName of checkedRowKeys.value) {
      try {
        await sandboxesApi.register(setupStore.selectedRemoteId, {
          container_name: String(containerName),
          container_user: 'root',
        })
        successCount++
      } catch (e: any) {
        message.error(`Failed to register ${containerName}: ${e.message}`)
      }
    }
    if (successCount > 0) {
      message.success(`Registered ${successCount} container(s)`)
      checkedRowKeys.value = []
      await sandboxesStore.load()
      await loadContainers()
    }
  } finally {
    registerLoading.value = false
  }
}

const containerColumns = computed<DataTableColumns<DockerContainer>>(() => [
  {
    type: 'selection',
    disabled(row: DockerContainer) {
      return row.is_registered
    },
  },
  {
    title: 'Container',
    key: 'name',
    render(row) {
      if (row.is_registered) {
        return h('span', { style: 'display: flex; align-items: center; gap: 8px' }, [
          row.name,
          h(NTag, { type: 'success', size: 'small', round: true }, () => 'Registered'),
        ])
      }
      return row.name
    },
  },
  {
    title: 'Image',
    key: 'image',
    width: 200,
    ellipsis: { tooltip: true },
  },
  {
    title: 'State',
    key: 'state',
    width: 100,
    render(row) {
      const typeMap: Record<string, 'success' | 'error' | 'warning' | 'info'> = {
        running: 'success',
        exited: 'error',
        paused: 'warning',
        created: 'info',
      }
      return h(NTag, {
        type: typeMap[row.state] || 'default',
        size: 'small',
        round: true,
      }, () => row.state)
    },
  },
  {
    title: 'CPU',
    key: 'cpu_percent',
    width: 80,
    render(row) {
      if (row.state !== 'running') return '--'
      return `${row.cpu_percent.toFixed(1)}%`
    },
  },
  {
    title: 'Memory',
    key: 'mem_usage',
    width: 140,
    render(row) {
      if (row.state !== 'running') return '--'
      return row.mem_usage || '--'
    },
  },
  {
    title: 'Ports',
    key: 'ports',
    width: 180,
    ellipsis: { tooltip: true },
  },
])

// --- Create new sandbox ---
const sandboxName = ref('')
const sshPort = ref<number>(2222)
const containerUser = ref('root')
const portLoading = ref(false)
const provisioning = ref(false)
const buildProgress = ref(0)
const buildStep = ref('')
const buildMessages = ref<string[]>([])
const buildComplete = ref(false)
const buildSuccess = ref(false)
const buildWs = ref<ReturnType<typeof useWebSocket> | null>(null)
const showCreateForm = ref(false)

// Claude check (inline after build)
const l4Loading = ref(false)
const l4Result = ref<LevelResult | null>(null)
const claudeInstalling = ref(false)

async function loadAvailablePort() {
  if (!setupStore.selectedRemoteId) return
  portLoading.value = true
  try {
    const result = await remotesApi.availablePort(setupStore.selectedRemoteId)
    sshPort.value = result.port
  } catch {
    // keep default
  } finally {
    portLoading.value = false
  }
}

async function provisionSandbox() {
  if (!setupStore.selectedRemoteId) return
  provisioning.value = true
  buildProgress.value = 0
  buildStep.value = 'Creating sandbox...'
  buildMessages.value = []
  buildComplete.value = false
  buildSuccess.value = false

  try {
    const sandbox = await sandboxesApi.create(setupStore.selectedRemoteId, {
      name: sandboxName.value,
      ssh_port: sshPort.value,
      container_user: containerUser.value,
    })

    const ws = useWebSocket(`/ws/build/${sandbox.id}`)
    buildWs.value = ws
    ws.connect()

    watch(
      () => ws.lastMessage.value,
      (msg) => {
        if (!msg) return
        if (msg.type === 'build_progress') {
          const p = msg as BuildProgress
          buildProgress.value = p.progress
          buildStep.value = p.step
          buildMessages.value.push(p.message)
        } else if (msg.type === 'build_complete') {
          const c = msg as BuildComplete
          buildComplete.value = true
          buildSuccess.value = c.success
          provisioning.value = false
          if (c.success) {
            message.success('Sandbox created successfully')
            // Auto-run Claude check
            runClaudeCheck()
            // Refresh containers list
            loadContainers()
          } else {
            message.error(`Build failed: ${c.message}`)
          }
          ws.close()
        }
      }
    )
  } catch (e: any) {
    message.error(`Failed to create sandbox: ${e.message}`)
    provisioning.value = false
  }
}

async function runClaudeCheck() {
  if (!setupStore.selectedRemoteId) return
  l4Loading.value = true
  try {
    const result = await setupApi.checkClaude(setupStore.selectedRemoteId, sandboxName.value || undefined)
    l4Result.value = result
    setupStore.setResult(4, result)
  } catch (e: any) {
    message.error(`Claude check failed: ${e.message}`)
  } finally {
    l4Loading.value = false
  }
}

async function installClaude() {
  if (!setupStore.selectedRemoteId) return
  claudeInstalling.value = true
  try {
    const result = await setupApi.provisionClaude(setupStore.selectedRemoteId)
    if (result.success) {
      message.success('Claude installed successfully')
      await runClaudeCheck()
    } else {
      message.error(`Claude install failed: ${result.message}`)
    }
  } catch (e: any) {
    message.error(`Claude install failed: ${e.message}`)
  } finally {
    claudeInstalling.value = false
  }
}

// ============================================================
// Navigation
// ============================================================
const currentStep = ref(1)

const canGoStep2 = computed(() => setupStore.targetType !== null)
const canGoStep3 = computed(() => setupStore.connectionTested)
const canGoStep4 = computed(() => l1Result.value?.can_proceed === true)
const canGoStep5 = computed(() => l2Result.value?.can_proceed === true)

function nextStep() {
  if (currentStep.value === 1 && canGoStep2.value) {
    currentStep.value = 2
  } else if (currentStep.value === 2 && canGoStep3.value) {
    // Save host and auto-proceed (handled in saveHostAndProceed)
    saveHostAndProceed()
  } else if (currentStep.value === 3 && canGoStep4.value) {
    currentStep.value = 4
    runDockerCheck()
  } else if (currentStep.value === 4 && canGoStep5.value) {
    currentStep.value = 5
    loadAvailablePort()
    startContainerPolling()
  }
}

function prevStep() {
  if (currentStep.value === 5) {
    stopContainerPolling()
  }
  if (currentStep.value > 1) {
    currentStep.value--
  }
}

function canProceedFromStep(step: number): boolean {
  switch (step) {
    case 1: return canGoStep2.value
    case 2: return canGoStep3.value
    case 3: return canGoStep4.value
    case 4: return canGoStep5.value
    default: return false
  }
}

// ============================================================
// Check result display helpers
// ============================================================
function getStatusIcon(status: CheckItem['status']) {
  switch (status) {
    case 'pass': return CheckCircle
    case 'warn': return AlertTriangle
    case 'fail': return XCircle
    case 'skip': return MinusCircle
    default: return MinusCircle
  }
}

function getStatusColor(status: CheckItem['status']) {
  switch (status) {
    case 'pass': return '#63e2b7'
    case 'warn': return '#f2c97d'
    case 'fail': return '#e88080'
    case 'skip': return '#9ca3af'
    default: return '#9ca3af'
  }
}

function renderChecks(result: LevelResult | null) {
  return result?.checks || []
}

// ============================================================
// Init / Cleanup
// ============================================================
onMounted(async () => {
  setupStore.reset()
  await remotesStore.load()
})

onUnmounted(() => {
  stopContainerPolling()
})
</script>

<template>
  <div>
    <h2 style="margin-bottom: 20px; color: #e2e8f0">Add Client</h2>

    <n-steps :current="currentStep" style="margin-bottom: 24px">
      <n-step title="Target" />
      <n-step title="Connection" />
      <n-step title="System Check" />
      <n-step title="Docker Check" />
      <n-step title="Register / Create" />
    </n-steps>

    <!-- ======== Step 1: Target ======== -->
    <n-card v-if="currentStep === 1" title="Choose Target">
      <p style="color: #94a3b8; margin-bottom: 20px">
        Where do you want to create the sandbox?
      </p>
      <div style="display: flex; gap: 16px; flex-wrap: wrap">
        <!-- Local card -->
        <div
          @click="selectTarget('local')"
          :style="{
            border: setupStore.targetType === 'local' ? '2px solid #6366f1' : '2px solid #334155',
            borderRadius: '12px',
            padding: '24px',
            width: '240px',
            cursor: 'pointer',
            background: setupStore.targetType === 'local' ? '#1e1b4b' : '#1e293b',
            transition: 'all 0.2s',
          }"
        >
          <div style="display: flex; align-items: center; gap: 10px; margin-bottom: 12px">
            <Monitor :size="24" :color="setupStore.targetType === 'local' ? '#818cf8' : '#94a3b8'" />
            <span style="font-weight: 600; font-size: 16px; color: #e2e8f0">Local Machine</span>
          </div>
          <p style="color: #94a3b8; font-size: 13px; margin: 0">
            Use Docker on this machine. Requires Docker Desktop running.
          </p>
        </div>

        <!-- Remote card -->
        <div
          @click="selectTarget('remote')"
          :style="{
            border: setupStore.targetType === 'remote' ? '2px solid #6366f1' : '2px solid #334155',
            borderRadius: '12px',
            padding: '24px',
            width: '240px',
            cursor: 'pointer',
            background: setupStore.targetType === 'remote' ? '#1e1b4b' : '#1e293b',
            transition: 'all 0.2s',
          }"
        >
          <div style="display: flex; align-items: center; gap: 10px; margin-bottom: 12px">
            <Server :size="24" :color="setupStore.targetType === 'remote' ? '#818cf8' : '#94a3b8'" />
            <span style="font-weight: 600; font-size: 16px; color: #e2e8f0">Remote Server</span>
          </div>
          <p style="color: #94a3b8; font-size: 13px; margin: 0">
            Connect to a Linux server via SSH. Requires SSH access + Docker installed.
          </p>
        </div>
      </div>
    </n-card>

    <!-- ======== Step 2: Connection ======== -->
    <n-card v-if="currentStep === 2" title="Test Connection">
      <!-- Local -->
      <template v-if="setupStore.targetType === 'local'">
        <p style="color: #94a3b8; margin-bottom: 16px">
          Verify Docker Desktop is running and accessible.
        </p>
        <n-form label-placement="left" label-width="160px" style="max-width: 520px; margin-bottom: 16px">
          <n-form-item label="Platform Running At">
            <n-input v-model:value="setupStore.credentials.projects_dir" placeholder="~/Desktop/Projects" />
            <template #feedback>
              <span style="color: #64748b; font-size: 12px">Host path mounted as /workspace/ inside containers</span>
            </template>
          </n-form-item>
        </n-form>
        <n-button type="primary" :loading="connectionTesting" @click="testConnection" style="margin-bottom: 16px">
          Test Docker Socket
        </n-button>
      </template>

      <!-- Remote -->
      <template v-else>
        <p style="color: #94a3b8; margin-bottom: 16px">
          Enter SSH credentials for the remote server.
        </p>
        <n-form label-placement="left" label-width="120px" style="max-width: 480px; margin-bottom: 16px">
          <n-form-item label="Host">
            <n-input v-model:value="setupStore.credentials.host" placeholder="192.168.1.100 or myserver.com" />
          </n-form-item>
          <n-form-item label="User">
            <n-input v-model:value="setupStore.credentials.user" placeholder="root" />
          </n-form-item>
          <n-form-item label="Password">
            <n-input
              v-model:value="setupStore.credentials.password"
              type="password"
              show-password-on="click"
              placeholder="SSH password"
            />
          </n-form-item>
          <n-form-item>
            <n-button
              type="primary"
              :loading="connectionTesting"
              :disabled="!setupStore.credentials.host || !setupStore.credentials.user"
              @click="testConnection"
            >
              Test Connection
            </n-button>
          </n-form-item>
        </n-form>
      </template>

      <!-- Connection result -->
      <div v-if="connectionResult" style="margin-top: 8px">
        <n-alert
          :type="connectionResult.connected ? 'success' : 'error'"
          :title="connectionResult.connected ? 'Connected' : 'Connection Failed'"
        >
          {{ connectionResult.message }}
          <template v-if="connectionResult.docker_version">
            <br />Docker: {{ connectionResult.docker_version }}
          </template>
        </n-alert>
      </div>
    </n-card>

    <!-- ======== Step 3: System Check (L1) ======== -->
    <n-card v-if="currentStep === 3" title="System Check">
      <p style="color: #94a3b8; margin-bottom: 16px">
        Checking system requirements...
      </p>
      <div v-if="l1Loading" style="display: flex; align-items: center; gap: 8px; color: #94a3b8; margin-bottom: 16px">
        <n-spin :size="16" />
        <span>Running system checks...</span>
      </div>
      <n-button
        v-if="!l1Loading && l1Result"
        type="primary"
        ghost
        size="small"
        @click="runSystemCheck"
        style="margin-bottom: 16px"
      >
        Re-run Check
      </n-button>
      <div v-if="l1Result">
        <div
          v-for="check in l1Result.checks"
          :key="check.name"
          style="display: flex; align-items: center; gap: 10px; padding: 8px 0; border-bottom: 1px solid #334155"
        >
          <component :is="getStatusIcon(check.status)" :size="18" :color="getStatusColor(check.status)" />
          <span style="font-weight: 500; min-width: 160px; color: #e2e8f0">{{ check.label }}</span>
          <span style="color: #94a3b8; font-size: 13px">{{ check.message }}</span>
        </div>
      </div>
    </n-card>

    <!-- ======== Step 4: Docker Check (L2) ======== -->
    <n-card v-if="currentStep === 4" title="Docker Check">
      <p style="color: #94a3b8; margin-bottom: 16px">
        Verifying Docker is installed and configured...
      </p>
      <div v-if="l2Loading" style="display: flex; align-items: center; gap: 8px; color: #94a3b8; margin-bottom: 16px">
        <n-spin :size="16" />
        <span>Running Docker checks...</span>
      </div>
      <n-space v-if="!l2Loading && l2Result" style="margin-bottom: 16px">
        <n-button type="primary" ghost size="small" @click="runDockerCheck">
          Re-run Check
        </n-button>
        <n-button
          v-if="l2Result.overall === 'fail'"
          type="warning"
          size="small"
          :loading="dockerInstalling"
          @click="installDocker"
        >
          Install Docker
        </n-button>
      </n-space>
      <div v-if="l2Result">
        <div
          v-for="check in l2Result.checks"
          :key="check.name"
          style="display: flex; align-items: center; gap: 10px; padding: 8px 0; border-bottom: 1px solid #334155"
        >
          <component :is="getStatusIcon(check.status)" :size="18" :color="getStatusColor(check.status)" />
          <span style="font-weight: 500; min-width: 160px; color: #e2e8f0">{{ check.label }}</span>
          <span style="color: #94a3b8; font-size: 13px">{{ check.message }}</span>
        </div>
      </div>
    </n-card>

    <!-- ======== Step 5: Register / Create ======== -->
    <n-card v-if="currentStep === 5" title="Register or Create Sandbox">

      <!-- Container Discovery Section -->
      <div style="margin-bottom: 24px">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px">
          <span style="color: #94a3b8; font-size: 14px">
            Docker Containers on this Client ({{ containers.length }} total, refreshing every 5s)
          </span>
          <n-space>
            <n-button
              type="primary"
              size="small"
              :disabled="checkedRowKeys.length === 0"
              :loading="registerLoading"
              @click="registerSelected"
            >
              Register Selected ({{ checkedRowKeys.length }})
            </n-button>
            <n-button
              size="small"
              secondary
              :loading="containersLoading"
              @click="loadContainers"
            >
              Refresh
            </n-button>
          </n-space>
        </div>

        <n-data-table
          :columns="containerColumns"
          :data="containers"
          :row-key="(row: DockerContainer) => row.name"
          :loading="containersLoading && containers.length === 0"
          v-model:checked-row-keys="checkedRowKeys"
          :bordered="false"
          :max-height="320"
          striped
          size="small"
        />
      </div>

      <!-- Create New Sandbox (collapsible) -->
      <n-collapse>
        <n-collapse-item title="Create New Sandbox" name="create">
          <template v-if="!buildComplete">
            <p style="color: #94a3b8; margin-bottom: 16px">
              Configure and build a new sandbox container.
            </p>
            <n-form label-placement="left" label-width="140px" style="max-width: 480px; margin-bottom: 16px">
              <n-form-item label="Sandbox Name">
                <n-input v-model:value="sandboxName" placeholder="my-sandbox" />
              </n-form-item>
              <n-form-item label="SSH Port">
                <n-input-number
                  v-model:value="sshPort"
                  :min="1024"
                  :max="65535"
                  :loading="portLoading"
                  style="width: 100%"
                />
              </n-form-item>
              <n-form-item label="Container User">
                <n-input v-model:value="containerUser" placeholder="root" />
              </n-form-item>
              <n-form-item>
                <n-button
                  type="primary"
                  :loading="provisioning"
                  :disabled="!sandboxName || provisioning"
                  @click="provisionSandbox"
                >
                  Create Sandbox
                </n-button>
              </n-form-item>
            </n-form>
          </template>

          <!-- Build progress -->
          <div v-if="provisioning || buildComplete">
            <n-progress
              type="line"
              :percentage="buildProgress"
              :status="buildComplete ? (buildSuccess ? 'success' : 'error') : 'default'"
              style="margin-bottom: 12px"
            />
            <div style="font-weight: 500; color: #e2e8f0; margin-bottom: 8px">{{ buildStep }}</div>
            <div
              style="
                background: #0f172a;
                border: 1px solid #334155;
                border-radius: 6px;
                padding: 12px;
                max-height: 200px;
                overflow: auto;
              "
            >
              <div
                v-for="(msg, i) in buildMessages"
                :key="i"
                style="font-family: 'JetBrains Mono', monospace; font-size: 12px; color: #94a3b8; line-height: 1.5"
              >
                {{ msg }}
              </div>
            </div>
          </div>

          <!-- Claude check (inline after build) -->
          <div v-if="buildComplete && buildSuccess" style="margin-top: 24px">
            <h3 style="color: #e2e8f0; margin-bottom: 12px; font-size: 15px">Claude CLI Check</h3>
            <div v-if="l4Loading" style="display: flex; align-items: center; gap: 8px; color: #94a3b8; margin-bottom: 12px">
              <n-spin :size="16" />
              <span>Checking Claude CLI...</span>
            </div>
            <n-space v-if="!l4Loading && l4Result" style="margin-bottom: 12px">
              <n-button type="primary" ghost size="small" @click="runClaudeCheck">
                Re-run Check
              </n-button>
              <n-button
                v-if="l4Result.overall === 'fail'"
                type="warning"
                size="small"
                :loading="claudeInstalling"
                @click="installClaude"
              >
                Install Claude
              </n-button>
            </n-space>
            <div v-if="l4Result">
              <div
                v-for="check in l4Result.checks"
                :key="check.name"
                style="display: flex; align-items: center; gap: 10px; padding: 8px 0; border-bottom: 1px solid #334155"
              >
                <component :is="getStatusIcon(check.status)" :size="18" :color="getStatusColor(check.status)" />
                <span style="font-weight: 500; min-width: 160px; color: #e2e8f0">{{ check.label }}</span>
                <span style="color: #94a3b8; font-size: 13px">{{ check.message }}</span>
              </div>
            </div>
          </div>
        </n-collapse-item>
      </n-collapse>

      <!-- Done button -->
      <div style="margin-top: 20px">
        <n-button type="primary" @click="router.push('/sandboxes')">
          Go to Sandboxes
        </n-button>
      </div>
    </n-card>

    <!-- ======== Navigation ======== -->
    <n-space style="margin-top: 20px" justify="space-between">
      <n-button :disabled="currentStep === 1" @click="prevStep">Back</n-button>
      <n-button
        v-if="currentStep < 5"
        type="primary"
        :disabled="!canProceedFromStep(currentStep)"
        :loading="currentStep === 2 && savingHost"
        @click="nextStep"
      >
        Next
      </n-button>
    </n-space>
  </div>
</template>
