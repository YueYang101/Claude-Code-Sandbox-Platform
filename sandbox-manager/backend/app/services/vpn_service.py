"""VPN (Tailscale) service — credential management and remote/container operations."""

import asyncio
import json
import logging
import os
import re
import subprocess

from ..infra.ssh_manager import run_ssh_command
from ..infra.local_docker import run_local_command

logger = logging.getLogger(__name__)

CREDENTIALS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))),
    "credentials", "vpn.json",
)


# ── Credential helpers ──────────────────────────────────────────────

def read_vpn_credentials() -> dict:
    """Read VPN credentials from credentials/vpn.json."""
    try:
        if os.path.exists(CREDENTIALS_PATH):
            with open(CREDENTIALS_PATH) as f:
                return json.load(f)
    except Exception as e:
        logger.warning(f"Could not read VPN credentials: {e}")
    return {"auth_key": "", "expiry": "", "provider": "tailscale"}


def save_vpn_credentials(auth_key: str, expiry: str = "") -> None:
    """Write VPN credentials to credentials/vpn.json."""
    os.makedirs(os.path.dirname(CREDENTIALS_PATH), exist_ok=True)
    data = {"auth_key": auth_key, "expiry": expiry, "provider": "tailscale"}
    with open(CREDENTIALS_PATH, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def get_auth_key() -> str | None:
    """Return the stored auth key, or None if not set."""
    creds = read_vpn_credentials()
    key = creds.get("auth_key", "")
    return key if key else None


# ── SSH command helpers ─────────────────────────────────────────────

async def _run_cmd(remote: dict, cmd: str, timeout: int = 30) -> tuple[int, str, str]:
    """Run a command on the remote (or local)."""
    if remote["is_local"]:
        return await run_local_command(cmd, timeout=timeout)
    return await run_ssh_command(
        remote["id"], remote["host"], remote["user"], remote["password"],
        cmd, timeout=timeout,
    )


async def _run_cmd_on_sandbox(sandbox: dict, cmd: str, timeout: int = 30) -> tuple[int, str, str]:
    """Run a command inside a sandbox container via SSH."""
    host = sandbox.get("remote_host", "localhost")
    is_local = sandbox.get("remote_is_local", False)
    port = sandbox.get("ssh_port", 2222)
    user = "root"
    password = "sandbox"

    if is_local:
        host = "localhost"

    return await run_ssh_command(
        sandbox["remote_id"], host, user, password,
        cmd, timeout=timeout,
        port=port, pool_key=f"sandbox:{sandbox['id']}",
    )


# ── Latency measurement ────────────────────────────────────────────

async def measure_latency(ip: str) -> float | None:
    """Ping an IP once and return the latency in ms, or None on failure."""
    try:
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: subprocess.run(
                ["ping", "-c", "1", "-W", "2", ip],
                capture_output=True, text=True, timeout=5,
            ),
        )
        if result.returncode == 0:
            match = re.search(r"time[=<]([\d.]+)\s*ms", result.stdout)
            if match:
                return round(float(match.group(1)), 1)
    except Exception as e:
        logger.debug(f"Latency measurement failed for {ip}: {e}")
    return None


# ── Tailscale binary discovery (macOS App Store + PATH) ────────────

_MACOS_TAILSCALE_PATHS = [
    "/Applications/Tailscale.app/Contents/MacOS/Tailscale",
]


async def _find_tailscale_binary(remote: dict) -> str | None:
    """Locate the tailscale binary on a remote (or local).

    1. Try ``which tailscale`` (works for Linux / Homebrew installs).
    2. For *local* remotes only, fall back to well-known macOS App Store paths.

    Returns the absolute path to the binary, or ``None``.
    """
    code, out, _ = await _run_cmd(remote, "which tailscale 2>/dev/null")
    if code == 0 and out.strip():
        return out.strip()

    if remote.get("is_local"):
        for path in _MACOS_TAILSCALE_PATHS:
            code, out, _ = await _run_cmd(remote, f'test -x "{path}" && echo found')
            if code == 0 and "found" in out:
                return path

    return None


# ── Tailscale operations — Remotes ─────────────────────────────────

async def check_tailscale(remote: dict) -> dict:
    """Check Tailscale status on a remote.

    Returns {installed, state, ip, hostname}.
    """
    ts_bin = await _find_tailscale_binary(remote)
    if not ts_bin:
        return {
            "installed": False,
            "state": "NotInstalled",
            "ip": None,
            "hostname": None,
        }

    code, out, _ = await _run_cmd(remote, f'"{ts_bin}" status --json 2>/dev/null', timeout=10)
    if code != 0:
        return {
            "installed": True,
            "state": "Stopped",
            "ip": None,
            "hostname": None,
        }

    try:
        status = json.loads(out)
    except (json.JSONDecodeError, ValueError):
        return {
            "installed": True,
            "state": "Unknown",
            "ip": None,
            "hostname": None,
        }

    backend_state = status.get("BackendState", "Unknown")
    self_node = status.get("Self", {})
    tailscale_ips = self_node.get("TailscaleIPs", [])
    hostname = self_node.get("HostName", None)
    ip = tailscale_ips[0] if tailscale_ips else None

    return {
        "installed": True,
        "state": backend_state,
        "ip": ip,
        "hostname": hostname,
    }


