"""Unified Docker abstraction for local and remote sandboxes."""

import logging
from ..infra.local_docker import (
    is_local, run_local_command,
    get_local_sandbox_status, get_local_container_stats,
    start_local_sandbox, stop_local_sandbox,
)
from ..infra.ssh_manager import run_ssh_command
from ..infra.monitor import get_container_stats
from ..services.remote_service import run_with_failover

logger = logging.getLogger(__name__)


def sb_is_local(sb: dict) -> bool:
    """Check if a sandbox is on a local remote."""
    return bool(sb.get("remote_is_local")) or is_local(sb.get("remote_host", ""))


async def get_status(sb: dict) -> str:
    """Get container status for a sandbox."""
    name = sb["name"]
    container = f"{name}-sandbox"

    if sb_is_local(sb):
        # Try the -sandbox suffixed name first, fall back to plain name
        status = await get_local_sandbox_status(name)
        if status == "not_created":
            cmd = f"docker inspect --format '{{{{.State.Status}}}}' {name} 2>/dev/null"
            code, out, _ = await run_local_command(cmd)
            if code == 0:
                raw = out.strip()
                if raw == "running":
                    return "running"
                elif raw in ("exited", "created", "paused"):
                    return "stopped"
        return status

    # Remote: try container name with -sandbox suffix, then plain name
    cmd = f"docker inspect --format '{{{{.State.Status}}}}' {container} 2>/dev/null || docker inspect --format '{{{{.State.Status}}}}' {name} 2>/dev/null"
    try:
        code, out, _ = await run_with_failover(
            sb["remote_id"], sb["remote_host"], sb["remote_user"],
            sb["remote_password"], cmd, timeout=10,
        )
        if code == 0:
            raw = out.strip().split("\n")[-1]  # take last line (successful one)
            if raw == "running":
                return "running"
            elif raw in ("exited", "created", "paused"):
                return "stopped"
        return "unknown"
    except Exception:
        return "unknown"


async def get_stats(sb: dict):
    """Get container stats for a sandbox."""
    if sb_is_local(sb):
        stats = await get_local_container_stats(sb["name"])
        if stats:
            return stats
        # Try plain container name (no -sandbox suffix)
        container = sb["name"]
        cmd = (
            f"docker stats {container} --no-stream "
            f"--format '{{{{.CPUPerc}}}}|{{{{.MemUsage}}}}|{{{{.MemPerc}}}}|{{{{.NetIO}}}}|{{{{.BlockIO}}}}|{{{{.PIDs}}}}' "
            f"2>/dev/null"
        )
        code, out, _ = await run_local_command(cmd, timeout=10)
        if code == 0 and out.strip():
            from ..models.stats import StatsOut
            parts = out.strip().split("|")
            if len(parts) >= 6:
                try:
                    return StatsOut(
                        cpu_percent=float(parts[0].strip().rstrip("%") or "0"),
                        mem_usage=parts[1].strip().split(" / ")[0],
                        mem_limit=parts[1].strip().split(" / ")[1] if " / " in parts[1] else "",
                        mem_percent=float(parts[2].strip().rstrip("%") or "0"),
                        net_io=parts[3].strip(),
                        block_io=parts[4].strip(),
                        pids=int(parts[5].strip()) if parts[5].strip().isdigit() else 0,
                    )
                except Exception:
                    pass
        return None

    return await get_container_stats(
        sb["remote_id"], sb["remote_host"], sb["remote_user"],
        sb["remote_password"], sb["name"], sb["remote_projects_dir"],
    )


async def start(sb: dict) -> tuple[int, str, str]:
    """Start a sandbox container."""
    name = sb["name"]
    container = f"{name}-sandbox"

    if sb_is_local(sb):
        return await start_local_sandbox(name, sb.get("remote_sandboxes_dir", sb["remote_projects_dir"]))

    # Remote: try docker compose first, fall back to docker start
    sandbox_dir = f"{sb.get('remote_sandboxes_dir', sb['remote_projects_dir'])}/{name}-sandbox"
    cmd = (
        f"if [ -d '{sandbox_dir}' ]; then "
        f"  cd {sandbox_dir} && docker compose up -d 2>&1; "
        f"else "
        f"  docker start {container} 2>/dev/null || docker start {name} 2>&1; "
        f"fi"
    )
    return await run_with_failover(
        sb["remote_id"], sb["remote_host"], sb["remote_user"],
        sb["remote_password"], cmd, timeout=60,
    )


