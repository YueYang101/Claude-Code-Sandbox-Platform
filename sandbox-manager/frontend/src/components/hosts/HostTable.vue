<script setup lang="ts">
import { h } from 'vue'
import { useRouter } from 'vue-router'
import { NDataTable, NTag } from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import type { Remote } from '@/types/api'
import { useSandboxesStore } from '@/stores/sandboxes'

defineProps<{
  hosts: Remote[]
  loading?: boolean
}>()

const router = useRouter()
const sandboxesStore = useSandboxesStore()

const columns: DataTableColumns<Remote> = [
  { title: 'Name', key: 'name', sorter: 'default' },
  { title: 'Host', key: 'host' },
  {
    title: 'Type',
    key: 'is_local',
    width: 100,
    render: (row) =>
      h(NTag, { type: row.is_local ? 'info' : 'default', size: 'small', round: true },
        () => row.is_local ? 'Local' : 'Remote'),
  },
  { title: 'Projects Dir', key: 'projects_dir' },
  {
    title: 'Sandboxes',
    key: 'sandboxes',
    width: 100,
    render: (row) => String(sandboxesStore.byRemote(row.id).length),
  },
]

function rowProps(row: Remote) {
  return {
    style: 'cursor: pointer',
    onClick: () => router.push(`/clients/${row.id}`),
  }
}
</script>

<template>
  <n-data-table
    :columns="columns"
    :data="hosts"
    :loading="loading"
    :row-props="rowProps"
    size="small"
    striped
  />
</template>
