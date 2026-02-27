import { apiFetch, apiAction } from './client'
import type { Remote, RemoteCreate, RemoteHost, SystemStats, ContainerListResponse } from '@/types/api'

export const remotesApi = {
  list: () => apiFetch<Remote[]>('GET', '/api/v1/remotes'),
  create: (data: RemoteCreate) => apiAction<Remote>('POST', '/api/v1/remotes', 'Create remote', data),
  update: (id: number, data: Partial<RemoteCreate>) => apiAction<Remote>('PUT', `/api/v1/remotes/${id}`, 'Update remote', data),
  delete: (id: number) => apiAction('DELETE', `/api/v1/remotes/${id}`, 'Delete remote'),
  test: (id: number) => apiAction<{ connected: boolean; message: string }>('POST', `/api/v1/remotes/${id}/test`, 'Test remote'),
  testConnection: (data: { host?: string; user?: string; password?: string; is_local?: boolean }) =>
    apiAction<{ connected: boolean; message: string; docker_version?: string }>('POST', '/api/v1/remotes/test-connection', 'Test connection', data),
  discover: (id: number) => apiAction<{ discovered: number; added: number }>('POST', `/api/v1/remotes/${id}/discover`, 'Discover sandboxes'),
  availablePort: (id: number) => apiFetch<{ port: number }>('GET', `/api/v1/remotes/${id}/available-port`),
  stats: (id: number) => apiFetch<SystemStats>('GET', `/api/v1/remotes/${id}/stats`),
  containers: (id: number) => apiFetch<ContainerListResponse>('GET', `/api/v1/remotes/${id}/containers`),
  addHost: (id: number, data: { host: string; user: string; password: string; label?: string }) =>
    apiAction<RemoteHost>('POST', `/api/v1/remotes/${id}/hosts`, 'Add host', data),
  deleteHost: (id: number, hostId: number) =>
    apiAction('DELETE', `/api/v1/remotes/${id}/hosts/${hostId}`, 'Delete host'),
  testAllHosts: (id: number) =>
    apiAction<Array<{ id: number; host: string; user: string; reachable: boolean; message: string }>>('POST', `/api/v1/remotes/${id}/hosts/test-all`, 'Test all hosts'),
  activateHost: (id: number, hostId: number) =>
    apiAction<{ status: string; host: string; user: string }>('POST', `/api/v1/remotes/${id}/hosts/${hostId}/activate`, 'Activate host'),
  checkLatency: (id: number) =>
    apiFetch<Array<{ id: number; host: string; user: string; reachable: boolean; latency_ms: number }>>('POST', `/api/v1/remotes/${id}/hosts/latency`),
}
