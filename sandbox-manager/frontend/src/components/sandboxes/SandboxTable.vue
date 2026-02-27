<script setup lang="ts">
import { h, computed } from 'vue'
import { useRouter } from 'vue-router'
import { NDataTable, NButton, NSpace, useMessage } from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import StatusBadge from '@/components/common/StatusBadge.vue'
import type { Sandbox } from '@/types/api'
import { sandboxesApi } from '@/api/sandboxes'
import { useSandboxesStore } from '@/stores/sandboxes'

const props = defineProps<{
  sandboxes: Sandbox[]
  loading?: boolean
}>()

const router = useRouter()
const message = useMessage()
const store = useSandboxesStore()

async function startSandbox(id: number) {
  try {
    await sandboxesApi.start(id)
    message.success('Sandbox started')
    await store.load()
  } catch (e: any) {
    message.error(e.message)
  }
}

async function stopSandbox(id: number) {
  try {
    await sandboxesApi.stop(id)
    message.success('Sandbox stopped')
    await store.load()
  } catch (e: any) {
    message.error(e.message)
  }
}

const columns: DataTableColumns<Sandbox> = [
  { title: 'Name', key: 'name', sorter: 'default' },
  { title: 'Client', key: 'remote_name' },
  {
    title: 'Status',
    key: 'status',
    render: (row) => h(StatusBadge, { status: row.status }),
    filterOptions: [
      { label: 'Running', value: 'running' },
      { label: 'Stopped', value: 'stopped' },
      { label: 'Unknown', value: 'unknown' },
    ],
    filter: (value, row) => row.status === value,
  },
  { title: 'SSH Port', key: 'ssh_port', width: 100 },
  { title: 'User', key: 'container_user', width: 100 },
  {
    title: 'Actions',
    key: 'actions',
    width: 220,
    render: (row) =>
      h(NSpace, { size: 'small' }, () => [
        row.status !== 'running'
          ? h(NButton, { size: 'tiny', type: 'success', onClick: () => startSandbox(row.id) }, () => 'Start')
          : h(NButton, { size: 'tiny', type: 'warning', onClick: () => stopSandbox(row.id) }, () => 'Stop'),
        h(NButton, { size: 'tiny', type: 'primary', onClick: () => router.push(`/terminal/${row.id}`) }, () => 'Terminal'),
        h(NButton, { size: 'tiny', secondary: true, onClick: () => router.push(`/sandboxes/${row.id}`) }, () => 'Detail'),
      ]),
  },
]

function rowProps(row: Sandbox) {
  return {
    style: 'cursor: pointer',
  }
}
</script>

<template>
  <n-data-table
    :columns="columns"
    :data="sandboxes"
    :loading="loading"
    :row-props="rowProps"
    :pagination="{ pageSize: 20 }"
    size="small"
    striped
  />
</template>
