"""Remote host CRUD + test + discover endpoints."""

import asyncio
import json
import logging
import os
import socket
import time
from fastapi import APIRouter, HTTPException

from ..models.remotes import RemoteCreate, RemoteUpdate, RemoteOut, RemoteHostCreate, RemoteHostOut, TestConnectionRequest
from ..models.stats import SystemStats
from ..models.containers import DockerContainer, ContainerListResponse
from ..database import get_db
from ..infra.ssh_manager import ssh_pool, test_ssh_connection
from ..infra.local_docker import LOCAL_HOST, run_local_command, list_all_local_containers, get_all_local_container_stats
from ..infra.monitor import get_system_stats, list_all_remote_containers, get_all_remote_container_stats
from ..services.remote_service import get_remote, remote_to_out, fetch_hosts_for_remote, host_to_out
from ..services.template_service import find_available_port
from ..services import activity_service

HOST_INFO_PATH = os.environ.get("HOST_INFO_PATH", "data/.host-info.json")

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/remotes", tags=["remotes"])


@router.get("", response_model=list[RemoteOut])
async def list_remotes():
    db = await get_db()
    try:
        cursor = await db.execute("SELECT * FROM remotes ORDER BY is_local DESC, created_at DESC")
        rows = await cursor.fetchall()
        result = []
        for r in rows:
            rd = dict(r)
            hosts = await fetch_hosts_for_remote(db, rd["id"])
            result.append(remote_to_out(rd, hosts))
        return result
    finally:
        await db.close()


@router.post("", response_model=RemoteOut)
async def create_remote(data: RemoteCreate):
    if data.is_local:
        code, _, _ = await run_local_command("docker info 2>/dev/null")
        if code != 0:
            raise HTTPException(400, "Docker socket not available")
        host = LOCAL_HOST
        user = ""
        password = ""
    else:
        ok, msg = await test_ssh_connection(data.host, data.user, data.password)
        if not ok:
            raise HTTPException(400, f"SSH connection failed: {msg}")
        host = data.host
        user = data.user
        password = data.password

    db = await get_db()
    try:
        cursor = await db.execute(
            "INSERT INTO remotes (name, host, user, password, projects_dir, sandboxes_dir, is_local) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (data.name, host, user, password, data.projects_dir, data.sandboxes_dir, int(data.is_local)),
        )
        await db.commit()
        remote_id = cursor.lastrowid

        # Seed initial host into remote_hosts for non-local remotes
        if not data.is_local and host:
            await db.execute(
                "INSERT OR IGNORE INTO remote_hosts (remote_id, host, user, password, priority) VALUES (?, ?, ?, ?, 0)",
                (remote_id, host, user, password),
            )
            await db.commit()

        if data.is_local:
            sandboxes = await discover_local_sandboxes(data.projects_dir)
        else:
            sandboxes = await discover_sandboxes(data.host, data.user, data.password, data.projects_dir)

        for sb in sandboxes:
            await db.execute(
                "INSERT OR IGNORE INTO sandboxes (remote_id, name, ssh_port) VALUES (?, ?, ?)",
                (remote_id, sb["name"], sb["ssh_port"]),
            )
        await db.commit()

        await activity_service.record("create", "remote", remote_id, data.name)

        cursor = await db.execute("SELECT * FROM remotes WHERE id = ?", (remote_id,))
        row = await cursor.fetchone()
        hosts = await fetch_hosts_for_remote(db, remote_id)
        return remote_to_out(dict(row), hosts)
    finally:
        await db.close()


@router.put("/{remote_id}", response_model=RemoteOut)
async def update_remote(remote_id: int, data: RemoteUpdate):
    remote = await get_remote(remote_id)
    db = await get_db()
    try:
        updates = {k: v for k, v in data.model_dump().items() if v is not None}
        if updates:
            if any(k in updates for k in ("host", "user", "password")):
                ssh_pool.remove(f"remote:{remote_id}")
            set_clause = ", ".join(f"{k} = ?" for k in updates)
            values = list(updates.values()) + [remote_id]
            await db.execute(f"UPDATE remotes SET {set_clause} WHERE id = ?", values)
            await db.commit()

            # Auto-add new host to remote_hosts if host/user changed
            if "host" in updates or "user" in updates:
                cursor_r = await db.execute("SELECT * FROM remotes WHERE id = ?", (remote_id,))
                updated = dict(await cursor_r.fetchone())
                await db.execute(
                    "INSERT OR IGNORE INTO remote_hosts (remote_id, host, user, password, priority) VALUES (?, ?, ?, ?, 0)",
                    (remote_id, updated["host"], updated["user"], updated.get("password", "")),
                )
                await db.commit()

        cursor = await db.execute("SELECT * FROM remotes WHERE id = ?", (remote_id,))
        row = await cursor.fetchone()
        hosts = await fetch_hosts_for_remote(db, remote_id)
        return remote_to_out(dict(row), hosts)
    finally:
        await db.close()


