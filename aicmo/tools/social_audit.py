"""Social media audit: fetch public account stats, then have the LLM score each account.

Auto-fetch works without logins for:
  - Reddit (public JSON for subreddits and user profiles)
  - YouTube (Data API when YOUTUBE_API_KEY is set, otherwise channel page + RSS feed)
LinkedIn, X and Instagram block anonymous access, so their numbers are entered manually
(X is fetched when TWITTER_BEARER_TOKEN is set).

Every metrics dict uses the same shape so manual and fetched data are interchangeable:
  {followers, posts_last_30d, posts_per_week, avg_engagement, engagement_rate, top_posts: [...], notes}
"""

from __future__ import annotations

import logging
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx

from aicmo import llm

logger = logging.getLogger(__name__)

AUTO_PLATFORMS = {"reddit", "youtube", "x"}
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}
_DAY = 86400


# ---------------------------------------------------------------------------
# Shared metric maths
# ---------------------------------------------------------------------------


def summarize_posts(posts: list[dict], followers: int | None, notes: str = "") -> dict:
    """posts: [{title, url, likes, comments, views?, timestamp}] -> standard metrics dict."""
    now = time.time()
    recent = [p for p in posts if p.get("timestamp") and now - p["timestamp"] <= 30 * _DAY]
    if posts and any(p.get("timestamp") for p in posts):
        stamps = sorted(p["timestamp"] for p in posts if p.get("timestamp"))
        span_weeks = max((now - stamps[0]) / (7 * _DAY), 1.0)
        posts_per_week = round(len(stamps) / span_weeks, 2)
    else:
        posts_per_week = None

    def engagement(p: dict) -> int:
        return int(p.get("likes") or 0) + int(p.get("comments") or 0)

    avg_engagement = round(sum(engagement(p) for p in posts) / len(posts), 1) if posts else None
    engagement_rate = (
        round(100 * avg_engagement / followers, 3) if avg_engagement is not None and followers else None
    )
    top = sorted(posts, key=lambda p: (engagement(p), p.get("views") or 0), reverse=True)[:3]
    top_posts = [
        {
            "title": (p.get("title") or "")[:160],
            "url": p.get("url", ""),
            "likes": p.get("likes"),
            "comments": p.get("comments"),
            "views": p.get("views"),
            "date": datetime.fromtimestamp(p["timestamp"], timezone.utc).strftime("%Y-%m-%d") if p.get("timestamp") else "",
        }
        for p in top
    ]
    return {
        "followers": followers,
        "posts_last_30d": len(recent),
        "posts_per_week": posts_per_week,
        "avg_engagement": avg_engagement,
        "engagement_rate": engagement_rate,
        "top_posts": top_posts,
        "sample_size": len(posts),
        "notes": notes,
    }


def normalize_manual_metrics(raw: dict) -> dict:
    """Clean numbers typed in by the user into the standard shape."""

    def num(value):
        if value in (None, ""):
            return None
        try:
            return float(str(value).replace(",", "").strip())
        except ValueError:
            return None

    followers = num(raw.get("followers"))
    avg_engagement = num(raw.get("avg_engagement"))
    top_posts = []
    for p in raw.get("top_posts") or []:
        if isinstance(p, dict) and (p.get("title") or p.get("url")):
            top_posts.append({
                "title": str(p.get("title", ""))[:160], "url": str(p.get("url", "")),
                "likes": num(p.get("likes")), "comments": num(p.get("comments")), "views": num(p.get("views")),
                "date": str(p.get("date", "")),
            })
    return {
        "followers": int(followers) if followers is not None else None,
        "posts_last_30d": int(num(raw.get("posts_last_30d")) or 0) if raw.get("posts_last_30d") not in (None, "") else None,
        "posts_per_week": num(raw.get("posts_per_week")),
        "avg_engagement": avg_engagement,
        "engagement_rate": round(100 * avg_engagement / followers, 3) if avg_engagement and followers else None,
        "top_posts": top_posts[:5],
        "notes": str(raw.get("notes", ""))[:1000],
    }


