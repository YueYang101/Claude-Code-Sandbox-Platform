"""System and container monitoring via SSH."""

import asyncio
import json
import logging
import os
import re
from typing import Optional
from fastapi import WebSocket, WebSocketDisconnect
from .ssh_manager import run_ssh_command
from .local_docker import get_all_local_container_stats
from ..models.stats import StatsOut, SystemStats


def _get_run_with_failover():
    """Lazy import to avoid circular imports."""
    from ..services.remote_service import run_with_failover
    return run_with_failover

logger = logging.getLogger(__name__)


def _read_host_info_as_stats() -> Optional[SystemStats]:
    """Read .host-info.json and return as SystemStats."""
    host_info_path = os.environ.get("HOST_INFO_PATH", "data/.host-info.json")
    try:
        if os.path.exists(host_info_path):
            with open(host_info_path) as f:
                info = json.load(f)
            disk_total = info.get("disk_total_gb", 0)
            disk_used = info.get("disk_used_gb", disk_total - info.get("disk_free_gb", 0))
            disk_pct = round(disk_used / max(disk_total, 1) * 100, 1)
            return SystemStats(
                cpu_count=info.get("cpus", 0),
                cpu_percent=info.get("cpu_percent", 0),
                mem_total_mb=int(info.get("ram_gb", 0) * 1024),
                mem_used_mb=info.get("mem_used_mb", 0),
                mem_percent=info.get("mem_percent", 0),
                disk_total_gb=disk_total,
                disk_used_gb=disk_used,
                disk_percent=disk_pct,
                uptime=info.get("uptime", ""),
                gpu_name=info.get("gpu_name", ""),
                gpu_utilization=info.get("gpu_utilization", 0),
                gpu_memory_used_mb=info.get("gpu_memory_used_mb", 0),
                gpu_memory_total_mb=info.get("gpu_memory_total_mb", 0),
                gpu_temp_c=info.get("gpu_temp_c", 0),
            )
    except Exception as e:
        logger.debug(f"Could not read host info: {e}")
    return None


async def local_monitor_stream(websocket: WebSocket, remote_id: int):
    """Stream local host stats from .host-info.json + Docker container stats."""
    await websocket.accept()
    try:
        while True:
            sys_stats = _read_host_info_as_stats()
            container_stats = await get_all_local_container_stats()

            payload = {
                "type": "monitor",
                "system": sys_stats.model_dump() if sys_stats else None,
                "containers": container_stats,
            }
            await websocket.send_text(json.dumps(payload))
            await asyncio.sleep(5)
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.debug(f"Local monitor stream error: {e}")
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


async def get_container_stats(
    remote_id: int, host: str, user: str, password: str,
    sandbox_name: str, projects_dir: str,
) -> Optional[StatsOut]:
    """Get Docker container stats for a sandbox."""
    service = f"{sandbox_name}-sandbox"
    fmt = "'{{.CPUPerc}}|{{.MemUsage}}|{{.MemPerc}}|{{.NetIO}}|{{.BlockIO}}|{{.PIDs}}'"
    # Try {name}-sandbox first, fall back to {name}
    cmd = (
        f"docker stats {service} --no-stream --format {fmt} 2>/dev/null || "
        f"docker stats {sandbox_name} --no-stream --format {fmt} 2>/dev/null"
    )
    try:
        _failover = _get_run_with_failover()
        code, out, _ = await _failover(remote_id, host, user, password, cmd, timeout=10)
        if code != 0 or not out.strip():
            return None

        parts = out.strip().split("|")
        if len(parts) < 6:
            return None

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
        logger.debug(f"Stats error for {sandbox_name}: {e}")
        return None