@router.delete("/{remote_id}")
async def delete_remote(remote_id: int):
    remote = await get_remote(remote_id)
    db = await get_db()
    try:
        await db.execute("DELETE FROM remotes WHERE id = ?", (remote_id,))
        await db.commit()
        ssh_pool.remove(f"remote:{remote_id}")
        await activity_service.record("delete", "remote", remote_id, remote["name"])
        return {"status": "deleted"}
    finally:
        await db.close()


@router.post("/{remote_id}/hosts", response_model=RemoteHostOut)
async def add_host(remote_id: int, data: RemoteHostCreate):
    """Add a new credential entry (host + user + password + label) for a remote."""
    await get_remote(remote_id)
    db = await get_db()
    try:
        cursor = await db.execute(
            "INSERT INTO remote_hosts (remote_id, host, user, password, label, priority) VALUES (?, ?, ?, ?, ?, ?)",
            (remote_id, data.host, data.user, data.password, data.label, 1),
        )
        await db.commit()
        host_id = cursor.lastrowid
        cursor = await db.execute("SELECT * FROM remote_hosts WHERE id = ?", (host_id,))
        row = await cursor.fetchone()
        return host_to_out(dict(row))
    except Exception as e:
        if "UNIQUE constraint" in str(e):
            raise HTTPException(409, "This host+user combination already exists")
        raise
    finally:
        await db.close()


@router.delete("/{remote_id}/hosts/{host_id}")
async def delete_host(remote_id: int, host_id: int):
    """Remove a host entry (can't delete the only one)."""
    await get_remote(remote_id)
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT COUNT(*) as cnt FROM remote_hosts WHERE remote_id = ?", (remote_id,)
        )
        row = await cursor.fetchone()
        if row["cnt"] <= 1:
            raise HTTPException(400, "Cannot delete the only host entry")

        await db.execute(
            "DELETE FROM remote_hosts WHERE id = ? AND remote_id = ?", (host_id, remote_id)
        )
        await db.commit()
        return {"status": "deleted"}
    finally:
        await db.close()


@router.post("/{remote_id}/hosts/test-all")
async def test_all_hosts(remote_id: int):
    """Test all host entries concurrently and update reachability."""
    await get_remote(remote_id)
    db = await get_db()
    try:
        hosts = await fetch_hosts_for_remote(db, remote_id)
    finally:
        await db.close()

    async def _test_one(h):
        ok, msg = await test_ssh_connection(h["host"], h["user"], h.get("password", ""))
        return {"id": h["id"], "host": h["host"], "user": h["user"], "reachable": ok, "message": msg}

    results = await asyncio.gather(*[_test_one(h) for h in hosts])

    # Update DB with results
    db = await get_db()
    try:
        for r in results:
            await db.execute(
                "UPDATE remote_hosts SET is_reachable = ?, last_checked = CURRENT_TIMESTAMP WHERE id = ?",
                (int(r["reachable"]), r["id"]),
            )
        await db.commit()
    finally:
        await db.close()

    return results


@router.post("/{remote_id}/hosts/latency")
async def check_latency(remote_id: int):
    """Measure TCP connect latency (port 22) for each host entry. Lightweight — no SSH auth."""
    await get_remote(remote_id)
    db = await get_db()
    try:
        hosts = await fetch_hosts_for_remote(db, remote_id)
    finally:
        await db.close()

    loop = asyncio.get_event_loop()

    def _measure_one(host: str, port: int = 22, timeout: float = 5.0) -> tuple[bool, float]:
        """TCP connect to measure latency in ms. Returns (reachable, latency_ms)."""
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(timeout)
            start = time.monotonic()
            sock.connect((host, port))
            elapsed = (time.monotonic() - start) * 1000  # ms
            sock.close()
            return True, round(elapsed, 1)
        except Exception:
            return False, -1

    async def _check_one(h):
        reachable, latency_ms = await loop.run_in_executor(
            None, _measure_one, h["host"]
        )
        return {
            "id": h["id"],
            "host": h["host"],
            "user": h["user"],
            "reachable": reachable,
            "latency_ms": latency_ms,
        }

    results = await asyncio.gather(*[_check_one(h) for h in hosts])

    # Update reachability in DB
    db = await get_db()
    try:
        for r in results:
            await db.execute(
                "UPDATE remote_hosts SET is_reachable = ?, last_checked = CURRENT_TIMESTAMP WHERE id = ?",
                (int(r["reachable"]), r["id"]),
            )
        await db.commit()
    finally:
        await db.close()

    return results


