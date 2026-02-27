import { apiFetch, apiAction } from './client'
import type { Sandbox, SandboxCreate, SandboxStats, CommandInfo, EnvVar, RegisterContainerRequest, RegisterContainerResponse } from '@/types/api'

export const sandboxesApi = {
  list: () => apiFetch<Sandbox[]>('GET', '/api/v1/sandboxes'),
  listByRemote: (remoteId: number) => apiFetch<Sandbox[]>('GET', `/api/v1/remotes/${remoteId}/sandboxes`),
  create: (remoteId: number, data: SandboxCreate) => apiAction<Sandbox>('POST', `/api/v1/remotes/${remoteId}/sandboxes`, 'Create sandbox', data),
  register: (remoteId: number, data: RegisterContainerRequest) => apiAction<RegisterContainerResponse>('POST', `/api/v1/remotes/${remoteId}/sandboxes/register`, 'Register container', data),
  update: (id: number, data: Partial<SandboxCreate>) => apiAction<Sandbox>('PUT', `/api/v1/sandboxes/${id}`, 'Update sandbox', data),
  start: (id: number) => apiAction<{ status: string; output: string }>('POST', `/api/v1/sandboxes/${id}/start`, 'Start sandbox'),
  stop: (id: number) => apiAction<{ status: string; output: string }>('POST', `/api/v1/sandboxes/${id}/stop`, 'Stop sandbox'),
  stats: (id: number) => apiFetch<SandboxStats>('GET', `/api/v1/sandboxes/${id}/stats`),
  status: (id: number) => apiFetch<{ status: string }>('GET', `/api/v1/sandboxes/${id}/status`),
  command: (id: number) => apiFetch<CommandInfo>('GET', `/api/v1/sandboxes/${id}/command`),
  logs: (id: number, tail = 100, since?: string) => {
    const params = new URLSearchParams({ tail: String(tail) })
    if (since) params.set('since', since)
    return apiFetch<{ logs: string }>('GET', `/api/v1/sandboxes/${id}/logs?${params}`)
  },
  listEnv: (id: number) => apiFetch<EnvVar[]>('GET', `/api/v1/sandboxes/${id}/env`),
  updateEnv: (id: number, vars: EnvVar[]) => apiAction('PUT', `/api/v1/sandboxes/${id}/env`, 'Update env vars', vars),
  checkDangerousClaude: (id: number) =>
    apiFetch<{ setup: boolean; command: string }>('GET', `/api/v1/sandboxes/${id}/dangerous-claude-status`),
  setupDangerousClaude: (id: number) =>
    apiAction<{ status: string; command: string }>('POST', `/api/v1/sandboxes/${id}/setup-dangerous-claude`, 'Setup dangerous-claude'),
  remove: (id: number, removeFiles = false) =>
    apiAction<{ status: string; output: string }>('POST', `/api/v1/sandboxes/${id}/remove?remove_files=${removeFiles}`, 'Remove container'),
  delete: (id: number, removeFiles = false) =>
    apiAction<{ status: string }>('DELETE', `/api/v1/sandboxes/${id}?remove_files=${removeFiles}`, 'Delete sandbox'),
}
