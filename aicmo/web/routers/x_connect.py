"""X (Twitter) OAuth 2.0 connection + post composer.

Posts never go out directly from here: the composer creates a pending "twitter_post" approval,
which publishes only when a person approves it on Review & Publish (and Auto Publish is on).
"""

from __future__ import annotations

import logging
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse

from aicmo import llm, storage
from aicmo.services.approval_service import create_approval
from aicmo.tools import x_oauth

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")

MAX_LEN = 280


def _err(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


async def _body(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return {}
    return body if isinstance(body, dict) else {}


async def redirect_uri(request: Request) -> str:
    """X rejects 'localhost' in callback URLs, so local installs use 127.0.0.1."""
    configured = await llm.get_key_async("X_REDIRECT_URI")
    if configured:
        return configured
    return str(request.url_for("x_callback")).replace("://localhost", "://127.0.0.1")


# ---------------------------------------------------------------------------
# Connection
# ---------------------------------------------------------------------------


@router.get("/x/status")
async def get_status(request: Request):
    return JSONResponse({**await x_oauth.status(), "redirect_uri": await redirect_uri(request)})


@router.get("/x/connect")
async def connect(request: Request, project_id: int | None = None):
    try:
        url = await x_oauth.authorize_url(await redirect_uri(request), project_id)
    except ValueError as exc:
        return _err(str(exc))
    return JSONResponse({"url": url})


@router.get("/x/callback", name="x_callback")
async def callback(request: Request, code: str = "", state: str = "", error: str = ""):
    valid, verifier, project_id = x_oauth.consume_state(state)
    target = f"/projects/{project_id}/replies" if project_id else "/workspace"
    if error:
        return RedirectResponse(f"{target}?x=error&reason={quote(error)}", status_code=302)
    if not valid or not code:
        return RedirectResponse(f"{target}?x=error&reason=invalid_state", status_code=302)
    try:
        await x_oauth.exchange_code(code, verifier, await redirect_uri(request))
    except Exception as exc:  # noqa: BLE001
        logger.warning("X token exchange failed: %s", exc)
        return RedirectResponse(f"{target}?x=error&reason=token_exchange", status_code=302)
    return RedirectResponse(f"{target}?x=connected", status_code=302)


@router.post("/x/disconnect")
async def disconnect():
    await x_oauth.disconnect()
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------------------
# Composer (creates pending approvals; never posts directly)
# ---------------------------------------------------------------------------


@router.get("/projects/{project_id}/x/posts")
async def list_posts(project_id: int):
    rows = [a for a in await storage.list_approvals(limit=500)
            if a.get("project_id") == project_id and a.get("approval_type") == "twitter_post"]
    return JSONResponse({"posts": rows})


@router.post("/projects/{project_id}/x/posts")
async def queue_post(project_id: int, request: Request):
    if not await storage.get_project(project_id):
        return _err("Project not found", 404)
    text = str((await _body(request)).get("text") or "").strip()
    if not text:
        return _err("Write something to post.")
    if len(text) > MAX_LEN:
        return _err(f"X posts can be at most {MAX_LEN} characters (this one is {len(text)}).")
    approval = await create_approval(project_id, "twitter_post", {"text": text}, title=text[:80],
                                     target_label="X post", agent_name="X Composer")
    return JSONResponse({"approval": approval}, status_code=201)


_DRAFT_SYSTEM = f"""You write posts for X (Twitter) for a brand's own account.
Audience: business owners and founders who haven't yet realised that podcasts and short-form video
can grow their business. Voice: confident operator, plain words, no hype, no hashtag spam (0-1 hashtag),
no emojis unless natural. Each post must stand alone, open with a strong first line, and be at most {MAX_LEN}
characters. Never invent statistics; if you mention a number, keep it general or clearly an example.
Return JSON: {{"posts": ["<post 1>", "<post 2>", "<post 3>"]}} — three different angles on the topic."""


@router.post("/projects/{project_id}/x/draft")
async def draft(project_id: int, request: Request):
    project = await storage.get_project(project_id)
    if not project:
        return _err("Project not found", 404)
    topic = str((await _body(request)).get("topic") or "").strip()[:300]
    if not topic:
        return _err("Give a topic to write about.")
    brand = f"{project.get('brand_name')} ({project.get('url')})"
    try:
        raw = await llm.chat_json(_DRAFT_SYSTEM, f"Brand: {brand}\nTopic: {topic}", temperature=0.7)
    except llm.LLMNotConfigured:
        return _err("Add an AI provider key in Settings to draft posts.")
    except Exception as exc:  # noqa: BLE001
        if getattr(exc, "status_code", None) == 429:
            return _err("The AI provider is rate-limiting requests. Try again in a minute.", 429)
        logger.warning("X draft failed: %s", exc)
        return _err(f"Couldn't draft posts: {exc}", 500)
    posts = [str(p).strip() for p in (raw.get("posts") if isinstance(raw, dict) else []) or [] if str(p).strip()]
    return JSONResponse({"posts": [p[:MAX_LEN] for p in posts][:3]})
