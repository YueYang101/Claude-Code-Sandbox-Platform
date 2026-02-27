<script setup lang="ts">
import type { SandboxStats } from '@/types/api'

defineProps<{
  stats: SandboxStats | null
}>()
</script>

<template>
  <n-grid :cols="4" :x-gap="12" v-if="stats">
    <n-gi>
      <n-statistic label="CPU">
        <n-number-animation :from="0" :to="stats.cpu_percent" :precision="1" />
        <template #suffix>%</template>
      </n-statistic>
    </n-gi>
    <n-gi>
      <n-statistic label="Memory">
        <n-number-animation :from="0" :to="stats.mem_percent" :precision="1" />
        <template #suffix>%</template>
      </n-statistic>
    </n-gi>
    <n-gi>
      <n-statistic label="Memory Usage" :value="stats.mem_usage + ' / ' + stats.mem_limit" />
    </n-gi>
    <n-gi>
      <n-statistic label="PIDs">
        <n-number-animation :from="0" :to="stats.pids" />
      </n-statistic>
    </n-gi>
  </n-grid>
  <n-text v-else depth="3">Stats unavailable</n-text>
</template>
