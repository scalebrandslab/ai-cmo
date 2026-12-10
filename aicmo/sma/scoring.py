"""Audit scoring: five weighted categories, each explained, out of 100.

Rules
-----
- A category with no usable data gets ``score=None`` and status ``insufficient_data``. It is
  excluded from the overall score and the remaining weights are re-normalised. Missing data is
  never scored as zero.
- A category scored on thin data (e.g. fewer than 5 posts) is marked ``provisional``.
- The overall score is provisional when any category is provisional or missing.
"""

from __future__ import annotations

from aicmo.sma.metrics import log_scale

WEIGHTS: dict[str, float] = {
    "content_quality": 0.25,
    "engagement": 0.25,
    "consistency": 0.20,
    "audience_relevance": 0.15,
    "profile_optimisation": 0.15,
}
LABELS: dict[str, str] = {
    "content_quality": "Content Quality",
    "engagement": "Engagement",
    "consistency": "Consistency",
    "audience_relevance": "Audience Relevance",
    "profile_optimisation": "Profile Optimisation",
}
MIN_POSTS = 5

# "Good" engagement rate (%) per platform, by denominator. A rate at the benchmark scores 70.
_BENCHMARKS: dict[str, dict[str, float]] = {
    "linkedin": {"impressions": 3.0, "followers": 1.0},
    "x": {"impressions": 1.5, "followers": 0.3},
    "reddit": {"impressions": 5.0, "followers": 0.5},
}


def _result(score: float | None, reasons: list[str], *, provisional: bool = False, source: str = "api") -> dict:
    if score is None:
        return {"score": None, "status": "insufficient_data", "provisional": True, "reasons": reasons, "source": source}
    return {
        "score": int(round(max(0.0, min(100.0, score)))),
        "status": "provisional" if provisional else "scored",
        "provisional": provisional,
        "reasons": reasons,
        "source": source,
    }


def score_content_quality(content: dict) -> dict:
    n = content.get("posts_with_metrics") or 0
    if n == 0:
        return _result(None, ["No posts with engagement data in this period."])
    mean, median = content.get("avg_engagement") or 0, content.get("median_engagement") or 0
    evenness = (median / mean) if mean else 0.0
    formats = len(content.get("formats") or [])
    variety = min(1.0, (formats - 1) / 2) if formats else 0.0
    commented = [p for p in (content.get("top_posts") or []) + (content.get("bottom_posts") or []) if p.get("comments")]
    sample = len((content.get("top_posts") or []) + (content.get("bottom_posts") or [])) or 1
    conversation = len(commented) / sample
    score = 50 * min(1.0, evenness) + 30 * variety + 20 * conversation
    reasons = [
        f"Typical post (median {median:g}) reaches {round(100 * min(1.0, evenness))}% of the average ({mean:g}): "
        + ("results are steady across posts." if evenness >= 0.6 else "a few posts carry most of the engagement."),
        f"{formats} content format(s) used" + (" — good variety." if formats >= 3 else " — try more formats."),
        f"{round(100 * conversation)}% of sampled posts started a conversation (had comments).",
    ]
    if n < MIN_POSTS:
        reasons.append(f"Only {n} post(s) with data — score is provisional.")
    return _result(score, reasons, provisional=n < MIN_POSTS)


def score_engagement(content: dict, engagement: dict, platform: str, followers: int | None) -> dict:
    n = content.get("posts_with_metrics") or 0
    if n == 0:
        return _result(None, ["No engagement data in this period."])
    rate = engagement.get("avg_engagement_rate")
    reasons: list[str] = []
    provisional = n < MIN_POSTS
    if rate is not None:
        basis = "impressions" if engagement.get("impressions") else "followers"
        bench = _BENCHMARKS.get(platform, _BENCHMARKS["linkedin"])[basis]
        score = 70 * rate / bench if rate <= bench else 70 + 30 * min(1.0, (rate - bench) / bench)
        reasons.append(
            f"Average engagement rate {rate:g}% per post (by {basis}) vs a {bench:g}% benchmark for {platform}."
        )
    else:
        avg = content.get("avg_engagement") or 0
        score = log_scale(avg, full_at=200)
        provisional = True
        reasons.append(
            f"No follower or impression data, so scored on average engagement per post ({avg:g}). Provisional."
        )
    share = engagement.get("comment_share")
    if share is not None:
        if share < 5:
            score -= 5
            reasons.append(f"Comments are only {share:g}% of interactions — posts get reactions but little discussion.")
        else:
            reasons.append(f"Comments make up {share:g}% of interactions.")
    if n < MIN_POSTS:
        reasons.append(f"Only {n} post(s) with data.")
    return _result(score, reasons, provisional=provisional)


def score_consistency(consistency: dict | None, *, data_available: bool) -> dict:
    if not data_available or consistency is None:
        return _result(None, ["Posting history isn't available for this account."])
    per_week = consistency.get("avg_per_week") or 0
    recommended = consistency.get("recommended_per_week") or 3
    longest = consistency.get("longest_gap_days") or 0
    regularity = consistency.get("regularity") or 0
    freq = 60 * min(1.0, per_week / recommended)
    gap_penalty = min(25.0, max(0.0, (longest - 7) * 1.5))
    score = freq + 40 * regularity - gap_penalty
    reasons = [
        f"{per_week:g} posts/week vs {recommended:g} recommended ({consistency.get('frequency_label')}).",
        f"Longest gap without posting: {longest:g} days" + (" (penalised)." if gap_penalty else "."),
        f"Week-to-week regularity {round(100 * regularity)}%.",
    ]
    provisional = (consistency.get("range_days") or 0) < 14
    if provisional:
        reasons.append("Short date range — choose 30 or 90 days for a firmer score.")
    return _result(score, reasons, provisional=provisional)


