import { apiFetch, apiAction } from './client'
import type { HistoryEntry, ActivityEntry } from '@/types/api'

export const systemApi = {
  refresh: () => apiAction<{ sandboxes: { id: number; name: string; status: string }[] }>('POST', '/api/v1/system/refresh', 'Refresh all'),
  history: () => apiFetch<HistoryEntry[]>('GET', '/api/v1/system/history'),
  activity: (page = 1, perPage = 50, hideUserActions = false) =>
    apiFetch<{ items: ActivityEntry[]; total: number; page: number; per_page: number }>(
      'GET', `/api/v1/system/activity?page=${page}&per_page=${perPage}&hide_user_actions=${hideUserActions}`,
    ),
  getSettings: () => apiFetch<Record<string, string>>('GET', '/api/v1/system/settings'),
  updateSettings: (data: Record<string, string>) => apiAction('PUT', '/api/v1/system/settings', 'Update settings', data),
}