@router.post("/{remote_id}/hosts/{host_id}/activate")
async def activate_host(remote_id: int, host_id: int):
    """Set a host entry as active: copy its credentials to remotes table, set priority=0."""
    await get_remote(remote_id)
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT * FROM remote_hosts WHERE id = ? AND remote_id = ?", (host_id, remote_id)
        )
        host_row = await cursor.fetchone()
        if not host_row:
            raise HTTPException(404, "Host entry not found")
        h = dict(host_row)

        # Set all priorities to 1, then set this one to 0
        await db.execute(
            "UPDATE remote_hosts SET priority = priority + 1 WHERE remote_id = ?", (remote_id,)
        )
        await db.execute(
            "UPDATE remote_hosts SET priority = 0 WHERE id = ?", (host_id,)
        )

        # Update the remotes table
        await db.execute(
            "UPDATE remotes SET host = ?, user = ?, password = ? WHERE id = ?",
            (h["host"], h["user"], h["password"], remote_id),
        )
        await db.commit()
        ssh_pool.remove(f"remote:{remote_id}")

        return {"status": "activated", "host": h["host"], "user": h["user"]}
    finally:
        await db.close()


@router.post("/{remote_id}/test")
async def test_remote(remote_id: int):
    remote = await get_remote(remote_id)
    if remote["is_local"]:
        code, _, _ = await run_local_command("docker info 2>/dev/null")
        return {"connected": code == 0, "message": "Docker socket OK" if code == 0 else "Docker unavailable"}
    ok, msg = await test_ssh_connection(remote["host"], remote["user"], remote["password"])
    return {"connected": ok, "message": msg}


@router.post("/test-connection")
async def test_connection(data: TestConnectionRequest):
    """Test connection without creating DB records. Supports local (Docker socket) and remote (SSH)."""
    if data.is_local:
        code, out, _ = await run_local_command("docker info --format '{{.ServerVersion}}' 2>/dev/null")
        if code == 0 and out.strip():
            return {
                "connected": True,
                "message": f"Docker socket OK (server v{out.strip()})",
                "docker_version": out.strip(),
            }
        return {"connected": False, "message": "Docker socket not available"}

    loop = asyncio.get_event_loop()

    def _test():
        from ..infra.ssh_manager import SSHConnection
        conn = SSHConnection(data.host, data.user, data.password)
        try:
            conn.connect()
            code, out, _ = conn.exec_command("echo OK")
            if code != 0 or "OK" not in out:
                return {"connected": False, "message": f"Unexpected response: {out}"}
            code, docker_out, _ = conn.exec_command("docker --version 2>/dev/null")
            docker_version = docker_out.strip() if code == 0 and docker_out.strip() else None
            return {
                "connected": True,
                "message": "Connection successful",
                "docker_version": docker_version,
            }
        except Exception as e:
            return {"connected": False, "message": str(e)}
        finally:
            conn.close()

    return await loop.run_in_executor(None, _test)


