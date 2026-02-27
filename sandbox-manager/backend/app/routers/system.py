"""System-wide endpoints: refresh, history, settings, activity."""

import logging
from fastapi import APIRouter
from pydantic import BaseModel

from ..models.common import HistoryOut
from ..database import get_db
from ..services.docker_service import get_status
from ..services import activity_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/system", tags=["system"])


class ActivityRecord(BaseModel):
    action: str
    entity_type: str | None = None
    entity_name: str | None = None
    detail: str | None = None


@router.post("/refresh")
async def refresh_all():
    """Refresh status of all sandboxes across all remotes."""
    db = await get_db()
    try:
        cursor = await db.execute("""
            SELECT s.id, s.name, r.id as remote_id,
                   r.host as remote_host, r.user as remote_user,
                   r.password as remote_password, r.projects_dir as remote_projects_dir,
                   COALESCE(r.sandboxes_dir, r.projects_dir) as remote_sandboxes_dir,
                   r.is_local as remote_is_local
            FROM sandboxes s JOIN remotes r ON s.remote_id = r.id
        """)
        rows = await cursor.fetchall()
        results = []
        for row in rows:
            sb = dict(row)
            status = await get_status(sb)
            await db.execute(
                "UPDATE sandboxes SET status = ?, last_seen = CURRENT_TIMESTAMP WHERE id = ?",
                (status, sb["id"]),
            )
            results.append({"id": sb["id"], "name": sb["name"], "status": status})
        await db.commit()
        return {"sandboxes": results}
    finally:
        await db.close()


@router.get("/history", response_model=list[HistoryOut])
async def list_history():
    db = await get_db()
    try:
        cursor = await db.execute("""
            SELECT h.*, s.name as sandbox_name, r.host as remote_host
            FROM history h
            JOIN sandboxes s ON h.sandbox_id = s.id
            JOIN remotes r ON s.remote_id = r.id
            ORDER BY h.connected_at DESC
            LIMIT 50
        """)
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]
    finally:
        await db.close()


@router.get("/activity")
async def get_activity(page: int = 1, per_page: int = 50, hide_user_actions: bool = False):
    return await activity_service.list_activity(page=page, per_page=per_page,
                                                hide_user_actions=hide_user_actions)


@router.post("/activity")
async def record_activity(data: ActivityRecord):
    """Record a client-side user interaction."""
    await activity_service.record(
        data.action,
        entity_type=data.entity_type,
        entity_name=data.entity_name,
        detail=data.detail,
    )
    return {"status": "ok"}


@router.get("/settings")
async def get_settings():
    db = await get_db()
    try:
        cursor = await db.execute("SELECT key, value FROM settings")
        rows = await cursor.fetchall()
        return {r["key"]: r["value"] for r in rows}
    finally:
        await db.close()


@router.put("/settings")
async def update_settings(data: dict):
    db = await get_db()
    try:
        for key, value in data.items():
            await db.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (key, str(value)),
            )
        await db.commit()
        return {"status": "updated"}
    finally:
        await db.close()
