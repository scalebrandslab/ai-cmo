"""Pure audit calculations over normalised posts. No network or database access.

A normalised post looks like::

    {"id": "...", "url": "...", "text": "...", "timestamp": 1735689600.0, "format": "image",
     "likes": 12, "comments": 3, "shares": 1, "impressions": 900, "clicks": None}

Metric values are ``None`` when the platform does not expose them. ``None`` is never treated as 0
in averages: only posts that actually report a metric are counted for that metric.
"""

from __future__ import annotations

import math
import re
import statistics
from collections import Counter
from datetime import datetime, timedelta, timezone

DAY = 86400.0

# Recommended posts per week, from common platform guidance for brand accounts.
RECOMMENDED_PER_WEEK: dict[str, float] = {"linkedin": 3.0, "x": 7.0, "reddit": 2.0}

FORMATS: tuple[str, ...] = ("text", "image", "video", "link", "carousel", "document", "poll", "other")

_STOPWORDS = set(
    """a about above after again against all am an and any are as at be because been before being below between both
    but by can could did do does doing down during each few for from further had has have having he her here hers
    him his how i if in into is it its itself just me more most my no nor not now of off on once only or other our
    ours out over own same she should so some such than that the their theirs them then there these they this those
    through to too under until up very was we were what when where which while who whom why will with you your yours
    https http www com amp rt via new get got one also like just really can't don't it's we're you're i'm us
    """.split()
)


def to_iso(ts: float | None) -> str:
    if ts is None:
        return ""
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def post_engagement(post: dict) -> int:
    """Likes + comments + shares. Unknown metrics count as 0 for the sum, but a post with no
    reported metric at all still returns 0 (callers use ``has_engagement_data`` to filter)."""
    return sum(int(post.get(k) or 0) for k in ("likes", "comments", "shares"))


def has_engagement_data(post: dict) -> bool:
    return any(post.get(k) is not None for k in ("likes", "comments", "shares"))


def post_engagement_rate(post: dict, followers: int | None) -> float | None:
    """Engagement rate in %. Uses impressions when the platform reports them (more accurate),
    otherwise followers. Returns None when neither denominator is known."""
    if not has_engagement_data(post):
        return None
    eng = post_engagement(post)
    impressions = post.get("impressions")
    if impressions:
        return round(100.0 * eng / impressions, 3)
    if followers:
        return round(100.0 * eng / followers, 3)
    return None


def filter_posts(posts: list[dict], start_ts: float, end_ts: float) -> list[dict]:
    """Posts published inside [start_ts, end_ts], newest first."""
    inside = [p for p in posts if p.get("timestamp") is not None and start_ts <= float(p["timestamp"]) <= end_ts]
    return sorted(inside, key=lambda p: float(p["timestamp"]), reverse=True)


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def _sum_known(posts: list[dict], key: str) -> int | None:
    values = [int(p[key]) for p in posts if p.get(key) is not None]
    return sum(values) if values else None


def _public_post(post: dict, followers: int | None) -> dict:
    """Post as shown in tables: metrics + computed engagement and rate."""
    return {
        "id": post.get("id", ""),
        "url": post.get("url", ""),
        "text": (post.get("text") or "")[:500],
        "date": to_iso(post.get("timestamp")),
        "format": post.get("format") or "other",
        "likes": post.get("likes"),
        "comments": post.get("comments"),
        "shares": post.get("shares"),
        "impressions": post.get("impressions"),
        "clicks": post.get("clicks"),
        "engagement": post_engagement(post) if has_engagement_data(post) else None,
        "engagement_rate": post_engagement_rate(post, followers),
    }


# ---------------------------------------------------------------------------
# Content performance
# ---------------------------------------------------------------------------


