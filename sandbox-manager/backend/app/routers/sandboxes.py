"""Sandbox CRUD + start/stop/stats endpoints."""

import json
import logging
from fastapi import APIRouter, HTTPException

from ..models.sandboxes import SandboxCreate, SandboxUpdate, SandboxOut
from ..models.stats import StatsOut
from ..models.common import CommandOut
from ..models.containers import RegisterContainerRequest
from ..database import get_db
from ..services.remote_service import get_remote, get_sandbox, sandbox_to_out, run_with_failover
from ..services.docker_service import sb_is_local, get_status, get_stats, start, stop, get_logs, remove
from ..services import activity_service
from ..infra.local_docker import is_local, run_local_command
from ..infra.ssh_manager import run_ssh_command

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/sandboxes", tags=["sandboxes"])


@router.get("", response_model=list[SandboxOut])
async def list_all_sandboxes():
    db = await get_db()
    try:
        cursor = await db.execute("""
            SELECT s.*, r.name as remote_name, r.host as remote_host,
                   r.user as remote_user, r.password as remote_password,
                   r.projects_dir as remote_projects_dir,
                   COALESCE(r.sandboxes_dir, r.projects_dir) as remote_sandboxes_dir,
                   r.is_local as remote_is_local
            FROM sandboxes s JOIN remotes r ON s.remote_id = r.id
            ORDER BY r.is_local DESC, r.name, s.name
        """)
        rows = await cursor.fetchall()
        return [sandbox_to_out(dict(r)) for r in rows]
    finally:
        await db.close()


@router.post("/{sandbox_id}/start")
async def start_sandbox(sandbox_id: int):
    sb = await get_sandbox(sandbox_id)
    code, out, err = await start(sb)
    if code != 0:
        raise HTTPException(500, f"Failed to start: {out} {err}")

    db = await get_db()
    try:
        await db.execute(
            "UPDATE sandboxes SET status = 'running', last_seen = CURRENT_TIMESTAMP WHERE id = ?",
            (sandbox_id,),
        )
        await db.commit()
    finally:
        await db.close()
    await activity_service.record("start", "sandbox", sandbox_id, sb["name"])
    return {"status": "started", "output": out}


@router.post("/{sandbox_id}/stop")
async def stop_sandbox(sandbox_id: int):
    sb = await get_sandbox(sandbox_id)
    code, out, err = await stop(sb)

    db = await get_db()
    try:
        await db.execute(
            "UPDATE sandboxes SET status = 'stopped' WHERE id = ?",
            (sandbox_id,),
        )
        await db.commit()
    finally:
        await db.close()
    await activity_service.record("stop", "sandbox", sandbox_id, sb["name"])
    return {"status": "stopped", "output": out}


def _dc_run_command(sb: dict, container: str) -> str:
    """Build a full host-side command to launch dangerous-claude."""
    if sb_is_local(sb):
        return (
            f"docker exec -it -u dangerous-claude {container} "
            f"bash -lc 'cd /workspace && claude --dangerously-skip-permissions'"
        )
    host = sb["remote_host"]
    user = sb["remote_user"]
    return (
        f"ssh -t {user}@{host} "
        f"'docker exec -it -u dangerous-claude {container} "
        f'bash -lc "cd /workspace && claude --dangerously-skip-permissions"\''
    )


@router.get("/{sandbox_id}/dangerous-claude-status")
async def dangerous_claude_status(sandbox_id: int):
    """Check if the dangerous-claude user exists (read-only, no side effects)."""
    sb = await get_sandbox(sandbox_id)
    name = sb["name"]
    container = f"{name}-sandbox"
    check_cmd = f"docker exec {container} id dangerous-claude 2>/dev/null"

    if sb_is_local(sb):
        code, _, _ = await run_local_command(check_cmd)
    else:
        code, _, _ = await run_with_failover(
            sb["remote_id"], sb["remote_host"], sb["remote_user"],
            sb["remote_password"], check_cmd, timeout=10,
        )

    if code == 0:
        db = await get_db()
        try:
            await db.execute(
                "UPDATE sandboxes SET container_user = 'dangerous-claude' WHERE id = ? AND container_user != 'dangerous-claude'",
                (sandbox_id,),
            )
            await db.commit()
        finally:
            await db.close()

    command = _dc_run_command(sb, container)
    return {"setup": code == 0, "command": command}


