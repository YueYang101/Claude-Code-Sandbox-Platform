"""Remote host DB + connection logic."""

import logging
import paramiko
from fastapi import HTTPException
from ..database import get_db
from ..infra.ssh_manager import ssh_pool, run_ssh_command, test_ssh_connection
from ..infra.local_docker import LOCAL_HOST, run_local_command, discover_local_sandboxes
from ..services import activity_service

logger = logging.getLogger(__name__)


# Use this import lazily to avoid circular imports
def _get_sandbox_builder():
    from .template_service import discover_sandboxes
    return discover_sandboxes


async def get_remote(remote_id: int) -> dict:
    db = await get_db()
    try:
        cursor = await db.execute("SELECT * FROM remotes WHERE id = ?", (remote_id,))
        row = await cursor.fetchone()
        if not row:
            raise HTTPException(404, "Remote not found")
        return dict(row)
    finally:
        await db.close()


async def get_sandbox(sandbox_id: int) -> dict:
    """Get a sandbox with its remote's connection info (includes password for internal use)."""
    db = await get_db()
    try:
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
        if not row:
            raise HTTPException(404, "Sandbox not found")
        return dict(row)
    finally:
        await db.close()


async def fetch_hosts_for_remote(db, remote_id: int) -> list[dict]:
    """Fetch all host entries for a remote, ordered by priority."""
    cursor = await db.execute(
        "SELECT * FROM remote_hosts WHERE remote_id = ? ORDER BY priority, id",
        (remote_id,),
    )
    rows = await cursor.fetchall()
    return [dict(r) for r in rows]


def host_to_out(h: dict) -> dict:
    """Convert a remote_hosts row to safe output (no password)."""
    return {
        "id": h["id"],
        "remote_id": h["remote_id"],
        "host": h["host"],
        "user": h["user"],
        "has_password": bool(h.get("password")),
        "label": h.get("label", ""),
        "is_reachable": bool(h.get("is_reachable")),
        "last_checked": h.get("last_checked"),
        "priority": h.get("priority", 0),
    }


def remote_to_out(remote: dict, hosts: list[dict] | None = None) -> dict:
    """Convert a remote DB row to a safe output (no password)."""
    out = {
        "id": remote["id"],
        "name": remote["name"],
        "host": remote["host"],
        "user": remote["user"],
        "has_password": bool(remote.get("password")),
        "projects_dir": remote["projects_dir"],
        "sandboxes_dir": remote.get("sandboxes_dir"),
        "is_local": remote["is_local"],
        "created_at": remote["created_at"],
        "hosts": [host_to_out(h) for h in hosts] if hosts else [],
    }
    return out


def sandbox_to_out(sb: dict) -> dict:
    """Convert a sandbox DB row (with joined remote) to a safe output (no password/user)."""
    sandboxes_dir = sb.get("remote_sandboxes_dir") or sb.get("remote_projects_dir")
    sandbox_path = f"{sandboxes_dir}/{sb['name']}-sandbox" if sandboxes_dir else None
    return {
        "id": sb["id"],
        "remote_id": sb["remote_id"],
        "name": sb["name"],
        "ssh_port": sb["ssh_port"],
        "container_user": sb.get("container_user", "sandbox"),
        "status": sb["status"],
        "last_seen": sb.get("last_seen"),
        "remote_name": sb.get("remote_name"),
        "remote_host": sb.get("remote_host"),
        "remote_is_local": sb.get("remote_is_local", 0),
        "sandboxes_dir": sandbox_path,
    }


async def ensure_local_remote(host_projects_dir: str):
    """Auto-create a 'Local Client' remote if Docker socket is available."""
    code, out, _ = await run_local_command("docker info --format '{{.Name}}' 2>/dev/null")
    if code != 0:
        logger.info("No Docker socket available — skipping local auto-detect")
        return

    db = await get_db()
    try:
        cursor = await db.execute("SELECT id, name FROM remotes WHERE is_local = 1")
        existing = await cursor.fetchone()
        if existing:
            local_remote_id = existing["id"]
            # Migrate old name if needed
            if existing["name"] == "Local Machine":
                await db.execute("UPDATE remotes SET name = 'Local Client' WHERE id = ?", (local_remote_id,))
                await db.commit()
        else:
            cursor = await db.execute(
                "INSERT INTO remotes (name, host, user, password, projects_dir, is_local) VALUES (?, ?, '', '', ?, 1)",
                ("Local Client", LOCAL_HOST, host_projects_dir),
            )
            await db.commit()
            local_remote_id = cursor.lastrowid
            logger.info(f"Created local remote (id={local_remote_id})")

        sandboxes = await discover_local_sandboxes(host_projects_dir)
        for sb in sandboxes:
            from ..infra.local_docker import get_local_sandbox_status
            status = await get_local_sandbox_status(sb["name"])
            cursor2 = await db.execute(
                "SELECT id FROM sandboxes WHERE remote_id = ? AND name = ?",
                (local_remote_id, sb["name"]),
            )
            row = await cursor2.fetchone()
            if row:
                await db.execute(
                    "UPDATE sandboxes SET ssh_port = ?, status = ?, last_seen = CURRENT_TIMESTAMP WHERE id = ?",
                    (sb["ssh_port"], status, row["id"]),
                )
            else:
                await db.execute(
                    "INSERT INTO sandboxes (remote_id, name, ssh_port, status, last_seen) VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)",
                    (local_remote_id, sb["name"], sb["ssh_port"], status),
                )
        await db.commit()
        logger.info(f"Discovered {len(sandboxes)} local sandbox(es)")
    finally:
        await db.close()


