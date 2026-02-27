"""Layered setup check/install logic (L1-L4)."""

import json
import logging
import os
from ..models.setup import CheckItem, CheckStatus, LevelResult
from ..infra.ssh_manager import run_ssh_command, test_ssh_connection
from ..infra.local_docker import run_local_command, is_local

logger = logging.getLogger(__name__)

HOST_INFO_PATH = os.environ.get("HOST_INFO_PATH", "data/.host-info.json")


def _read_host_info() -> dict | None:
    """Read host info written by dev.sh on the Mac host."""
    try:
        if os.path.exists(HOST_INFO_PATH):
            with open(HOST_INFO_PATH) as f:
                return json.load(f)
    except Exception as e:
        logger.warning(f"Could not read host info: {e}")
    return None


async def _run_cmd(remote: dict, cmd: str, timeout: int = 10) -> tuple[int, str, str]:
    """Run a command on the remote (or local)."""
    if remote["is_local"]:
        return await run_local_command(cmd, timeout=timeout)
    return await run_ssh_command(
        remote["id"], remote["host"], remote["user"], remote["password"],
        cmd, timeout=timeout,
    )


async def check_system(remote: dict) -> LevelResult:
    """L1: System health check — SSH, OS, RAM, disk, CPU."""
    checks = []

    # SSH connectivity
    if remote["is_local"]:
        code, _, _ = await run_local_command("echo OK")
        if code == 0:
            checks.append(CheckItem(name="ssh_connectivity", label="Local Docker Access", status=CheckStatus.PASS, message="Docker socket available"))
        else:
            checks.append(CheckItem(name="ssh_connectivity", label="Local Docker Access", status=CheckStatus.FAIL, message="Cannot access Docker"))
    else:
        ok, msg = await test_ssh_connection(remote["host"], remote["user"], remote["password"])
        checks.append(CheckItem(
            name="ssh_connectivity", label="SSH Connectivity",
            status=CheckStatus.PASS if ok else CheckStatus.FAIL, message=msg,
        ))

    if checks[-1].status == CheckStatus.FAIL:
        return LevelResult(level=1, title="System Health Check", checks=checks, overall=CheckStatus.FAIL, can_proceed=False)

    if remote["is_local"]:
        # Local: try to read host info written by dev.sh on the Mac host
        host_info = _read_host_info()
        if host_info:
            os_name = host_info.get("os", "macOS")
            checks.append(CheckItem(name="os_version", label="Host OS", status=CheckStatus.PASS, message=os_name))

            arch = host_info.get("arch", "")
            if arch:
                checks.append(CheckItem(name="architecture", label="Architecture", status=CheckStatus.PASS, message=arch))

            ram_gb = host_info.get("ram_gb", 0)
            checks.append(CheckItem(name="ram", label="Host RAM", status=CheckStatus.PASS, message=f"{ram_gb:.0f} GB"))

            disk_free = host_info.get("disk_free_gb", 0)
            disk_total = host_info.get("disk_total_gb", 0)
            checks.append(CheckItem(name="disk", label="Host Disk", status=CheckStatus.PASS, message=f"{disk_free} GB free / {disk_total} GB total"))

            cpus = host_info.get("cpus", 0)
            checks.append(CheckItem(name="cpu_cores", label="Host CPUs", status=CheckStatus.PASS, message=f"{cpus} cores"))

            # Docker VM info
            code, out, _ = await run_local_command("docker info --format '{{.MemTotal}}' 2>/dev/null")
            if code == 0 and out.strip():
                try:
                    vm_bytes = int(out.strip())
                    vm_gb = vm_bytes / (1024 ** 3)
                    checks.append(CheckItem(name="docker_vm", label="Docker VM RAM", status=CheckStatus.PASS, message=f"{vm_gb:.1f} GB allocated (adjust in Docker Desktop Settings)"))
                except ValueError:
                    pass
        else:
            # Fallback: read from Docker info
            code, out, _ = await run_local_command("docker info --format '{{.MemTotal}}' 2>/dev/null")
            if code == 0 and out.strip():
                try:
                    vm_bytes = int(out.strip())
                    vm_gb = vm_bytes / (1024 ** 3)
                    checks.append(CheckItem(name="ram", label="Docker VM RAM", status=CheckStatus.PASS, message=f"{vm_gb:.1f} GB allocated"))
                except ValueError:
                    checks.append(CheckItem(name="ram", label="RAM", status=CheckStatus.SKIP, message="Could not detect"))
            else:
                checks.append(CheckItem(name="ram", label="RAM", status=CheckStatus.SKIP, message="Could not detect"))

            code, out, _ = await run_local_command("nproc 2>/dev/null")
            if code == 0 and out.strip().isdigit():
                checks.append(CheckItem(name="cpu_cores", label="CPU Cores", status=CheckStatus.PASS, message=f"{out.strip()} cores"))
    else:
        # Remote: use SSH commands with relaxed thresholds
        # OS version
        code, out, _ = await _run_cmd(remote, "cat /etc/os-release 2>/dev/null | grep PRETTY_NAME | cut -d'\"' -f2 || uname -s")
        os_name = out.strip() if code == 0 else "Unknown"
        checks.append(CheckItem(name="os_version", label="OS Version", status=CheckStatus.PASS, message=os_name))

        # Architecture
        code, out, _ = await _run_cmd(remote, "uname -m")
        arch = out.strip() if code == 0 else "unknown"
        checks.append(CheckItem(name="architecture", label="Architecture", status=CheckStatus.PASS, message=arch))

        # RAM — relaxed: PASS 4+, WARN 2-4, FAIL <2
        code, out, _ = await _run_cmd(remote, "free -m 2>/dev/null | grep Mem | awk '{print $2}'")
        if code == 0 and out.strip().isdigit():
            ram_mb = int(out.strip())
            ram_gb = ram_mb / 1024
            if ram_gb >= 4:
                status = CheckStatus.PASS
            elif ram_gb >= 2:
                status = CheckStatus.WARN
            else:
                status = CheckStatus.FAIL
            checks.append(CheckItem(name="ram", label="RAM", status=status, message=f"{ram_gb:.1f} GB total"))
        else:
            checks.append(CheckItem(name="ram", label="RAM", status=CheckStatus.SKIP, message="Could not detect"))

        # Disk
        code, out, _ = await _run_cmd(remote, "df -BG / 2>/dev/null | tail -1 | awk '{print $4}'")
        if code == 0 and out.strip().rstrip("G").isdigit():
            free_gb = int(out.strip().rstrip("G"))
            if free_gb >= 20:
                status = CheckStatus.PASS
            elif free_gb >= 10:
                status = CheckStatus.WARN
            else:
                status = CheckStatus.FAIL
            checks.append(CheckItem(name="disk", label="Disk Space", status=status, message=f"{free_gb} GB free"))
        else:
            checks.append(CheckItem(name="disk", label="Disk Space", status=CheckStatus.SKIP, message="Could not detect"))

        # CPU cores
        code, out, _ = await _run_cmd(remote, "nproc 2>/dev/null || sysctl -n hw.ncpu 2>/dev/null")
        if code == 0 and out.strip().isdigit():
            cores = int(out.strip())
            checks.append(CheckItem(name="cpu_cores", label="CPU Cores", status=CheckStatus.PASS, message=f"{cores} cores"))
        else:
            checks.append(CheckItem(name="cpu_cores", label="CPU Cores", status=CheckStatus.SKIP, message="Could not detect"))

    # Determine overall
    statuses = [c.status for c in checks]
    if CheckStatus.FAIL in statuses:
        overall = CheckStatus.FAIL
    elif CheckStatus.WARN in statuses:
        overall = CheckStatus.WARN
    else:
        overall = CheckStatus.PASS

    return LevelResult(
        level=1, title="System Health Check", checks=checks,
        overall=overall, can_proceed=CheckStatus.FAIL not in statuses,
    )


