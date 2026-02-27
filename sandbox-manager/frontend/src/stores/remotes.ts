import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { Remote } from '@/types/api'
import { remotesApi } from '@/api/remotes'

export const useRemotesStore = defineStore('remotes', () => {
  const remotes = ref<Remote[]>([])
  const loading = ref(false)

  async function load() {
    loading.value = true
    try {
      remotes.value = await remotesApi.list()
    } finally {
      loading.value = false
    }
  }

  function getById(id: number) {
    return remotes.value.find(r => r.id === id)
  }

  return { remotes, loading, load, getById }
})