# ---------------------------------------------------------------------------
# Reddit
# ---------------------------------------------------------------------------


_reddit_token: dict = {"value": None, "expires": 0.0}


async def _reddit_oauth_token() -> str | None:
    """App-only OAuth token from Reddit's official API (needs REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET)."""
    client_id = await llm.get_key_async("REDDIT_CLIENT_ID")
    secret = await llm.get_key_async("REDDIT_CLIENT_SECRET")
    if not (client_id and secret):
        return None
    if _reddit_token["value"] and _reddit_token["expires"] > time.time() + 60:
        return _reddit_token["value"]
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            "https://www.reddit.com/api/v1/access_token",
            data={"grant_type": "client_credentials"},
            auth=(client_id, secret),
            headers={"User-Agent": "python:aicmo:v1.0 (local marketing app)"},
        )
    resp.raise_for_status()
    data = resp.json()
    _reddit_token.update(value=data["access_token"], expires=time.time() + float(data.get("expires_in", 3600)))
    return _reddit_token["value"]


async def reddit_get(path: str, params: dict | None = None):
    """GET a Reddit listing, e.g. '/r/foo/about'. Uses the official OAuth API when credentials
    exist; otherwise one try at the public JSON endpoint. Raises RedditBlocked if Reddit refuses."""
    token = await _reddit_oauth_token()
    if token:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                f"https://oauth.reddit.com{path}", params={**(params or {}), "raw_json": "1"},
                headers={"Authorization": f"Bearer {token}", "User-Agent": "python:aicmo:v1.0 (local marketing app)"},
            )
        resp.raise_for_status()
        return resp.json()
    from aicmo.tools.community_providers import _http_get_json

    result = await _http_get_json(f"https://www.reddit.com{path}.json", params=params)
    if result.status_code in (401, 403):
        raise RedditBlocked()
    if result.error:
        raise RuntimeError(f"Reddit returned {result.error}")
    return result.data


class RedditBlocked(RuntimeError):
    def __init__(self) -> None:
        super().__init__(
            "Reddit only shares data with registered apps. Create a free app at reddit.com/prefs/apps and add its "
            "Client ID and Secret in Settings → Reddit, or use 'Enter numbers manually' below."
        )


async def _reddit_json(url: str, params: dict | None = None):
    path = urlparse(url).path.removesuffix(".json")
    return await reddit_get(path, params)


async def fetch_reddit(url: str) -> dict:
    path = urlparse(url).path.strip("/").split("/")
    if len(path) < 2 or path[0].lower() not in ("r", "u", "user"):
        raise ValueError("Reddit link must look like reddit.com/r/<name> or reddit.com/user/<name>")
    name = path[1]
    if path[0].lower() == "r":
        about = (await _reddit_json(f"https://www.reddit.com/r/{name}/about.json")).get("data", {})
        listing = await _reddit_json(f"https://www.reddit.com/r/{name}/new.json", {"limit": "50"})
        followers = about.get("subscribers")
        notes = f"Subreddit r/{name}"
    else:
        about = (await _reddit_json(f"https://www.reddit.com/user/{name}/about.json")).get("data", {})
        listing = await _reddit_json(f"https://www.reddit.com/user/{name}/submitted.json", {"limit": "50"})
        followers = None  # Reddit doesn't expose user follower counts
        notes = f"User u/{name}, total karma {about.get('total_karma', 'unknown')} (Reddit hides follower counts)"
    posts = []
    for child in (listing or {}).get("data", {}).get("children", []):
        d = child.get("data", {})
        posts.append({
            "title": d.get("title", ""), "url": f"https://www.reddit.com{d.get('permalink', '')}",
            "likes": d.get("score", 0), "comments": d.get("num_comments", 0), "timestamp": d.get("created_utc"),
        })
    return summarize_posts(posts, followers, notes)


# ---------------------------------------------------------------------------
# YouTube
# ---------------------------------------------------------------------------


