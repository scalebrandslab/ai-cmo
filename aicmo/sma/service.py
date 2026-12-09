"""Social Media Audit orchestration.

run_audit():
  1. Load each linked LinkedIn / X / Reddit account: cached snapshot (< CACHE_HOURS old and covering the
     requested range) unless force_refresh, otherwise fetch via the official API. If the API is
     unavailable, fall back to numbers the user entered manually; otherwise mark the account unavailable.
  2. Fetch up to 5 competitor profiles (public data only).
  3. Pure analysis per platform (metrics.py).
  4. One AI call grounded in the collected numbers: topics, audience relevance, competitor themes,
     recommendations, 30-day plan and the assumptions it made.
  5. Score (scoring.py), compare with the previous completed audit, persist.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from aicmo import llm
from aicmo.sma import MAX_COMPETITORS, PLATFORMS, RANGE_DAYS_ALLOWED, fetchers, metrics, scoring
from aicmo.sma import linkedin as li_auth
from aicmo.storage import sma as store

logger = logging.getLogger(__name__)

CACHE_HOURS = 6
Emit = Callable[[str, str], Awaitable[None]]


async def _noop_emit(phase: str, summary: str) -> None:  # pragma: no cover - default callback
    return None


def _parse_dt(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def audit_accounts(project: dict) -> dict[str, str]:
    links = project.get("social_links") or {}
    return {p: links[p] for p in PLATFORMS if links.get(p)}


# ---------------------------------------------------------------------------
# Connections
# ---------------------------------------------------------------------------


async def connections() -> dict[str, dict]:
    from aicmo.tools.social_audit import _reddit_oauth_token

    x = await fetchers.x_credentials()
    li = await li_auth.status()
    try:
        reddit_api = bool(await _reddit_oauth_token())
    except Exception:  # noqa: BLE001 - bad credentials shouldn't break the status call
        reddit_api = False
    x_user = fetchers._has_user_keys(x)
    return {
        "linkedin": {
            "state": li["state"], "method": "OAuth (Community Management API)",
            "expires_at": li["expires_at"], "days_left": li["days_left"],
            "detail": {
                "not_configured": "Add your LinkedIn app's Client ID and Secret in Settings, then connect.",
                "not_connected": "Click 'Connect LinkedIn' (you must be an admin of the company page).",
                "expired": "The LinkedIn connection expired. Reconnect to refresh data.",
                "connected": f"Connected · expires in {li['days_left']} day(s)." if li["days_left"] is not None else "Connected.",
            }[li["state"]],
        },
        "x": {
            "state": "connected" if (x_user or x.get("bearer")) else "not_connected",
            "method": "User keys (incl. own-account metrics)" if x_user else "Bearer token (public metrics)" if x.get("bearer") else None,
            "detail": "Connected." if (x_user or x.get("bearer")) else
            "Add an X bearer token or the X API keys in Settings. Reads need a paid X API tier.",
        },
        "reddit": {
            "state": "connected" if reddit_api else "public",
            "method": "Official API (app-only OAuth)" if reddit_api else "Public endpoints (may be blocked)",
            "detail": "Connected." if reddit_api else
            "Works without keys when Reddit allows it. Add Reddit Client ID/Secret in Settings for reliable access.",
        },
    }


# ---------------------------------------------------------------------------
# Snapshots (cache + fetch + manual fallback)
# ---------------------------------------------------------------------------


async def get_snapshot(project_id: int, platform: str, url: str, start_ts: float, end_ts: float, *,
                       force: bool = False, competitor_id: int | None = None) -> dict:
    now = time.time()
    if not force:
        cached = await store.latest_snapshot(project_id, platform, url)
        synced = _parse_dt((cached or {}).get("synced_at"))
        if (cached and cached.get("source") in ("api", "public") and synced and now - synced < CACHE_HOURS * 3600
                and (cached.get("range_start_ts") or now) <= start_ts + 3600):
            cached["from_cache"] = True
            return cached
    try:
        snap = await fetchers.fetch(platform, url, start_ts, end_ts, competitor=competitor_id is not None)
        snap["range_start_ts"] = start_ts
        snap["synced_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        await store.save_snapshot(project_id, platform, url, snap, competitor_id=competitor_id)
        return snap
    except fetchers.FetchError as exc:
        error, code = str(exc), exc.code
    except Exception as exc:  # noqa: BLE001 - unexpected API shapes shouldn't fail the whole audit
        logger.warning("Fetching %s %s failed: %s", platform, url, exc)
        error, code = f"Couldn't fetch {platform} data: {exc}", "error"
    if competitor_id is None:
        manual = await store.latest_snapshot(project_id, platform, url, source="manual")
        if manual:
            manual["errors"] = [*manual.get("errors", []), f"API unavailable ({error}) — using your manual numbers."]
            manual["error_code"] = code
            return manual
    snap = fetchers.empty_snapshot(platform, url, fetchers.handle_from_url(platform, url))
    snap["errors"], snap["error_code"] = [error], code
    return snap


async def save_manual(project: dict, platform: str, raw: dict) -> dict:
    if platform not in PLATFORMS:
        raise ValueError(f"Unsupported platform '{platform}'.")
    url = audit_accounts(project).get(platform)
    if not url:
        raise ValueError(f"Add a {platform} link to this project first.")
    snap = fetchers.manual_snapshot(platform, url, raw)
    await store.save_snapshot(project["id"], platform, url, snap)
    return snap


# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------


def analyze_snapshot(snapshot: dict, start_ts: float, end_ts: float) -> dict:
    platform = snapshot["platform"]
    followers = (snapshot.get("account") or {}).get("followers")
    dated = [p for p in snapshot.get("posts") or [] if p.get("timestamp") is not None]
    posts = metrics.filter_posts(dated, start_ts, end_ts) if dated else list(snapshot.get("posts") or [])
    content = metrics.analyze_content(posts, followers)
    engagement = metrics.analyze_engagement(posts, followers, start_ts, end_ts)
    consistency = metrics.analyze_consistency(posts, start_ts, end_ts, platform) if snapshot.get("posts_available") else None
    manual = snapshot.get("manual") or {}
    if consistency is None and manual.get("posts_per_week") is not None:
        consistency = {
            "total_posts": manual.get("posts_last_30d"), "range_days": 30,
            "avg_per_week": manual["posts_per_week"],
            "recommended_per_week": metrics.RECOMMENDED_PER_WEEK.get(platform, 3.0),
            "frequency_label": "entered manually", "longest_gap_days": None, "gaps": [], "regularity": None,
            "active_weeks": None, "weeks_in_range": None, "by_weekday": {}, "manual": True,
        }
    return {"content": content, "engagement": engagement, "consistency": consistency, "posts_in_range": len(posts)}


def _post_brief(p: dict) -> str:
    stats = ", ".join(f"{k}={p[k]}" for k in ("likes", "comments", "shares", "impressions") if p.get(k) is not None)
    return f"[{p.get('format')}, {p.get('date', '')[:10]}] {(p.get('text') or '').replace(chr(10), ' ')[:220]} ({stats})"


_AI_SYSTEM = """You are a senior social media strategist writing a data-driven audit.
Use ONLY the data provided. Every claim must trace back to a number or post in the input.
When you go beyond the data (e.g. industry norms), put that statement in "assumptions" and set
"assumption": true on any recommendation that relies on it. Never invent metrics.
Competitor data is public only: never claim access to their private analytics.
Write for a business owner in plain language: refer to competitors by their name (not their id) and never
quote raw field names such as "avg_per_week" or "recommended_per_week" — say "posts per week" instead.

