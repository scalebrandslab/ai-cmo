"""End-to-end audit service with fake fetchers and a fake AI (no network, throwaway DB)."""

import time

import pytest
import pytest_asyncio

from aicmo import llm, storage
from aicmo.sma import fetchers, report, service
from aicmo.storage import sma as store

DAY = 86400


def fake_snapshot(platform: str, url: str, *, followers=1000, n_posts=8) -> dict:
    snap = fetchers.empty_snapshot(platform, url, fetchers.handle_from_url(platform, url))
    now = time.time()
    snap.update(
        source="api", posts_available=True,
        account={"profile_fetched": True, "name": "Brand", "bio": "We help founders scale content " * 2,
                 "followers": followers, "total_posts": 400, "impressions": None, "reach": None,
                 "profile_visits": None, "has_link": True, "has_image": True},
        posts=[{"id": f"{platform}-{i}", "url": f"{url}/{i}", "text": f"podcast tips post {i}",
                "timestamp": now - (i * 3 + 1) * DAY, "format": "video" if i % 2 else "text",
                "likes": 10 + i, "comments": 2, "shares": 1, "impressions": None, "clicks": None}
               for i in range(n_posts)],
    )
    fetchers._mark(snap, "api", "followers", "likes", "comments", "shares")
    return snap


FAKE_AI = {
    "topics": [{"platform": "x", "topic": "Podcast tips", "posts": 8, "performance": "above average", "evidence": "top posts"}],
    "audience_relevance": {"x": {"score": 72, "rationale": "Topics match founders."},
                           "reddit": {"score": 60, "rationale": "Partly relevant."}},
    "strengths": ["Steady video posts"], "weaknesses": ["Few comments"],
    "content_suggestions": ["More video"], "engagement_suggestions": ["Ask questions"],
    "content_pillars": [{"name": "Podcast tips", "why": "Best performer", "example_post": "3 tips"}],
    "posting_schedule": [{"platform": "x", "posts_per_week": 5, "best_days": ["Tue"], "notes": ""}],
    "recommendations": [{"title": f"Rec {i}", "detail": "Do it", "evidence": "data", "impact": "high", "assumption": i == 4}
                        for i in range(5)],
    "plan_30_days": [{"week": w, "focus": "Focus", "actions": ["a"]} for w in range(1, 5)],
    "competitor_insights": [], "assumptions": ["Benchmarks are industry averages."],
}


@pytest_asyncio.fixture
async def project():
    pid = await storage.ensure_project(f"Brand{time.time_ns()}", f"https://brand{time.time_ns()}.example", "marketing")
    await storage.update_social_links(pid, {"x": "https://x.com/brand", "reddit": "https://www.reddit.com/r/brand"})
    return await storage.get_project(pid)


@pytest.fixture
def fake_apis(monkeypatch):
    calls = {"fetch": 0}

    async def fetch(platform, url, start_ts, end_ts, *, competitor=False):
        calls["fetch"] += 1
        return fake_snapshot(platform, url)

    async def chat_json(system, user, **kwargs):
        return FAKE_AI

    monkeypatch.setattr(fetchers, "fetch", fetch)
    monkeypatch.setattr(llm, "chat_json", chat_json)
    return calls


async def _run(project, force=False):
    audit = await store.create_audit(project["id"], 30, "", "")
    await service.run_audit(project, audit["id"], 30, force=force)
    return await store.get_audit(audit["id"])


@pytest.mark.asyncio
async def test_full_audit_completes_with_scores_and_recommendations(project, fake_apis):
    audit = await _run(project)
    assert audit["status"] == "completed"
    result = audit["result"]
    assert set(result["platforms"]) == {"x", "reddit"}
    assert result["missing_platforms"] == ["linkedin"]
    assert 0 <= audit["overall_score"] <= 100
    cats = result["scores"]["categories"]
    assert cats["audience_relevance"]["score"] == 66  # mean of AI 72 and 60
    assert len(result["ai"]["recommendations"]) == 5
    assert result["platforms"]["x"]["content"]["top_posts"]
    assert result["comparison"] is None  # first audit


