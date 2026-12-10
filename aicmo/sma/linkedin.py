"""LinkedIn OAuth 2.0 (authorization code flow) for the Social Media Audit.

Credentials: LINKEDIN_CLIENT_ID / LINKEDIN_CLIENT_SECRET (Settings or .env).
Tokens are stored in the settings table (never returned by any GET endpoint):
  LINKEDIN_ACCESS_TOKEN, LINKEDIN_TOKEN_EXPIRES_AT (epoch seconds),
  LINKEDIN_REFRESH_TOKEN, LINKEDIN_REFRESH_EXPIRES_AT (only if LinkedIn issues refresh tokens to the app).
Reading organisation analytics requires LinkedIn's Community Management API product.
"""

from __future__ import annotations

import secrets
import time
from urllib.parse import urlencode

import httpx

from aicmo import llm, storage

AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
DEFAULT_SCOPES = "r_organization_social rw_organization_admin"
# LinkedIn versions its REST API monthly (YYYYMM) and supports roughly the last 12 months.
DEFAULT_API_VERSION = "202611"

_STATE_TTL = 600
_pending_states: dict[str, tuple[float, int | None]] = {}


async def _setting(key: str) -> str | None:
    return await llm.get_key_async(key)


async def api_version() -> str:
    return (await _setting("LINKEDIN_API_VERSION")) or DEFAULT_API_VERSION


async def client_credentials() -> tuple[str | None, str | None]:
    return await _setting("LINKEDIN_CLIENT_ID"), await _setting("LINKEDIN_CLIENT_SECRET")


def new_state(project_id: int | None) -> str:
    now = time.time()
    for key, (created, _) in list(_pending_states.items()):
        if now - created > _STATE_TTL:
            _pending_states.pop(key, None)
    state = secrets.token_urlsafe(24)
    _pending_states[state] = (now, project_id)
    return state


def consume_state(state: str) -> tuple[bool, int | None]:
    entry = _pending_states.pop(state or "", None)
    if not entry or time.time() - entry[0] > _STATE_TTL:
        return False, None
    return True, entry[1]


async def authorize_url(redirect_uri: str, project_id: int | None) -> str:
    client_id, client_secret = await client_credentials()
    if not (client_id and client_secret):
        raise ValueError("Add your LinkedIn app's Client ID and Client Secret in Settings first.")
    scopes = (await _setting("LINKEDIN_SCOPES")) or DEFAULT_SCOPES
    return AUTH_URL + "?" + urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri,
        "state": new_state(project_id), "scope": scopes,
    })


async def _save_tokens(data: dict) -> None:
    now = time.time()
    await storage.set_setting("LINKEDIN_ACCESS_TOKEN", data["access_token"])
    await storage.set_setting("LINKEDIN_TOKEN_EXPIRES_AT", str(int(now + float(data.get("expires_in", 0)))))
    if data.get("refresh_token"):
        await storage.set_setting("LINKEDIN_REFRESH_TOKEN", data["refresh_token"])
        await storage.set_setting(
            "LINKEDIN_REFRESH_EXPIRES_AT", str(int(now + float(data.get("refresh_token_expires_in", 0))))
        )
    if data.get("scope"):
        await storage.set_setting("LINKEDIN_GRANTED_SCOPES", str(data["scope"]))


async def exchange_code(code: str, redirect_uri: str) -> None:
    client_id, client_secret = await client_credentials()
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(TOKEN_URL, data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
            "client_id": client_id, "client_secret": client_secret,
        })
    if r.status_code != 200:
        raise ValueError(f"LinkedIn rejected the sign-in ({r.status_code}). {r.text[:200]}")
    await _save_tokens(r.json())


async def _refresh() -> str | None:
    refresh_token = await storage.get_setting("LINKEDIN_REFRESH_TOKEN")
    refresh_expires = float(await storage.get_setting("LINKEDIN_REFRESH_EXPIRES_AT") or 0)
    if not refresh_token or refresh_expires < time.time():
        return None
    client_id, client_secret = await client_credentials()
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(TOKEN_URL, data={
            "grant_type": "refresh_token", "refresh_token": refresh_token,
            "client_id": client_id, "client_secret": client_secret,
        })
    if r.status_code != 200:
        return None
    await _save_tokens(r.json())
    return r.json()["access_token"]


async def get_valid_token() -> str | None:
    """Current access token, refreshed if expired and a refresh token exists; None if unusable."""
    token = await storage.get_setting("LINKEDIN_ACCESS_TOKEN")
    expires = float(await storage.get_setting("LINKEDIN_TOKEN_EXPIRES_AT") or 0)
    if token and expires > time.time() + 60:
        return token
    if token:
        return await _refresh()
    return None


async def disconnect() -> None:
    for key in ("LINKEDIN_ACCESS_TOKEN", "LINKEDIN_TOKEN_EXPIRES_AT", "LINKEDIN_REFRESH_TOKEN",
                "LINKEDIN_REFRESH_EXPIRES_AT", "LINKEDIN_GRANTED_SCOPES"):
        await storage.delete_setting(key)


async def status() -> dict:
    client_id, client_secret = await client_credentials()
    token = await storage.get_setting("LINKEDIN_ACCESS_TOKEN")
    expires = float(await storage.get_setting("LINKEDIN_TOKEN_EXPIRES_AT") or 0)
    refresh_ok = float(await storage.get_setting("LINKEDIN_REFRESH_EXPIRES_AT") or 0) > time.time()
    if not (client_id and client_secret):
        state = "not_configured"
    elif not token:
        state = "not_connected"
    elif expires <= time.time() and not refresh_ok:
        state = "expired"
    else:
        state = "connected"
    return {
        "state": state,
        "expires_at": int(expires) if token else None,
        "days_left": max(0, int((expires - time.time()) // 86400)) if token and expires else None,
        "scopes": await storage.get_setting("LINKEDIN_GRANTED_SCOPES"),
    }