@router.post("/{remote_id}/discover")
async def discover_remote_sandboxes(remote_id: int):
    remote = await get_remote(remote_id)

    # Discover all containers via docker ps -a
    if remote["is_local"]:
        containers_raw = await list_all_local_containers()
    else:
        containers_raw = await list_all_remote_containers(
            remote_id, remote["host"], remote["user"], remote["password"]
        )

    # Build state lookup from raw container data (no extra SSH calls needed)
    state_lookup: dict[str, str] = {}
    for c in containers_raw:
        raw_state = c.get("state", "").lower()
        if raw_state == "running":
            state_lookup[c["name"]] = "running"
        elif raw_state in ("exited", "created", "paused"):
            state_lookup[c["name"]] = "stopped"
        else:
            state_lookup[c["name"]] = "unknown"

    sandboxes = []
    for c in containers_raw:
        c_name = c["name"]
        # Derive sandbox name: strip -sandbox suffix if present
        sb_name = c_name[:-len("-sandbox")] if c_name.endswith("-sandbox") else c_name
        # Detect SSH port from port mapping string (e.g. "0.0.0.0:2222->22/tcp")
        ssh_port = 2222
        for port_map in c.get("ports", "").split(","):
            port_map = port_map.strip()
            if "->22/tcp" in port_map:
                try:
                    ssh_port = int(port_map.split(":")[1].split("->")[0])
                except (ValueError, IndexError):
                    pass
        # Resolve status: try {name}-sandbox first, then {name}
        status = state_lookup.get(f"{sb_name}-sandbox", state_lookup.get(sb_name, "unknown"))
        sandboxes.append({"name": sb_name, "ssh_port": ssh_port, "status": status})

    db = await get_db()
    try:
        added = 0
        for sb in sandboxes:
            cursor = await db.execute(
                "SELECT id FROM sandboxes WHERE remote_id = ? AND name = ?",
                (remote_id, sb["name"]),
            )
            existing = await cursor.fetchone()
            if existing:
                # Update status on re-discovery
                await db.execute(
                    "UPDATE sandboxes SET status = ?, last_seen = CURRENT_TIMESTAMP WHERE id = ?",
                    (sb["status"], existing["id"]),
                )
            else:
                await db.execute(
                    "INSERT INTO sandboxes (remote_id, name, ssh_port, status, last_seen) VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)",
                    (remote_id, sb["name"], sb["ssh_port"], sb["status"]),
                )
                added += 1
        await db.commit()
        return {"discovered": len(sandboxes), "added": added}
    finally:
        await db.close()


@router.get("/{remote_id}/available-port")
async def available_port(remote_id: int):
    remote = await get_remote(remote_id)
    if remote["is_local"]:
        for port in range(2222, 2322):
            code, out, _ = await run_local_command(
                f"(lsof -i :{port} 2>/dev/null | grep -q LISTEN || ss -tlnp 2>/dev/null | grep -q ':{port} ') && echo USED || echo FREE"
            )
            if "FREE" in out:
                return {"port": port}
        return {"port": 2322}
    port = await find_available_port(remote["host"], remote["user"], remote["password"])
    return {"port": port}


@router.get("/{remote_id}/containers", response_model=ContainerListResponse)
async def list_containers(remote_id: int):
    """List ALL Docker containers on a remote/local host with stats."""
    remote = await get_remote(remote_id)

    if remote["is_local"]:
        containers_raw = await list_all_local_containers()
        stats = await get_all_local_container_stats()
    else:
        containers_raw = await list_all_remote_containers(
            remote_id, remote["host"], remote["user"], remote["password"]
        )
        stats = await get_all_remote_container_stats(
            remote_id, remote["host"], remote["user"], remote["password"]
        )

    # Cross-reference with sandboxes table
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT id, name FROM sandboxes WHERE remote_id = ?", (remote_id,)
        )
        sandbox_rows = await cursor.fetchall()
    finally:
        await db.close()

    sandbox_map: dict[str, int] = {}
    for row in sandbox_rows:
        sb_name = row["name"]
        # A container named "foo-sandbox" matches sandbox name "foo"
        sandbox_map[f"{sb_name}-sandbox"] = row["id"]
        # A container named "bar" matches sandbox name "bar"
        sandbox_map[sb_name] = row["id"]

    containers = []
    for c in containers_raw:
        c_name = c["name"]
        c_stats = stats.get(c_name, {})
        registered_id = sandbox_map.get(c_name)

        containers.append(DockerContainer(
            name=c_name,
            image=c["image"],
            status=c["status"],
            state=c["state"],
            ports=c["ports"],
            cpu_percent=c_stats.get("cpu_percent", 0.0),
            mem_usage=c_stats.get("mem_usage", ""),
            mem_percent=c_stats.get("mem_percent", 0.0),
            is_registered=registered_id is not None,
            registered_sandbox_id=registered_id,
        ))

    return ContainerListResponse(containers=containers, total=len(containers))


@router.get("/{remote_id}/stats", response_model=SystemStats)
async def remote_system_stats(remote_id: int):
    remote = await get_remote(remote_id)
    if remote["is_local"]:
        # Try to read host info from .host-info.json
        try:
            if os.path.exists(HOST_INFO_PATH):
                with open(HOST_INFO_PATH) as f:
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
        except Exception:
            pass
        raise HTTPException(501, "System stats not available for local mode")
    stats = await get_system_stats(
        remote_id, remote["host"], remote["user"], remote["password"]
    )
    if not stats:
        raise HTTPException(503, "System stats unavailable")
    return stats