async def install_tailscale(remote: dict) -> dict:
    """Install Tailscale on a remote via SSH."""
    code, out, err = await _run_cmd(
        remote,
        "curl -fsSL https://tailscale.com/install.sh | sh 2>&1",
        timeout=120,
    )
    if code != 0:
        return {"success": False, "message": f"Install failed: {(out + err)[-500:]}"}
    return {"success": True, "message": "Tailscale installed successfully"}


async def connect_tailscale(remote: dict, auth_key: str) -> dict:
    """Authenticate and connect Tailscale on a remote."""
    ts_bin = await _find_tailscale_binary(remote)
    if not ts_bin:
        return {"success": False, "message": "Tailscale binary not found", "ip": None}

    code, out, err = await _run_cmd(
        remote,
        f'sudo "{ts_bin}" up --authkey={auth_key} --ssh 2>&1',
        timeout=30,
    )
    if code != 0:
        return {"success": False, "message": f"Connect failed: {(out + err)[-500:]}", "ip": None}

    code2, ip_out, _ = await _run_cmd(remote, f'"{ts_bin}" ip -4 2>/dev/null', timeout=10)
    ip = ip_out.strip() if code2 == 0 and ip_out.strip() else None

    return {"success": True, "message": "Tailscale connected", "ip": ip}


async def disconnect_tailscale(remote: dict) -> dict:
    """Disconnect Tailscale on a remote."""
    ts_bin = await _find_tailscale_binary(remote)
    if not ts_bin:
        return {"success": False, "message": "Tailscale binary not found"}

    code, out, err = await _run_cmd(remote, f'sudo "{ts_bin}" down 2>&1', timeout=15)
    if code != 0:
        return {"success": False, "message": f"Disconnect failed: {(out + err)[-300:]}"}
    return {"success": True, "message": "Tailscale disconnected"}


async def setup_tailscale(remote: dict, auth_key: str) -> dict:
    """One-click: install (if needed) + connect. Returns {success, message, ip}."""
    status = await check_tailscale(remote)

    if status["state"] == "Running" and status["ip"]:
        return {"success": True, "message": "Already connected", "ip": status["ip"]}

    if not status["installed"]:
        install_result = await install_tailscale(remote)
        if not install_result["success"]:
            return {"success": False, "message": install_result["message"], "ip": None}

    return await connect_tailscale(remote, auth_key)


# ── Tailscale operations — Sandboxes (Containers) ──────────────────

async def check_tailscale_on_sandbox(sandbox: dict) -> dict:
    """Check Tailscale status inside a sandbox container."""
    code, out, _ = await _run_cmd_on_sandbox(sandbox, "which tailscale 2>/dev/null")
    if code != 0 or not out.strip():
        return {
            "installed": False,
            "state": "NotInstalled",
            "ip": None,
            "hostname": None,
        }

    code, out, _ = await _run_cmd_on_sandbox(sandbox, "tailscale status --json 2>/dev/null", timeout=10)
    if code != 0:
        return {
            "installed": True,
            "state": "Stopped",
            "ip": None,
            "hostname": None,
        }

    try:
        status = json.loads(out)
    except (json.JSONDecodeError, ValueError):
        return {
            "installed": True,
            "state": "Unknown",
            "ip": None,
            "hostname": None,
        }

    backend_state = status.get("BackendState", "Unknown")
    self_node = status.get("Self", {})
    tailscale_ips = self_node.get("TailscaleIPs", [])
    hostname = self_node.get("HostName", None)
    ip = tailscale_ips[0] if tailscale_ips else None

    return {
        "installed": True,
        "state": backend_state,
        "ip": ip,
        "hostname": hostname,
    }


async def install_tailscale_on_sandbox(sandbox: dict) -> dict:
    """Install Tailscale inside a sandbox container."""
    code, out, err = await _run_cmd_on_sandbox(
        sandbox,
        "curl -fsSL https://tailscale.com/install.sh | sh 2>&1",
        timeout=120,
    )
    if code != 0:
        return {"success": False, "message": f"Install failed: {(out + err)[-500:]}"}
    return {"success": True, "message": "Tailscale installed successfully"}


