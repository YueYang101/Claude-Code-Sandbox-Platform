<script setup lang="ts">
import { h } from 'vue'
import { NIcon } from 'naive-ui'
import { CheckCircle, AlertTriangle, XCircle, MinusCircle } from 'lucide-vue-next'
import type { LevelResult } from '@/types/api'

defineProps<{
  result: LevelResult | null
  loading?: boolean
}>()

const emit = defineEmits<{
  (e: 'run'): void
  (e: 'install'): void
}>()

function statusIcon(status: string) {
  switch (status) {
    case 'pass': return { icon: CheckCircle, color: '#4ade80' }
    case 'warn': return { icon: AlertTriangle, color: '#facc15' }
    case 'fail': return { icon: XCircle, color: '#f87171' }
    default: return { icon: MinusCircle, color: '#94a3b8' }
  }
}
</script>

<template>
  <div>
    <n-button v-if="!result" :loading="loading" type="primary" @click="emit('run')">
      Run Check
    </n-button>

    <div v-if="result" style="margin-top: 16px;">
      <n-list bordered>
        <n-list-item v-for="check in result.checks" :key="check.name">
          <template #prefix>
            <n-icon :color="statusIcon(check.status).color" size="20">
              <component :is="statusIcon(check.status).icon" />
            </n-icon>
          </template>
          <n-thing :title="check.label" :description="check.message" />
        </n-list-item>
      </n-list>

      <div style="margin-top: 12px; display: flex; align-items: center; gap: 12px;">
        <n-tag :type="result.can_proceed ? 'success' : 'error'" round>
          {{ result.can_proceed ? 'Can proceed' : 'Cannot proceed' }}
        </n-tag>
        <slot name="actions" />
      </div>
    </div>
  </div>
</template>