Return JSON with exactly these keys:
{
  "topics": [{"platform": "<linkedin|x|reddit>", "topic": "<short label>", "posts": <int>, "performance": "<above|average|below> average", "evidence": "<which posts/numbers>"}],
  "audience_relevance": {"<platform>": {"score": <0-100>, "rationale": "<1-2 sentences>"}},
  "strengths": ["..."], "weaknesses": ["..."],
  "content_suggestions": ["..."], "engagement_suggestions": ["..."],
  "content_pillars": [{"name": "...", "why": "...", "example_post": "..."}],
  "posting_schedule": [{"platform": "...", "posts_per_week": <number>, "best_days": ["Tue", ...], "notes": "..."}],
  "recommendations": [{"title": "...", "detail": "...", "evidence": "<data it is based on>", "impact": "<high|medium|low>", "assumption": <true|false>}],
  "plan_30_days": [{"week": 1, "focus": "...", "actions": ["...", "..."]}],
  "competitor_insights": [{"competitor_id": <int>, "themes": ["..."], "formats": "...", "positioning": "...", "engagement_note": "..."}],
  "assumptions": ["..."]
}
Give exactly 5 recommendations (most impactful first) and 4 weeks in plan_30_days."""


def _ai_input(project: dict, platforms: dict[str, dict], competitors: list[dict], range_days: int) -> str:
    lines = [f"Brand: {project.get('brand_name')} ({project.get('url')}), category: {project.get('category') or 'unknown'}",
             f"Audit period: last {range_days} days", ""]
    for platform, item in platforms.items():
        snap, a = item["snapshot"], item["analysis"]
        if snap.get("source") == "unavailable":
            lines.append(f"## {platform}: NO DATA ({'; '.join(snap.get('errors') or [])})\n")
            continue
        acc = snap.get("account") or {}
        lines += [
            f"## {platform} ({snap.get('handle')}) — data source: {snap.get('source')}",
            "Account: " + json.dumps({k: acc.get(k) for k in ("name", "bio", "followers", "total_posts", "impressions",
                                                               "reach", "profile_visits")}, default=str),
            "Content: " + json.dumps({k: a["content"].get(k) for k in ("post_count", "avg_engagement", "median_engagement",
                                                                       "avg_engagement_rate", "formats", "keywords")}),
            "Engagement: " + json.dumps({k: a["engagement"].get(k) for k in ("likes", "comments", "shares", "impressions",
                                                                             "comment_share", "trend")}),
            "Consistency: " + json.dumps({k: (a["consistency"] or {}).get(k) for k in (
                "total_posts", "avg_per_week", "recommended_per_week", "longest_gap_days", "regularity", "by_weekday")}),
            "Top posts:", *[f"- {_post_brief(p)}" for p in a["content"]["top_posts"]],
            "Bottom posts:", *[f"- {_post_brief(p)}" for p in a["content"]["bottom_posts"]], "",
        ]
    if competitors:
        lines.append("## Competitors (public data only)")
        for c in competitors:
            s = c.get("summary") or {}
            lines.append(f"- id={c['id']} {c['platform']} {c.get('label') or c['handle']}: "
                         + (json.dumps({k: s.get(k) for k in ("followers", "avg_per_week", "avg_engagement", "formats", "keywords")})
                            if s else f"no data ({'; '.join(c.get('errors') or [])})")
                         + (f" | bio: {c['bio'][:200]}" if c.get("bio") else ""))
            for p in (s.get("top_posts") or [])[:3]:
                lines.append(f"    top post: {_post_brief(p)}")
    return "\n".join(lines)


def _clean_ai(raw: dict) -> dict:
    def strs(key: str, limit: int = 8) -> list[str]:
        return [str(x) for x in (raw.get(key) or []) if x][:limit]

    def dicts(key: str, limit: int) -> list[dict]:
        return [x for x in (raw.get(key) or []) if isinstance(x, dict)][:limit]

    relevance = {}
    for platform, value in (raw.get("audience_relevance") or {}).items():
        if isinstance(value, dict) and value.get("score") is not None:
            try:
                relevance[platform] = {"score": max(0, min(100, int(value["score"]))), "rationale": str(value.get("rationale", ""))}
            except (TypeError, ValueError):
                continue
    return {
        "topics": dicts("topics", 15), "audience_relevance": relevance,
        "strengths": strs("strengths"), "weaknesses": strs("weaknesses"),
        "content_suggestions": strs("content_suggestions"), "engagement_suggestions": strs("engagement_suggestions"),
        "content_pillars": dicts("content_pillars", 5), "posting_schedule": dicts("posting_schedule", 5),
        "recommendations": dicts("recommendations", 5), "plan_30_days": dicts("plan_30_days", 4),
        "competitor_insights": dicts("competitor_insights", MAX_COMPETITORS), "assumptions": strs("assumptions", 10),
    }


async def ai_analysis(project: dict, platforms: dict[str, dict], competitors: list[dict], range_days: int) -> tuple[dict | None, str]:
    if not any(item["snapshot"].get("source") != "unavailable" for item in platforms.values()):
        return None, "No account data to analyse yet."
    try:
        raw = await llm.chat_json(_AI_SYSTEM, _ai_input(project, platforms, competitors, range_days), temperature=0.3, timeout=180)
    except llm.LLMNotConfigured:
        return None, "Add an AI provider key in Settings to get AI recommendations."
    except Exception as exc:  # noqa: BLE001
        status = getattr(exc, "status_code", None)
        if status == 429:
            return None, "The AI provider is rate-limiting requests. Re-run the audit in a minute."
        logger.warning("SMA AI analysis failed: %s", exc)
        return None, f"AI analysis failed: {exc}"
    if not isinstance(raw, dict):
        return None, "AI returned an unexpected format."
    return _clean_ai(raw), ""


# ---------------------------------------------------------------------------
# Comparison with the previous audit
# ---------------------------------------------------------------------------


def compare(current: dict, previous: dict | None) -> dict | None:
    if not previous:
        return None
    prev = previous.get("result") or {}
    def delta(a, b):
        return None if a is None or b is None else a - b
    cur_cats = (current.get("scores") or {}).get("categories") or {}
    prev_cats = (prev.get("scores") or {}).get("categories") or {}
    platform_deltas = {}
    for p, item in (current.get("platforms") or {}).items():
        old = (prev.get("platforms") or {}).get(p)
        if not old:
            continue
        platform_deltas[p] = {
            "followers": delta((item.get("account") or {}).get("followers"), (old.get("account") or {}).get("followers")),
            "avg_engagement": delta(item["content"].get("avg_engagement"), old.get("content", {}).get("avg_engagement")),
            "avg_per_week": delta((item.get("consistency") or {}).get("avg_per_week"),
                                  (old.get("consistency") or {}).get("avg_per_week")),
        }
    return {
        "previous_audit_id": previous["id"], "previous_date": previous.get("completed_at") or previous.get("created_at"),
        "previous_score": previous.get("overall_score"),
        "score_delta": delta((current.get("scores") or {}).get("overall", {}).get("score"), previous.get("overall_score")),
        "category_deltas": {k: delta((cur_cats.get(k) or {}).get("score"), (prev_cats.get(k) or {}).get("score"))
                            for k in scoring.WEIGHTS},
        "platform_deltas": platform_deltas,
    }


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


async def run_audit(project: dict, audit_id: int, range_days: int = 30, *, force: bool = False,
                    emit: Emit = _noop_emit) -> dict:
    if range_days not in RANGE_DAYS_ALLOWED:
        raise ValueError(f"range_days must be one of {RANGE_DAYS_ALLOWED}")
    end_ts = time.time()
    start_ts = end_ts - range_days * metrics.DAY
    await store.update_audit(audit_id, status="running")
    accounts = audit_accounts(project)

    platforms: dict[str, dict] = {}
    for platform, url in accounts.items():
        await emit("collect", f"Fetching {platform} data")
        snap = await get_snapshot(project["id"], platform, url, start_ts, end_ts, force=force)
        platforms[platform] = {"snapshot": snap, "analysis": analyze_snapshot(snap, start_ts, end_ts)}

    competitors_out: list[dict] = []
    for comp in (await store.list_competitors(project["id"]))[:MAX_COMPETITORS]:
        await emit("competitors", f"Checking competitor {comp['label'] or comp['handle']}")
        snap = await get_snapshot(project["id"], comp["platform"], comp["url"], start_ts, end_ts, force=force,
                                  competitor_id=comp["id"])
        dated = metrics.filter_posts([p for p in snap.get("posts") or [] if p.get("timestamp")], start_ts, end_ts)
        has_data = snap.get("source") != "unavailable"
        competitors_out.append({
            **comp, "source": snap.get("source"), "errors": snap.get("errors") or [],
            "bio": (snap.get("account") or {}).get("bio") or "",
            "summary": metrics.summarize_for_comparison(dated, (snap.get("account") or {}).get("followers"),
                                                        start_ts, end_ts, comp["platform"]) if has_data else None,
            "synced_at": snap.get("synced_at"),
        })

    await emit("ai", "Writing AI analysis and recommendations")
    ai, ai_error = await ai_analysis(project, platforms, competitors_out, range_days)

    await emit("score", "Scoring")
    platform_scores = {
        p: scoring.score_platform(p, item["snapshot"], item["analysis"], ((ai or {}).get("audience_relevance") or {}).get(p))
        for p, item in platforms.items()
    }
    scores = scoring.aggregate(platform_scores) if platform_scores else {
        "categories": {k: scoring._result(None, ["No LinkedIn, X or Reddit links on this project."]) for k in scoring.WEIGHTS},
        "overall": scoring.combine({}),
    }
    insights = {i.get("competitor_id"): i for i in (ai or {}).get("competitor_insights", [])}
    for c in competitors_out:
        c["ai"] = insights.get(c["id"])

    result = {
        "version": 1,
        "range": {"days": range_days, "start": metrics.to_iso(start_ts), "end": metrics.to_iso(end_ts)},
        "platforms": {
            p: {
                "platform": p, "url": item["snapshot"]["url"], "handle": item["snapshot"].get("handle"),
                "source": item["snapshot"].get("source"), "account": item["snapshot"].get("account"),
                "availability": item["snapshot"].get("availability"), "synced_at": item["snapshot"].get("synced_at"),
                "from_cache": bool(item["snapshot"].get("from_cache")),
                "errors": item["snapshot"].get("errors") or [], "error_code": item["snapshot"].get("error_code"),
                "warnings": item["snapshot"].get("warnings") or [],
                "content": item["analysis"]["content"], "engagement": item["analysis"]["engagement"],
                "consistency": item["analysis"]["consistency"], "scores": platform_scores[p],
            }
            for p, item in platforms.items()
        },
        "missing_platforms": [p for p in PLATFORMS if p not in accounts],
        "competitors": competitors_out,
        "scores": scores,
        "ai": ai,
        "ai_error": ai_error,
    }
    previous = await store.latest_completed_audit(project["id"], before_id=audit_id)
    result["comparison"] = compare(result, previous)
    overall = scores["overall"]
    await store.update_audit(audit_id, status="completed", overall_score=overall.get("score"),
                             provisional=overall.get("provisional", True), result=result, error="", completed_at="now")
    return result