async def connect_tailscale_on_sandbox(sandbox: dict, auth_key: str) -> dict:
    """Authenticate and connect Tailscale inside a sandbox container.

    Containers lack systemd, so we manually ensure ``tailscaled`` is running
    before calling ``tailscale up``.
    """
    # ── ensure tailscaled daemon is running ──
    start_daemon_script = (
        'if ! pgrep -x tailscaled >/dev/null 2>&1; then '
        '  mkdir -p /var/lib/tailscale /var/run/tailscale && '
        '  nohup tailscaled '
        '    --tun=userspace-networking '
        '    --state=/var/lib/tailscale/tailscaled.state '
        '    --socket=/var/run/tailscale/tailscaled.sock '
        '    > /tmp/tailscaled.log 2>&1 & '
        '  for i in $(seq 1 20); do '
        '    [ -S /var/run/tailscale/tailscaled.sock ] && break; '
        '    sleep 0.5; '
        '  done; '
        'fi && '
        'test -S /var/run/tailscale/tailscaled.sock && '
        # Wait for tailscaled to be fully ready (socket exists != ready)
        'for i in $(seq 1 10); do '
        '  tailscale status >/dev/null 2>&1 && break; '
        '  sleep 0.5; '
        'done'
    )
    code, out, err = await _run_cmd_on_sandbox(sandbox, start_daemon_script, timeout=30)
    if code != 0:
        return {
            "success": False,
            "message": f"Failed to start tailscaled daemon: {(out + err)[-500:]}",
            "ip": None,
        }

    # ── connect (retry up to 3 times — daemon may still be initializing) ──
    for attempt in range(3):
        code, out, err = await _run_cmd_on_sandbox(
            sandbox,
            f"tailscale up --authkey={auth_key} --ssh 2>&1",
            timeout=30,
        )
        if code == 0:
            break
        if attempt < 2:
            await asyncio.sleep(1)
    if code != 0:
        return {"success": False, "message": f"Connect failed: {(out + err)[-500:]}", "ip": None}

    code2, ip_out, _ = await _run_cmd_on_sandbox(sandbox, "tailscale ip -4 2>/dev/null", timeout=10)
    ip = ip_out.strip() if code2 == 0 and ip_out.strip() else None

    return {"success": True, "message": "Tailscale connected", "ip": ip}


async def disconnect_tailscale_on_sandbox(sandbox: dict) -> dict:
    """Disconnect Tailscale inside a sandbox container."""
    code, out, err = await _run_cmd_on_sandbox(sandbox, "sudo tailscale down 2>&1", timeout=15)
    if code != 0:
        return {"success": False, "message": f"Disconnect failed: {(out + err)[-300:]}"}
    return {"success": True, "message": "Tailscale disconnected"}


async def setup_tailscale_on_sandbox(sandbox: dict, auth_key: str) -> dict:
    """One-click: install (if needed) + connect inside a sandbox container."""
    status = await check_tailscale_on_sandbox(sandbox)

    if status["state"] == "Running" and status["ip"]:
        return {"success": True, "message": "Already connected", "ip": status["ip"]}

    if not status["installed"]:
        install_result = await install_tailscale_on_sandbox(sandbox)
        if not install_result["success"]:
            return {"success": False, "message": install_result["message"], "ip": None}

    return await connect_tailscale_on_sandbox(sandbox, auth_key)


# ── Aggregated status — flat unified nodes ─────────────────────────

async def get_all_vpn_status(
    remotes: list[dict],
    sandboxes: list[dict],
) -> list[dict]:
    """Check VPN status for all remotes and running sandboxes concurrently.

    Returns a flat list of unified node dicts.
    """
    async def _check_remote(remote: dict) -> dict:
        try:
            result = await check_tailscale(remote)
        except Exception as e:
            logger.warning(f"VPN check failed for remote {remote['name']}: {e}")
            result = {
                "installed": False,
                "state": "Error",
                "ip": None,
                "hostname": None,
            }

        latency_ms = None
        if result["state"] == "Running" and result["ip"]:
            latency_ms = await measure_latency(result["ip"])

        return {
            "node_type": "remote",
            "node_id": f"remote:{remote['id']}",
            "remote_id": remote["id"],
            "sandbox_id": None,
            "name": remote["name"],
            "is_local": bool(remote["is_local"]),
            **result,
            "latency_ms": latency_ms,
        }

    async def _check_sandbox(sandbox: dict) -> dict:
        try:
            result = await check_tailscale_on_sandbox(sandbox)
        except Exception as e:
            logger.warning(f"VPN check failed for sandbox {sandbox['name']}: {e}")
            result = {
                "installed": False,
                "state": "Error",
                "ip": None,
                "hostname": None,
            }

        latency_ms = None
        if result["state"] == "Running" and result["ip"]:
            latency_ms = await measure_latency(result["ip"])

        return {
            "node_type": "sandbox",
            "node_id": f"sandbox:{sandbox['id']}",
            "remote_id": sandbox["remote_id"],
            "sandbox_id": sandbox["id"],
            "name": sandbox["name"],
            "is_local": bool(sandbox.get("remote_is_local", False)),
            **result,
            "latency_ms": latency_ms,
        }

    # Only check running sandboxes (can't SSH into stopped containers)
    running_sandboxes = [s for s in sandboxes if s.get("status") == "running"]

    tasks = [_check_remote(r) for r in remotes]
    tasks += [_check_sandbox(s) for s in running_sandboxes]

    results = await asyncio.gather(*tasks)
    return list(results)
