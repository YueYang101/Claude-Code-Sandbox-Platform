<script setup lang="ts">
defineProps<{
  show: boolean
  title: string
  content: string
  positiveText?: string
  negativeText?: string
}>()

const emit = defineEmits<{
  (e: 'confirm'): void
  (e: 'cancel'): void
  (e: 'update:show', value: boolean): void
}>()
</script>

<template>
  <n-modal
    :show="show"
    preset="dialog"
    :title="title"
    :content="content"
    :positive-text="positiveText || 'Confirm'"
    :negative-text="negativeText || 'Cancel'"
    @positive-click="emit('confirm')"
    @negative-click="emit('cancel')"
    @update:show="emit('update:show', $event)"
  />
</template>