@router.post("/{sandbox_id}/setup-dangerous-claude")
async def setup_dangerous_claude(sandbox_id: int):
    sb = await get_sandbox(sandbox_id)
    name = sb["name"]
    container = f"{name}-sandbox"

    check_cmd = f"docker exec {container} id dangerous-claude 2>/dev/null"
    create_cmd = (
        f"docker exec {container} bash -c '"
        f"useradd -m -s /bin/bash dangerous-claude"
        f" && apt-get install -y -qq sudo >/dev/null 2>&1;"
        f" echo \"ALL ALL=(dangerous-claude) NOPASSWD: ALL\" > /etc/sudoers.d/dangerous-claude"
        f" && chmod 440 /etc/sudoers.d/dangerous-claude"
        f"'"
    )
    # Ensure sudoers rule exists even if user was created before this fix
    fix_sudo_cmd = (
        f"docker exec {container} bash -c '"
        f"apt-get install -y -qq sudo >/dev/null 2>&1;"
        f" echo \"ALL ALL=(dangerous-claude) NOPASSWD: ALL\" > /etc/sudoers.d/dangerous-claude"
        f" && chmod 440 /etc/sudoers.d/dangerous-claude"
        f"'"
    )

    if sb_is_local(sb):
        code, _, _ = await run_local_command(check_cmd)
        if code == 0:
            await run_local_command(fix_sudo_cmd)
            status = "exists"
        else:
            code, out, err = await run_local_command(create_cmd)
            if code != 0:
                raise HTTPException(500, f"Failed to create user: {out} {err}")
            status = "created"
    else:
        code, _, _ = await run_with_failover(
            sb["remote_id"], sb["remote_host"], sb["remote_user"],
            sb["remote_password"], check_cmd, timeout=10,
        )
        if code == 0:
            await run_with_failover(
                sb["remote_id"], sb["remote_host"], sb["remote_user"],
                sb["remote_password"], fix_sudo_cmd, timeout=15,
            )
            status = "exists"
        else:
            code, out, err = await run_with_failover(
                sb["remote_id"], sb["remote_host"], sb["remote_user"],
                sb["remote_password"], create_cmd, timeout=15,
            )
            if code != 0:
                raise HTTPException(500, f"Failed to create user: {out} {err}")
            status = "created"

    # Update container_user to dangerous-claude in DB
    db = await get_db()
    try:
        await db.execute(
            "UPDATE sandboxes SET container_user = 'dangerous-claude' WHERE id = ?",
            (sandbox_id,),
        )
        await db.commit()
    finally:
        await db.close()

    command = _dc_run_command(sb, container)
    return {"status": status, "command": command}


@router.post("/{sandbox_id}/remove")
async def remove_sandbox(sandbox_id: int, remove_files: bool = False):
    sb = await get_sandbox(sandbox_id)
    code, out, err = await remove(sb, remove_files=remove_files)
    if code != 0:
        raise HTTPException(500, f"Failed to remove: {out} {err}")

    db = await get_db()
    try:
        await db.execute(
            "UPDATE sandboxes SET status = 'not_created' WHERE id = ?",
            (sandbox_id,),
        )
        await db.commit()
    finally:
        await db.close()
    await activity_service.record("remove", "sandbox", sandbox_id, sb["name"])
    return {"status": "removed", "output": out}


@router.delete("/{sandbox_id}")
async def delete_sandbox(sandbox_id: int, remove_files: bool = False):
    """Tear down the container (if any) and delete the DB row permanently."""
    sb = await get_sandbox(sandbox_id)
    try:
        await remove(sb, remove_files=remove_files)
    except Exception:
        pass  # container may already be gone
    db = await get_db()
    try:
        await db.execute("DELETE FROM sandboxes WHERE id = ?", (sandbox_id,))
        await db.commit()
    finally:
        await db.close()
    await activity_service.record("delete", "sandbox", sandbox_id, sb["name"])
    return {"status": "deleted"}


@router.get("/{sandbox_id}/stats", response_model=StatsOut)
async def sandbox_stats(sandbox_id: int):
    sb = await get_sandbox(sandbox_id)
    stats = await get_stats(sb)
    if not stats:
        raise HTTPException(503, "Stats unavailable — container may not be running")
    return stats


@router.get("/{sandbox_id}/status")
async def sandbox_status_endpoint(sandbox_id: int):
    sb = await get_sandbox(sandbox_id)
    status = await get_status(sb)

    db = await get_db()
    try:
        await db.execute(
            "UPDATE sandboxes SET status = ?, last_seen = CURRENT_TIMESTAMP WHERE id = ?",
            (status, sandbox_id),
        )
        await db.commit()
    finally:
        await db.close()
    return {"status": status}


