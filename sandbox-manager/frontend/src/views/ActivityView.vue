<script setup lang="ts">
import { ref, reactive, onMounted, h } from 'vue'
import type { DataTableColumns, PaginationProps } from 'naive-ui'
import { NSwitch } from 'naive-ui'
import { systemApi } from '@/api/system'
import type { ActivityEntry } from '@/types/api'

const data = ref<ActivityEntry[]>([])
const loading = ref(false)
const hideUserActions = ref(false)
const pagination = reactive<PaginationProps>({
  page: 1,
  pageSize: 50,
  itemCount: 0,
  showSizePicker: true,
  pageSizes: [25, 50, 100],
  onChange: (page: number) => {
    pagination.page = page
    loadActivity()
  },
  onUpdatePageSize: (pageSize: number) => {
    pagination.pageSize = pageSize
    pagination.page = 1
    loadActivity()
  },
})

const columns: DataTableColumns<ActivityEntry> = [
  {
    title: 'Action',
    key: 'action',
    width: 140,
    render(row) {
      return h(
        'span',
        { style: { fontWeight: '500', color: '#e2e8f0' } },
        row.action
      )
    },
  },
  {
    title: 'Entity Type',
    key: 'entity_type',
    width: 120,
    render(row) {
      return row.entity_type ?? '--'
    },
  },
  {
    title: 'Entity Name',
    key: 'entity_name',
    width: 160,
    render(row) {
      return row.entity_name ?? '--'
    },
  },
  {
    title: 'Detail',
    key: 'detail',
    ellipsis: { tooltip: true },
    render(row) {
      return row.detail ?? '--'
    },
  },
  {
    title: 'Time',
    key: 'created_at',
    width: 180,
    render(row) {
      return new Date(row.created_at).toLocaleString()
    },
  },
]

async function loadActivity() {
  loading.value = true
  try {
    const result = await systemApi.activity(pagination.page!, pagination.pageSize!, hideUserActions.value)
    data.value = result.items
    pagination.itemCount = result.total
  } catch {
    // silent
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  loadActivity()
})
</script>

<template>
  <div>
    <h2 style="margin-bottom: 20px; color: #e2e8f0">Activity Log</h2>

    <n-card>
      <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 16px">
        <n-switch v-model:value="hideUserActions" @update:value="() => { pagination.page = 1; loadActivity() }" />
        <span style="color: #a0aec0; font-size: 14px">Hide user actions</span>
      </div>
      <n-data-table
        :columns="columns"
        :data="data"
        :loading="loading"
        :pagination="pagination"
        :bordered="false"
        remote
        striped
      />
    </n-card>
  </div>
</template>