async def seed_known_remotes(known_remotes: list[dict]):
    """Ensure known remote hosts exist in DB (won't duplicate)."""
    if not known_remotes:
        return
    discover = _get_sandbox_builder()
    db = await get_db()
    try:
        for remote in known_remotes:
            cursor = await db.execute(
                "SELECT id FROM remotes WHERE host = ? AND user = ?",
                (remote["host"], remote["user"]),
            )
            existing = await cursor.fetchone()
            if existing:
                remote_id = existing["id"]
            else:
                cursor = await db.execute(
                    "INSERT INTO remotes (name, host, user, password, projects_dir, is_local) VALUES (?, ?, ?, ?, ?, 0)",
                    (remote["name"], remote["host"], remote["user"], remote["password"], remote["projects_dir"]),
                )
                await db.commit()
                remote_id = cursor.lastrowid
                logger.info(f"Seeded remote '{remote['name']}' (id={remote_id})")

            try:
                sandboxes = await discover(
                    remote["host"], remote["user"], remote["password"], remote["projects_dir"]
                )
                for sb in sandboxes:
                    cursor2 = await db.execute(
                        "SELECT id FROM sandboxes WHERE remote_id = ? AND name = ?",
                        (remote_id, sb["name"]),
                    )
                    if not await cursor2.fetchone():
                        await db.execute(
                            "INSERT INTO sandboxes (remote_id, name, ssh_port, status, last_seen) VALUES (?, ?, ?, 'unknown', CURRENT_TIMESTAMP)",
                            (remote_id, sb["name"], sb["ssh_port"]),
                        )
                await db.commit()
                logger.info(f"Discovered {len(sandboxes)} sandbox(es) on {remote['name']}")
            except Exception as e:
                logger.warning(f"Could not discover sandboxes on {remote['name']}: {e}")
    finally:
        await db.close()


def _is_connection_error(exc: Exception) -> bool:
    """Check if an exception is an SSH connection error (vs. a command error)."""
    if isinstance(exc, (OSError, TimeoutError, ConnectionError)):
        return True
    if isinstance(exc, (paramiko.SSHException, paramiko.AuthenticationException)):
        return True
    msg = str(exc).lower()
    return any(kw in msg for kw in ("connection refused", "timed out", "no route", "network is unreachable", "ssh"))


async def run_with_failover(
    remote_id: int, host: str, user: str, password: str,
    cmd: str, timeout: int = 30,
) -> tuple[int, str, str]:
    """Try active host, auto-failover to alternates on connection failure."""
    try:
        return await run_ssh_command(remote_id, host, user, password, cmd, timeout)
    except Exception as e:
        if not _is_connection_error(e):
            raise
        original_error = e

    # Failover: try alternates ordered by priority (each has its own user+password)
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT id, host, user, password FROM remote_hosts "
            "WHERE remote_id = ? AND NOT (host = ? AND user = ?) ORDER BY priority",
            (remote_id, host, user),
        )
        alternates = await cursor.fetchall()
    finally:
        await db.close()

    for alt in alternates:
        try:
            result = await run_ssh_command(
                remote_id, alt["host"], alt["user"], alt["password"], cmd, timeout
            )
            # Success — switch active credentials
            db = await get_db()
            try:
                await db.execute(
                    "UPDATE remotes SET host = ?, user = ?, password = ? WHERE id = ?",
                    (alt["host"], alt["user"], alt["password"], remote_id),
                )
                await db.execute(
                    "UPDATE remote_hosts SET is_reachable = 1, last_checked = CURRENT_TIMESTAMP WHERE id = ?",
                    (alt["id"],),
                )
                await db.commit()
            finally:
                await db.close()
            ssh_pool.remove(f"remote:{remote_id}")
            logger.info(f"Auto-failover: remote {remote_id} switched to {alt['user']}@{alt['host']}")
            return result
        except Exception:
            continue

    raise original_error
