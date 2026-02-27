import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  {
    path: '/',
    name: 'dashboard',
    component: () => import('@/views/DashboardView.vue'),
  },
  {
    path: '/clients',
    name: 'clients',
    component: () => import('@/views/ClientsView.vue'),
  },
  {
    path: '/clients/:id',
    name: 'client-detail',
    component: () => import('@/views/ClientDetailView.vue'),
    props: true,
  },
  {
    path: '/sandboxes',
    name: 'sandboxes',
    component: () => import('@/views/SandboxListView.vue'),
  },
  {
    path: '/sandboxes/:id',
    name: 'sandbox-detail',
    component: () => import('@/views/SandboxDetailView.vue'),
    props: true,
  },
  {
    path: '/add-client',
    name: 'add-client',
    component: () => import('@/views/AddClientView.vue'),
  },
  // Redirects for old paths
  {
    path: '/hosts',
    redirect: '/clients',
  },
  {
    path: '/hosts/:id',
    redirect: (to: any) => `/clients/${to.params.id}`,
  },
  {
    path: '/add-sandbox',
    redirect: '/add-client',
  },
  {
    path: '/setup',
    redirect: '/add-client',
  },
  {
    path: '/terminal/:id',
    name: 'terminal',
    component: () => import('@/views/TerminalView.vue'),
    props: true,
  },
  {
    path: '/vpn',
    name: 'vpn',
    component: () => import('@/views/VpnView.vue'),
  },
  {
    path: '/activity',
    name: 'activity',
    component: () => import('@/views/ActivityView.vue'),
  },
  {
    path: '/settings',
    name: 'settings',
    component: () => import('@/views/SettingsView.vue'),
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

export default router
