import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { LevelResult } from '@/types/api'

export type TargetType = 'local' | 'remote'

export interface WizardCredentials {
  host: string
  user: string
  password: string
  projects_dir: string
  sandboxes_dir: string
}

export const useSetupStore = defineStore('setup', () => {
  const selectedRemoteId = ref<number | null>(null)
  const currentLevel = ref(1)
  const results = ref<Record<number, LevelResult>>({})
  const loading = ref(false)

  // New wizard fields
  const targetType = ref<TargetType | null>(null)
  const credentials = ref<WizardCredentials>({
    host: '',
    user: 'root',
    password: '',
    projects_dir: '~/projects',
    sandboxes_dir: '',
  })
  const connectionTested = ref(false)

  function reset() {
    selectedRemoteId.value = null
    currentLevel.value = 1
    results.value = {}
    targetType.value = null
    credentials.value = { host: '', user: 'root', password: '', projects_dir: '~/projects', sandboxes_dir: '' }
    connectionTested.value = false
  }

  function setResult(level: number, result: LevelResult) {
    results.value[level] = result
  }

  return {
    selectedRemoteId, currentLevel, results, loading,
    targetType, credentials, connectionTested,
    reset, setResult,
  }
})
