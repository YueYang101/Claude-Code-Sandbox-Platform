"""Local Docker command execution — runs docker commands directly via the mounted socket."""

import asyncio
import logging
import os
import subprocess
from typing import Optional

from ..models.stats import StatsOut

logger = logging.getLogger(__name__)

# Marker value for "local" remotes (no SSH needed)
LOCAL_HOST = "__local__"


def is_local(host: str) -> bool:
    return host == LOCAL_HOST


async def run_local_command(command: str, timeout: int = 30) -> tuple[int, str, str]:
    """Run a shell command locally (inside the manager container, with Docker socket access).

    The environment is enriched with common tool paths (Homebrew, /usr/local)
    so that binaries like ``tailscale`` are found even when the backend is
    launched from a minimal PATH context (e.g. a macOS Launch Agent).
    """
    loop = asyncio.get_event_loop()

    # Build an enriched env so tools in Homebrew / /usr/local are discoverable.
    _extra_paths = [
        "/opt/homebrew/bin",
        "/opt/homebrew/sbin",
        "/usr/local/bin",
        "/usr/local/sbin",
    ]
    env = os.environ.copy()
    existing = env.get("PATH", "/usr/bin:/bin")
    env["PATH"] = ":".join(_extra_paths) + ":" + existing

    def _run():
        try:
            r = subprocess.run(
                ["sh", "-c", command],
                capture_output=True, text=True, timeout=timeout,
                env=env,
            )
            return r.returncode, r.stdout, r.stderr
        except subprocess.TimeoutExpired:
            return 1, "", "Command timed out"
        except Exception as e:
            return 1, "", str(e)

    return await loop.run_in_executor(None, _run)


async def discover_local_sandboxes(projects_dir: str) -> list[dict]:
    """Discover sandbox containers running on the local Docker daemon."""
    cmd = "docker ps -a --format '{{.Names}}|{{.Status}}|{{.Ports}}' 2>/dev/null"
    code, out, _ = await run_local_command(cmd)
    if code != 0:
        logger.warning(f"Failed to list local containers: {out}")
        return []

    results = []
    for line in out.strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        parts = line.split("|")
        if len(parts) < 3:
            continue
        container_name = parts[0]
        ports_str = parts[2]

        if not container_name.endswith("-sandbox") or container_name == "sandbox-manager":
            continue

        name = container_name.replace("-sandbox", "")

        ssh_port = 2222
        for port_map in ports_str.split(","):
            port_map = port_map.strip()
            if "->22/tcp" in port_map:
                try:
                    ssh_port = int(port_map.split(":")[1].split("->")[0])
                except (ValueError, IndexError):
                    pass

        results.append({"name": name, "ssh_port": ssh_port})

    return results


async def get_local_sandbox_status(sandbox_name: str) -> str:
    """Check if a local sandbox container is running."""
    container = f"{sandbox_name}-sandbox"
    cmd = f"docker inspect --format '{{{{.State.Status}}}}' {container} 2>/dev/null"
    code, out, _ = await run_local_command(cmd)
    if code != 0:
        return "not_created"
    status = out.strip()
    if status == "running":
        return "running"
    elif status in ("exited", "created", "paused"):
        return "stopped"
    return "unknown"


async def get_local_container_stats(sandbox_name: str) -> Optional[StatsOut]:
    """Get Docker stats for a local container."""
    container = f"{sandbox_name}-sandbox"
    cmd = (
        f"docker stats {container} --no-stream "
        f"--format '{{{{.CPUPerc}}}}|{{{{.MemUsage}}}}|{{{{.MemPerc}}}}|{{{{.NetIO}}}}|{{{{.BlockIO}}}}|{{{{.PIDs}}}}' "
        f"2>/dev/null"
    )
    code, out, _ = await run_local_command(cmd, timeout=10)
    if code != 0 or not out.strip():
        return None

    parts = out.strip().split("|")
    if len(parts) < 6:
        return None

    try:
        cpu_str = parts[0].strip().rstrip("%")
        mem_usage_parts = parts[1].strip().split(" / ")
        mem_perc_str = parts[2].strip().rstrip("%")

        return StatsOut(
            cpu_percent=float(cpu_str) if cpu_str else 0.0,
            mem_usage=mem_usage_parts[0] if mem_usage_parts else "",
            mem_limit=mem_usage_parts[1] if len(mem_usage_parts) > 1 else "",
            mem_percent=float(mem_perc_str) if mem_perc_str else 0.0,
            net_io=parts[3].strip(),
            block_io=parts[4].strip(),
            pids=int(parts[5].strip()) if parts[5].strip().isdigit() else 0,
        )
    except Exception as e:
        logger.debug(f"Local stats parse error: {e}")
        return None


async def start_local_sandbox(sandbox_name: str, projects_dir: str) -> tuple[int, str, str]:
    """Start a local sandbox container (compose up if compose dir exists, else docker start)."""
    container = f"{sandbox_name}-sandbox"
    sandbox_dir = f"{projects_dir}/{sandbox_name}-sandbox"
    cmd = (
        f"if [ -d '{sandbox_dir}' ]; then "
        f"  cd {sandbox_dir} && docker compose up -d 2>&1; "
        f"else "
        f"  docker start {container} 2>&1; "
        f"fi"
    )
    return await run_local_command(cmd, timeout=60)


async def stop_local_sandbox(sandbox_name: str, projects_dir: str) -> tuple[int, str, str]:
    """Stop a local sandbox container."""
    container = f"{sandbox_name}-sandbox"
    cmd = f"docker stop {container} 2>&1"
    return await run_local_command(cmd, timeout=60)


async def list_all_local_containers() -> list[dict]:
    """List ALL Docker containers on the local daemon (no sandbox filter)."""
    cmd = "docker ps -a --format '{{.Names}}|{{.Image}}|{{.Status}}|{{.State}}|{{.Ports}}' 2>/dev/null"
    code, out, _ = await run_local_command(cmd)
    if code != 0:
        logger.warning(f"Failed to list local containers: {out}")
        return []

    results = []
    for line in out.strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        parts = line.split("|")
        if len(parts) < 5:
            continue
        results.append({
            "name": parts[0],
            "image": parts[1],
            "status": parts[2],
            "state": parts[3],
            "ports": parts[4],
        })

    return results


async def get_all_local_container_stats() -> dict[str, dict]:
    """Get Docker stats for ALL running containers. Returns dict[container_name, stats]."""
    cmd = "docker stats --no-stream --format '{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}|{{.MemPerc}}' 2>/dev/null"
    code, out, _ = await run_local_command(cmd, timeout=15)
    if code != 0 or not out.strip():
        return {}

    result = {}
    for line in out.strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        parts = line.split("|")
        if len(parts) < 4:
            continue
        name = parts[0].strip()
        try:
            cpu_str = parts[1].strip().rstrip("%")
            mem_usage = parts[2].strip()
            mem_perc_str = parts[3].strip().rstrip("%")
            result[name] = {
                "cpu_percent": float(cpu_str) if cpu_str else 0.0,
                "mem_usage": mem_usage,
                "mem_percent": float(mem_perc_str) if mem_perc_str else 0.0,
            }
        except (ValueError, IndexError) as e:
            logger.debug(f"Stats parse error for {name}: {e}")

    return result