@router.get("/{sandbox_id}/command", response_model=CommandOut)
async def sandbox_command(sandbox_id: int):
    sb = await get_sandbox(sandbox_id)
    name = sb["name"]
    service = f"{name}-sandbox"
    container_user = sb.get("container_user", "root")

    if sb_is_local(sb):
        sandboxes_dir = sb.get("remote_sandboxes_dir", sb["remote_projects_dir"])
        sandbox_dir = f"{sandboxes_dir}/{name}-sandbox"
        ssh_command = (
            f"ssh {container_user}@localhost -p {sb['ssh_port']}  "
            f"# password: sandbox"
        )
        docker_exec_command = (
            f"docker compose -f {sandbox_dir}/docker-compose.yml exec -u {container_user} {service} bash -l"
        )
    else:
        host = sb["remote_host"]
        user = sb["remote_user"]

        ssh_command = (
            f"ssh -t {user}@{host} "
            f"'docker exec -it {service} bash -lc \"cd /workspace && claude --dangerously-skip-permissions\"'"
        )
        docker_exec_command = (
            f"ssh -t {user}@{host} "
            f"'docker exec -it -u {container_user} {service} bash -l'"
        )

    return CommandOut(
        ssh_command=ssh_command,
        docker_exec_command=docker_exec_command,
    )


@router.put("/{sandbox_id}", response_model=SandboxOut)
async def update_sandbox(sandbox_id: int, data: SandboxUpdate):
    await get_sandbox(sandbox_id)
    db = await get_db()
    try:
        updates = {k: v for k, v in data.model_dump().items() if v is not None}
        if updates:
            set_clause = ", ".join(f"{k} = ?" for k in updates)
            values = list(updates.values()) + [sandbox_id]
            await db.execute(f"UPDATE sandboxes SET {set_clause} WHERE id = ?", values)
            await db.commit()
        cursor = await db.execute("""
            SELECT s.*, r.name as remote_name, r.host as remote_host,
                   r.user as remote_user, r.password as remote_password,
                   r.projects_dir as remote_projects_dir,
                   COALESCE(r.sandboxes_dir, r.projects_dir) as remote_sandboxes_dir,
                   r.is_local as remote_is_local
            FROM sandboxes s JOIN remotes r ON s.remote_id = r.id
            WHERE s.id = ?
        """, (sandbox_id,))
        row = await cursor.fetchone()
        return sandbox_to_out(dict(row))
    finally:
        await db.close()


@router.get("/{sandbox_id}/logs")
async def sandbox_logs(sandbox_id: int, tail: int = 100, since: str = None):
    sb = await get_sandbox(sandbox_id)
    logs = await get_logs(sb, tail=tail, since=since)
    return {"logs": logs}


@router.get("/{sandbox_id}/env")
async def list_env_vars(sandbox_id: int):
    await get_sandbox(sandbox_id)
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT id, key, value, is_secret FROM sandbox_env_vars WHERE sandbox_id = ?",
            (sandbox_id,),
        )
        rows = await cursor.fetchall()
        return [
            {
                "id": r["id"],
                "key": r["key"],
                "value": "***" if r["is_secret"] else r["value"],
                "is_secret": bool(r["is_secret"]),
            }
            for r in rows
        ]
    finally:
        await db.close()


@router.put("/{sandbox_id}/env")
async def update_env_vars(sandbox_id: int, env_vars: list[dict]):
    await get_sandbox(sandbox_id)
    db = await get_db()
    try:
        await db.execute("DELETE FROM sandbox_env_vars WHERE sandbox_id = ?", (sandbox_id,))
        for ev in env_vars:
            await db.execute(
                "INSERT INTO sandbox_env_vars (sandbox_id, key, value, is_secret) VALUES (?, ?, ?, ?)",
                (sandbox_id, ev["key"], ev["value"], int(ev.get("is_secret", False))),
            )
        await db.commit()
        return {"status": "updated", "count": len(env_vars)}
    finally:
        await db.close()


# Routes that belong under /api/v1/remotes/{id}/sandboxes
remotes_sandboxes_router = APIRouter(prefix="/api/v1/remotes", tags=["sandboxes"])


@remotes_sandboxes_router.get("/{remote_id}/sandboxes", response_model=list[SandboxOut])
async def list_sandboxes(remote_id: int):
    await get_remote(remote_id)
    db = await get_db()
    try:
        cursor = await db.execute("""
            SELECT s.*, r.name as remote_name, r.host as remote_host,
                   r.user as remote_user, r.password as remote_password,
                   r.projects_dir as remote_projects_dir,
                   COALESCE(r.sandboxes_dir, r.projects_dir) as remote_sandboxes_dir,
                   r.is_local as remote_is_local
            FROM sandboxes s JOIN remotes r ON s.remote_id = r.id
            WHERE s.remote_id = ?
            ORDER BY s.name
        """, (remote_id,))
        rows = await cursor.fetchall()
        return [sandbox_to_out(dict(r)) for r in rows]
    finally:
        await db.close()


