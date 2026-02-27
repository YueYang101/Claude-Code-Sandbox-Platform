<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useMessage } from 'naive-ui'
import { systemApi } from '@/api/system'

const message = useMessage()

const entries = ref<Array<{ key: string; value: string }>>([])
const loading = ref(false)
const saving = ref(false)

async function loadSettings() {
  loading.value = true
  try {
    const data = await systemApi.getSettings()
    entries.value = Object.entries(data).map(([key, value]) => ({ key, value }))
  } catch (e: any) {
    message.error(`Failed to load settings: ${e.message}`)
  } finally {
    loading.value = false
  }
}

function addEntry() {
  entries.value.push({ key: '', value: '' })
}

function removeEntry(index: number) {
  entries.value.splice(index, 1)
}

async function saveSettings() {
  saving.value = true
  try {
    const data: Record<string, string> = {}
    for (const entry of entries.value) {
      if (entry.key.trim()) {
        data[entry.key.trim()] = entry.value
      }
    }
    await systemApi.updateSettings(data)
    message.success('Settings saved')
    await loadSettings()
  } catch (e: any) {
    message.error(`Failed to save settings: ${e.message}`)
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  loadSettings()
})
</script>

<template>
  <div>
    <h2 style="margin-bottom: 20px; color: #e2e8f0">Settings</h2>

    <n-card title="Application Settings">
      <n-spin :show="loading">
        <div
          v-for="(entry, index) in entries"
          :key="index"
          style="display: flex; gap: 8px; margin-bottom: 8px; align-items: center"
        >
          <n-input
            v-model:value="entry.key"
            placeholder="Key"
            style="width: 240px"
          />
          <n-input
            v-model:value="entry.value"
            placeholder="Value"
            style="flex: 1"
          />
          <n-button type="error" secondary size="small" @click="removeEntry(index)">
            Remove
          </n-button>
        </div>
        <n-space style="margin-top: 16px">
          <n-button secondary @click="addEntry">Add Entry</n-button>
          <n-button type="primary" :loading="saving" @click="saveSettings">Save</n-button>
        </n-space>
      </n-spin>
    </n-card>
  </div>
</template>
