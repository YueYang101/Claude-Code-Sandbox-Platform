<script setup lang="ts">
import { h, onMounted, computed } from 'vue'
import { useRouter } from 'vue-router'
import { NButton, NSpace, useMessage } from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import { useRemotesStore } from '@/stores/remotes'
import { useSandboxesStore } from '@/stores/sandboxes'
import { sandboxesApi } from '@/api/sandboxes'
import { systemApi } from '@/api/system'
import StatusBadge from '@/components/common/StatusBadge.vue'
import type { Sandbox } from '@/types/api'

const router = useRouter()
const message = useMessage()
const remotesStore = useRemotesStore()
const sandboxesStore = useSandboxesStore()

const totalHosts = computed(() => remotesStore.remotes.length)
const runningCount = computed(() => sandboxesStore.running.length)
const stoppedCount = computed(() => sandboxesStore.stopped.length)

const actionLoading = computed(() => sandboxesStore.loading)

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

const columns: DataTableColumns<Sandbox> = [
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
    title: 'Last Seen',
    key: 'last_seen',
    render(row) {
      return row.last_seen ? new Date(row.last_seen).toLocaleString() : '--'
    },
  },
  {
    title: 'Actions',
    key: 'actions',
    width: 180,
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

onMounted(async () => {
  await Promise.all([remotesStore.load(), sandboxesStore.load()])
  // Background: refresh all sandbox statuses then reload store
  systemApi.refresh().then(() => sandboxesStore.load()).catch(() => {})
})
</script>

<template>
  <div>
    <h2 style="margin-bottom: 20px; color: #e2e8f0">Dashboard</h2>

    <n-grid :x-gap="16" :y-gap="16" :cols="3" style="margin-bottom: 24px">
      <n-gi>
        <n-card>
          <n-statistic label="Total Clients" :value="totalHosts" />
        </n-card>
      </n-gi>
      <n-gi>
        <n-card>
          <n-statistic label="Running Sandboxes" :value="runningCount">
            <template #prefix>
              <span style="color: #63e2b7">&#9679;</span>
            </template>
          </n-statistic>
        </n-card>
      </n-gi>
      <n-gi>
        <n-card>
          <n-statistic label="Stopped Sandboxes" :value="stoppedCount">
            <template #prefix>
              <span style="color: #9ca3af">&#9679;</span>
            </template>
          </n-statistic>
        </n-card>
      </n-gi>
    </n-grid>

    <n-card title="All Sandboxes">
      <n-data-table
        :columns="columns"
        :data="sandboxesStore.sandboxes"
        :loading="sandboxesStore.loading"
        :row-props="rowProps"
        :bordered="false"
        striped
      />
    </n-card>
  </div>
</template>
