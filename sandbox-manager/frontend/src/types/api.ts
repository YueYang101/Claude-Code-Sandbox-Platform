export interface RemoteHost {
  id: number
  remote_id: number
  host: string
  user: string
  has_password: boolean
  label: string
  is_reachable: boolean
  last_checked: string | null
  priority: number
}

export interface Remote {
  id: number
  name: string
  host: string
  user: string
  has_password: boolean
  projects_dir: string
  sandboxes_dir: string | null
  is_local: number
  created_at: string
  hosts: RemoteHost[]
}

export interface RemoteCreate {
  name: string
  host?: string
  user?: string
  password?: string
  projects_dir?: string
  sandboxes_dir?: string | null
  is_local?: boolean
}

export interface Sandbox {
  id: number
  remote_id: number
  name: string
  ssh_port: number
  container_user: string
  status: string
  last_seen: string | null
  remote_name: string | null
  remote_host: string | null
  remote_is_local: number
  sandboxes_dir: string | null
}

export interface SandboxCreate {
  name: string
  ssh_port?: number
  container_user?: string
}

export interface SandboxStats {
  cpu_percent: number
  mem_usage: string
  mem_limit: string
  mem_percent: number
  net_io: string
  block_io: string
  pids: number
}

export interface SystemStats {
  cpu_count: number
  cpu_percent: number
  mem_total_mb: number
  mem_used_mb: number
  mem_percent: number
  disk_total_gb: number
  disk_used_gb: number
  disk_percent: number
  uptime: string
  gpu_name: string
  gpu_utilization: number
  gpu_memory_used_mb: number
  gpu_memory_total_mb: number
  gpu_temp_c: number
}

export interface HistoryEntry {
  id: number
  sandbox_id: number
  sandbox_name: string | null
  remote_host: string | null
  workspace_dir: string | null
  connected_at: string
  disconnected_at: string | null
}

export interface CommandInfo {
  ssh_command: string
  docker_exec_command: string
}

export interface CheckItem {
  name: string
  label: string
  status: 'pass' | 'warn' | 'fail' | 'skip'
  message: string
}

export interface LevelResult {
  level: number
  title: string
  checks: CheckItem[]
  overall: 'pass' | 'warn' | 'fail' | 'skip'
  can_proceed: boolean
}

export interface ActivityEntry {
  id: number
  action: string
  entity_type: string | null
  entity_id: number | null
  entity_name: string | null
  detail: string | null
  created_at: string
}

export interface EnvVar {
  id?: number
  key: string
  value: string
  is_secret: boolean
}

export interface DockerContainer {
  name: string
  image: string
  status: string
  state: string
  ports: string
  cpu_percent: number
  mem_usage: string
  mem_percent: number
  is_registered: boolean
  registered_sandbox_id: number | null
}

export interface ContainerListResponse {
  containers: DockerContainer[]
  total: number
}

export interface RegisterContainerRequest {
  container_name: string
  container_user?: string
  ssh_port?: number | null
}

export interface RegisterContainerResponse {
  sandbox_id: number
  name: string
  ssh_port: number
  status: string
  container_name: string
}
