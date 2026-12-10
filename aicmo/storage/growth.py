"""Storage for growth features: social audits, content items (blogs, LinkedIn posts),
LinkedIn weekly topics, and client ICP audits."""

from __future__ import annotations

import json

from aicmo.storage._db import get_db
from aicmo.storage.projects import _parse_social


def _loads(raw: str | None, default):
    try:
        value = json.loads(raw) if raw else default
    except (TypeError, ValueError):
        return default
    return value if isinstance(value, type(default)) else default


async def _fetch_all(sql: str, params: tuple = ()) -> list:
    db = await get_db()
    try:
        cursor = await db.execute(sql, params)
        return await cursor.fetchall()
    finally:
        await db.close()


async def _execute(sql: str, params: tuple = ()) -> tuple[int, int]:
    """Run a write. Returns (lastrowid, rowcount)."""
    db = await get_db()
    try:
        cursor = await db.execute(sql, params)
        await db.commit()
        return cursor.lastrowid, cursor.rowcount
    finally:
        await db.close()


# ---------------------------------------------------------------------------
# Social audits (one row per audit run per platform; latest row wins)
# ---------------------------------------------------------------------------

_AUDIT_COLS = "id, project_id, client_id, platform, url, source, metrics_json, report_json, error, created_at"


def _audit_row(r) -> dict:
    return {
        "id": r[0], "project_id": r[1], "client_id": r[2], "platform": r[3], "url": r[4],
        "source": r[5], "metrics": _loads(r[6], {}), "report": _loads(r[7], {}),
        "error": r[8], "created_at": r[9],
    }