def analyze_content(posts: list[dict], followers: int | None, top_n: int = 5) -> dict:
    """Top/bottom posts, averages and format breakdown for posts in the selected range."""
    scored = [p for p in posts if has_engagement_data(p)]
    engagements = [post_engagement(p) for p in scored]
    ranked = sorted(scored, key=lambda p: (post_engagement(p), p.get("impressions") or 0), reverse=True)
    bottom = sorted(scored, key=lambda p: (post_engagement(p), p.get("impressions") or 0))
    # Never show the same post in both lists when there are fewer than 2 * top_n posts.
    top_posts = ranked[:top_n]
    top_ids = {id(p) for p in top_posts}
    bottom_posts = [p for p in bottom if id(p) not in top_ids][:top_n]

    by_format: dict[str, list[int]] = {}
    for p in scored:
        by_format.setdefault(p.get("format") or "other", []).append(post_engagement(p))
    total = len(scored) or 1
    formats = sorted(
        (
            {
                "format": fmt,
                "count": len(vals),
                "share": round(100.0 * len(vals) / total, 1),
                "avg_engagement": round(sum(vals) / len(vals), 2),
            }
            for fmt, vals in by_format.items()
        ),
        key=lambda f: f["avg_engagement"],
        reverse=True,
    )
    rates = [r for r in (post_engagement_rate(p, followers) for p in scored) if r is not None]
    return {
        "post_count": len(posts),
        "posts_with_metrics": len(scored),
        "avg_engagement": _mean([float(e) for e in engagements]),
        "median_engagement": round(statistics.median(engagements), 2) if engagements else None,
        "avg_engagement_rate": _mean(rates),
        "top_posts": [_public_post(p, followers) for p in top_posts],
        "bottom_posts": [_public_post(p, followers) for p in bottom_posts],
        "formats": formats,
        "best_format": formats[0]["format"] if formats and len(formats) > 1 else None,
        "keywords": top_keywords(scored),
    }


def top_keywords(posts: list[dict], limit: int = 8) -> list[dict]:
    """Most frequent meaningful words/hashtags, with the average engagement of posts using them.
    A deterministic stand-in for topics; the AI step adds human-readable topic labels."""
    counts: Counter[str] = Counter()
    engagement: dict[str, list[int]] = {}
    for p in posts:
        words = {w.lower().lstrip("#") for w in re.findall(r"#?[A-Za-z][A-Za-z'\-]{2,}", p.get("text") or "")}
        for w in words - _STOPWORDS:
            counts[w] += 1
            engagement.setdefault(w, []).append(post_engagement(p))
    ranked = [w for w, c in counts.most_common() if c >= 2][:limit]
    return [{"term": w, "posts": counts[w], "avg_engagement": round(sum(engagement[w]) / len(engagement[w]), 1)} for w in ranked]


# ---------------------------------------------------------------------------
# Engagement analysis
# ---------------------------------------------------------------------------


def _week_start(ts: float) -> str:
    d = datetime.fromtimestamp(ts, timezone.utc).date()
    return (d - timedelta(days=d.weekday())).isoformat()


def weekly_series(posts: list[dict], start_ts: float, end_ts: float) -> list[dict]:
    """One row per ISO week in the range (Monday start), including weeks with zero posts."""
    weeks: dict[str, dict] = {}
    cursor = start_ts
    while cursor <= end_ts + DAY:
        key = _week_start(cursor)
        weeks.setdefault(key, {"week": key, "posts": 0, "engagement": 0, "impressions": None})
        cursor += 7 * DAY
    for p in posts:
        row = weeks.setdefault(_week_start(float(p["timestamp"])),
                               {"week": _week_start(float(p["timestamp"])), "posts": 0, "engagement": 0, "impressions": None})
        row["posts"] += 1
        row["engagement"] += post_engagement(p)
        if p.get("impressions") is not None:
            row["impressions"] = (row["impressions"] or 0) + int(p["impressions"])
    rows = sorted(weeks.values(), key=lambda r: r["week"])
    for r in rows:
        r["avg_engagement"] = round(r["engagement"] / r["posts"], 2) if r["posts"] else 0
    return rows


