"""Growth API: social audit, reply drafts, LinkedIn, blogs, clients + ICP audits.

Nothing in this router publishes content. Reply drafts become pending approvals that the
user reviews on the Review & Publish page.
"""

from __future__ import annotations

import logging
from functools import wraps
from urllib.parse import urlparse

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from aicmo import llm, storage
from aicmo.services import growth_service as growth
from aicmo.storage import growth as gstore
from aicmo.storage.projects import SOCIAL_PLATFORMS

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")

BLOG_STATUSES = {"draft", "approved", "published"}


def _err(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def _provider_error(exc: Exception) -> tuple[str, int] | None:
    """Plain-language message for common AI-provider failures (rate limit, bad key, outage)."""
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    if status == 429:
        return ("The AI provider is limiting requests right now (free plans have per-minute and daily limits). "
                "Wait a minute and try again, or switch to a paid key in Settings.", 429)
    if status in (401, 403):
        return "The AI provider rejected the API key. Check the key in Settings.", 400
    if status in (500, 502, 503, 504):
        return "The AI provider is busy or unavailable right now. Please try again in a moment.", 503
    return None


def handle_errors(fn):
    """Turn missing-key / validation problems into clean 400s instead of stack traces."""

    @wraps(fn)
    async def wrapper(*args, **kwargs):
        try:
            return await fn(*args, **kwargs)
        except llm.LLMNotConfigured as exc:
            return _err(str(exc), 400)
        except ValueError as exc:
            return _err(str(exc), 400)
        except Exception as exc:  # surface the reason in the UI
            logger.exception("Growth endpoint failed")
            friendly = _provider_error(exc)
            if friendly:
                return _err(*friendly)
            return _err(f"Something went wrong: {exc}", 500)

    return wrapper


async def _body(request: Request) -> dict:
    try:
        data = await request.json()
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _valid_url(url: str) -> bool:
    parsed = urlparse(url or "")
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


# ---------------------------------------------------------------------------
# Social audit (projects and clients share the same logic)
# ---------------------------------------------------------------------------


async def _owner(kind: str, owner_id: int) -> tuple[dict | None, dict | None]:
    if kind == "projects":
        return await storage.get_project(owner_id), None
    return None, await gstore.get_client(owner_id)


@router.get("/{kind}/{owner_id}/social-audit")
@handle_errors
async def get_social_audit(kind: str, owner_id: int):
    if kind not in ("projects", "clients"):
        return _err("Not found", 404)
    project, client = await _owner(kind, owner_id)
    if not (project or client):
        return _err("Not found", 404)
    key = {"project_id": owner_id} if project else {"client_id": owner_id}
    return JSONResponse({"audits": await gstore.latest_social_audits(**key)})


@router.post("/{kind}/{owner_id}/social-audit/run")
@handle_errors
async def run_social_audit(kind: str, owner_id: int):
    if kind not in ("projects", "clients"):
        return _err("Not found", 404)
    project, client = await _owner(kind, owner_id)
    if not (project or client):
        return _err("Not found", 404)
    if not (project or client).get("social_links"):
        return _err("Add at least one social link first.")
    return JSONResponse({"audits": await growth.run_social_audit(project=project, client=client)})


@router.post("/{kind}/{owner_id}/social-audit/manual")
@handle_errors
async def manual_social_audit(kind: str, owner_id: int, request: Request):
    if kind not in ("projects", "clients"):
        return _err("Not found", 404)
    project, client = await _owner(kind, owner_id)
    if not (project or client):
        return _err("Not found", 404)
    body = await _body(request)
    platform = body.get("platform")
    if platform not in SOCIAL_PLATFORMS:
        return _err("Unknown platform")
    if not isinstance(body.get("metrics"), dict):
        return _err("metrics must be an object")
    audit = await growth.save_manual_audit(platform, body["metrics"], project=project, client=client)
    return JSONResponse({"audit": audit})


# ---------------------------------------------------------------------------
# Reddit & X reply drafts
# ---------------------------------------------------------------------------


@router.post("/projects/{project_id}/replies/find")
@handle_errors
async def find_replies(project_id: int, request: Request):
    project = await storage.get_project(project_id)
    if not project:
        return _err("Not found", 404)
    body = await _body(request)
    limit = max(1, min(int(body.get("limit") or 8), 15))
    return JSONResponse(await growth.find_reply_opportunities(project, limit=limit))


@router.get("/projects/{project_id}/replies")
@handle_errors
async def list_replies(project_id: int):
    approvals = [
        a for a in await storage.list_approvals(limit=500)
        if a.get("project_id") == project_id and a.get("approval_type") in ("reddit_reply", "twitter_reply")
    ]
    return JSONResponse({"replies": approvals})


# ---------------------------------------------------------------------------
# LinkedIn
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/linkedin")
@handle_errors
async def get_linkedin(project_id: int):
    return JSONResponse({
        "topics": await gstore.list_linkedin_topics(project_id),
        "posts": await gstore.list_content_items(project_id, "linkedin"),
    })


@router.post("/projects/{project_id}/linkedin/topics")
@handle_errors
async def create_linkedin_topics(project_id: int, request: Request):
    project = await storage.get_project(project_id)
    if not project:
        return _err("Not found", 404)
    weeks = max(1, min(int((await _body(request)).get("weeks") or 8), 12))
    return JSONResponse({"topics": await growth.generate_linkedin_topics(project, weeks=weeks)})


@router.post("/projects/{project_id}/linkedin/generate")
@handle_errors
async def create_linkedin_post(project_id: int, request: Request):
    project = await storage.get_project(project_id)
    if not project:
        return _err("Not found", 404)
    body = await _body(request)
    topic_id = body.get("topic_id")
    item = await growth.generate_linkedin_post(
        project, topic_id=int(topic_id) if topic_id else None, custom_topic=str(body.get("topic") or ""),
    )
    return JSONResponse({"post": item}, status_code=201)


@router.get("/content/{item_id}/carousel.pdf")
@handle_errors
async def download_carousel(item_id: int):
    item = await gstore.get_content_item(item_id)
    if not item or item["kind"] != "linkedin":
        return _err("Not found", 404)
    project = await storage.get_project(item["project_id"])
    pdf = await growth.carousel_pdf(item, project or {"brand_name": "", "social_links": {}})
    slug = "".join(c if c.isalnum() else "-" for c in item["title"].lower()).strip("-")[:60] or "carousel"
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="carousel-{slug}.pdf"'})


# ---------------------------------------------------------------------------
# Blogs and shared content editing
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/blogs")
@handle_errors
async def list_blogs(project_id: int):
    return JSONResponse({"blogs": await gstore.list_content_items(project_id, "blog")})


@router.post("/projects/{project_id}/blogs")
@handle_errors
async def create_blog(project_id: int, request: Request):
    project = await storage.get_project(project_id)
    if not project:
        return _err("Not found", 404)
    body = await _body(request)
    topic = str(body.get("topic") or "").strip()
    if not topic:
        return _err("topic is required")
    item = await growth.generate_blog(project, topic, str(body.get("keywords") or ""))
    return JSONResponse({"blog": item}, status_code=201)


@router.patch("/content/{item_id}")
@handle_errors
async def update_content(item_id: int, request: Request):
    item = await gstore.get_content_item(item_id)
    if not item:
        return _err("Not found", 404)
    body = await _body(request)
    status = body.get("status")
    published_url = body.get("published_url")
    if status is not None and status not in BLOG_STATUSES:
        return _err("status must be draft, approved or published")
    if published_url is not None:
        published_url = str(published_url).strip()
        if published_url and not _valid_url(published_url):
            return _err("published_url must be a full http(s) link")
        if published_url and status is None:
            status = "published"
    if status == "published" and not (published_url or item["published_url"]):
        return _err("Add the published link to mark this as published")
    updated = await gstore.update_content_item(
        item_id, title=body.get("title"), body=body.get("body"), status=status, published_url=published_url,
    )
    return JSONResponse({"item": updated})


@router.delete("/content/{item_id}")
@handle_errors
async def delete_content(item_id: int):
    if not await gstore.delete_content_item(item_id):
        return _err("Not found", 404)
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------------------
# Clients + ICP audit
# ---------------------------------------------------------------------------


@router.get("/clients")
@handle_errors
async def list_clients():
    return JSONResponse({"clients": await gstore.list_clients()})


@router.post("/clients")
@handle_errors
async def create_client(request: Request):
    from aicmo.tools.social_links import _normalize_site_url, discover_social_links, merge_social_links

    body = await _body(request)
    url = _normalize_site_url(str(body.get("url") or ""))
    if not _valid_url(url):
        return _err("A valid website URL is required")
    name = str(body.get("name") or "").strip() or (urlparse(url).hostname or url).removeprefix("www.").split(".")[0].capitalize()
    manual = body.get("social_links") if isinstance(body.get("social_links"), dict) else {}
    links = merge_social_links(manual, await discover_social_links(url))
    client = await gstore.create_client(name, url, links)
    return JSONResponse({"client": client}, status_code=201)


@router.get("/clients/{client_id}")
@handle_errors
async def get_client(client_id: int):
    client = await gstore.get_client(client_id)
    return JSONResponse({"client": client}) if client else _err("Not found", 404)


@router.put("/clients/{client_id}/social-links")
@handle_errors
async def update_client_links(client_id: int, request: Request):
    from aicmo.storage.projects import _parse_social
    import json

    links = (await _body(request)).get("social_links")
    if not isinstance(links, dict):
        return _err("social_links must be an object")
    clean = _parse_social(json.dumps({k: (v or "").strip() for k, v in links.items() if isinstance(v, str)}))
    client = await gstore.update_client(client_id, social_links=clean)
    return JSONResponse({"client": client}) if client else _err("Not found", 404)


@router.delete("/clients/{client_id}")
@handle_errors
async def delete_client(client_id: int):
    return JSONResponse({"ok": True}) if await gstore.delete_client(client_id) else _err("Not found", 404)


@router.post("/clients/{client_id}/icp-audit")
@handle_errors
async def icp_audit(client_id: int, request: Request):
    client = await gstore.get_client(client_id)
    if not client:
        return _err("Not found", 404)
    notes = str((await _body(request)).get("content_notes") or "")
    return JSONResponse({"client": await growth.run_icp_audit(client, notes)})