async def save_social_audit(
    platform: str,
    url: str,
    *,
    project_id: int | None = None,
    client_id: int | None = None,
    source: str = "auto",
    metrics: dict | None = None,
    report: dict | None = None,
    error: str = "",
) -> dict:
    row_id, _ = await _execute(
        """INSERT INTO social_audits (project_id, client_id, platform, url, source, metrics_json, report_json, error)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (project_id, client_id, platform, url, source, json.dumps(metrics or {}), json.dumps(report or {}), error),
    )
    rows = await _fetch_all(f"SELECT {_AUDIT_COLS} FROM social_audits WHERE id = ?", (row_id,))
    return _audit_row(rows[0])


async def latest_social_audits(*, project_id: int | None = None, client_id: int | None = None) -> list[dict]:
    """Latest audit row per platform for a project or a client."""
    column, value = ("project_id", project_id) if project_id is not None else ("client_id", client_id)
    rows = await _fetch_all(
        f"""SELECT {_AUDIT_COLS} FROM social_audits a
            WHERE {column} = ? AND id = (
                SELECT MAX(id) FROM social_audits b WHERE b.{column} = a.{column} AND b.platform = a.platform
            )
            ORDER BY platform""",
        (value,),
    )
    return [_audit_row(r) for r in rows]


# ---------------------------------------------------------------------------
# Content items — kind is 'blog' or 'linkedin'
# ---------------------------------------------------------------------------

_CONTENT_COLS = "id, project_id, kind, title, body, data_json, status, published_url, created_at, updated_at"


def _content_row(r) -> dict:
    return {
        "id": r[0], "project_id": r[1], "kind": r[2], "title": r[3], "body": r[4],
        "data": _loads(r[5], {}), "status": r[6], "published_url": r[7],
        "created_at": r[8], "updated_at": r[9],
    }


async def create_content_item(project_id: int, kind: str, title: str, body: str, data: dict | None = None) -> dict:
    row_id, _ = await _execute(
        "INSERT INTO content_items (project_id, kind, title, body, data_json) VALUES (?, ?, ?, ?, ?)",
        (project_id, kind, title, body, json.dumps(data or {})),
    )
    return await get_content_item(row_id)  # type: ignore[return-value]


async def get_content_item(item_id: int) -> dict | None:
    rows = await _fetch_all(f"SELECT {_CONTENT_COLS} FROM content_items WHERE id = ?", (item_id,))
    return _content_row(rows[0]) if rows else None


async def list_content_items(project_id: int, kind: str, status: str | None = None) -> list[dict]:
    sql = f"SELECT {_CONTENT_COLS} FROM content_items WHERE project_id = ? AND kind = ?"
    params: tuple = (project_id, kind)
    if status:
        sql += " AND status = ?"
        params += (status,)
    rows = await _fetch_all(sql + " ORDER BY id DESC", params)
    return [_content_row(r) for r in rows]


async def update_content_item(item_id: int, **fields) -> dict | None:
    """Update any of: title, body, data, status, published_url."""
    allowed = {"title", "body", "status", "published_url"}
    sets, params = [], []
    for key, value in fields.items():
        if key == "data":
            sets.append("data_json = ?")
            params.append(json.dumps(value or {}))
        elif key in allowed and value is not None:
            sets.append(f"{key} = ?")
            params.append(value)
    if sets:
        sets.append("updated_at = datetime('now')")
        await _execute(f"UPDATE content_items SET {', '.join(sets)} WHERE id = ?", (*params, item_id))
    return await get_content_item(item_id)


async def delete_content_item(item_id: int) -> bool:
    _, count = await _execute("DELETE FROM content_items WHERE id = ?", (item_id,))
    return count > 0


# ---------------------------------------------------------------------------
# LinkedIn weekly topics
# ---------------------------------------------------------------------------


def _topic_row(r) -> dict:
    return {"id": r[0], "project_id": r[1], "week_start": r[2], "topic": r[3], "angle": r[4], "content_item_id": r[5]}


async def add_linkedin_topics(project_id: int, topics: list[dict]) -> list[dict]:
    for t in topics:
        await _execute(
            "INSERT INTO linkedin_topics (project_id, week_start, topic, angle) VALUES (?, ?, ?, ?)",
            (project_id, t["week_start"], t["topic"], t.get("angle", "")),
        )
    return await list_linkedin_topics(project_id)


async def list_linkedin_topics(project_id: int) -> list[dict]:
    rows = await _fetch_all(
        "SELECT id, project_id, week_start, topic, angle, content_item_id FROM linkedin_topics"
        " WHERE project_id = ? ORDER BY week_start, id",
        (project_id,),
    )
    return [_topic_row(r) for r in rows]


async def mark_topic_used(topic_id: int, content_item_id: int) -> None:
    await _execute("UPDATE linkedin_topics SET content_item_id = ? WHERE id = ?", (content_item_id, topic_id))


# ---------------------------------------------------------------------------
# Clients (for ICP audits)
# ---------------------------------------------------------------------------


def _client_row(r) -> dict:
    return {
        "id": r[0], "name": r[1], "url": r[2], "social_links": _parse_social(r[3]),
        "icp_report": _loads(r[4], {}), "created_at": r[5], "updated_at": r[6],
    }


_CLIENT_COLS = "id, name, url, social_links, icp_report_json, created_at, updated_at"


async def create_client(name: str, url: str, social_links: dict) -> dict:
    row_id, _ = await _execute(
        "INSERT INTO clients (name, url, social_links) VALUES (?, ?, ?)",
        (name, url, json.dumps(social_links or {})),
    )
    return await get_client(row_id)  # type: ignore[return-value]


async def get_client(client_id: int) -> dict | None:
    rows = await _fetch_all(f"SELECT {_CLIENT_COLS} FROM clients WHERE id = ?", (client_id,))
    return _client_row(rows[0]) if rows else None


async def list_clients() -> list[dict]:
    rows = await _fetch_all(f"SELECT {_CLIENT_COLS} FROM clients ORDER BY id DESC")
    return [_client_row(r) for r in rows]


async def update_client(client_id: int, *, social_links: dict | None = None, icp_report: dict | None = None) -> dict | None:
    if social_links is not None:
        await _execute(
            "UPDATE clients SET social_links = ?, updated_at = datetime('now') WHERE id = ?",
            (json.dumps(social_links), client_id),
        )
    if icp_report is not None:
        await _execute(
            "UPDATE clients SET icp_report_json = ?, updated_at = datetime('now') WHERE id = ?",
            (json.dumps(icp_report), client_id),
        )
    return await get_client(client_id)


async def delete_client(client_id: int) -> bool:
    await _execute("DELETE FROM social_audits WHERE client_id = ?", (client_id,))
    _, count = await _execute("DELETE FROM clients WHERE id = ?", (client_id,))
    return count > 0