def score_audience_relevance(ai_assessment: dict | None, post_count: int) -> dict:
    if not ai_assessment or ai_assessment.get("score") is None:
        return _result(None, ["AI analysis unavailable (no AI key, or the AI step failed)."], source="ai")
    try:
        score = float(ai_assessment["score"])
    except (TypeError, ValueError):
        return _result(None, ["AI returned no usable relevance score."], source="ai")
    reasons = [str(ai_assessment.get("rationale") or "AI judgement of topic fit with the brand's audience.")]
    provisional = post_count < MIN_POSTS
    if provisional:
        reasons.append(f"Based on only {post_count} post(s).")
    return _result(score, reasons, provisional=provisional, source="ai")


_PROFILE_CHECKS: dict[str, list[tuple[str, str]]] = {
    "linkedin": [("name", "Page name"), ("bio", "Description of 40+ characters"), ("has_link", "Website link"),
                 ("has_image", "Logo")],
    "x": [("name", "Display name"), ("bio", "Bio of 40+ characters"), ("has_link", "Link in profile"),
          ("has_image", "Profile picture")],
    "reddit": [("name", "Name"), ("bio", "Description of 40+ characters"), ("has_image", "Icon / avatar")],
}


def score_profile(platform: str, account: dict | None) -> dict:
    if not account or not account.get("profile_fetched"):
        return _result(None, ["Profile details weren't available from the API for this account."])
    checks = _PROFILE_CHECKS.get(platform, _PROFILE_CHECKS["x"])
    passed, missing = [], []
    for key, label in checks:
        value = account.get(key)
        ok = len(value.strip()) >= 40 if key == "bio" and isinstance(value, str) else bool(value)
        (passed if ok else missing).append(label)
    score = 100 * len(passed) / len(checks)
    reasons = [f"{len(passed)}/{len(checks)} profile essentials in place."]
    if missing:
        reasons.append("Missing or weak: " + ", ".join(missing) + ".")
    if platform == "x" and account.get("verified"):
        reasons.append("Account is verified.")
    return _result(score, reasons)


def combine(categories: dict[str, dict]) -> dict:
    """Weighted overall score over the categories that have a score."""
    available = {k: v for k, v in categories.items() if v.get("score") is not None}
    missing = [LABELS[k] for k in WEIGHTS if k not in available]
    if not available:
        return {"score": None, "provisional": True, "missing": missing, "weights_used": {},
                "explanation": "Not enough data to score yet."}
    weight_sum = sum(WEIGHTS[k] for k in available)
    used = {k: round(WEIGHTS[k] / weight_sum, 3) for k in available}
    score = sum(available[k]["score"] * used[k] for k in available)
    provisional = bool(missing) or any(v.get("provisional") for v in available.values())
    explanation = "Weighted average of " + ", ".join(f"{LABELS[k]} ({round(100 * used[k])}%)" for k in available) + "."
    if missing:
        explanation += f" Not scored (data unavailable): {', '.join(missing)}; their weight was redistributed."
    return {"score": int(round(score)), "provisional": provisional, "missing": missing, "weights_used": used,
            "explanation": explanation}


def score_platform(platform: str, snapshot: dict, analysis: dict, ai_relevance: dict | None) -> dict:
    """All five categories for one platform, plus its combined score."""
    content, engagement, consistency = analysis["content"], analysis["engagement"], analysis["consistency"]
    if snapshot.get("source") == "unavailable":
        # No data at all: nothing is scored (an AI opinion alone must not produce a score).
        reason = (snapshot.get("errors") or ["Account data unavailable."])[0]
        categories = {k: _result(None, [reason], source="ai" if k == "audience_relevance" else "api") for k in WEIGHTS}
        return {"categories": categories, "overall": combine(categories)}
    has_posts = bool(snapshot.get("posts_available", True))
    categories = {
        "content_quality": score_content_quality(content),
        "engagement": score_engagement(content, engagement, platform, (snapshot.get("account") or {}).get("followers")),
        "consistency": score_consistency(consistency, data_available=has_posts),
        "audience_relevance": score_audience_relevance(ai_relevance, content.get("posts_with_metrics") or 0),
        "profile_optimisation": score_profile(platform, snapshot.get("account")),
    }
    return {"categories": categories, "overall": combine(categories)}


def aggregate(platform_scores: dict[str, dict]) -> dict:
    """Combine platform scores into one audit score per category and overall."""
    categories: dict[str, dict] = {}
    for key in WEIGHTS:
        rows = [(p, s["categories"][key]) for p, s in platform_scores.items()]
        scored = [(p, c) for p, c in rows if c.get("score") is not None]
        if not scored:
            categories[key] = _result(None, [f"{p}: {c['reasons'][0]}" for p, c in rows] or ["No connected accounts."],
                                      source="ai" if key == "audience_relevance" else "api")
            continue
        avg = sum(c["score"] for _, c in scored) / len(scored)
        reasons = [f"{p}: {c['score']}/100 — {c['reasons'][0]}" for p, c in scored]
        reasons += [f"{p}: not scored — {c['reasons'][0]}" for p, c in rows if c.get("score") is None]
        provisional = any(c.get("provisional") for _, c in scored) or len(scored) < len(rows)
        categories[key] = _result(avg, reasons, provisional=provisional,
                                  source="ai" if key == "audience_relevance" else "api")
    return {"categories": categories, "overall": combine(categories)}
