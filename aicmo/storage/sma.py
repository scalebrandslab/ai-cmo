"""Storage for the Social Media Audit module: snapshot cache, audit history, competitor profiles."""

from __future__ import annotations

import json

from aicmo.storage.growth import _execute, _fetch_all, _loads

# ---------------------------------------------------------------------------
# Snapshots (latest fetched data per project + platform + url; competitor_id set for competitors)
# ---------------------------------------------------------------------------


async def save_snapshot(project_id: int, platform: str, url: str, data: dict, *, competitor_id: int | None = None) -> None:
    await _execute(
        """INSERT INTO sma_snapshots (project_id, competitor_id, platform, url, source, data_json)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (project_id, competitor_id, platform, url, data.get("source", "api"), json.dumps(data, default=str)),
    )
    # Keep the cache small: only the 5 newest snapshots per account.
    await _execute(
        """DELETE FROM sma_snapshots WHERE project_id = ? AND platform = ? AND url = ? AND id NOT IN (
               SELECT id FROM sma_snapshots WHERE project_id = ? AND platform = ? AND url = ?
               ORDER BY id DESC LIMIT 5)""",
        (project_id, platform, url, project_id, platform, url),
    )


async def latest_snapshot(project_id: int, platform: str, url: str, *, source: str | None = None) -> dict | None:
    sql = "SELECT data_json, synced_at FROM sma_snapshots WHERE project_id = ? AND platform = ? AND url = ?"
    params: tuple = (project_id, platform, url)
    if source:
        sql += " AND source = ?"
        params += (source,)
    rows = await _fetch_all(sql + " ORDER BY id DESC LIMIT 1", params)
    if not rows:
        return None
    data = _loads(rows[0][0], {})
    data["synced_at"] = rows[0][1]
    return data


# ---------------------------------------------------------------------------
# Audits (one row per run; result_json holds the full report)
# ---------------------------------------------------------------------------

_AUDIT_COLS = ("id, project_id, status, range_days, range_start, range_end, task_id, overall_score, provisional, "
               "result_json, error, created_at, completed_at")


def _audit_row(r, *, with_result: bool = True) -> dict:
    row = {
        "id": r[0], "project_id": r[1], "status": r[2], "range_days": r[3], "range_start": r[4],
        "range_end": r[5], "task_id": r[6], "overall_score": r[7], "provisional": bool(r[8]),
        "error": r[10], "created_at": r[11], "completed_at": r[12],
    }
    if with_result:
        row["result"] = _loads(r[9], {})
    return row


async def create_audit(project_id: int, range_days: int, range_start: str, range_end: str) -> dict:
    row_id, _ = await _execute(
        "INSERT INTO sma_audits (project_id, range_days, range_start, range_end) VALUES (?, ?, ?, ?)",
        (project_id, range_days, range_start, range_end),
    )
    return await get_audit(row_id)


async def get_audit(audit_id: int) -> dict | None:
    rows = await _fetch_all(f"SELECT {_AUDIT_COLS} FROM sma_audits WHERE id = ?", (audit_id,))
    return _audit_row(rows[0]) if rows else None


async def update_audit(audit_id: int, **fields) -> None:
    allowed = {"status", "task_id", "overall_score", "provisional", "result", "error", "completed_at"}
    sets, params = [], []
    for key, value in fields.items():
        if key not in allowed:
            raise ValueError(f"Unknown audit field {key}")
        if key == "result":
            sets.append("result_json = ?")
            params.append(json.dumps(value, default=str))
        elif key == "provisional":
            sets.append("provisional = ?")
            params.append(1 if value else 0)
        elif key == "completed_at" and value == "now":
            sets.append("completed_at = datetime('now')")
        else:
            sets.append(f"{key} = ?")
            params.append(value)
    if sets:
        await _execute(f"UPDATE sma_audits SET {', '.join(sets)} WHERE id = ?", (*params, audit_id))


async def list_audits(project_id: int, limit: int = 20) -> list[dict]:
    rows = await _fetch_all(
        f"SELECT {_AUDIT_COLS} FROM sma_audits WHERE project_id = ? ORDER BY id DESC LIMIT ?", (project_id, limit),
    )
    return [_audit_row(r, with_result=False) for r in rows]


async def latest_completed_audit(project_id: int, *, before_id: int | None = None) -> dict | None:
    sql = f"SELECT {_AUDIT_COLS} FROM sma_audits WHERE project_id = ? AND status = 'completed'"
    params: tuple = (project_id,)
    if before_id is not None:
        sql += " AND id < ?"
        params += (before_id,)
    rows = await _fetch_all(sql + " ORDER BY id DESC LIMIT 1", params)
    return _audit_row(rows[0]) if rows else None


async def mark_stale_running(project_id: int) -> None:
    """Audits left 'running'/'queued' by a crashed worker are marked failed after an hour."""
    await _execute(
        """UPDATE sma_audits SET status = 'failed', error = 'Interrupted (the app restarted during the audit).'
           WHERE project_id = ? AND status IN ('queued', 'running') AND created_at < datetime('now', '-1 hour')""",
        (project_id,),
    )


# ---------------------------------------------------------------------------
# Competitors
# ---------------------------------------------------------------------------


def _competitor_row(r) -> dict:
    return {"id": r[0], "project_id": r[1], "platform": r[2], "url": r[3], "handle": r[4], "label": r[5], "created_at": r[6]}


async def list_competitors(project_id: int) -> list[dict]:
    rows = await _fetch_all(
        "SELECT id, project_id, platform, url, handle, label, created_at FROM sma_competitors WHERE project_id = ? ORDER BY id",
        (project_id,),
    )
    return [_competitor_row(r) for r in rows]


async def add_competitor(project_id: int, platform: str, url: str, handle: str, label: str) -> dict:
    row_id, _ = await _execute(
        "INSERT INTO sma_competitors (project_id, platform, url, handle, label) VALUES (?, ?, ?, ?, ?)",
        (project_id, platform, url, handle, label),
    )
    rows = await _fetch_all(
        "SELECT id, project_id, platform, url, handle, label, created_at FROM sma_competitors WHERE id = ?", (row_id,),
    )
    return _competitor_row(rows[0])


async def delete_competitor(project_id: int, competitor_id: int) -> bool:
    _, count = await _execute("DELETE FROM sma_competitors WHERE id = ? AND project_id = ?", (competitor_id, project_id))
    await _execute("DELETE FROM sma_snapshots WHERE competitor_id = ? AND project_id = ?", (competitor_id, project_id))
    return count > 0
