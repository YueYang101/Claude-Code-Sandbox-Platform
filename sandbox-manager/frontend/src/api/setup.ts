import { apiFetch } from './client'
import type { LevelResult } from '@/types/api'

export const setupApi = {
  checkSystem: (remoteId: number) => apiFetch<LevelResult>('POST', `/api/v1/setup/${remoteId}/check/system`),
  checkDocker: (remoteId: number) => apiFetch<LevelResult>('POST', `/api/v1/setup/${remoteId}/check/docker`),
  installDocker: (remoteId: number) => apiFetch<{ success: boolean; message: string }>('POST', `/api/v1/setup/${remoteId}/install/docker`),
  checkClaude: (remoteId: number, sandboxName?: string) => {
    const params = sandboxName ? `?sandbox_name=${sandboxName}` : ''
    return apiFetch<LevelResult>('POST', `/api/v1/setup/${remoteId}/check/claude${params}`)
  },
  provisionClaude: (remoteId: number) => apiFetch<{ success: boolean; message: string }>('POST', `/api/v1/setup/${remoteId}/provision/claude`),
}
