"""Official-API data collection for the Social Media Audit.

Each fetcher returns a *snapshot*::

    {"platform", "url", "handle", "source": "api"|"public"|"unavailable",
     "account": {name, bio, followers, following, total_posts, impressions, reach, profile_visits,
                 verified, has_link, has_image, profile_fetched},
     "availability": {metric_name: "api"|"public"|"unavailable"},
     "posts": [normalised posts], "posts_available": bool,
     "errors": [str], "warnings": [str]}

Rules: official APIs only, no scraping of restricted pages, no invented numbers. Anything the API
doesn't return is ``None`` and listed as "unavailable".
Reused: ``aicmo.tools.social_audit.reddit_get`` (Reddit OAuth client) and the X / Reddit
credentials stored in Settings.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from urllib.parse import quote, urlparse

import httpx

from aicmo import llm

logger = logging.getLogger(__name__)

ACCOUNT_METRICS = ("followers", "total_posts", "impressions", "reach", "profile_visits")
POST_METRICS = ("likes", "comments", "shares", "impressions", "clicks")


class FetchError(RuntimeError):
    """A fetch failed in a way the user can act on (missing permission, expired token, rate limit)."""

    def __init__(self, message: str, *, code: str = "error") -> None:
        super().__init__(message)
        self.code = code  # "not_connected" | "expired" | "permission" | "rate_limited" | "not_found" | "error"


def empty_snapshot(platform: str, url: str, handle: str = "") -> dict:
    return {
        "platform": platform, "url": url, "handle": handle, "source": "unavailable",
        "account": {"profile_fetched": False}, "availability": {m: "unavailable" for m in (*ACCOUNT_METRICS, *POST_METRICS)},
        "posts": [], "posts_available": False, "errors": [], "warnings": [],
    }


def handle_from_url(platform: str, url: str) -> str:
    path = [p for p in urlparse(url).path.split("/") if p]
    if platform == "reddit" and len(path) >= 2:
        return f"{'r' if path[0].lower() == 'r' else 'u'}/{path[1]}"
    if platform == "linkedin" and len(path) >= 2:
        return path[1]  # /company/<vanity> or /in/<name>
    return path[0].lstrip("@") if path else ""


def detect_platform(url: str) -> str | None:
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    if host.endswith("linkedin.com"):
        return "linkedin"
    if host in ("x.com", "twitter.com", "mobile.twitter.com"):
        return "x"
    if host.endswith("reddit.com"):
        return "reddit"
    return None


def _ts(value: str | int | float | None) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) / (1000.0 if value > 1e11 else 1.0)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _mark(snapshot: dict, source: str, *metrics: str) -> None:
    for m in metrics:
        snapshot["availability"][m] = source


# ---------------------------------------------------------------------------
# Reddit (official OAuth API via the existing client; public JSON as fallback)
# ---------------------------------------------------------------------------


def _reddit_format(d: dict) -> str:
    if d.get("is_gallery"):
        return "carousel"
    if d.get("poll_data"):
        return "poll"
    hint = d.get("post_hint") or ""
    if d.get("is_video") or hint in ("hosted:video", "rich:video"):
        return "video"
    if hint == "image":
        return "image"
    if d.get("is_self"):
        return "text"
    if hint == "link" or d.get("url_overridden_by_dest"):
        return "link"
    return "other"


async def fetch_reddit(url: str, *, competitor: bool = False) -> dict:
    from aicmo.tools.social_audit import RedditBlocked, _reddit_oauth_token, reddit_get

    handle = handle_from_url("reddit", url)
    snap = empty_snapshot("reddit", url, handle)
    if "/" not in handle:
        raise FetchError("Reddit link must look like reddit.com/r/<name> or reddit.com/user/<name>.", code="not_found")
    kind, name = handle.split("/", 1)
    source = "api" if await _reddit_oauth_token() else "public"
    try:
        if kind == "r":
            about = (await reddit_get(f"/r/{name}/about")).get("data", {})
            listing = await reddit_get(f"/r/{name}/new", {"limit": "100"})
        else:
            about = (await reddit_get(f"/user/{name}/about")).get("data", {})
            listing = await reddit_get(f"/user/{name}/submitted", {"limit": "100", "sort": "new"})
    except RedditBlocked as exc:
        raise FetchError(str(exc), code="not_connected") from exc
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 404:
            raise FetchError(f"Reddit {handle} not found.", code="not_found") from exc
        if status == 429:
            raise FetchError("Reddit rate limit reached. Try again in a few minutes.", code="rate_limited") from exc
        if status in (401, 403):
            raise FetchError("Reddit refused access (private, banned or suspended).", code="permission") from exc
        raise

    if not about:
        raise FetchError(f"Reddit {handle} not found.", code="not_found")
    sub = about.get("subreddit") or {}
    snap["source"] = source
    snap["account"] = {
        "profile_fetched": True,
        "name": about.get("title") or about.get("display_name_prefixed") or sub.get("title") or about.get("name"),
        "bio": about.get("public_description") or sub.get("public_description") or "",
        "followers": about.get("subscribers") if kind == "r" else None,
        "following": None,
        "total_posts": None,
        "impressions": None, "reach": None, "profile_visits": None,
        "karma": about.get("total_karma") if kind == "u" else None,
        "verified": bool(about.get("verified")),
        "has_link": None,
        "has_image": bool(about.get("icon_img") or about.get("community_icon") or sub.get("icon_img")),
    }
    if kind == "r":
        _mark(snap, source, "followers")
    else:
        snap["warnings"].append("Reddit doesn't publish follower counts for user profiles; karma is shown instead.")
    posts = []
    for child in (listing or {}).get("data", {}).get("children", []):
        d = child.get("data", {})
        posts.append({
            "id": d.get("name") or d.get("id", ""),
            "url": f"https://www.reddit.com{d.get('permalink', '')}",
            "text": (d.get("title") or "") + ("\n" + d["selftext"][:300] if d.get("selftext") else ""),
            "timestamp": _ts(d.get("created_utc")),
            "format": _reddit_format(d),
            "likes": d.get("score"), "comments": d.get("num_comments"), "shares": d.get("num_crossposts"),
            "impressions": None, "clicks": None,
        })
    snap["posts"], snap["posts_available"] = posts, True
    _mark(snap, source, "likes", "comments", "shares")
    snap["warnings"].append("Reddit doesn't expose impressions, reach or profile visits. 'Likes' are net upvotes (score).")
    return snap


# ---------------------------------------------------------------------------
# X (API v2: bearer token for public data, or the user keys from Settings via tweepy)
# ---------------------------------------------------------------------------

_X_USER_FIELDS = "public_metrics,description,profile_image_url,url,verified,created_at,name,entities"
_X_TWEET_FIELDS = "public_metrics,created_at,attachments,entities"


def _x_format(tweet: dict, media_types: dict[str, str]) -> str:
    keys = (tweet.get("attachments") or {}).get("media_keys") or []
    kinds = [media_types.get(k, "") for k in keys]
    if (tweet.get("attachments") or {}).get("poll_ids"):
        return "poll"
    if any(k in ("video", "animated_gif") for k in kinds):
        return "video"
    if len(kinds) > 1:
        return "carousel"
    if kinds:
        return "image"
    if (tweet.get("entities") or {}).get("urls"):
        return "link"
    return "text"


def _x_snapshot(url: str, user: dict, tweets: list[dict], media: list[dict], *, own_non_public: bool) -> dict:
    handle = user.get("username") or handle_from_url("x", url)
    snap = empty_snapshot("x", url, handle)
    pm = user.get("public_metrics") or {}
    snap["source"] = "api"
    snap["account"] = {
        "profile_fetched": True, "name": user.get("name"), "bio": user.get("description") or "",
        "followers": pm.get("followers_count"), "following": pm.get("following_count"),
        "total_posts": pm.get("tweet_count"), "impressions": None, "reach": None, "profile_visits": None,
        "verified": bool(user.get("verified")),
        "has_link": bool(user.get("url")), "has_image": bool(user.get("profile_image_url"))
        and "default_profile" not in (user.get("profile_image_url") or ""),
    }
    _mark(snap, "api", "followers", "total_posts", "likes", "comments", "shares", "impressions")
    media_types = {m.get("media_key"): m.get("type", "") for m in media}
    posts, profile_clicks = [], 0
    for t in tweets:
        m = t.get("public_metrics") or {}
        npm = t.get("non_public_metrics") or {}
        profile_clicks += int(npm.get("user_profile_clicks") or 0)
        posts.append({
            "id": t.get("id", ""), "url": f"https://x.com/{handle}/status/{t.get('id')}", "text": t.get("text", ""),
            "timestamp": _ts(t.get("created_at")), "format": _x_format(t, media_types),
            "likes": m.get("like_count"), "comments": m.get("reply_count"),
            "shares": (m.get("retweet_count") or 0) + (m.get("quote_count") or 0),
            "impressions": m.get("impression_count"), "clicks": npm.get("url_link_clicks"),
        })
    snap["posts"], snap["posts_available"] = posts, True
    if own_non_public and tweets:
        snap["account"]["profile_visits"] = profile_clicks
        _mark(snap, "api", "profile_visits", "clicks")
    else:
        snap["warnings"].append("Profile visits and link clicks need the account owner's API keys (last 30 days only).")
    snap["warnings"].append("X doesn't expose reach (unique viewers); impressions are shown instead.")
    return snap


def _x_error(status: int, detail: str = "") -> FetchError:
    if status == 401:
        return FetchError("X rejected the API credentials. Check the X keys in Settings.", code="expired")
    if status == 402:
        return FetchError(
            "X is connected, but your X developer account has no API credits left. Add credits in the X developer "
            "console (console.x.com → Billing), then re-run the audit, or enter the numbers manually.",
            code="payment",
        )
    if status == 403:
        return FetchError("Your X API plan doesn't allow reading this data (a paid X API tier is needed). " + detail,
                          code="permission")
    if status == 429:
        return FetchError("X API rate limit reached (common on the free tier). Try again later.", code="rate_limited")
    if status == 404:
        return FetchError("X account not found.", code="not_found")
    return FetchError(f"X API error {status}. {detail}".strip())


async def _x_via_bearer(url: str, token: str, start_iso: str) -> dict:
    handle = handle_from_url("x", url)
    async with httpx.AsyncClient(timeout=20, headers={"Authorization": f"Bearer {token}"}) as client:
        r = await client.get(f"https://api.twitter.com/2/users/by/username/{quote(handle)}",
                             params={"user.fields": _X_USER_FIELDS})
        if r.status_code != 200:
            raise _x_error(r.status_code, r.text[:160])
        user = r.json().get("data")
        if not user:
            raise FetchError("X account not found.", code="not_found")
        r = await client.get(f"https://api.twitter.com/2/users/{user['id']}/tweets", params={
            "max_results": "100", "tweet.fields": _X_TWEET_FIELDS, "exclude": "replies,retweets",
            "expansions": "attachments.media_keys", "media.fields": "type", "start_time": start_iso,
        })
        if r.status_code != 200:
            raise _x_error(r.status_code, r.text[:160])
        body = r.json()
    return _x_snapshot(url, user, body.get("data", []), (body.get("includes") or {}).get("media", []),
                       own_non_public=False)


async def _x_via_user_keys(url: str, keys: dict, start_iso: str, *, competitor: bool) -> dict:
    import asyncio

    import tweepy  # installed with the "publish" extra (Docker image)

    def _run() -> dict:
        client = tweepy.Client(consumer_key=keys["api_key"], consumer_secret=keys["api_secret"],
                               access_token=keys["access_token"], access_token_secret=keys["access_secret"])
        handle = handle_from_url("x", url)
        try:
            me = client.get_me(user_auth=True).data
            user_resp = client.get_user(username=handle, user_fields=_X_USER_FIELDS.split(","), user_auth=True)
            user = user_resp.data
            if user is None:
                raise FetchError("X account not found.", code="not_found")
            own = not competitor and me is not None and str(me.id) == str(user.id)
            fields = _X_TWEET_FIELDS.split(",") + (["non_public_metrics"] if own else [])
            resp = client.get_users_tweets(
                user.id, max_results=100, tweet_fields=fields, exclude=["replies", "retweets"],
                expansions=["attachments.media_keys"], media_fields=["type"], start_time=start_iso, user_auth=True,
            )
        except tweepy.TweepyException as exc:
            status = getattr(getattr(exc, "response", None), "status_code", 0) or 0
            raise _x_error(status, str(exc)[:160]) from exc
        tweets = [t.data for t in (resp.data or [])]
        media = [m.data for m in ((resp.includes or {}).get("media") or [])]
        return _x_snapshot(url, user.data, tweets, media, own_non_public=own)

    return await asyncio.to_thread(_run)


async def x_credentials() -> dict:
    return {
        "bearer": await llm.get_key_async("TWITTER_BEARER_TOKEN"),
        "api_key": await llm.get_key_async("TWITTER_API_KEY"),
        "api_secret": await llm.get_key_async("TWITTER_API_SECRET"),
        "access_token": await llm.get_key_async("TWITTER_ACCESS_TOKEN"),
        "access_secret": await llm.get_key_async("TWITTER_ACCESS_SECRET"),
    }


def _has_user_keys(keys: dict) -> bool:
    return all(keys.get(k) for k in ("api_key", "api_secret", "access_token", "access_secret"))


async def fetch_x(url: str, start_ts: float, *, competitor: bool = False) -> dict:
    keys = await x_credentials()
    start_iso = datetime.fromtimestamp(start_ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if _has_user_keys(keys):
        try:
            return await _x_via_user_keys(url, keys, start_iso, competitor=competitor)
        except ImportError:
            logger.info("tweepy not installed; falling back to bearer token for X")
    if keys.get("bearer"):
        return await _x_via_bearer(url, keys["bearer"], start_iso)
    raise FetchError(
        "X isn't connected. Add an X API bearer token or the X API keys in Settings (a paid X API tier is "
        "needed for regular reads), or enter the numbers manually.",
        code="not_connected",
    )


# ---------------------------------------------------------------------------
# LinkedIn (Community Management API, organisation pages)
# ---------------------------------------------------------------------------

LINKEDIN_API = "https://api.linkedin.com/rest"


def _li_post_format(post: dict) -> str:
    content = post.get("content") or {}
    if "multiImage" in content:
        return "carousel"
    if "poll" in content:
        return "poll"
    if "article" in content:
        return "link"
    media = content.get("media") or {}
    media_id = str(media.get("id") or "")
    if "video" in media_id:
        return "video"
    if "document" in media_id:
        return "document"
    if "image" in media_id:
        return "image"
    return "text"


class LinkedInClient:
    """Minimal Rest.li client. Query strings are built by hand because Rest.li needs literal
    parentheses/commas with URL-encoded URNs inside List(...)."""

    def __init__(self, token: str, version: str) -> None:
        self.headers = {
            "Authorization": f"Bearer {token}",
            "LinkedIn-Version": version,
            "X-Restli-Protocol-Version": "2.0.0",
        }

    async def get(self, client: httpx.AsyncClient, path_and_query: str) -> dict:
        r = await client.get(f"{LINKEDIN_API}{path_and_query}", headers=self.headers)
        if r.status_code == 401:
            raise FetchError("LinkedIn connection expired. Reconnect LinkedIn on the audit page.", code="expired")
        if r.status_code == 403:
            raise FetchError(
                "LinkedIn denied access. The app needs Community Management API approval with the "
                "r_organization_social and rw_organization_admin permissions, and you must be an admin of the page.",
                code="permission",
            )
        if r.status_code == 404:
            raise FetchError("LinkedIn page not found or not managed by the connected account.", code="not_found")
        if r.status_code == 429:
            raise FetchError("LinkedIn rate limit reached. Try again later.", code="rate_limited")
        if r.status_code >= 400:
            raise FetchError(f"LinkedIn API error {r.status_code}: {r.text[:160]}")
        return r.json()


def _time_interval(start_ts: float, end_ts: float) -> str:
    return f"(timeRange:(start:{int(start_ts * 1000)},end:{int(end_ts * 1000)}),timeGranularityType:DAY)"


def _sum_stats(elements: list[dict], key: str) -> dict:
    total: dict[str, int] = {}
    for e in elements:
        for k, v in (e.get(key) or {}).items():
            if isinstance(v, (int, float)):
                total[k] = total.get(k, 0) + v
    return total


async def fetch_linkedin(url: str, start_ts: float, end_ts: float, *, competitor: bool = False) -> dict:
    from aicmo.sma import linkedin as li_auth

    handle = handle_from_url("linkedin", url)
    snap = empty_snapshot("linkedin", url, handle)
    if competitor:
        raise FetchError(
            "LinkedIn doesn't give API access to other companies' pages or analytics. Competitor metrics are "
            "unavailable; only AI analysis of what you describe can be used.",
            code="permission",
        )
    if "/in/" in url:
        raise FetchError("LinkedIn personal-profile analytics aren't available via the API. Use a company page URL "
                         "(linkedin.com/company/...), or enter the numbers manually.", code="permission")
    token = await li_auth.get_valid_token()
    if not token:
        raise FetchError("LinkedIn isn't connected. Click 'Connect LinkedIn' on the audit page.", code="not_connected")
    api = LinkedInClient(token, await li_auth.api_version())
    async with httpx.AsyncClient(timeout=25) as client:
        org = (await api.get(client, f"/organizations?q=vanityName&vanityName={quote(handle)}")).get("elements") or []
        if not org:
            raise FetchError(f"LinkedIn page '{handle}' not found.", code="not_found")
        org = org[0]
        urn = f"urn:li:organization:{org['id']}"
        enc = quote(urn, safe="")
        followers = (await api.get(client, f"/networkSizes/{enc}?edgeType=COMPANY_FOLLOWED_BY_MEMBER")).get("firstDegreeSize")
        interval = _time_interval(start_ts, end_ts)
        totals = _sum_stats((await api.get(
            client, f"/organizationalEntityShareStatistics?q=organizationalEntity&organizationalEntity={enc}&timeIntervals={interval}",
        )).get("elements") or [], "totalShareStatistics")
        try:
            page = (await api.get(
                client, f"/organizationPageStatistics?q=organization&organization={enc}&timeIntervals={interval}",
            )).get("elements") or []
            page_views = sum(
                int(((e.get("totalPageStatistics") or {}).get("views") or {}).get("allPageViews", {}).get("pageViews") or 0)
                for e in page
            )
        except FetchError as exc:
            page_views = None
            snap["warnings"].append(f"Page views unavailable: {exc}")
        posts_raw = (await api.get(client, f"/posts?q=author&author={enc}&count=50&sortBy=LAST_MODIFIED")).get("elements") or []
        in_range = [p for p in posts_raw if (_ts(p.get("createdAt") or p.get("publishedAt")) or 0) >= start_ts]
        stats: dict[str, dict] = {}
        for i in range(0, len(in_range), 20):
            batch = in_range[i:i + 20]
            shares = ",".join(quote(p["id"], safe="") for p in batch if ":share:" in p["id"])
            ugc = ",".join(quote(p["id"], safe="") for p in batch if ":ugcPost:" in p["id"])
            query = f"/organizationalEntityShareStatistics?q=organizationalEntity&organizationalEntity={enc}"
            if shares:
                query += f"&shares=List({shares})"
            if ugc:
                query += f"&ugcPosts=List({ugc})"
            if shares or ugc:
                for e in (await api.get(client, query)).get("elements") or []:
                    key = e.get("share") or e.get("ugcPost")
                    if key:
                        stats[key] = e.get("totalShareStatistics") or {}

    snap["source"] = "api"
    snap["account"] = {
        "profile_fetched": True, "name": org.get("localizedName"),
        "bio": org.get("localizedDescription") or (org.get("description") or {}).get("localized", {}).get("en_US", ""),
        "followers": followers, "following": None, "total_posts": None,
        "impressions": totals.get("impressionCount"), "reach": totals.get("uniqueImpressionsCount"),
        "profile_visits": page_views, "verified": None,
        "has_link": bool(org.get("localizedWebsite") or org.get("website")),
        "has_image": bool(org.get("logoV2")),
    }
    _mark(snap, "api", "followers", "impressions", "reach", "likes", "comments", "shares", "clicks")
    if page_views is not None:
        _mark(snap, "api", "profile_visits")
    posts = []
    for p in in_range:
        s = stats.get(p["id"], {})
        posts.append({
            "id": p["id"], "url": f"https://www.linkedin.com/feed/update/{p['id']}/",
            "text": p.get("commentary") or "", "timestamp": _ts(p.get("createdAt") or p.get("publishedAt")),
            "format": _li_post_format(p),
            "likes": s.get("likeCount"), "comments": s.get("commentCount"), "shares": s.get("shareCount"),
            "impressions": s.get("impressionCount"), "clicks": s.get("clickCount"),
        })
    snap["posts"], snap["posts_available"] = posts, True
    snap["warnings"].append("'Total posts' isn't exposed by LinkedIn; post counts cover the selected period.")
    return snap


async def fetch(platform: str, url: str, start_ts: float, end_ts: float, *, competitor: bool = False) -> dict:
    if platform == "reddit":
        return await fetch_reddit(url, competitor=competitor)
    if platform == "x":
        return await fetch_x(url, start_ts, competitor=competitor)
    if platform == "linkedin":
        return await fetch_linkedin(url, start_ts, end_ts, competitor=competitor)
    raise FetchError(f"{platform} isn't supported by the audit yet.", code="not_found")


def manual_snapshot(platform: str, url: str, raw: dict) -> dict:
    """Snapshot from numbers the user typed in (source = "manual")."""
    from aicmo.tools.social_audit import normalize_manual_metrics

    m = normalize_manual_metrics(raw)
    snap = empty_snapshot(platform, url, handle_from_url(platform, url))
    snap["source"] = "manual"
    snap["account"] = {
        "profile_fetched": False, "followers": m.get("followers"), "total_posts": None,
        "impressions": _num(raw.get("impressions")), "reach": _num(raw.get("reach")),
        "profile_visits": _num(raw.get("profile_visits")),
    }
    for key in ("followers", "impressions", "reach", "profile_visits"):
        if snap["account"].get(key) is not None:
            snap["availability"][key] = "manual"
    posts = []
    for i, p in enumerate(raw.get("posts") or m.get("top_posts") or []):
        posts.append({
            "id": f"manual-{i}", "url": p.get("url", ""), "text": p.get("title") or p.get("text") or "",
            "timestamp": _ts(p.get("date")) if p.get("date") else None, "format": p.get("format") or "other",
            "likes": _num(p.get("likes")), "comments": _num(p.get("comments")), "shares": _num(p.get("shares")),
            "impressions": _num(p.get("impressions")), "clicks": None,
        })
    snap["posts"] = posts
    snap["posts_available"] = any(p["timestamp"] for p in posts)
    snap["manual"] = {"posts_per_week": m.get("posts_per_week"), "posts_last_30d": m.get("posts_last_30d"),
                      "avg_engagement": m.get("avg_engagement"), "notes": m.get("notes")}
    if posts:
        _mark(snap, "manual", "likes", "comments")
    snap["warnings"].append("Numbers entered manually.")
    return snap


def _num(value) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(float(str(value).replace(",", "")))
    except ValueError:
        return None