def _parse_count(text: str) -> int | None:
    match = re.search(r"([\d.,]+)\s*([KMB]?)", text or "", re.I)
    if not match:
        return None
    value = float(match.group(1).replace(",", ""))
    return int(value * {"": 1, "K": 1e3, "M": 1e6, "B": 1e9}[match.group(2).upper()])


async def _youtube_via_api(url: str, key: str) -> dict:
    base = "https://www.googleapis.com/youtube/v3"
    path = urlparse(url).path.strip("/")
    params = {"part": "statistics,contentDetails,snippet", "key": key}
    if path.startswith("@"):
        params["forHandle"] = path.split("/")[0]
    elif path.startswith("channel/"):
        params["id"] = path.split("/")[1]
    else:
        params["forUsername"] = path.split("/")[-1]
    async with httpx.AsyncClient(timeout=15) as client:
        items = (await client.get(f"{base}/channels", params=params)).json().get("items", [])
        if not items:
            raise RuntimeError("YouTube channel not found")
        channel = items[0]
        uploads = channel["contentDetails"]["relatedPlaylists"]["uploads"]
        playlist = (await client.get(f"{base}/playlistItems", params={
            "part": "contentDetails", "playlistId": uploads, "maxResults": "30", "key": key,
        })).json().get("items", [])
        ids = ",".join(i["contentDetails"]["videoId"] for i in playlist)
        videos = (await client.get(f"{base}/videos", params={
            "part": "statistics,snippet", "id": ids, "key": key,
        })).json().get("items", []) if ids else []
    posts = []
    for v in videos:
        stats = v.get("statistics", {})
        published = datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00")).timestamp()
        posts.append({
            "title": v["snippet"]["title"], "url": f"https://www.youtube.com/watch?v={v['id']}",
            "likes": int(stats.get("likeCount", 0)), "comments": int(stats.get("commentCount", 0)),
            "views": int(stats.get("viewCount", 0)), "timestamp": published,
        })
    followers = int(channel.get("statistics", {}).get("subscriberCount", 0)) or None
    return summarize_posts(posts, followers, f"{channel['statistics'].get('videoCount', '?')} videos total (YouTube API)")


