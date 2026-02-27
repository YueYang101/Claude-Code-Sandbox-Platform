import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { Sandbox, SandboxStats } from '@/types/api'
import { sandboxesApi } from '@/api/sandboxes'

export const useSandboxesStore = defineStore('sandboxes', () => {
  const sandboxes = ref<Sandbox[]>([])
  const statsCache = ref<Record<number, SandboxStats>>({})
  const loading = ref(false)

  async function load() {
    loading.value = true
    try {
      sandboxes.value = await sandboxesApi.list()
    } finally {
      loading.value = false
    }
  }

  function getById(id: number) {
    return sandboxes.value.find(s => s.id === id)
  }

  function byRemote(remoteId: number) {
    return sandboxes.value.filter(s => s.remote_id === remoteId)
  }

  const running = computed(() => sandboxes.value.filter(s => s.status === 'running'))
  const stopped = computed(() => sandboxes.value.filter(s => s.status === 'stopped'))

  async function loadStats(id: number) {
    try {
      statsCache.value[id] = await sandboxesApi.stats(id)
    } catch {
      // stats unavailable
    }
  }

  return { sandboxes, statsCache, loading, load, getById, byRemote, running, stopped, loadStats }
})
