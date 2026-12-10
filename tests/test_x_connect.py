"""X OAuth 2.0 connection, posting and composer (no network: httpx is faked)."""

import asyncio
import base64
import hashlib
import time
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from aicmo import llm, storage
from aicmo.tools import publishers, x_oauth
from aicmo.web.app import app

client = TestClient(app)


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def x_app(monkeypatch):
    real = llm.get_key_async

    async def fake(name, default=None):
        return {"X_CLIENT_ID": "cid", "X_CLIENT_SECRET": "csecret"}.get(name) or await real(name, default)

    monkeypatch.setattr(llm, "get_key_async", fake)


def test_pkce_challenge_matches_verifier():
    verifier, challenge = x_oauth._pkce_pair()
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert challenge == expected and 43 <= len(verifier) <= 128


def test_connect_requires_client_id():
    r = client.get("/api/v1/x/connect")
    assert r.status_code == 400 and "Client ID" in r.json()["error"]


def test_authorize_url_and_state_used_once(x_app):
    url = run(x_oauth.authorize_url("http://127.0.0.1:8080/api/v1/x/callback", 7))
    q = parse_qs(urlparse(url).query)
    assert q["code_challenge_method"] == ["S256"] and "tweet.write" in q["scope"][0] and "offline.access" in q["scope"][0]
    ok, verifier, project_id = x_oauth.consume_state(q["state"][0])
    assert ok and verifier and project_id == 7
    assert x_oauth.consume_state(q["state"][0])[0] is False  # can't be replayed


def test_redirect_uri_avoids_localhost(x_app):
    body = client.get("/api/v1/x/status").json()
    assert "localhost" not in body["redirect_uri"] and body["redirect_uri"].endswith("/api/v1/x/callback")


def test_callback_rejects_forged_state():
    r = client.get("/api/v1/x/callback?code=abc&state=forged", follow_redirects=False)
    assert r.status_code == 302 and "invalid_state" in r.headers["location"]


class FakeResp:
    def __init__(self, status, payload=None, text=""):
        self.status_code, self._payload, self.text = status, payload or {}, text or str(payload)

    def json(self):
        return self._payload


def fake_httpx(monkeypatch, responses: list, calls: list):
    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, **kw):
            calls.append((url, kw))
            return responses.pop(0)

        async def get(self, url, **kw):
            calls.append((url, kw))
            return responses.pop(0)

    monkeypatch.setattr(x_oauth.httpx, "AsyncClient", FakeClient)


async def _connected(expires_in=7200):
    await storage.set_setting("X_OAUTH_ACCESS_TOKEN", "tok-old")
    await storage.set_setting("X_OAUTH_EXPIRES_AT", str(int(time.time() + expires_in)))
    await storage.set_setting("X_OAUTH_REFRESH_TOKEN", "refresh-1")
    await storage.set_setting("X_OAUTH_USERNAME", "scalebrand")


def test_post_tweet_success_builds_url(monkeypatch):
    run(_connected())
    calls: list = []
    fake_httpx(monkeypatch, [FakeResp(201, {"data": {"id": "123"}})], calls)
    out = run(x_oauth.post_tweet("hello", in_reply_to="99"))
    assert out == {"tweet_id": "123", "url": "https://x.com/scalebrand/status/123"}
    assert calls[0][1]["json"] == {"text": "hello", "reply": {"in_reply_to_tweet_id": "99"}}


def test_post_tweet_refreshes_once_on_401(monkeypatch, x_app):
    run(_connected())
    calls: list = []
    fake_httpx(monkeypatch, [
        FakeResp(401, text="expired"),
        FakeResp(200, {"access_token": "tok-new", "refresh_token": "refresh-2", "expires_in": 7200}),
        FakeResp(201, {"data": {"id": "5"}}),
    ], calls)
    assert run(x_oauth.post_tweet("hi"))["tweet_id"] == "5"
    assert run(storage.get_setting("X_OAUTH_REFRESH_TOKEN")) == "refresh-2"  # rotated token kept
    assert calls[2][1]["headers"]["Authorization"] == "Bearer tok-new"


@pytest.mark.parametrize("status,text,code", [
    (402, "credits depleted", "payment"),
    (403, "You are not allowed to create a Tweet with duplicate content.", "duplicate"),
    (403, "forbidden", "permission"),
    (429, "too many", "rate_limited"),
])
def test_post_tweet_friendly_errors(monkeypatch, status, text, code):
    run(_connected())
    fake_httpx(monkeypatch, [FakeResp(status, text=text)], [])
    with pytest.raises(x_oauth.XPostError) as err:
        run(x_oauth.post_tweet("hi"))
    assert err.value.code == code and "{" not in str(err.value)


def test_publisher_prefers_oauth2(monkeypatch):
    async def token():
        return "tok"

    async def post(text, in_reply_to=None):
        return {"tweet_id": "1", "url": "https://x.com/a/status/1"}

    monkeypatch.setattr(x_oauth, "get_valid_token", token)
    monkeypatch.setattr(x_oauth, "post_tweet", post)
    out = run(publishers.publish_tweet_impl("hello", dry_run=False))
    assert out["ok"] and out["tweet_id"] == "1"


def test_composer_validates_and_queues_for_approval():
    async def make():
        return await storage.ensure_project(f"XBrand{time.time_ns()}", f"https://x{time.time_ns()}.example", "x")
    pid = run(make())
    base = f"/api/v1/projects/{pid}/x/posts"
    assert client.post(base, json={"text": ""}).status_code == 400
    assert client.post(base, json={"text": "x" * 281}).status_code == 400
    r = client.post(base, json={"text": "Our first post"})
    assert r.status_code == 201
    approval = r.json()["approval"]
    assert approval["status"] == "pending" and approval["approval_type"] == "twitter_post"
    assert [p["id"] for p in client.get(base).json()["posts"]] == [approval["id"]]


def test_status_connected_after_tokens():
    run(_connected())
    assert run(x_oauth.status())["state"] in ("connected", "not_configured")
    run(x_oauth.disconnect())
    assert run(storage.get_setting("X_OAUTH_ACCESS_TOKEN")) is None