async def _youtube_via_page(url: str) -> dict:
    async with httpx.AsyncClient(timeout=15, follow_redirects=True, headers=_HEADERS) as client:
        page = (await client.get(url)).text
        match = (
            re.search(r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"', page)
            or re.search(r'"externalId":"(UC[\w-]{22})"', page)
            or re.search(r'"channelId":"(UC[\w-]{22})"', page)
            or re.search(r"channel_id=(UC[\w-]{22})", page)
        )
        if not match:
            raise RuntimeError("Could not find the YouTube channel id on the page")
        channel_id = match.group(1)
        subs = re.search(r'"subscriberCountText":\{[^}]*?"simpleText":"([^"]+)"', page) or re.search(
            r'([\d.,]+[KMB]?) subscribers', page
        )
        followers = _parse_count(subs.group(1)) if subs else None
        feed = (await client.get(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}")).text
    ns = {"a": "http://www.w3.org/2005/Atom", "m": "http://search.yahoo.com/mrss/"}
    posts = []
    for entry in ET.fromstring(feed).findall("a:entry", ns):
        stats = entry.find(".//m:statistics", ns)
        rating = entry.find(".//m:starRating", ns)
        published = entry.findtext("a:published", default="", namespaces=ns)
        link = entry.find("a:link", ns)
        posts.append({
            "title": entry.findtext("a:title", default="", namespaces=ns),
            "url": link.get("href") if link is not None else "",
            "views": int(stats.get("views", 0)) if stats is not None else None,
            "likes": int(rating.get("count", 0)) if rating is not None else 0,
            "comments": 0,
            "timestamp": datetime.fromisoformat(published).timestamp() if published else None,
        })
    return summarize_posts(posts, followers, "Last 15 videos from the public feed (comment counts not available)")


async def fetch_youtube(url: str) -> dict:
    key = await llm.get_key_async("YOUTUBE_API_KEY")
    return await (_youtube_via_api(url, key) if key else _youtube_via_page(url))


# ---------------------------------------------------------------------------
# X (only with a bearer token — X's API is paid)
# ---------------------------------------------------------------------------


async def fetch_x(url: str) -> dict:
    token = await llm.get_key_async("TWITTER_BEARER_TOKEN")
    if not token:
        raise NotImplementedError(
            "X stats need an X API key (not connected), so enter the numbers manually from the account's analytics."
        )
    handle = urlparse(url).path.strip("/").split("/")[0]
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(timeout=15, headers=headers) as client:
        user = (await client.get(
            f"https://api.twitter.com/2/users/by/username/{handle}", params={"user.fields": "public_metrics"},
        )).json().get("data")
        if not user:
            raise RuntimeError("X account not found or token rejected")
        tweets = (await client.get(f"https://api.twitter.com/2/users/{user['id']}/tweets", params={
            "max_results": "50", "tweet.fields": "public_metrics,created_at", "exclude": "replies,retweets",
        })).json().get("data", [])
    posts = [{
        "title": t["text"][:160], "url": f"https://x.com/{handle}/status/{t['id']}",
        "likes": t["public_metrics"]["like_count"] + t["public_metrics"]["retweet_count"],
        "comments": t["public_metrics"]["reply_count"],
        "timestamp": datetime.fromisoformat(t["created_at"].replace("Z", "+00:00")).timestamp(),
    } for t in tweets]
    return summarize_posts(posts, user["public_metrics"]["followers_count"], "X API")


async def fetch_metrics(platform: str, url: str) -> dict:
    """Fetch public stats. Raises NotImplementedError when the platform needs manual input."""
    if platform == "reddit":
        return await fetch_reddit(url)
    if platform == "youtube":
        return await fetch_youtube(url)
    if platform == "x":
        return await fetch_x(url)
    name = {"linkedin": "LinkedIn", "instagram": "Instagram"}.get(platform, platform.capitalize())
    raise NotImplementedError(f"{name} doesn't allow automatic access, so enter the numbers manually from its insights page.")


# ---------------------------------------------------------------------------
# LLM scoring
# ---------------------------------------------------------------------------

_AUDIT_SYSTEM = """You are a senior social media strategist auditing one brand account.
Judge the account on: audience size, posting consistency, engagement relative to audience,
content quality (from the top posts), and fit with the brand's goals on this platform.
Be specific and practical. Base every problem on the numbers or posts provided; if data is missing, say so.
Return JSON:
{
  "score": <integer 0-100>,
  "summary": "<2 sentences>",
  "problems": ["<main problem>", ... up to 4],
  "fixes": [{"title": "<short action>", "detail": "<how to do it, 1-2 sentences>"}, exactly 3 items, most impactful first]
}"""


async def score_account(platform: str, url: str, metrics: dict, brand: dict) -> dict:
    import json

    category = (brand.get("category") or "").strip()
    if category.lower() in ("", "auto"):  # "auto" = not detected yet, not the automotive industry
        category = "unknown"
    user = (
        f"Brand: {brand.get('brand_name', '')} ({brand.get('url', '')}), category: {category}\n"
        f"Platform: {platform}\nAccount: {url}\n"
        f"Metrics (null = unknown):\n{json.dumps(metrics, indent=2, default=str)}"
    )
    report = await llm.chat_json(_AUDIT_SYSTEM, user, temperature=0.3)
    if not isinstance(report, dict):
        raise ValueError("Unexpected audit format from model")
    try:
        report["score"] = max(0, min(100, int(report.get("score", 0))))
    except (TypeError, ValueError):
        report["score"] = 0
    report["problems"] = [str(p) for p in report.get("problems", [])][:4]
    report["fixes"] = [f for f in report.get("fixes", []) if isinstance(f, dict)][:3]
    return report
