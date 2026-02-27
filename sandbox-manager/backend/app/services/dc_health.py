"""Startup health check for Dangerous Claude sandboxes.

On backend startup, check all running sandboxes for the dangerous-claude
user and sync the DB in both directions:
  - DC user exists but container_user != 'dangerous-claude' → set it
  - DC user missing but container_user == 'dangerous-claude' → reset to 'root'
"""

import logging

from ..database import get_db
from ..infra.local_docker import is_local, run_local_command
from ..infra.ssh_manager import run_ssh_command

logger = logging.getLogger(__name__)


async def check_dc_health():
    """Check all running sandboxes and sync container_user with reality."""
    db = await get_db()
    try:
        cursor = await db.execute("""
            SELECT s.id, s.name, s.container_user,
                   r.host AS remote_host, r.user AS remote_user,
                   r.password AS remote_password, r.is_local AS remote_is_local,
                   r.id AS remote_id
            FROM sandboxes s JOIN remotes r ON s.remote_id = r.id
            WHERE s.status = 'running'
        """)
        rows = await cursor.fetchall()
    finally:
        await db.close()

    if not rows:
        logger.info("DC health: no running sandboxes to check")
        return

    logger.info("DC health: checking %d running sandbox(es)", len(rows))

    for row in rows:
        row = dict(row)
        sandbox_id = row["id"]
        name = row["name"]
        container = f"{name}-sandbox"
        check_cmd = f"docker exec {container} id dangerous-claude 2>/dev/null"

        try:
            if row["remote_is_local"] or is_local(row["remote_host"] or ""):
                code, _, _ = await run_local_command(check_cmd, timeout=10)
            else:
                code, _, _ = await run_ssh_command(
                    row["remote_id"], row["remote_host"],
                    row["remote_user"], row["remote_password"],
                    check_cmd, timeout=10,
                )
        except Exception as exc:
            logger.warning("DC health: failed to check %s: %s", name, exc)
            continue

        if code == 0 and row["container_user"] != "dangerous-claude":
            logger.info(
                "DC health: dangerous-claude user found in '%s', updating DB",
                name,
            )
            db = await get_db()
            try:
                await db.execute(
                    "UPDATE sandboxes SET container_user = 'dangerous-claude' WHERE id = ?",
                    (sandbox_id,),
                )
                await db.commit()
            finally:
                await db.close()
        elif code != 0 and row["container_user"] == "dangerous-claude":
            logger.warning(
                "DC health: dangerous-claude user missing in '%s', resetting to root",
                name,
            )
            db = await get_db()
            try:
                await db.execute(
                    "UPDATE sandboxes SET container_user = 'root' WHERE id = ?",
                    (sandbox_id,),
                )
                await db.commit()
            finally:
                await db.close()
        else:
            logger.info("DC health: '%s' OK (user=%s)", name, row["container_user"])