async def stop(sb: dict) -> tuple[int, str, str]:
    """Stop a sandbox container."""
    name = sb["name"]
    container = f"{name}-sandbox"

    if sb_is_local(sb):
        return await stop_local_sandbox(name, sb.get("remote_sandboxes_dir", sb["remote_projects_dir"]))

    # Remote: try docker compose first, fall back to docker stop
    sandbox_dir = f"{sb.get('remote_sandboxes_dir', sb['remote_projects_dir'])}/{name}-sandbox"
    cmd = (
        f"if [ -d '{sandbox_dir}' ]; then "
        f"  cd {sandbox_dir} && docker compose down 2>&1; "
        f"else "
        f"  docker stop {container} 2>/dev/null || docker stop {name} 2>&1; "
        f"fi"
    )
    return await run_with_failover(
        sb["remote_id"], sb["remote_host"], sb["remote_user"],
        sb["remote_password"], cmd, timeout=60,
    )


async def remove(sb: dict, remove_files: bool = False) -> tuple[int, str, str]:
    """Remove a sandbox container (and optionally its files)."""
    name = sb["name"]
    container = f"{name}-sandbox"
    sandboxes_base = sb.get("remote_sandboxes_dir", sb["remote_projects_dir"])
    sandbox_dir = f"{sandboxes_base}/{name}-sandbox"

    if sb_is_local(sb):
        import os as _os
        container_dir = _os.environ.get("CONTAINER_PROJECTS_DIR", sandboxes_base)
        local_sandbox_dir = f"{container_dir}/{name}-sandbox"
        code, out, err = await run_local_command(
            f"if [ -d '{local_sandbox_dir}' ]; then "
            f"  cd {local_sandbox_dir} && docker compose down --volumes 2>&1; "
            f"else "
            f"  docker rm -f {container} 2>/dev/null || docker rm -f {name} 2>&1; "
            f"fi",
            timeout=60,
        )
        if remove_files:
            await run_local_command(f"rm -rf {local_sandbox_dir}", timeout=30)
        return code, out, err

    # Remote
    cmd = (
        f"if [ -d '{sandbox_dir}' ]; then "
        f"  cd {sandbox_dir} && docker compose down --volumes 2>&1; "
        f"else "
        f"  docker rm -f {container} 2>/dev/null || docker rm -f {name} 2>&1; "
        f"fi"
    )
    code, out, err = await run_with_failover(
        sb["remote_id"], sb["remote_host"], sb["remote_user"],
        sb["remote_password"], cmd, timeout=60,
    )
    if remove_files:
        await run_with_failover(
            sb["remote_id"], sb["remote_host"], sb["remote_user"],
            sb["remote_password"], f"rm -rf {sandbox_dir}", timeout=30,
        )
    return code, out, err


async def get_logs(sb: dict, tail: int = 100, since: str = None) -> str:
    """Get container logs."""
    name = sb["name"]
    container = f"{name}-sandbox"
    since_flag = f"--since {since}" if since else ""

    if sb_is_local(sb):
        cmd = f"docker logs {container} --tail {tail} {since_flag} 2>&1 || docker logs {name} --tail {tail} {since_flag} 2>&1"
        code, out, _ = await run_local_command(cmd, timeout=15)
        return out if code == 0 else f"Error: {out}"

    # Remote: try compose logs, fall back to docker logs
    sandbox_dir = f"{sb.get('remote_sandboxes_dir', sb['remote_projects_dir'])}/{name}-sandbox"
    cmd = (
        f"if [ -d '{sandbox_dir}' ]; then "
        f"  cd {sandbox_dir} && docker compose logs --tail {tail} {since_flag} 2>&1; "
        f"else "
        f"  docker logs {container} --tail {tail} {since_flag} 2>/dev/null || "
        f"  docker logs {name} --tail {tail} {since_flag} 2>&1; "
        f"fi"
    )
    code, out, _ = await run_with_failover(
        sb["remote_id"], sb["remote_host"], sb["remote_user"],
        sb["remote_password"], cmd, timeout=15,
    )
    return out if code == 0 else f"Error: {out}"