async def get_system_stats(
    remote_id: int, host: str, user: str, password: str,
) -> Optional[SystemStats]:
    """Get remote system stats (CPU, memory, disk, uptime)."""
    cmd = (
        "nproc 2>/dev/null; "
        "top -bn1 2>/dev/null | grep 'Cpu(s)' || echo 'cpu_idle:'; "
        "free -m 2>/dev/null | grep Mem; "
        "df -BG / 2>/dev/null | tail -1; "
        "uptime -p 2>/dev/null || uptime 2>/dev/null; "
        "echo '---GPU---'; "
        "nvidia-smi --query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu "
        "--format=csv,noheader,nounits 2>/dev/null || echo NO_GPU"
    )
    try:
        _failover = _get_run_with_failover()
        code, out, _ = await _failover(remote_id, host, user, password, cmd, timeout=10)
        if not out or not out.strip():
            logger.warning(f"System stats: empty output from {host} (exit {code})")
            return None

        lines = out.strip().split("\n")

        # Parse each section defensively — any section can fail independently
        cpu_count = 0
        cpu_percent = 0.0
        mem_total = 0
        mem_used = 0
        mem_percent = 0.0
        disk_total = 0
        disk_used = 0
        disk_percent = 0.0
        uptime = ""
        gpu_name = ""
        gpu_utilization = 0.0
        gpu_memory_used_mb = 0
        gpu_memory_total_mb = 0
        gpu_temp_c = 0.0

        # Split at GPU marker
        gpu_section = ""
        main_lines = lines
        for i, line in enumerate(lines):
            if line.strip() == "---GPU---":
                main_lines = lines[:i]
                gpu_section = "\n".join(lines[i+1:]).strip()
                break

        # Parse GPU section
        if gpu_section and gpu_section != "NO_GPU":
            try:
                # Format: "GPU Name, utilization%, mem_used, mem_total, temp"
                gpu_parts = gpu_section.split("\n")[0].split(",")
                if len(gpu_parts) >= 5:
                    gpu_name = gpu_parts[0].strip()
                    gpu_utilization = float(gpu_parts[1].strip())
                    gpu_memory_used_mb = int(float(gpu_parts[2].strip()))
                    gpu_memory_total_mb = int(float(gpu_parts[3].strip()))
                    gpu_temp_c = float(gpu_parts[4].strip())
            except (ValueError, IndexError) as e:
                logger.debug(f"GPU parse error: {e}")

        for line in main_lines:
            line = line.strip()
            if not line:
                continue
            try:
                # nproc: single integer
                if line.isdigit() and cpu_count == 0:
                    cpu_count = int(line)
                # top Cpu(s) line, e.g. "%Cpu(s):  0.5 us,  0.2 sy, ... 99.0 id, ..."
                elif "cpu(s)" in line.lower():
                    # Extract idle percentage and compute usage
                    idle_match = re.search(r'([\d.]+)\s*id', line)
                    if idle_match:
                        cpu_percent = round(100.0 - float(idle_match.group(1)), 1)
                # free -m Mem line
                elif line.startswith("Mem:"):
                    parts = line.split()
                    mem_total = int(parts[1]) if len(parts) > 1 else 0
                    mem_used = int(parts[2]) if len(parts) > 2 else 0
                    mem_percent = (mem_used / mem_total * 100) if mem_total > 0 else 0
                # df -BG line (e.g. "/dev/sda1  50G  20G  28G  42% /")
                elif line.startswith("/") and "G" in line:
                    parts = line.split()
                    disk_total = int(parts[1].rstrip("G")) if len(parts) > 1 else 0
                    disk_used = int(parts[2].rstrip("G")) if len(parts) > 2 else 0
                    disk_percent_str = parts[4].rstrip("%") if len(parts) > 4 else "0"
                    disk_percent = float(disk_percent_str)
                # uptime line (last resort — anything with "up" in it)
                elif "up" in line.lower() and not uptime:
                    uptime = line
            except (ValueError, IndexError) as e:
                logger.warning(f"System stats parse error for line '{line}': {e}")

        return SystemStats(
            cpu_count=cpu_count,
            cpu_percent=cpu_percent,
            mem_total_mb=mem_total,
            mem_used_mb=mem_used,
            mem_percent=round(mem_percent, 1),
            disk_total_gb=disk_total,
            disk_used_gb=disk_used,
            disk_percent=disk_percent,
            uptime=uptime,
            gpu_name=gpu_name,
            gpu_utilization=gpu_utilization,
            gpu_memory_used_mb=gpu_memory_used_mb,
            gpu_memory_total_mb=gpu_memory_total_mb,
            gpu_temp_c=gpu_temp_c,
        )
    except Exception as e:
        logger.warning(f"System stats error for {host}: {e}")
        return None


async def list_all_remote_containers(
    remote_id: int, host: str, user: str, password: str,
) -> list[dict]:
    """List ALL Docker containers on a remote host (no sandbox filter)."""
    cmd = "docker ps -a --format '{{.Names}}|{{.Image}}|{{.Status}}|{{.State}}|{{.Ports}}' 2>/dev/null"
    try:
        _failover = _get_run_with_failover()
        code, out, _ = await _failover(remote_id, host, user, password, cmd, timeout=15)
        if code != 0:
            logger.warning(f"Failed to list remote containers: {out}")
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
    except Exception as e:
        logger.debug(f"Remote container list error: {e}")
        return []


async def get_all_remote_container_stats(
    remote_id: int, host: str, user: str, password: str,
) -> dict[str, dict]:
    """Get Docker stats for ALL running containers on a remote host."""
    cmd = "docker stats --no-stream --format '{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}|{{.MemPerc}}' 2>/dev/null"
    try:
        _failover = _get_run_with_failover()
        code, out, _ = await _failover(remote_id, host, user, password, cmd, timeout=15)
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
                logger.debug(f"Remote stats parse error for {name}: {e}")

        return result
    except Exception as e:
        logger.debug(f"Remote container stats error: {e}")
        return {}


async def monitor_stream(
    websocket: WebSocket,
    remote_id: int, host: str, user: str, password: str,
    sandboxes: list[dict],
):
    """WebSocket stream that pushes monitoring data every 5 seconds."""
    await websocket.accept()
    try:
        while True:
            sys_stats = await get_system_stats(remote_id, host, user, password)

            container_stats = {}
            for sb in sandboxes:
                stats = await get_container_stats(
                    remote_id, host, user, password,
                    sb["name"], sb["projects_dir"],
                )
                if stats:
                    container_stats[sb["name"]] = stats.model_dump()

            payload = {
                "type": "monitor",
                "system": sys_stats.model_dump() if sys_stats else None,
                "containers": container_stats,
            }
            await websocket.send_text(json.dumps(payload))
            await asyncio.sleep(5)
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.debug(f"Monitor stream error: {e}")
    finally:
        try:
            await websocket.close()
        except Exception:
            pass
