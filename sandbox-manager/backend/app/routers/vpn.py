"""VPN (Tailscale) management endpoints."""

import logging
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..services.remote_service import get_remote, get_sandbox
from ..services import vpn_service, activity_service
from ..database import get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/vpn", tags=["vpn"])


# ── Request / response models ───────────────────────────────────────

class CredentialsSave(BaseModel):
    auth_key: str
    expiry: str = ""


class CredentialsOut(BaseModel):
    has_key: bool
    expiry: str
    provider: str


class VpnNodeOut(BaseModel):
    node_type: str          # "remote" | "sandbox"
    node_id: str            # "remote:3" | "sandbox:7"
    remote_id: int
    sandbox_id: int | None = None
    name: str
    is_local: bool
    installed: bool
    state: str
    ip: str | None
    hostname: str | None
    latency_ms: float | None = None


class VpnActionResult(BaseModel):
    success: bool
    message: str
    ip: str | None = None


# ── Credentials endpoints ───────────────────────────────────────────

@router.get("/credentials", response_model=CredentialsOut)
async def get_credentials():
    """Return credential status (never exposes the actual key)."""
    creds = vpn_service.read_vpn_credentials()
    return CredentialsOut(
        has_key=bool(creds.get("auth_key")),
        expiry=creds.get("expiry", ""),
        provider=creds.get("provider", "tailscale"),
    )


@router.put("/credentials", response_model=CredentialsOut)
async def save_credentials(data: CredentialsSave):
    """Save/update the Tailscale auth key."""
    vpn_service.save_vpn_credentials(data.auth_key, data.expiry)
    await activity_service.record("vpn_credentials_updated", "vpn", detail="Auth key saved")
    return CredentialsOut(
        has_key=True,
        expiry=data.expiry,
        provider="tailscale",
    )


# ── Status endpoint ─────────────────────────────────────────────────

@router.get("/status", response_model=list[VpnNodeOut])
async def vpn_status():
    """Check VPN status for all remotes and running sandboxes."""
    db = await get_db()
    try:
        # Fetch remotes
        cursor = await db.execute("SELECT * FROM remotes ORDER BY name")
        rows = await cursor.fetchall()
        remotes = [dict(r) for r in rows]

        # Fetch sandboxes with joined remote credentials
        sb_cursor = await db.execute("""
            SELECT s.*, r.host as remote_host, r.user as remote_user,
                   r.password as remote_password, r.is_local as remote_is_local
            FROM sandboxes s JOIN remotes r ON s.remote_id = r.id
            ORDER BY s.name
        """)
        sb_rows = await sb_cursor.fetchall()
        sandboxes = [dict(sb) for sb in sb_rows]
    finally:
        await db.close()

    results = await vpn_service.get_all_vpn_status(remotes, sandboxes)
    return [VpnNodeOut(**r) for r in results]


# ── Per-remote action endpoints ─────────────────────────────────────

@router.post("/{remote_id}/install", response_model=VpnActionResult)
async def install_vpn(remote_id: int):
    """Install Tailscale on a remote."""
    remote = await get_remote(remote_id)
    result = await vpn_service.install_tailscale(remote)
    if result["success"]:
        await activity_service.record("vpn_install", "remote", remote_id, remote["name"])
    return VpnActionResult(**result)


@router.post("/{remote_id}/connect", response_model=VpnActionResult)
async def connect_vpn(remote_id: int):
    """Connect Tailscale on a remote using stored auth key."""
    remote = await get_remote(remote_id)
    auth_key = vpn_service.get_auth_key()
    if not auth_key:
        raise HTTPException(400, "No VPN auth key configured. Save one first.")
    result = await vpn_service.connect_tailscale(remote, auth_key)
    if result["success"]:
        await activity_service.record("vpn_connect", "remote", remote_id, remote["name"])
    return VpnActionResult(**result)


@router.post("/{remote_id}/disconnect", response_model=VpnActionResult)
async def disconnect_vpn(remote_id: int):
    """Disconnect Tailscale on a remote."""
    remote = await get_remote(remote_id)
    result = await vpn_service.disconnect_tailscale(remote)
    if result["success"]:
        await activity_service.record("vpn_disconnect", "remote", remote_id, remote["name"])
    return VpnActionResult(**result)


@router.post("/{remote_id}/setup", response_model=VpnActionResult)
async def setup_vpn(remote_id: int):
    """One-click: install + connect Tailscale on a remote."""
    remote = await get_remote(remote_id)
    auth_key = vpn_service.get_auth_key()
    if not auth_key:
        raise HTTPException(400, "No VPN auth key configured. Save one first.")
    result = await vpn_service.setup_tailscale(remote, auth_key)
    if result["success"]:
        await activity_service.record("vpn_setup", "remote", remote_id, remote["name"],
                                      detail=f"IP: {result.get('ip', 'N/A')}")
    return VpnActionResult(**result)


# ── Per-sandbox action endpoints ────────────────────────────────────

@router.post("/sandbox/{sandbox_id}/setup", response_model=VpnActionResult)
async def setup_sandbox_vpn(sandbox_id: int):
    """One-click: install + connect Tailscale inside a sandbox container."""
    sandbox = await get_sandbox(sandbox_id)
    auth_key = vpn_service.get_auth_key()
    if not auth_key:
        raise HTTPException(400, "No VPN auth key configured. Save one first.")
    result = await vpn_service.setup_tailscale_on_sandbox(sandbox, auth_key)
    if result["success"]:
        await activity_service.record("vpn_setup", "sandbox", sandbox_id, sandbox["name"],
                                      detail=f"IP: {result.get('ip', 'N/A')}")
    return VpnActionResult(**result)


@router.post("/sandbox/{sandbox_id}/disconnect", response_model=VpnActionResult)
async def disconnect_sandbox_vpn(sandbox_id: int):
    """Disconnect Tailscale inside a sandbox container."""
    sandbox = await get_sandbox(sandbox_id)
    result = await vpn_service.disconnect_tailscale_on_sandbox(sandbox)
    if result["success"]:
        await activity_service.record("vpn_disconnect", "sandbox", sandbox_id, sandbox["name"])
    return VpnActionResult(**result)


@router.post("/sandbox/{sandbox_id}/install", response_model=VpnActionResult)
async def install_sandbox_vpn(sandbox_id: int):
    """Install Tailscale inside a sandbox container."""
    sandbox = await get_sandbox(sandbox_id)
    result = await vpn_service.install_tailscale_on_sandbox(sandbox)
    if result["success"]:
        await activity_service.record("vpn_install", "sandbox", sandbox_id, sandbox["name"])
    return VpnActionResult(**result)


@router.post("/sandbox/{sandbox_id}/connect", response_model=VpnActionResult)
async def connect_sandbox_vpn(sandbox_id: int):
    """Connect Tailscale inside a sandbox container using stored auth key."""
    sandbox = await get_sandbox(sandbox_id)
    auth_key = vpn_service.get_auth_key()
    if not auth_key:
        raise HTTPException(400, "No VPN auth key configured. Save one first.")
    result = await vpn_service.connect_tailscale_on_sandbox(sandbox, auth_key)
    if result["success"]:
        await activity_service.record("vpn_connect", "sandbox", sandbox_id, sandbox["name"])
    return VpnActionResult(**result)