@remotes_sandboxes_router.post("/{remote_id}/sandboxes", response_model=SandboxOut)
async def create_sandbox(remote_id: int, data: SandboxCreate):
    await get_remote(remote_id)
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT id FROM sandboxes WHERE remote_id = ? AND name = ?",
            (remote_id, data.name),
        )
        if await cursor.fetchone():
            raise HTTPException(400, f"Sandbox '{data.name}' already exists on this remote")

        cursor = await db.execute(
            "INSERT INTO sandboxes (remote_id, name, ssh_port, container_user, status) VALUES (?, ?, ?, ?, 'building')",
            (remote_id, data.name, data.ssh_port, data.container_user),
        )
        await db.commit()
        sandbox_id = cursor.lastrowid

        await activity_service.record("create", "sandbox", sandbox_id, data.name)

        cursor = await db.execute("""
            SELECT s.*, r.name as remote_name, r.host as remote_host,
                   r.user as remote_user, r.password as remote_password,
                   r.projects_dir as remote_projects_dir,
                   COALESCE(r.sandboxes_dir, r.projects_dir) as remote_sandboxes_dir,
                   r.is_local as remote_is_local
            FROM sandboxes s JOIN remotes r ON s.remote_id = r.id
            WHERE s.id = ?
        """, (sandbox_id,))
        row = await cursor.fetchone()
        return sandbox_to_out(dict(row))
    finally:
        await db.close()


@remotes_sandboxes_router.post("/{remote_id}/sandboxes/register")
async def register_container(remote_id: int, data: RegisterContainerRequest):
    """Register an existing Docker container as a managed sandbox."""
    remote = await get_remote(remote_id)

    # Derive sandbox name: strip -sandbox suffix if present
    sandbox_name = data.container_name
    if sandbox_name.endswith("-sandbox"):
        sandbox_name = sandbox_name[:-len("-sandbox")]

    # Check for duplicate
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT id FROM sandboxes WHERE remote_id = ? AND name = ?",
            (remote_id, sandbox_name),
        )
        if await cursor.fetchone():
            raise HTTPException(400, f"Sandbox '{sandbox_name}' already exists on this remote")
    finally:
        await db.close()

    # Auto-detect SSH port from container port mappings if not provided
    ssh_port = data.ssh_port
    if ssh_port is None:
        ssh_port = 2222  # default
        inspect_cmd = f"docker inspect --format '{{{{range $p, $conf := .NetworkSettings.Ports}}}}{{{{$p}}}}={{{{range $conf}}}}{{{{.HostPort}}}}{{{{end}}}} {{{{end}}}}' {data.container_name} 2>/dev/null"
        if remote["is_local"]:
            code, out, _ = await run_local_command(inspect_cmd)
        else:
            code, out, _ = await run_ssh_command(
                remote_id, remote["host"], remote["user"], remote["password"], inspect_cmd
            )
        if code == 0 and out.strip():
            for mapping in out.strip().split():
                if mapping.startswith("22/tcp="):
                    try:
                        ssh_port = int(mapping.split("=")[1])
                    except (ValueError, IndexError):
                        pass

    # Detect current container state
    state_cmd = f"docker inspect --format '{{{{.State.Status}}}}' {data.container_name} 2>/dev/null"
    if remote["is_local"]:
        code, out, _ = await run_local_command(state_cmd)
    else:
        code, out, _ = await run_ssh_command(
            remote_id, remote["host"], remote["user"], remote["password"], state_cmd
        )
    status = "unknown"
    if code == 0:
        raw_state = out.strip()
        if raw_state == "running":
            status = "running"
        elif raw_state in ("exited", "created", "paused"):
            status = "stopped"

    # Insert into sandboxes table
    db = await get_db()
    try:
        cursor = await db.execute(
            "INSERT INTO sandboxes (remote_id, name, ssh_port, container_user, status) VALUES (?, ?, ?, ?, ?)",
            (remote_id, sandbox_name, ssh_port, data.container_user, status),
        )
        await db.commit()
        sandbox_id = cursor.lastrowid

        await activity_service.record("register", "sandbox", sandbox_id, sandbox_name,
                                       f"Registered existing container '{data.container_name}'")

        return {
            "sandbox_id": sandbox_id,
            "name": sandbox_name,
            "ssh_port": ssh_port,
            "status": status,
            "container_name": data.container_name,
        }
    finally:
        await db.close()
