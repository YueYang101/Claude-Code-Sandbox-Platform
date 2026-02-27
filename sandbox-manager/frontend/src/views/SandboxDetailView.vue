<script setup lang="ts">
import { ref, computed, onMounted, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { useMessage } from 'naive-ui'
import { useSandboxesStore } from '@/stores/sandboxes'
import { useRemotesStore } from '@/stores/remotes'
import { sandboxesApi } from '@/api/sandboxes'
import { wsUrl } from '@/api/client'
import StatusBadge from '@/components/common/StatusBadge.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { useTerminal } from '@/composables/useTerminal'
import type { SandboxStats, EnvVar } from '@/types/api'
import 'xterm/css/xterm.css'

const props = defineProps<{ id: string }>()

const router = useRouter()
const message = useMessage()
const sandboxesStore = useSandboxesStore()
const remotesStore = useRemotesStore()
const terminal = useTerminal()

const sandboxId = computed(() => Number(props.id))
const sandbox = computed(() => sandboxesStore.getById(sandboxId.value))

// --- Tabs ---
const activeTab = ref('overview')

// --- Overview / Stats ---
const stats = ref<SandboxStats | null>(null)
const statsLoading = ref(false)
const actionLoading = ref(false)

async function loadStats() {
  statsLoading.value = true
  try {
    stats.value = await sandboxesApi.stats(sandboxId.value)
  } catch {
    stats.value = null
  } finally {
    statsLoading.value = false
  }
}

async function handleStart() {
  actionLoading.value = true
  try {
    message.info(`Starting ${sandbox.value?.name}...`)
    await sandboxesApi.start(sandboxId.value)
    message.success(`${sandbox.value?.name} started`)
    await sandboxesStore.load()
    await loadStats()
    await checkDangerousClaude()
  } catch (e: any) {
    message.error(`Failed to start: ${e.message}`)
  } finally {
    actionLoading.value = false
  }
}

async function handleStop() {
  actionLoading.value = true
  try {
    message.info(`Stopping ${sandbox.value?.name}...`)
    await sandboxesApi.stop(sandboxId.value)
    message.success(`${sandbox.value?.name} stopped`)
    await sandboxesStore.load()
    stats.value = null
    dangerousClaudeSetup.value = false
  } catch (e: any) {
    message.error(`Failed to stop: ${e.message}`)
  } finally {
    actionLoading.value = false
  }
}

// --- Dangerous Claude ---
const dangerousClaudeSetup = ref(false)
const dangerousClaudeCommand = ref('')
const dangerousClaudeChecking = ref(false)
const dangerousClaudeLoading = ref(false)

async function checkDangerousClaude() {
  dangerousClaudeChecking.value = true
  try {
    const result = await sandboxesApi.checkDangerousClaude(sandboxId.value)
    dangerousClaudeSetup.value = result.setup
    dangerousClaudeCommand.value = result.command
  } catch {
    dangerousClaudeSetup.value = false
    dangerousClaudeCommand.value = ''
  } finally {
    dangerousClaudeChecking.value = false
  }
}

async function handleSetupDangerousClaude() {
  dangerousClaudeLoading.value = true
  try {
    const result = await sandboxesApi.setupDangerousClaude(sandboxId.value)
    dangerousClaudeSetup.value = true
    dangerousClaudeCommand.value = result.command
    message.success('Dangerous Claude user created')
    await sandboxesStore.load()
  } catch (e: any) {
    message.error(`Failed to setup dangerous-claude: ${e.message}`)
  } finally {
    dangerousClaudeLoading.value = false
  }
}

async function handleRunDangerousClaude() {
  try {
    await navigator.clipboard.writeText(dangerousClaudeCommand.value)
    message.success('Command copied to clipboard')
  } catch (e: any) {
    message.error(`Failed to copy command: ${e.message}`)
  }
}

// --- Terminal ---
const terminalRef = ref<HTMLElement | null>(null)
let terminalCleanup: (() => void) | null = null

function handleTabChange(tabName: string) {
  activeTab.value = tabName
  if (tabName === 'terminal') {
    nextTick(() => {
      if (terminalRef.value) {
        terminalCleanup = terminal.open(terminalRef.value, sandboxId.value) ?? null
      }
    })
  } else {
    if (terminalCleanup) {
      terminalCleanup()
      terminalCleanup = null
    }
  }
}

// --- Logs ---
const logs = ref('')
const logsLoading = ref(false)
const tailCount = ref(100)

async function loadLogs() {
  logsLoading.value = true
  try {
    const result = await sandboxesApi.logs(sandboxId.value, tailCount.value)
    logs.value = result.logs
  } catch (e: any) {
    message.error(`Failed to load logs: ${e.message}`)
  } finally {
    logsLoading.value = false
  }
}

// --- Environment ---
const envVars = ref<EnvVar[]>([])
const envLoading = ref(false)
const envSaving = ref(false)

async function loadEnv() {
  envLoading.value = true
  try {
    envVars.value = await sandboxesApi.listEnv(sandboxId.value)
  } catch (e: any) {
    message.error(`Failed to load env vars: ${e.message}`)
  } finally {
    envLoading.value = false
  }
}

function addEnvVar() {
  envVars.value.push({ key: '', value: '', is_secret: false })
}

function removeEnvVar(index: number) {
  envVars.value.splice(index, 1)
}

async function saveEnv() {
  envSaving.value = true
  try {
    await sandboxesApi.updateEnv(sandboxId.value, envVars.value)
    message.success('Environment variables saved')
    await loadEnv()
  } catch (e: any) {
    message.error(`Failed to save env: ${e.message}`)
  } finally {
    envSaving.value = false
  }
}

// --- Settings ---
const settingsUser = ref('')
const settingsPort = ref<number>(2222)
const settingsSaving = ref(false)

function loadSettingsFromSandbox() {
  if (sandbox.value) {
    settingsUser.value = sandbox.value.container_user
    settingsPort.value = sandbox.value.ssh_port
  }
}

async function saveSettings() {
  settingsSaving.value = true
  try {
    await sandboxesApi.update(sandboxId.value, {
      container_user: settingsUser.value,
      ssh_port: settingsPort.value,
    })
    message.success('Settings saved')
    await sandboxesStore.load()
  } catch (e: any) {
    message.error(`Failed to save settings: ${e.message}`)
  } finally {
    settingsSaving.value = false
  }
}

// --- Container Management ---
const buildProgress = ref(0)
const buildStep = ref('')
const buildMessages = ref<string[]>([])
const buildComplete = ref(false)
const buildSuccess = ref(false)
const building = ref(false)
const removeLoading = ref(false)
const showRemoveConfirm = ref(false)
const showRebuildConfirm = ref(false)
const removeFiles = ref(false)

const containerExists = computed(() =>
  ['running', 'stopped', 'error'].includes(sandbox.value?.status ?? '')
)

function startBuild(rebuild = false) {
  building.value = true
  buildComplete.value = false
  buildSuccess.value = false
  buildProgress.value = 0
  buildStep.value = ''
  buildMessages.value = []

  const url = wsUrl(`/ws/build/${sandboxId.value}?rebuild=${rebuild}`)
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

function handleBuild() {
  startBuild(false)
}

function handleRebuild() {
  showRebuildConfirm.value = true
}

function confirmRebuild() {
  showRebuildConfirm.value = false
  startBuild(true)
}

function handleRemove() {
  removeFiles.value = false
  showRemoveConfirm.value = true
}

async function confirmRemove() {
  showRemoveConfirm.value = false
  removeLoading.value = true
  try {
    message.info('Removing container...')
    await sandboxesApi.remove(sandboxId.value, removeFiles.value)
    message.success('Container removed')
    await sandboxesStore.load()
    stats.value = null
    dangerousClaudeSetup.value = false
  } catch (e: any) {
    message.error(`Failed to remove: ${e.message}`)
  } finally {
    removeLoading.value = false
  }
}

// --- Init ---
onMounted(async () => {
  await Promise.all([sandboxesStore.load(), remotesStore.load()])
  loadSettingsFromSandbox()
  if (sandbox.value?.status === 'running') {
    loadStats()
    checkDangerousClaude()
  }
})
</script>

<template>
  <div>
    <div style="display: flex; align-items: center; gap: 12px; margin-bottom: 20px">
      <n-button size="small" secondary @click="router.back()">Back</n-button>
      <h2 style="color: #e2e8f0; margin: 0">{{ sandbox?.name ?? 'Sandbox' }}</h2>
      <StatusBadge v-if="sandbox" :status="sandbox.status" />
    </div>

    <n-tabs type="line" :value="activeTab" @update:value="handleTabChange">
      <!-- Overview Tab -->
      <n-tab-pane name="overview" tab="Overview">
        <n-card title="Sandbox Info" style="margin-bottom: 16px">
          <n-descriptions bordered :column="2" label-placement="left">
            <n-descriptions-item label="Name">{{ sandbox?.name }}</n-descriptions-item>
            <n-descriptions-item label="Host">{{ sandbox?.remote_name ?? sandbox?.remote_host ?? 'Local' }}</n-descriptions-item>
            <n-descriptions-item label="SSH Port">{{ sandbox?.ssh_port }}</n-descriptions-item>
            <n-descriptions-item label="Container User">{{ sandbox?.container_user }}</n-descriptions-item>
            <n-descriptions-item label="Status">
              <StatusBadge v-if="sandbox" :status="sandbox.status" />
            </n-descriptions-item>
            <n-descriptions-item label="Last Seen">
              {{ sandbox?.last_seen ? new Date(sandbox.last_seen).toLocaleString() : '--' }}
            </n-descriptions-item>
            <n-descriptions-item v-if="sandbox?.sandboxes_dir" label="Directory" :span="2">
              <code style="font-size: 13px; color: #94a3b8">{{ sandbox.sandboxes_dir }}</code>
            </n-descriptions-item>
          </n-descriptions>
        </n-card>

        <n-grid :x-gap="16" :y-gap="16" :cols="3" style="margin-bottom: 16px">
          <n-gi>
            <n-card>
              <n-statistic label="CPU %" :value="stats?.cpu_percent ?? 0">
                <template #suffix>%</template>
              </n-statistic>
            </n-card>
          </n-gi>
          <n-gi>
            <n-card>
              <n-statistic label="Memory %" :value="stats?.mem_percent ?? 0">
                <template #suffix>%</template>
              </n-statistic>
            </n-card>
          </n-gi>
          <n-gi>
            <n-card>
              <n-statistic label="PIDs" :value="stats?.pids ?? 0" />
            </n-card>
          </n-gi>
        </n-grid>

        <n-space>
          <n-button
            type="success"
            :loading="actionLoading"
            :disabled="sandbox?.status === 'running'"
            @click="handleStart"
          >
            Start
          </n-button>
          <n-button
            type="warning"
            :loading="actionLoading"
            :disabled="sandbox?.status !== 'running'"
            @click="handleStop"
          >
            Stop
          </n-button>
          <n-tag
            :type="dangerousClaudeSetup ? 'success' : 'error'"
            :bordered="false"
            size="small"
            round
            style="margin-left: 8px"
          >
            {{ dangerousClaudeSetup ? 'DC Ready' : 'DC Not Set Up' }}
          </n-tag>
          <n-button
            type="error"
            secondary
            :loading="dangerousClaudeLoading"
            :disabled="sandbox?.status !== 'running' || dangerousClaudeSetup"
            @click="handleSetupDangerousClaude"
          >
            Setup Dangerous Claude
          </n-button>
          <n-button
            type="warning"
            secondary
            :disabled="!dangerousClaudeSetup"
            @click="handleRunDangerousClaude"
          >
            Run Dangerous Claude
          </n-button>
        </n-space>
      </n-tab-pane>

      <!-- Terminal Tab -->
      <n-tab-pane name="terminal" tab="Terminal">
        <div
          ref="terminalRef"
          style="width: 100%; height: calc(100vh - 280px); background: #0f172a; border-radius: 6px; padding: 4px"
        />
      </n-tab-pane>

      <!-- Container Tab -->
      <n-tab-pane name="container" tab="Container">
        <n-card title="Container Info" style="margin-bottom: 16px">
          <n-descriptions bordered :column="2" label-placement="left">
            <n-descriptions-item label="Container Name">{{ sandbox?.name }}-sandbox</n-descriptions-item>
            <n-descriptions-item label="Status">
              <StatusBadge v-if="sandbox" :status="sandbox.status" />
            </n-descriptions-item>
          </n-descriptions>
        </n-card>

        <n-space style="margin-bottom: 16px">
          <n-button
            v-if="!containerExists"
            type="primary"
            :loading="building"
            @click="handleBuild"
          >
            Build
          </n-button>
          <n-button
            v-if="containerExists"
            type="warning"
            :loading="building"
            @click="handleRebuild"
          >
            Rebuild
          </n-button>
          <n-button
            v-if="containerExists"
            type="error"
            :loading="removeLoading"
            @click="handleRemove"
          >
            Remove
          </n-button>
        </n-space>

        <!-- Build Progress -->
        <div v-if="building || buildComplete" style="margin-top: 8px">
          <n-card title="Build Progress">
            <n-progress
              type="line"
              :percentage="buildProgress"
              :status="buildComplete ? (buildSuccess ? 'success' : 'error') : 'default'"
              :indicator-placement="'inside'"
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
        </div>

        <!-- Rebuild Confirm -->
        <ConfirmDialog
          :show="showRebuildConfirm"
          title="Rebuild Container"
          content="This will tear down the existing container and rebuild from scratch with --no-cache. Continue?"
          positive-text="Rebuild"
          @confirm="confirmRebuild"
          @cancel="showRebuildConfirm = false"
          @update:show="showRebuildConfirm = $event"
        />

        <!-- Remove Confirm -->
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

      <!-- Logs Tab -->
      <n-tab-pane name="logs" tab="Logs" @tab-activate="loadLogs">
        <n-space align="center" style="margin-bottom: 12px">
          <n-button type="primary" secondary :loading="logsLoading" @click="loadLogs">
            Refresh Logs
          </n-button>
          <span style="color: #94a3b8; font-size: 13px">Tail lines:</span>
          <n-input-number
            v-model:value="tailCount"
            :min="10"
            :max="10000"
            :step="50"
            size="small"
            style="width: 120px"
          />
        </n-space>
        <pre style="
          background: #0f172a;
          color: #e2e8f0;
          padding: 16px;
          border-radius: 6px;
          font-family: 'JetBrains Mono', monospace;
          font-size: 13px;
          line-height: 1.6;
          overflow: auto;
          max-height: calc(100vh - 340px);
          white-space: pre-wrap;
          word-break: break-all;
          border: 1px solid #334155;
        ">{{ logs || 'No logs available. Click "Refresh Logs" to load.' }}</pre>
      </n-tab-pane>

      <!-- Environment Tab -->
      <n-tab-pane name="environment" tab="Environment" @tab-activate="loadEnv">
        <n-spin :show="envLoading">
          <div v-for="(envVar, index) in envVars" :key="index" style="display: flex; gap: 8px; margin-bottom: 8px; align-items: center">
            <n-input
              v-model:value="envVar.key"
              placeholder="KEY"
              style="width: 200px"
            />
            <n-input
              v-model:value="envVar.value"
              :placeholder="envVar.is_secret ? '********' : 'value'"
              :type="envVar.is_secret ? 'password' : 'text'"
              style="flex: 1"
            />
            <n-checkbox v-model:checked="envVar.is_secret">Secret</n-checkbox>
            <n-button type="error" secondary size="small" @click="removeEnvVar(index)">
              Remove
            </n-button>
          </div>
          <n-space style="margin-top: 12px">
            <n-button type="primary" secondary @click="addEnvVar">Add Variable</n-button>
            <n-button type="primary" :loading="envSaving" @click="saveEnv">Save</n-button>
          </n-space>
        </n-spin>
      </n-tab-pane>

      <!-- Settings Tab -->
      <n-tab-pane name="settings" tab="Settings" @tab-activate="loadSettingsFromSandbox">
        <n-card title="Sandbox Settings" style="max-width: 480px">
          <n-form label-placement="left" label-width="140px">
            <n-form-item label="Container User">
              <n-input v-model:value="settingsUser" placeholder="root" />
            </n-form-item>
            <n-form-item label="SSH Port">
              <n-input-number
                v-model:value="settingsPort"
                :min="1024"
                :max="65535"
                style="width: 100%"
              />
            </n-form-item>
            <n-form-item>
              <n-button type="primary" :loading="settingsSaving" @click="saveSettings">
                Save Settings
              </n-button>
            </n-form-item>
          </n-form>
        </n-card>
      </n-tab-pane>
    </n-tabs>
  </div>
</template>