def analyze_engagement(posts: list[dict], followers: int | None, start_ts: float, end_ts: float) -> dict:
    scored = [p for p in posts if has_engagement_data(p)]
    likes, comments, shares = (_sum_known(scored, k) for k in ("likes", "comments", "shares"))
    impressions = _sum_known(scored, "impressions")
    total = sum(v or 0 for v in (likes, comments, shares))
    rates = [r for r in (post_engagement_rate(p, followers) for p in scored) if r is not None]
    series = weekly_series(posts, start_ts, end_ts)
    active = [r for r in series if r["posts"]]
    trend = None
    if len(active) >= 2:
        first, last = active[0]["avg_engagement"], active[-1]["avg_engagement"]
        if first == 0 and last == 0:
            trend = "flat"
        else:
            change = (last - first) / max(first, 1)
            trend = "up" if change > 0.15 else "down" if change < -0.15 else "flat"
    return {
        "likes": likes,
        "comments": comments,
        "shares": shares,
        "impressions": impressions,
        "total_engagement": total if scored else None,
        "avg_engagement_rate": _mean(rates),
        "comment_share": round(100.0 * (comments or 0) / total, 1) if total else None,
        "weekly": series,
        "trend": trend,
    }


# ---------------------------------------------------------------------------
# Posting consistency
# ---------------------------------------------------------------------------


def analyze_consistency(posts: list[dict], start_ts: float, end_ts: float, platform: str) -> dict:
    days = max((end_ts - start_ts) / DAY, 1.0)
    weeks = days / 7.0
    stamps = sorted(float(p["timestamp"]) for p in posts if p.get("timestamp") is not None)
    recommended = RECOMMENDED_PER_WEEK.get(platform, 3.0)

    gaps: list[dict] = []
    longest = None
    if stamps:
        edges = [start_ts, *stamps, end_ts]
        intervals = [(edges[i], edges[i + 1]) for i in range(len(edges) - 1)]
        longest = round(max(b - a for a, b in intervals) / DAY, 1)
        gaps = [
            {"from": to_iso(a), "to": to_iso(b), "days": round((b - a) / DAY, 1)}
            for a, b in intervals
            if (b - a) / DAY >= 7
        ]
    else:
        longest = round(days, 1)

    weekly_counts = [r["posts"] for r in weekly_series(posts, start_ts, end_ts)]
    regularity = None
    if len(weekly_counts) >= 2 and sum(weekly_counts) > 0:
        mean = sum(weekly_counts) / len(weekly_counts)
        cv = statistics.pstdev(weekly_counts) / mean if mean else None
        regularity = round(max(0.0, 1.0 - cv), 2) if cv is not None else None

    weekday = Counter(datetime.fromtimestamp(s, timezone.utc).strftime("%a") for s in stamps)
    per_week = round(len(stamps) / weeks, 2)
    if per_week == 0:
        label = "inactive"
    elif per_week < recommended * 0.5:
        label = "below recommended"
    elif per_week <= recommended * 1.5:
        label = "on track"
    else:
        label = "above recommended"
    return {
        "total_posts": len(stamps),
        "range_days": round(days),
        "avg_per_week": per_week,
        "recommended_per_week": recommended,
        "frequency_label": label,
        "longest_gap_days": longest,
        "gaps": gaps[:10],
        "regularity": regularity,  # 1.0 = same number of posts every week
        "active_weeks": sum(1 for c in weekly_counts if c),
        "weeks_in_range": len(weekly_counts),
        "by_weekday": {d: weekday.get(d, 0) for d in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")},
    }


def summarize_for_comparison(posts: list[dict], followers: int | None, start_ts: float, end_ts: float, platform: str) -> dict:
    """Compact public indicators used for competitor comparison."""
    content = analyze_content(posts, followers, top_n=3)
    consistency = analyze_consistency(posts, start_ts, end_ts, platform)
    return {
        "followers": followers,
        "posts_in_range": consistency["total_posts"],
        "avg_per_week": consistency["avg_per_week"],
        "avg_engagement": content["avg_engagement"],
        "avg_engagement_rate": content["avg_engagement_rate"],
        "formats": content["formats"],
        "keywords": content["keywords"],
        "top_posts": content["top_posts"],
    }


def log_scale(value: float, full_at: float) -> float:
    """0..100 on a log scale, reaching 100 at ``full_at``."""
    if value <= 0:
        return 0.0
    return min(100.0, 100.0 * math.log10(1 + value) / math.log10(1 + full_at))
