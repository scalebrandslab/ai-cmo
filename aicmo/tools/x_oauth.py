"""X (Twitter) OAuth 2.0 user connection: Authorization Code + PKCE, token refresh, and posting.

Why: X apps created on or after 2026-12-01 can't use OAuth 1.0a user keys, so posting needs an
OAuth 2.0 user token. The user connects once ("Connect X"); tokens refresh automatically.

Credentials (Settings or .env): X_CLIENT_ID, X_CLIENT_SECRET (from the X app's "User authentication
settings"; the secret is only issued to confidential "Web app" clients).
Stored in the settings table, never returned by any GET endpoint:
  X_OAUTH_ACCESS_TOKEN, X_OAUTH_EXPIRES_AT (epoch), X_OAUTH_REFRESH_TOKEN, X_OAUTH_USERNAME, X_OAUTH_SCOPES.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import secrets
import time
from urllib.parse import urlencode

import httpx

from aicmo import llm, storage

AUTH_URL = "https://x.com/i/oauth2/authorize"
TOKEN_URL = "https://api.x.com/2/oauth2/token"
API = "https://api.x.com/2"
SCOPES = "tweet.read tweet.write users.read offline.access"

_STATE_TTL = 600
_pending: dict[str, tuple[float, str, int | None]] = {}  # state -> (created, code_verifier, project_id)
_refresh_lock = asyncio.Lock()


class XPostError(RuntimeError):
    def __init__(self, message: str, *, code: str = "error") -> None:
        super().__init__(message)
        self.code = code  # not_connected | expired | payment | permission | duplicate | rate_limited | error


async def client_credentials() -> tuple[str | None, str | None]:
    return await llm.get_key_async("X_CLIENT_ID"), await llm.get_key_async("X_CLIENT_SECRET")


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


async def authorize_url(redirect_uri: str, project_id: int | None) -> str:
    client_id, _ = await client_credentials()
    if not client_id:
        raise ValueError("Add your X app's OAuth 2.0 Client ID (and Client Secret) in Settings → Twitter / X first.")
    now = time.time()
    for key, entry in list(_pending.items()):
        if now - entry[0] > _STATE_TTL:
            _pending.pop(key, None)
    state = secrets.token_urlsafe(24)
    verifier, challenge = _pkce_pair()
    _pending[state] = (now, verifier, project_id)
    return AUTH_URL + "?" + urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri, "scope": SCOPES,
        "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
    })


def consume_state(state: str) -> tuple[bool, str, int | None]:
    entry = _pending.pop(state or "", None)
    if not entry or time.time() - entry[0] > _STATE_TTL:
        return False, "", None
    return True, entry[1], entry[2]


async def _token_request(data: dict) -> dict:
    client_id, client_secret = await client_credentials()
    data = {**data, "client_id": client_id}
    auth = (client_id, client_secret) if client_secret else None  # confidential clients use Basic auth
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(TOKEN_URL, data=data, auth=auth)
    if r.status_code != 200:
        raise ValueError(f"X rejected the token request ({r.status_code}): {r.text[:200]}")
    return r.json()


async def _save_tokens(data: dict) -> None:
    await storage.set_setting("X_OAUTH_ACCESS_TOKEN", data["access_token"])
    await storage.set_setting("X_OAUTH_EXPIRES_AT", str(int(time.time() + float(data.get("expires_in", 7200)))))
    if data.get("refresh_token"):  # X rotates refresh tokens: always keep the newest
        await storage.set_setting("X_OAUTH_REFRESH_TOKEN", data["refresh_token"])
    if data.get("scope"):
        await storage.set_setting("X_OAUTH_SCOPES", str(data["scope"]))


async def exchange_code(code: str, verifier: str, redirect_uri: str) -> None:
    data = await _token_request({"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
                                 "code_verifier": verifier})
    await _save_tokens(data)
    try:  # best effort: show which account is connected
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {data['access_token']}"})
        if r.status_code == 200:
            await storage.set_setting("X_OAUTH_USERNAME", r.json().get("data", {}).get("username", ""))
    except Exception:  # noqa: BLE001
        pass


async def _refresh() -> str | None:
    async with _refresh_lock:
        token = await storage.get_setting("X_OAUTH_ACCESS_TOKEN")
        if token and float(await storage.get_setting("X_OAUTH_EXPIRES_AT") or 0) > time.time() + 60:
            return token  # another request refreshed it while we waited
        refresh_token = await storage.get_setting("X_OAUTH_REFRESH_TOKEN")
        if not refresh_token:
            return None
        try:
            data = await _token_request({"grant_type": "refresh_token", "refresh_token": refresh_token})
        except ValueError:
            return None
        await _save_tokens(data)
        return data["access_token"]


async def get_valid_token() -> str | None:
    token = await storage.get_setting("X_OAUTH_ACCESS_TOKEN")
    if not token:
        return None
    if float(await storage.get_setting("X_OAUTH_EXPIRES_AT") or 0) > time.time() + 60:
        return token
    return await _refresh()


async def disconnect() -> None:
    for key in ("X_OAUTH_ACCESS_TOKEN", "X_OAUTH_EXPIRES_AT", "X_OAUTH_REFRESH_TOKEN", "X_OAUTH_USERNAME", "X_OAUTH_SCOPES"):
        await storage.delete_setting(key)


async def status() -> dict:
    client_id, _ = await client_credentials()
    has_token = bool(await storage.get_setting("X_OAUTH_ACCESS_TOKEN"))
    has_refresh = bool(await storage.get_setting("X_OAUTH_REFRESH_TOKEN"))
    if not client_id:
        state = "not_configured"
    elif not has_token:
        state = "not_connected"
    elif not has_refresh and float(await storage.get_setting("X_OAUTH_EXPIRES_AT") or 0) <= time.time():
        state = "expired"
    else:
        state = "connected"
    return {"state": state, "username": await storage.get_setting("X_OAUTH_USERNAME") or None,
            "scopes": await storage.get_setting("X_OAUTH_SCOPES")}


def _post_error(status_code: int, body: str) -> XPostError:
    low = body.lower()
    if status_code == 401:
        return XPostError("X connection expired. Click 'Connect X' again.", code="expired")
    if status_code == 402:
        return XPostError("X says your developer account has no API credits. Add credits at console.x.com → Billing.",
                          code="payment")
    if status_code == 403 and "duplicate" in low:
        return XPostError("X rejected this as a duplicate of an earlier post. Change the wording and try again.",
                          code="duplicate")
    if status_code == 403:
        return XPostError("X refused to post. Check the X app's permissions are 'Read and write', then reconnect X.",
                          code="permission")
    if status_code == 429:
        return XPostError("X rate limit reached. Try again later.", code="rate_limited")
    return XPostError(f"X API error {status_code}: {body[:200]}")


async def post_tweet(text: str, *, in_reply_to: str | None = None) -> dict:
    """Post as the connected account. Retries once after a refresh if the token was rejected."""
    payload: dict = {"text": text}
    if in_reply_to:
        payload["reply"] = {"in_reply_to_tweet_id": str(in_reply_to)}
    token = await get_valid_token()
    if not token:
        raise XPostError("X isn't connected. Click 'Connect X' (Reddit & X Replies page or Settings).", code="not_connected")
    for attempt in range(2):
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.post(f"{API}/tweets", json=payload, headers={"Authorization": f"Bearer {token}"})
        if r.status_code in (200, 201):
            tweet_id = r.json().get("data", {}).get("id")
            username = await storage.get_setting("X_OAUTH_USERNAME")
            url = f"https://x.com/{username}/status/{tweet_id}" if username else f"https://x.com/i/status/{tweet_id}"
            return {"tweet_id": tweet_id, "url": url}
        if r.status_code == 401 and attempt == 0:
            await storage.set_setting("X_OAUTH_EXPIRES_AT", "0")
            token = await _refresh()
            if token:
                continue
        raise _post_error(r.status_code, r.text)
    raise XPostError("X posting failed.")