async def check_docker(remote: dict) -> LevelResult:
    """L2: Docker check — installed, version, running, compose, permissions."""
    checks = []

    # Docker installed
    code, out, _ = await _run_cmd(remote, "which docker 2>/dev/null")
    installed = code == 0 and out.strip()
    checks.append(CheckItem(
        name="docker_installed", label="Docker Installed",
        status=CheckStatus.PASS if installed else CheckStatus.FAIL,
        message=out.strip() if installed else "Docker not found",
    ))

    if not installed:
        return LevelResult(level=2, title="Docker Check", checks=checks, overall=CheckStatus.FAIL, can_proceed=False)

    # Docker version
    code, out, _ = await _run_cmd(remote, "docker --version 2>/dev/null")
    checks.append(CheckItem(
        name="docker_version", label="Docker Version",
        status=CheckStatus.PASS if code == 0 else CheckStatus.WARN,
        message=out.strip() if code == 0 else "Could not get version",
    ))

    # Docker running
    code, out, _ = await _run_cmd(remote, "docker info --format '{{.ServerVersion}}' 2>/dev/null")
    running = code == 0 and out.strip()
    checks.append(CheckItem(
        name="docker_running", label="Docker Running",
        status=CheckStatus.PASS if running else CheckStatus.FAIL,
        message=f"Server v{out.strip()}" if running else "Docker daemon not running",
    ))

    # Docker Compose — WARN (not FAIL) since sandboxes use docker start/stop, not compose
    code, out, _ = await _run_cmd(remote, "docker compose version 2>/dev/null")
    checks.append(CheckItem(
        name="docker_compose", label="Docker Compose",
        status=CheckStatus.PASS if code == 0 else CheckStatus.WARN,
        message=out.strip() if code == 0 else "docker compose not available (optional)",
    ))

    # Docker permissions
    code, out, _ = await _run_cmd(remote, "docker ps -q 2>/dev/null | head -1; echo OK")
    has_perm = code == 0 and "OK" in out
    checks.append(CheckItem(
        name="docker_permissions", label="Docker Permissions",
        status=CheckStatus.PASS if has_perm else CheckStatus.WARN,
        message="User can run Docker" if has_perm else "Permission issue",
    ))

    statuses = [c.status for c in checks]
    if CheckStatus.FAIL in statuses:
        overall = CheckStatus.FAIL
    elif CheckStatus.WARN in statuses:
        overall = CheckStatus.WARN
    else:
        overall = CheckStatus.PASS

    return LevelResult(
        level=2, title="Docker Check", checks=checks,
        overall=overall, can_proceed=CheckStatus.FAIL not in statuses,
    )


