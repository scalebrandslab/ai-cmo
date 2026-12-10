"""Audit scoring (aicmo.sma.scoring)."""

from aicmo.sma import scoring


def cat(score, provisional=False):
    return scoring._result(score, ["reason"], provisional=provisional)


def test_weights_add_up_to_100_percent():
    assert abs(sum(scoring.WEIGHTS.values()) - 1.0) < 1e-9


def test_combine_all_categories():
    cats = {k: cat(80) for k in scoring.WEIGHTS}
    out = scoring.combine(cats)
    assert out["score"] == 80 and out["provisional"] is False and out["missing"] == []


def test_missing_category_is_excluded_not_zero_and_marks_provisional():
    cats = {k: cat(80) for k in scoring.WEIGHTS}
    cats["audience_relevance"] = scoring._result(None, ["no AI"])
    out = scoring.combine(cats)
    assert out["score"] == 80  # re-normalised, not dragged down by a zero
    assert out["provisional"] is True
    assert "Audience Relevance" in out["missing"]
    assert abs(sum(out["weights_used"].values()) - 1.0) < 0.01


def test_combine_weighting_is_applied():
    cats = {k: cat(0) for k in scoring.WEIGHTS}
    cats["content_quality"] = cat(100)  # 25%
    assert scoring.combine(cats)["score"] == 25


def test_no_data_at_all():
    out = scoring.combine({k: scoring._result(None, ["x"]) for k in scoring.WEIGHTS})
    assert out["score"] is None and out["provisional"] is True


def test_content_quality_insufficient_and_provisional():
    assert scoring.score_content_quality({"posts_with_metrics": 0})["status"] == "insufficient_data"
    few = {"posts_with_metrics": 3, "avg_engagement": 10, "median_engagement": 9, "formats": [{}, {}],
           "top_posts": [{"comments": 1}], "bottom_posts": []}
    r = scoring.score_content_quality(few)
    assert r["score"] is not None and r["provisional"] is True


def test_engagement_at_benchmark_scores_70():
    content = {"posts_with_metrics": 10, "avg_engagement": 50}
    engagement = {"avg_engagement_rate": 1.0, "impressions": None, "comment_share": 20}
    r = scoring.score_engagement(content, engagement, "linkedin", followers=5000)
    assert r["score"] == 70 and r["provisional"] is False


def test_engagement_without_rate_is_provisional():
    r = scoring.score_engagement({"posts_with_metrics": 10, "avg_engagement": 30},
                                 {"avg_engagement_rate": None, "comment_share": None}, "reddit", None)
    assert r["provisional"] is True and r["score"] is not None


def test_consistency_unavailable_vs_inactive():
    assert scoring.score_consistency(None, data_available=False)["score"] is None
    inactive = {"avg_per_week": 0, "recommended_per_week": 3, "longest_gap_days": 30, "regularity": None, "range_days": 30}
    r = scoring.score_consistency(inactive, data_available=True)
    assert r["score"] == 0  # real data: they didn't post, which is not "missing data"


def test_consistency_on_track():
    good = {"avg_per_week": 3, "recommended_per_week": 3, "longest_gap_days": 4, "regularity": 1.0, "range_days": 30,
            "frequency_label": "on track"}
    assert scoring.score_consistency(good, data_available=True)["score"] == 100


def test_profile_checklist():
    account = {"profile_fetched": True, "name": "Brand", "bio": "x" * 50, "has_link": True, "has_image": False}
    r = scoring.score_profile("x", account)
    assert r["score"] == 75 and "Profile picture" in " ".join(r["reasons"])
    assert scoring.score_profile("x", {"profile_fetched": False})["score"] is None


def test_audience_relevance_needs_ai():
    assert scoring.score_audience_relevance(None, 10)["score"] is None
    r = scoring.score_audience_relevance({"score": 64, "rationale": "fits"}, 10)
    assert r["score"] == 64 and r["source"] == "ai"


def test_aggregate_across_platforms():
    p1 = {"categories": {k: cat(80) for k in scoring.WEIGHTS}}
    p2 = {"categories": {k: cat(60) for k in scoring.WEIGHTS}}
    p2["categories"]["profile_optimisation"] = scoring._result(None, ["n/a"])
    out = scoring.aggregate({"x": p1, "reddit": p2})
    assert out["categories"]["content_quality"]["score"] == 70
    assert out["categories"]["profile_optimisation"]["score"] == 80
    assert out["categories"]["profile_optimisation"]["provisional"] is True  # one platform missing it
