"""Social Media Audit API.

Audits run as background tasks (kind "social_media_audit"); the UI follows progress through the
existing /api/v1/tasks/{task_id}/events stream and polls the audit row for the result.
Nothing here publishes anything. Credentials are never returned.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from aicmo import storage
from aicmo.background import service as bg_service
from aicmo.sma import MAX_COMPETITORS, PLATFORMS, RANGE_DAYS_ALLOWED, fetchers, report, service
from aicmo.sma import linkedin as li_auth
from aicmo.storage import sma as store

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")


def _err(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


async def _body(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return {}
    return body if isinstance(body, dict) else {}


async def _project(project_id: int) -> dict | None:
    return await storage.get_project(project_id)


def normalize_profile_url(raw: str) -> str:
    url = (raw or "").strip()
    if url and not url.lower().startswith(("http://", "https://")):
        url = "https://" + url.lstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or " " in url:
        raise ValueError("Enter a valid profile URL, e.g. https://x.com/brand")
    return url.rstrip("/")


# ---------------------------------------------------------------------------
# Audits
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/social-media-audit")
async def get_overview(project_id: int):
    project = await _project(project_id)
    if not project:
        return _err("Project not found", 404)
    await store.mark_stale_running(project_id)
    history = await store.list_audits(project_id)
    latest = await store.latest_completed_audit(project_id)
    running = next((a for a in history if a["status"] in ("queued", "running")), None)
    last_failed = history[0] if history and history[0]["status"] == "failed" else None
    return JSONResponse({
        "latest": latest, "running": running, "last_failed": last_failed, "history": history,
        "accounts": service.audit_accounts(project),
        "unsupported_links": [p for p in (project.get("social_links") or {}) if p not in PLATFORMS],
        "competitors": await store.list_competitors(project_id),
        "connections": await service.connections(),
        "limits": {"max_competitors": MAX_COMPETITORS, "range_days": list(RANGE_DAYS_ALLOWED)},
    })


@router.post("/projects/{project_id}/social-media-audit/run")
async def run(project_id: int, request: Request):
    project = await _project(project_id)
    if not project:
        return _err("Project not found", 404)
    body = await _body(request)
    try:
        range_days = int(body.get("range_days") or 30)
    except (TypeError, ValueError):
        return _err("range_days must be a number")
    if range_days not in RANGE_DAYS_ALLOWED:
        return _err(f"range_days must be one of {list(RANGE_DAYS_ALLOWED)}")
    if not service.audit_accounts(project):
        return _err("Add a LinkedIn, X or Reddit link to this project first (Edit links in the header).")
    history = await store.list_audits(project_id, limit=1)
    if history and history[0]["status"] in ("queued", "running"):
        return JSONResponse({"audit": history[0], "task_id": history[0]["task_id"], "already_running": True})
    end = datetime.now(timezone.utc)
    audit = await store.create_audit(project_id, range_days, (end - timedelta(days=range_days)).isoformat(), end.isoformat())
    task = await bg_service.enqueue_task(
        kind="social_media_audit", project_id=project_id, max_attempts=1,
        payload={"audit_id": audit["id"], "project_id": project_id, "range_days": range_days,
                 "force": bool(body.get("force_refresh"))},
        dedupe_key=f"social_media_audit:{project_id}",
    )
    await store.update_audit(audit["id"], task_id=task["task_id"])
    return JSONResponse({"audit": await store.get_audit(audit["id"]), "task_id": task["task_id"]}, status_code=202)


# Must stay above /social-media-audit/{audit_id}, or "connections" is parsed as an audit id.
@router.get("/social-media-audit/connections")
async def get_connections():
    return JSONResponse({"connections": await service.connections()})


@router.get("/social-media-audit/{audit_id}")
async def get_audit(audit_id: int):
    audit = await store.get_audit(audit_id)
    return JSONResponse({"audit": audit}) if audit else _err("Audit not found", 404)


@router.get("/social-media-audit/{audit_id}/export")
async def export(audit_id: int, format: str = "md"):
    audit = await store.get_audit(audit_id)
    if not audit or audit["status"] != "completed":
        return _err("Completed audit not found", 404)
    project = await _project(audit["project_id"]) or {"brand_name": "Project"}
    stamp = (audit.get("completed_at") or "")[:10] or "audit"
    name = f"social-media-audit-{project.get('brand_name', 'project').lower().replace(' ', '-')}-{stamp}"
    if format == "json":
        return JSONResponse(audit, headers={"Content-Disposition": f'attachment; filename="{name}.json"'})
    if format == "pdf":
        try:
            pdf = await report.to_pdf(audit, project)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Audit PDF export failed")
            return _err(f"PDF export failed: {exc}. Try Markdown export instead.", 500)
        return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})
    if format == "md":
        return Response(report.to_markdown(audit, project), media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.md"'})
    return _err("format must be md, json or pdf")


# ---------------------------------------------------------------------------
# Manual numbers (platforms without API access)
# ---------------------------------------------------------------------------


@router.post("/projects/{project_id}/social-media-audit/manual")
async def manual(project_id: int, request: Request):
    project = await _project(project_id)
    if not project:
        return _err("Project not found", 404)
    body = await _body(request)
    try:
        snap = await service.save_manual(project, str(body.get("platform") or ""), body.get("metrics") or {})
    except ValueError as exc:
        return _err(str(exc))
    return JSONResponse({"snapshot": snap})


# ---------------------------------------------------------------------------
# Competitors (max 5, public data only)
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/social-media-audit/competitors")
async def list_competitors(project_id: int):
    return JSONResponse({"competitors": await store.list_competitors(project_id)})


@router.post("/projects/{project_id}/social-media-audit/competitors")
async def add_competitor(project_id: int, request: Request):
    if not await _project(project_id):
        return _err("Project not found", 404)
    body = await _body(request)
    try:
        url = normalize_profile_url(str(body.get("url") or ""))
    except ValueError as exc:
        return _err(str(exc))
    platform = fetchers.detect_platform(url)
    if platform not in PLATFORMS:
        return _err("Use a LinkedIn, X or Reddit profile URL.")
    existing = await store.list_competitors(project_id)
    if len(existing) >= MAX_COMPETITORS:
        return _err(f"You can track up to {MAX_COMPETITORS} competitors. Remove one first.")
    if any(c["url"].lower() == url.lower() for c in existing):
        return _err("That competitor is already added.")
    handle = fetchers.handle_from_url(platform, url)
    label = str(body.get("label") or "").strip()[:80] or handle
    competitor = await store.add_competitor(project_id, platform, url, handle, label)
    return JSONResponse({"competitor": competitor}, status_code=201)


@router.delete("/projects/{project_id}/social-media-audit/competitors/{competitor_id}")
async def delete_competitor(project_id: int, competitor_id: int):
    ok = await store.delete_competitor(project_id, competitor_id)
    return JSONResponse({"ok": True}) if ok else _err("Competitor not found", 404)


# ---------------------------------------------------------------------------
# Connections + LinkedIn OAuth
# ---------------------------------------------------------------------------


async def _redirect_uri(request: Request) -> str:
    configured = await li_auth._setting("LINKEDIN_REDIRECT_URI")
    return configured or str(request.url_for("linkedin_callback"))


@router.get("/linkedin/connect")
async def linkedin_connect(request: Request, project_id: int | None = None):
    try:
        url = await li_auth.authorize_url(await _redirect_uri(request), project_id)
    except ValueError as exc:
        return _err(str(exc))
    return JSONResponse({"url": url})


@router.get("/linkedin/callback", name="linkedin_callback")
async def linkedin_callback(request: Request, code: str = "", state: str = "", error: str = "", error_description: str = ""):
    valid, project_id = li_auth.consume_state(state)
    target = f"/projects/{project_id}/social" if project_id else "/workspace"
    if error:
        return RedirectResponse(f"{target}?linkedin=error&reason={error}", status_code=302)
    if not valid or not code:
        return RedirectResponse(f"{target}?linkedin=error&reason=invalid_state", status_code=302)
    try:
        await li_auth.exchange_code(code, await _redirect_uri(request))
    except Exception as exc:  # noqa: BLE001
        logger.warning("LinkedIn token exchange failed: %s", exc)
        return RedirectResponse(f"{target}?linkedin=error&reason=token_exchange", status_code=302)
    return RedirectResponse(f"{target}?linkedin=connected", status_code=302)


@router.post("/linkedin/disconnect")
async def linkedin_disconnect():
    await li_auth.disconnect()
    return JSONResponse({"ok": True})
