"""WebSocket endpoints: terminal, monitor, build, logs."""

import asyncio
import json
import logging
from fastapi import APIRouter, WebSocket

from ..database import get_db
from ..services.remote_service import get_remote, get_sandbox
from ..services.docker_service import sb_is_local
from ..infra.terminal import terminal_session, terminal_session_direct
from ..infra.monitor import monitor_stream, local_monitor_stream
from ..services.template_service import build_sandbox, build_sandbox_local

logger = logging.getLogger(__name__)

router = APIRouter(tags=["websocket"])


@router.websocket("/ws/terminal/{sandbox_id}")
async def ws_terminal(websocket: WebSocket, sandbox_id: int):
    sb = await get_sandbox(sandbox_id)

    db = await get_db()
    try:
        cursor = await db.execute(
            "INSERT INTO history (sandbox_id) VALUES (?)",
            (sandbox_id,),
        )
        await db.commit()
        history_id = cursor.lastrowid
    finally:
        await db.close()

    if sb_is_local(sb):
        await terminal_session_direct(
            websocket,
            container_name=f"{sb['name']}-sandbox",
            ssh_port=sb["ssh_port"],
        )
    else:
        await terminal_session(
            websocket,
            host=sb["remote_host"],
            user=sb["remote_user"],
            password=sb["remote_password"],
            sandbox_name=sb["name"],
            projects_dir=sb["remote_projects_dir"],
        )

    db = await get_db()
    try:
        await db.execute(
            "UPDATE history SET disconnected_at = CURRENT_TIMESTAMP WHERE id = ?",
            (history_id,),
        )
        await db.commit()
    finally:
        await db.close()


@router.websocket("/ws/monitor/{remote_id}")
async def ws_monitor(websocket: WebSocket, remote_id: int):
    remote = await get_remote(remote_id)
    if remote["is_local"]:
        await local_monitor_stream(websocket, remote_id)
        return

    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT name FROM sandboxes WHERE remote_id = ?",
            (remote_id,),
        )
        rows = await cursor.fetchall()
        sandboxes = [{"name": r["name"], "projects_dir": remote["projects_dir"]} for r in rows]
    finally:
        await db.close()

    await monitor_stream(
        websocket, remote_id,
        remote["host"], remote["user"], remote["password"],
        sandboxes,
    )


@router.websocket("/ws/build/{sandbox_id}")
async def ws_build(websocket: WebSocket, sandbox_id: int, rebuild: bool = False):
    await websocket.accept()
    sb = await get_sandbox(sandbox_id)

    if rebuild:
        # Tear down existing container first
        try:
            await websocket.send_text(json.dumps({
                "type": "build_progress",
                "step": "teardown",
                "progress": 5,
                "message": "Tearing down existing container...",
            }))
            from ..services.docker_service import remove as docker_remove
            await docker_remove(sb, remove_files=False)
            await websocket.send_text(json.dumps({
                "type": "build_progress",
                "step": "teardown",
                "progress": 8,
                "message": "Container removed. Starting rebuild...",
            }))
        except Exception as e:
            logger.warning(f"Teardown warning: {e}")

    sandboxes_dir = sb.get("remote_sandboxes_dir", sb["remote_projects_dir"])

    if sb_is_local(sb):
        success, message = await build_sandbox_local(
            projects_dir=sb["remote_projects_dir"],
            sandboxes_dir=sandboxes_dir,
            name=sb["name"],
            ssh_port=sb["ssh_port"],
            container_user=sb.get("container_user", "sandbox"),
            websocket=websocket,
            no_cache=rebuild,
        )
    else:
        success, message = await build_sandbox(
            host=sb["remote_host"],
            user=sb["remote_user"],
            password=sb["remote_password"],
            projects_dir=sb["remote_projects_dir"],
            sandboxes_dir=sandboxes_dir,
            name=sb["name"],
            ssh_port=sb["ssh_port"],
            container_user=sb.get("container_user", "sandbox"),
            websocket=websocket,
            no_cache=rebuild,
        )

    db = await get_db()
    try:
        status = "running" if success else "error"
        await db.execute(
            "UPDATE sandboxes SET status = ?, last_seen = CURRENT_TIMESTAMP WHERE id = ?",
            (status, sandbox_id),
        )
        await db.commit()
    finally:
        await db.close()

    await websocket.send_text(json.dumps({
        "type": "build_complete",
        "success": success,
        "message": message,
    }))
    await websocket.close()


@router.websocket("/ws/logs/{sandbox_id}")
async def ws_logs(websocket: WebSocket, sandbox_id: int):
    """Stream live container logs via WebSocket."""
    await websocket.accept()
    sb = await get_sandbox(sandbox_id)

    try:
        from ..services.docker_service import get_logs
        while True:
            logs = await get_logs(sb, tail=20, since="5s")
            if logs.strip():
                await websocket.send_text(json.dumps({
                    "type": "logs",
                    "data": logs,
                }))
            await asyncio.sleep(2)
    except Exception as e:
        logger.debug(f"Log stream error: {e}")
    finally:
        try:
            await websocket.close()
        except Exception:
            pass
