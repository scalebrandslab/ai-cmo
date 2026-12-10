"""Social Media Audit API: validation, competitor limit, run queuing (no worker, no network)."""

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from aicmo import storage
from aicmo.web.app import app

client = TestClient(app)


@pytest.fixture
def project_id():
    async def make():
        pid = await storage.ensure_project(f"Api{time.time_ns()}", f"https://api{time.time_ns()}.example", "marketing")
        await storage.update_social_links(pid, {"x": "https://x.com/brand"})
        return pid
    return asyncio.run(make())


def test_overview_shape(project_id):
    r = client.get(f"/api/v1/projects/{project_id}/social-media-audit")
    assert r.status_code == 200
    body = r.json()
    assert body["accounts"] == {"x": "https://x.com/brand"}
    assert body["latest"] is None and body["limits"]["max_competitors"] == 5
    assert set(body["connections"]) == {"linkedin", "x", "reddit"}
    assert body["connections"]["linkedin"]["state"] == "not_configured"


def test_unknown_project_404():
    assert client.get("/api/v1/projects/999999/social-media-audit").status_code == 404


def test_competitor_validation_and_limit(project_id):
    base = f"/api/v1/projects/{project_id}/social-media-audit/competitors"
    assert client.post(base, json={"url": "not a url"}).status_code == 400
    assert client.post(base, json={"url": "https://example.com/brand"}).status_code == 400  # unsupported platform
    for i in range(5):
        r = client.post(base, json={"url": f"x.com/rival{i}"})  # scheme added automatically
        assert r.status_code == 201, r.text
        assert r.json()["competitor"]["platform"] == "x"
    assert client.post(base, json={"url": "https://x.com/rival0"}).status_code == 400  # limit reached
    comps = client.get(base).json()["competitors"]
    assert len(comps) == 5
    assert client.delete(f"{base}/{comps[0]['id']}").status_code == 200
    assert client.post(base, json={"url": "https://x.com/rival0"}).status_code == 201


def test_run_validates_range_and_queues(project_id):
    base = f"/api/v1/projects/{project_id}/social-media-audit/run"
    assert client.post(base, json={"range_days": 12}).status_code == 400
    r = client.post(base, json={"range_days": 30})
    assert r.status_code == 202
    body = r.json()
    assert body["audit"]["status"] == "queued" and body["task_id"]
    again = client.post(base, json={"range_days": 30}).json()
    assert again["already_running"] is True  # no duplicate audits


def test_run_requires_supported_links():
    async def make():
        return await storage.ensure_project(f"NoLinks{time.time_ns()}", f"https://n{time.time_ns()}.example", "x")
    pid = asyncio.run(make())
    r = client.post(f"/api/v1/projects/{pid}/social-media-audit/run", json={"range_days": 30})
    assert r.status_code == 400 and "LinkedIn, X or Reddit" in r.json()["error"]


def test_manual_entry_validation(project_id):
    base = f"/api/v1/projects/{project_id}/social-media-audit/manual"
    assert client.post(base, json={"platform": "linkedin", "metrics": {}}).status_code == 400  # no linkedin link
    r = client.post(base, json={"platform": "x", "metrics": {"followers": "1200", "posts_per_week": "2"}})
    assert r.status_code == 200 and r.json()["snapshot"]["source"] == "manual"


def test_linkedin_connect_needs_app_credentials():
    r = client.get("/api/v1/linkedin/connect")
    assert r.status_code == 400 and "Client ID" in r.json()["error"]


def test_linkedin_callback_rejects_bad_state():
    r = client.get("/api/v1/linkedin/callback?code=abc&state=forged", follow_redirects=False)
    assert r.status_code == 302 and "invalid_state" in r.headers["location"]


def test_settings_never_return_new_secrets():
    body = client.get("/api/v1/settings").json()
    assert "linkedin_app_configured" in body and "twitter_bearer_set" in body
    assert not any(k in body for k in ("LINKEDIN_CLIENT_SECRET", "linkedin_client_secret", "TWITTER_BEARER_TOKEN"))


def test_connections_endpoint_is_not_shadowed_by_audit_route():
    r = client.get("/api/v1/social-media-audit/connections")
    assert r.status_code == 200
    assert set(r.json()["connections"]) == {"linkedin", "x", "reddit"}