@pytest.mark.asyncio
async def test_second_audit_uses_cache_and_compares(project, fake_apis):
    await _run(project)
    first_fetches = fake_apis["fetch"]
    second = await _run(project)
    assert fake_apis["fetch"] == first_fetches  # served from the snapshot cache
    assert second["result"]["platforms"]["x"]["from_cache"] is True
    assert second["result"]["comparison"]["score_delta"] == 0
    await _run(project, force=True)
    assert fake_apis["fetch"] == first_fetches + 2  # force refresh re-fetches both platforms


@pytest.mark.asyncio
async def test_unavailable_platform_is_not_scored_as_zero(project, monkeypatch):
    async def fetch(platform, url, start_ts, end_ts, *, competitor=False):
        if platform == "x":
            raise fetchers.FetchError("X isn't connected.", code="not_connected")
        return fake_snapshot(platform, url)

    async def chat_json(system, user, **kwargs):
        return FAKE_AI

    monkeypatch.setattr(fetchers, "fetch", fetch)
    monkeypatch.setattr(llm, "chat_json", chat_json)
    audit = await _run(project, force=True)
    x = audit["result"]["platforms"]["x"]
    assert x["source"] == "unavailable" and x["error_code"] == "not_connected"
    assert x["scores"]["overall"]["score"] is None
    assert audit["overall_score"] is not None  # Reddit still scored
    assert audit["provisional"] is True


@pytest.mark.asyncio
async def test_manual_numbers_used_when_api_unavailable(project, monkeypatch):
    async def fetch(platform, url, start_ts, end_ts, *, competitor=False):
        raise fetchers.FetchError("no access", code="permission")

    async def chat_json(system, user, **kwargs):
        raise llm.LLMNotConfigured()

    monkeypatch.setattr(fetchers, "fetch", fetch)
    monkeypatch.setattr(llm, "chat_json", chat_json)
    await service.save_manual(project, "x", {"followers": "2,500", "posts_per_week": "3", "avg_engagement": "40"})
    audit = await _run(project, force=True)
    x = audit["result"]["platforms"]["x"]
    assert x["source"] == "manual"
    assert x["account"]["followers"] == 2500
    assert x["consistency"]["avg_per_week"] == 3.0
    assert audit["result"]["ai"] is None and "AI provider" in audit["result"]["ai_error"]


@pytest.mark.asyncio
async def test_competitors_are_fetched_publicly(project, fake_apis):
    comp = await store.add_competitor(project["id"], "x", "https://x.com/rival", "rival", "Rival")
    audit = await _run(project, force=True)
    comps = audit["result"]["competitors"]
    assert comps[0]["id"] == comp["id"] and comps[0]["summary"]["posts_in_range"] > 0


@pytest.mark.asyncio
async def test_markdown_export_mentions_scores_and_sources(project, fake_apis):
    audit = await _run(project)
    md = report.to_markdown(audit, project)
    assert "Overall score" in md and "Top 5 recommendations" in md and "(assumption)" in md
    assert "<table>" in report.to_html(audit, project)


def test_platform_detection_and_handles():
    assert fetchers.detect_platform("https://twitter.com/brand") == "x"
    assert fetchers.detect_platform("https://www.linkedin.com/company/acme") == "linkedin"
    assert fetchers.detect_platform("https://example.com") is None
    assert fetchers.handle_from_url("reddit", "https://www.reddit.com/user/someone") == "u/someone"
    assert fetchers.handle_from_url("linkedin", "https://www.linkedin.com/company/acme/") == "acme"


def test_x_402_means_no_credits_with_friendly_message():
    err = fetchers._x_error(402, '{"detail":"credits depleted"}')
    assert err.code == "payment" and "credits" in str(err) and "{" not in str(err)
