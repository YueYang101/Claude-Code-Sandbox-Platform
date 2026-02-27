const BASE_URL = ''

export async function apiFetch<T = any>(
  method: string,
  path: string,
  body?: any,
): Promise<T> {
  const opts: RequestInit = {
    method,
    headers: { 'Content-Type': 'application/json' },
  }
  if (body) opts.body = JSON.stringify(body)

  const resp = await fetch(`${BASE_URL}${path}`, opts)
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }))
    throw new Error(err.detail || 'Request failed')
  }
  return resp.json()
}

function logActivity(action: string, detail?: string) {
  fetch('/api/v1/system/activity', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action, detail, entity_type: 'user_action' }),
  }).catch(() => {}) // fire-and-forget
}

export async function apiAction<T = any>(
  method: string,
  path: string,
  actionLabel: string,
  body?: any,
): Promise<T> {
  logActivity(actionLabel, `${method} ${path}`)
  try {
    const result = await apiFetch<T>(method, path, body)
    logActivity(`${actionLabel} succeeded`, `${method} ${path}`)
    return result
  } catch (e: any) {
    logActivity(`${actionLabel} failed`, `${method} ${path}: ${e.message}`)
    throw e
  }
}

export function wsUrl(path: string): string {
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${location.host}${path}`
}
