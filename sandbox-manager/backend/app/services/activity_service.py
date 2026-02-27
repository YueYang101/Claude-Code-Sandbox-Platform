"""Audit log / activity recording."""

import logging
from ..database import get_db

logger = logging.getLogger(__name__)


async def record(action: str, entity_type: str = None, entity_id: int = None,
                 entity_name: str = None, detail: str = None):
    """Record an activity log entry."""
    db = await get_db()
    try:
        await db.execute(
            "INSERT INTO activity_log (action, entity_type, entity_id, entity_name, detail) "
            "VALUES (?, ?, ?, ?, ?)",
            (action, entity_type, entity_id, entity_name, detail),
        )
        await db.commit()
    except Exception as e:
        logger.debug(f"Failed to record activity: {e}")
    finally:
        await db.close()


async def list_activity(page: int = 1, per_page: int = 50,
                        hide_user_actions: bool = False) -> dict:
    """Get paginated activity log."""
    db = await get_db()
    try:
        offset = (page - 1) * per_page
        where = ""
        if hide_user_actions:
            where = " WHERE entity_type IS NOT NULL AND entity_type != 'user_action'"

        cursor = await db.execute(
            f"SELECT COUNT(*) FROM activity_log{where}"
        )
        row = await cursor.fetchone()
        total = row[0]

        cursor = await db.execute(
            f"SELECT * FROM activity_log{where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (per_page, offset),
        )
        rows = await cursor.fetchall()
        return {
            "items": [dict(r) for r in rows],
            "total": total,
            "page": page,
            "per_page": per_page,
        }
    finally:
        await db.close()
