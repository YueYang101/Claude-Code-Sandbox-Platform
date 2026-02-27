<script setup lang="ts">
import { h, ref } from 'vue'
import { useRouter } from 'vue-router'
import { NButton, NTag, useMessage } from 'naive-ui'
import type { DataTableColumns, FormInst, FormRules } from 'naive-ui'
import { useRemotesStore } from '@/stores/remotes'
import { remotesApi } from '@/api/remotes'
import { useSandboxesStore } from '@/stores/sandboxes'
import type { Remote, RemoteCreate } from '@/types/api'

const router = useRouter()
const message = useMessage()
const remotesStore = useRemotesStore()
const sandboxesStore = useSandboxesStore()

const showAddModal = ref(false)
const formRef = ref<FormInst | null>(null)
const submitting = ref(false)
const testingConnection = ref(false)

const formModel = ref<RemoteCreate>({
  name: '',
  host: '',
  user: 'root',
  password: '',
  projects_dir: '/workspace',
})

const formRules: FormRules = {
  name: [{ required: true, message: 'Name is required', trigger: 'blur' }],
  host: [{ required: true, message: 'Host is required', trigger: 'blur' }],
  user: [{ required: true, message: 'User is required', trigger: 'blur' }],
  password: [{ required: true, message: 'Password is required', trigger: 'blur' }],
}

function resetForm() {
  formModel.value = {
    name: '',
    host: '',
    user: 'root',
    password: '',
    projects_dir: '/workspace',
  }
}

async function testConnection() {
  const { host, user, password } = formModel.value
  if (!host || !user || !password) {
    message.warning('Please fill in host, user, and password first')
    return
  }
  testingConnection.value = true
  try {
    const result = await remotesApi.testConnection({ host, user, password })
    if (result.connected) {
      message.success(`Connected successfully${result.docker_version ? ` (Docker ${result.docker_version})` : ''}`)
    } else {
      message.error(`Connection failed: ${result.message}`)
    }
  } catch (e: any) {
    message.error(`Connection test failed: ${e.message}`)
  } finally {
    testingConnection.value = false
  }
}

async function handleSubmit() {
  try {
    await formRef.value?.validate()
  } catch {
    return
  }
  submitting.value = true
  try {
    await remotesApi.create(formModel.value)
    message.success('Client added successfully')
    showAddModal.value = false
    resetForm()
    await remotesStore.load()
  } catch (e: any) {
    message.error(`Failed to add client: ${e.message}`)
  } finally {
    submitting.value = false
  }
}

function getSandboxCount(remoteId: number): number {
  return sandboxesStore.byRemote(remoteId).length
}

const columns: DataTableColumns<Remote> = [
  {
    title: 'Name',
    key: 'name',
    ellipsis: { tooltip: true },
  },
  {
    title: 'Host / IP',
    key: 'host',
    render(row) {
      return row.is_local ? 'localhost' : row.host
    },
  },
  {
    title: 'Type',
    key: 'is_local',
    width: 120,
    render(row) {
      return row.is_local
        ? h(NTag, { type: 'info', size: 'small', round: true }, () => 'Local')
        : h(NTag, { type: 'warning', size: 'small', round: true }, () => 'Remote')
    },
  },
  {
    title: 'Projects Dir',
    key: 'projects_dir',
  },
  {
    title: 'Sandboxes',
    key: 'sandboxes_count',
    width: 120,
    render(row) {
      return getSandboxCount(row.id)
    },
  },
]

function handleRowClick(row: Remote) {
  router.push({ name: 'client-detail', params: { id: String(row.id) } })
}

const rowProps = (row: Remote) => ({
  style: 'cursor: pointer',
  onClick: () => handleRowClick(row),
})
</script>

<template>
  <div>
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px">
      <h2 style="color: #e2e8f0">Clients</h2>
      <n-button type="primary" @click="showAddModal = true">
        Add Client
      </n-button>
    </div>

    <n-card>
      <n-data-table
        :columns="columns"
        :data="remotesStore.remotes"
        :loading="remotesStore.loading"
        :row-props="rowProps"
        :bordered="false"
        striped
      />
    </n-card>

    <n-modal
      v-model:show="showAddModal"
      preset="card"
      title="Add Remote Client"
      style="width: 520px"
      :mask-closable="!submitting"
      :closable="!submitting"
    >
      <n-form
        ref="formRef"
        :model="formModel"
        :rules="formRules"
        label-placement="left"
        label-width="110"
        require-mark-placement="right-hanging"
      >
        <n-form-item label="Name" path="name">
          <n-input v-model:value="formModel.name" placeholder="e.g. My Server" />
        </n-form-item>
        <n-form-item label="Host" path="host">
          <n-input v-model:value="formModel.host" placeholder="e.g. 192.168.1.100" />
        </n-form-item>
        <n-form-item label="User" path="user">
          <n-input v-model:value="formModel.user" placeholder="e.g. root" />
        </n-form-item>
        <n-form-item label="Password" path="password">
          <n-input
            v-model:value="formModel.password"
            type="password"
            show-password-on="mousedown"
            placeholder="SSH password"
          />
        </n-form-item>
        <n-form-item label="Projects Dir" path="projects_dir">
          <n-input v-model:value="formModel.projects_dir" placeholder="/workspace" />
        </n-form-item>
      </n-form>

      <div style="display: flex; justify-content: space-between; margin-top: 8px">
        <n-button
          secondary
          :loading="testingConnection"
          :disabled="submitting"
          @click="testConnection"
        >
          Test Connection
        </n-button>
        <n-space>
          <n-button :disabled="submitting" @click="showAddModal = false">Cancel</n-button>
          <n-button type="primary" :loading="submitting" @click="handleSubmit">
            Add Client
          </n-button>
        </n-space>
      </div>
    </n-modal>
  </div>
</template>
