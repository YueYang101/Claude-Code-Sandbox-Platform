export interface BuildProgress {
  type: 'build_progress'
  step: string
  progress: number
  message: string
}

export interface BuildComplete {
  type: 'build_complete'
  success: boolean
  message: string
}

export interface MonitorPayload {
  type: 'monitor'
  system: import('./api').SystemStats | null
  containers: Record<string, import('./api').SandboxStats>
}

export interface LogPayload {
  type: 'logs'
  data: string
}

export type WsMessage = BuildProgress | BuildComplete | MonitorPayload | LogPayload
