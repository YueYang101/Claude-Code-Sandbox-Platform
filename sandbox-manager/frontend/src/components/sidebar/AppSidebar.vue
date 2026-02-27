<script setup lang="ts">
import { computed, h } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { NMenu, NIcon } from 'naive-ui'
import {
  LayoutDashboard,
  Server,
  Container,
  PlusCircle,
  Shield,
  Activity,
  Settings,
} from 'lucide-vue-next'
import { useRemotesStore } from '@/stores/remotes'
import { useSandboxesStore } from '@/stores/sandboxes'

const router = useRouter()
const route = useRoute()
const remotesStore = useRemotesStore()
const sandboxesStore = useSandboxesStore()

function renderIcon(icon: any) {
  return () => h(NIcon, null, { default: () => h(icon) })
}

const menuOptions = computed(() => [
  {
    label: 'Dashboard',
    key: 'dashboard',
    icon: renderIcon(LayoutDashboard),
  },
  {
    label: 'Clients',
    key: 'clients',
    icon: renderIcon(Server),
    children: [
      ...remotesStore.remotes.map(r => ({
        label: r.is_local ? 'Local Client' : r.name,
        key: `client-${r.id}`,
      })),
      {
        label: 'Add Client',
        key: 'add-client',
        icon: renderIcon(PlusCircle),
      },
    ],
  },
  {
    label: `Sandboxes (${sandboxesStore.sandboxes.length})`,
    key: 'sandboxes',
    icon: renderIcon(Container),
  },
  {
    label: 'VPN',
    key: 'vpn',
    icon: renderIcon(Shield),
  },
  {
    type: 'divider',
    key: 'divider',
  },
  {
    label: 'Activity Log',
    key: 'activity',
    icon: renderIcon(Activity),
  },
  {
    label: 'Settings',
    key: 'settings',
    icon: renderIcon(Settings),
  },
])

const selectedKey = computed(() => {
  const name = route.name as string
  if (name === 'client-detail') return `client-${route.params.id}`
  return name || 'dashboard'
})

function handleSelect(key: string) {
  if (key.startsWith('client-')) {
    const id = key.replace('client-', '')
    router.push({ name: 'client-detail', params: { id } })
  } else {
    router.push({ name: key })
  }
}
</script>

<template>
  <div style="padding: 16px 12px 8px 16px; display: flex; align-items: center; gap: 8px; color: #6366f1; font-weight: 700; font-size: 14px;">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="20" height="20">
      <rect x="2" y="3" width="20" height="14" rx="2"/>
      <line x1="8" y1="21" x2="16" y2="21"/>
      <line x1="12" y1="17" x2="12" y2="21"/>
    </svg>
    Sandbox Manager
  </div>
  <n-menu
    :options="menuOptions"
    :value="selectedKey"
    :indent="20"
    @update:value="handleSelect"
    style="--n-item-text-color: #94a3b8;"
  />
</template>
