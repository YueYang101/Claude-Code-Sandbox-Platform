import { apiFetch, apiAction } from "./client"

export interface VpnCredentials {
  has_key: boolean
  expiry: string
  provider: string
}

export interface VpnNode {
  node_type: "remote" | "sandbox"
  node_id: string
  remote_id: number
  sandbox_id: number | null
  name: string
  is_local: boolean
  installed: boolean
  state: string
  ip: string | null
  hostname: string | null
  latency_ms: number | null
}

export interface VpnActionResult {
  success: boolean
  message: string
  ip: string | null
}

export const vpnApi = {
  getCredentials: () =>
    apiFetch<VpnCredentials>("GET", "/api/v1/vpn/credentials"),

  saveCredentials: (data: { auth_key: string; expiry: string }) =>
    apiAction<VpnCredentials>("PUT", "/api/v1/vpn/credentials", "Save VPN key", data),

  getStatus: () =>
    apiFetch<VpnNode[]>("GET", "/api/v1/vpn/status"),

  // Remote actions
  setupRemote: (remoteId: number) =>
    apiAction<VpnActionResult>("POST", `/api/v1/vpn/${remoteId}/setup`, "Setup VPN"),

  disconnectRemote: (remoteId: number) =>
    apiAction<VpnActionResult>("POST", `/api/v1/vpn/${remoteId}/disconnect`, "Disconnect VPN"),

  installRemote: (remoteId: number) =>
    apiAction<VpnActionResult>("POST", `/api/v1/vpn/${remoteId}/install`, "Install VPN"),

  connectRemote: (remoteId: number) =>
    apiAction<VpnActionResult>("POST", `/api/v1/vpn/${remoteId}/connect`, "Connect VPN"),

  // Sandbox actions
  setupSandbox: (sandboxId: number) =>
    apiAction<VpnActionResult>("POST", `/api/v1/vpn/sandbox/${sandboxId}/setup`, "Setup VPN"),

  disconnectSandbox: (sandboxId: number) =>
    apiAction<VpnActionResult>("POST", `/api/v1/vpn/sandbox/${sandboxId}/disconnect`, "Disconnect VPN"),

  installSandbox: (sandboxId: number) =>
    apiAction<VpnActionResult>("POST", `/api/v1/vpn/sandbox/${sandboxId}/install`, "Install VPN"),

  connectSandbox: (sandboxId: number) =>
    apiAction<VpnActionResult>("POST", `/api/v1/vpn/sandbox/${sandboxId}/connect`, "Connect VPN"),
}
