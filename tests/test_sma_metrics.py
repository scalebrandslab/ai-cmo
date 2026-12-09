"""Audit calculations (aicmo.sma.metrics)."""

from aicmo.sma import metrics

DAY = metrics.DAY
END = 1_767_225_600.0  # 2026-01-01T00:00:00Z
START = END - 30 * DAY


def post(days_ago: float, likes=None, comments=None, shares=None, impressions=None, fmt="text", text="hello world"):
    return {"id": f"p{days_ago}", "url": "", "text": text, "timestamp": END - days_ago * DAY, "format": fmt,
            "likes": likes, "comments": comments, "shares": shares, "impressions": impressions, "clicks": None}


def test_filter_posts_keeps_range_and_sorts_newest_first():
    posts = [post(40, 1), post(2, 1), post(10, 1)]
    out = metrics.filter_posts(posts, START, END)
    assert [p["id"] for p in out] == ["p2", "p10"]


def test_engagement_rate_prefers_impressions_then_followers():
    assert metrics.post_engagement_rate(post(1, likes=8, comments=2, impressions=500), followers=10_000) == 2.0
    assert metrics.post_engagement_rate(post(1, likes=8, comments=2), followers=1_000) == 1.0
    assert metrics.post_engagement_rate(post(1, likes=8), followers=None) is None
    assert metrics.post_engagement_rate(post(1), followers=1_000) is None  # no metrics at all


def test_posts_without_metrics_are_not_averaged_as_zero():
    posts = [post(1, likes=10), post(2), post(3, likes=20)]
    content = metrics.analyze_content(posts, followers=None)
    assert content["post_count"] == 3
    assert content["posts_with_metrics"] == 2
    assert content["avg_engagement"] == 15.0


def test_top_and_bottom_posts_never_overlap():
    posts = [post(i, likes=i) for i in range(1, 7)]  # 6 posts, top_n = 5
    content = metrics.analyze_content(posts, followers=100)
    top = {p["id"] for p in content["top_posts"]}
    bottom = {p["id"] for p in content["bottom_posts"]}
    assert len(top) == 5 and top.isdisjoint(bottom)
    assert content["top_posts"][0]["engagement"] == 6


def test_format_breakdown_and_best_format():
    posts = [post(1, likes=100, fmt="video"), post(2, likes=80, fmt="video"), post(3, likes=5, fmt="text")]
    content = metrics.analyze_content(posts, followers=None)
    assert content["formats"][0]["format"] == "video"
    assert content["formats"][0]["count"] == 2
    assert content["best_format"] == "video"


def test_engagement_totals_unknown_metric_stays_none():
    posts = [post(1, likes=5, comments=1), post(2, likes=3, comments=0)]
    eng = metrics.analyze_engagement(posts, followers=100, start_ts=START, end_ts=END)
    assert eng["likes"] == 8 and eng["comments"] == 1
    assert eng["shares"] is None  # never reported, so not shown as 0
    assert eng["impressions"] is None


def test_consistency_detects_gaps_and_frequency():
    posts = [post(1), post(2), post(25)]  # gap of 23 days between day 25 and day 2
    c = metrics.analyze_consistency(posts, START, END, "linkedin")
    assert c["total_posts"] == 3
    assert c["avg_per_week"] == round(3 / (30 / 7), 2)
    assert c["longest_gap_days"] == 23.0
    assert any(g["days"] == 23.0 for g in c["gaps"])
    assert c["recommended_per_week"] == 3.0
    assert c["frequency_label"] == "below recommended"


def test_consistency_with_no_posts_is_inactive():
    c = metrics.analyze_consistency([], START, END, "x")
    assert c["total_posts"] == 0 and c["frequency_label"] == "inactive" and c["longest_gap_days"] == 30.0


def test_weekly_series_includes_empty_weeks():
    series = metrics.weekly_series([post(1, likes=4)], START, END)
    assert len(series) >= 4
    assert sum(r["posts"] for r in series) == 1
    assert any(r["posts"] == 0 for r in series)


def test_keywords_ignore_stopwords_and_need_two_posts():
    posts = [post(1, likes=10, text="Podcast growth tips"), post(2, likes=2, text="the podcast launch"),
             post(3, likes=1, text="random words")]
    terms = {k["term"]: k for k in metrics.top_keywords(posts)}
    assert "podcast" in terms and terms["podcast"]["posts"] == 2
    assert "the" not in terms and "random" not in terms