async def install_docker(remote: dict) -> dict:
    """Install Docker on the remote host."""
    code, out, err = await _run_cmd(remote, "curl -fsSL https://get.docker.com | sh 2>&1", timeout=300)
    if code != 0:
        return {"success": False, "message": f"Docker install failed: {out[-500:]}{err[-500:]}"}

    # Start Docker service
    await _run_cmd(remote, "systemctl start docker 2>/dev/null || service docker start 2>/dev/null", timeout=30)

    return {"success": True, "message": "Docker installed successfully"}


async def check_claude(remote: dict, sandbox_name: str = None) -> LevelResult:
    """L4: Claude readiness check — CLI, Python, Node, workspace, auth."""
    checks = []

    # If we're checking inside a specific sandbox container
    prefix = ""
    if sandbox_name:
        container = f"{sandbox_name}-sandbox"
        prefix = f"docker exec {container} "

    # Claude CLI
    code, out, _ = await _run_cmd(remote, f"{prefix}claude --version 2>/dev/null")
    checks.append(CheckItem(
        name="claude_cli", label="Claude CLI",
        status=CheckStatus.PASS if code == 0 else CheckStatus.FAIL,
        message=out.strip() if code == 0 else "Claude CLI not found",
    ))

    # Node version
    code, out, _ = await _run_cmd(remote, f"{prefix}node --version 2>/dev/null")
    checks.append(CheckItem(
        name="node_version", label="Node.js",
        status=CheckStatus.PASS if code == 0 else CheckStatus.FAIL,
        message=out.strip() if code == 0 else "Node.js not found",
    ))

    # Python version
    code, out, _ = await _run_cmd(remote, f"{prefix}python --version 2>/dev/null")
    checks.append(CheckItem(
        name="python_version", label="Python",
        status=CheckStatus.PASS if code == 0 else CheckStatus.WARN,
        message=out.strip() if code == 0 else "Python not found",
    ))

    # Conda
    code, out, _ = await _run_cmd(remote, f"{prefix}bash -lc 'conda --version' 2>/dev/null")
    checks.append(CheckItem(
        name="conda_available", label="Conda",
        status=CheckStatus.PASS if code == 0 else CheckStatus.WARN,
        message=out.strip() if code == 0 else "Conda not available",
    ))

    # Workspace writable
    code, out, _ = await _run_cmd(remote, f"{prefix}test -w /workspace && echo writable || echo not_writable")
    writable = "writable" in out
    checks.append(CheckItem(
        name="workspace_writable", label="Workspace",
        status=CheckStatus.PASS if writable else CheckStatus.WARN,
        message="/workspace is writable" if writable else "/workspace not writable",
    ))

    # Auth mounted
    code, out, _ = await _run_cmd(remote, f"{prefix}test -d /root/.claude && echo mounted || echo missing")
    mounted = "mounted" in out
    checks.append(CheckItem(
        name="auth_mounted", label="Auth Mount",
        status=CheckStatus.PASS if mounted else CheckStatus.WARN,
        message="~/.claude mounted" if mounted else "~/.claude not found",
    ))

    statuses = [c.status for c in checks]
    if CheckStatus.FAIL in statuses:
        overall = CheckStatus.FAIL
    elif CheckStatus.WARN in statuses:
        overall = CheckStatus.WARN
    else:
        overall = CheckStatus.PASS

    return LevelResult(
        level=4, title="Claude Readiness", checks=checks,
        overall=overall, can_proceed=True,
    )


async def install_claude(remote: dict) -> dict:
    """Install Claude CLI if missing."""
    code, out, err = await _run_cmd(remote, "npm install -g @anthropic-ai/claude-code 2>&1", timeout=120)
    if code != 0:
        return {"success": False, "message": f"Claude install failed: {out[-300:]}{err[-300:]}"}
    return {"success": True, "message": "Claude Code CLI installed"}
