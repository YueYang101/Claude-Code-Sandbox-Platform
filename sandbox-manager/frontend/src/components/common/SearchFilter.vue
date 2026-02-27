<script setup lang="ts">
const props = defineProps<{
  modelValue: string
  placeholder?: string
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: string): void
}>()
</script>

<template>
  <n-input
    :value="modelValue"
    :placeholder="placeholder || 'Search...'"
    clearable
    size="small"
    @update:value="emit('update:modelValue', $event)"
    style="max-width: 300px;"
  >
    <template #prefix>
      <n-icon size="16">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <circle cx="11" cy="11" r="8"/>
          <line x1="21" y1="21" x2="16.65" y2="16.65"/>
        </svg>
      </n-icon>
    </template>
  </n-input>
</template>
