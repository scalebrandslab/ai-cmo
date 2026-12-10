"""Growth features: social audit, Reddit/X reply drafts, LinkedIn posts + carousels,
blogs, and client ICP audits.

All LLM calls go through aicmo.llm (OpenAI or Gemini). Nothing here publishes anything:
replies are created as *pending* approvals and only go out when the user approves them
on the Review & Publish page (and AICMO_AUTO_PUBLISH=1 is set).
"""

from __future__ import annotations

import html as html_lib
import json
import logging
import re
import time
from datetime import date, timedelta

import httpx

from aicmo import llm, storage
from aicmo.storage import growth as gstore
from aicmo.tools import social_audit

logger = logging.getLogger(__name__)

LINKEDIN_AUDIENCE = (
    "Owners, founders and CEOs of established businesses (service firms, B2B companies, clinics, agencies, "
    "coaches, local and regional brands) who rely on referrals, outbound or paid ads and feel stuck. They don't "
    "see themselves as 'content people' and think podcasts and short-form video are vanity or only for "
    "influencers. They have NOT yet realised that one long-form conversation can become a month of "
    "trust-building clips that shortens their sales cycle."
)


def _brand_context(project: dict) -> str:
    # "auto" is the placeholder for "not detected yet", not the automotive industry.
    category = project.get("category") or ""
    if category.strip().lower() in ("", "auto"):
        category = "not known yet - infer it from the website"
    return f"{project['brand_name']} ({project['url']}), category: {category}"


# ---------------------------------------------------------------------------
# Website text (used by reply drafting and ICP audits)
# ---------------------------------------------------------------------------


async def fetch_page_text(url: str, max_chars: int = 8000) -> str:
    """Plain-text version of a page: title, meta description and visible text."""
    from aicmo.tools.crawl import _extract_html_metadata
    from aicmo.tools.social_links import _HEADERS, _normalize_site_url

    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True, headers=_HEADERS) as client:
            resp = await client.get(_normalize_site_url(url))
            resp.raise_for_status()
            raw = resp.text
    except Exception as exc:
        logger.info("Could not fetch %s: %s", url, exc)
        return ""
    meta = _extract_html_metadata(raw)
    body = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", raw)
    body = html_lib.unescape(re.sub(r"(?s)<[^>]+>", " ", body))
    body = re.sub(r"\s+", " ", body).strip()
    return f"{meta}\n\n{body}"[:max_chars]


# ---------------------------------------------------------------------------
# Feature 2 — Social media audit
# ---------------------------------------------------------------------------


async def _score_and_save(platform: str, url: str, metrics: dict, brand: dict, *, source: str, owner: dict) -> dict:
    report, error = {}, ""
    try:
        report = await social_audit.score_account(platform, url, metrics, brand)
    except llm.LLMNotConfigured as exc:
        error = str(exc)
    except Exception as exc:
        logger.warning("Audit scoring failed for %s: %s", url, exc)
        error = f"AI scoring failed: {exc}"
    return await gstore.save_social_audit(platform, url, source=source, metrics=metrics, report=report, error=error, **owner)


async def run_social_audit(*, project: dict | None = None, client: dict | None = None) -> list[dict]:
    """Audit every linked account. Platforms that can't be fetched keep their last manual
    numbers (re-scored), or are saved with needs_manual so the UI asks for input."""
    entity = project or client
    owner = {"project_id": project["id"]} if project else {"client_id": client["id"]}
    brand = {"brand_name": entity.get("brand_name") or entity.get("name"), "url": entity["url"],
             "category": entity.get("category", "")}
    previous = {a["platform"]: a for a in await gstore.latest_social_audits(**owner)}
    for platform, url in (entity.get("social_links") or {}).items():
        try:
            metrics = await social_audit.fetch_metrics(platform, url)
            await _score_and_save(platform, url, metrics, brand, source="auto", owner=owner)
        except NotImplementedError as exc:
            prior = previous.get(platform)
            if prior and prior["source"] == "manual" and prior["url"] == url:
                await _score_and_save(platform, url, prior["metrics"], brand, source="manual", owner=owner)
            else:
                await gstore.save_social_audit(platform, url, source="needs_manual", error=str(exc), **owner)
        except Exception as exc:
            logger.info("Fetching %s failed: %s", url, exc)
            await gstore.save_social_audit(
                platform, url, source="needs_manual", error=f"Couldn't fetch automatically ({exc}). Enter the numbers manually.", **owner,
            )
    return await gstore.latest_social_audits(**owner)


async def save_manual_audit(platform: str, raw_metrics: dict, *, project: dict | None = None, client: dict | None = None) -> dict:
    entity = project or client
    owner = {"project_id": project["id"]} if project else {"client_id": client["id"]}
    url = (entity.get("social_links") or {}).get(platform, "")
    brand = {"brand_name": entity.get("brand_name") or entity.get("name"), "url": entity["url"],
             "category": entity.get("category", "")}
    metrics = social_audit.normalize_manual_metrics(raw_metrics)
    return await _score_and_save(platform, url, metrics, brand, source="manual", owner=owner)


# ---------------------------------------------------------------------------
# Feature 3 — Reddit & X reply drafts (always go to Review & Publish as pending)
# ---------------------------------------------------------------------------

_QUERY_SYSTEM = """You plan community research for a brand. Suggest search queries that find Reddit and X
posts where the brand's ideal customers ask for help, recommendations, or complain about the problem the
product solves. Prefer problem-language over brand names. Return JSON: {"queries": ["...", ...]} (4-6 short queries)."""

_REPLY_SYSTEM = """You write genuinely helpful community replies on behalf of a brand.
Rules:
- First decide if the post is relevant: would a knowledgeable person from this brand have something useful to add?
- The reply must help the poster even if they never click anything. Lead with a concrete answer or tip.
- Mention the product or link a blog ONLY when it directly solves what the poster asked. Most replies should
  NOT mention the product. Never more than one link. Disclose affiliation when mentioning the product
  (e.g. "I work on X").
- Sound like a person: no hype, no marketing words, no hashtags, no emojis on Reddit. Match the community tone.
- Reddit replies: 40-150 words. X replies: max 260 characters.
Return JSON: {"items": [{"index": <int>, "relevant": true|false, "reason": "<short>",
 "reply": "<text or empty>", "mentions_product": true|false, "link_used": "<url or empty>"}]}"""


async def _reply_queries(project: dict) -> list[str]:
    keywords = [k["keyword"] for k in await storage.list_tracked_keywords(project["id"])][:10]
    site = await fetch_page_text(project["url"], max_chars=2000)
    data = await llm.chat_json(
        _QUERY_SYSTEM,
        f"Brand: {_brand_context(project)}\nTracked keywords: {', '.join(keywords) or 'none'}\nWebsite:\n{site}",
        temperature=0.3,
    )
    queries = [q.strip() for q in (data.get("queries") if isinstance(data, dict) else []) or [] if isinstance(q, str) and q.strip()]
    return queries[:6] or keywords[:4] or [project["brand_name"]]


async def _search_reddit(queries: list[str]) -> tuple[list[dict], str]:
    """Returns (posts, error). Uses Reddit's official API when credentials are configured."""
    import asyncio

    from aicmo.tools.community_providers import RedditProvider

    posts: list[dict] = []
    for q in queries:
        try:
            data = await social_audit.reddit_get("/search", {"q": q, "sort": "relevance", "t": "month", "limit": "10"})
        except social_audit.RedditBlocked as exc:
            return posts, str(exc)
        except Exception as exc:
            logger.info("Reddit search failed for %r: %s", q, exc)
            continue
        for h in RedditProvider.parse_search_response(data, "reply_finder"):
            posts.append({"platform": "reddit", "id": h.detail_id, "url": h.url, "title": h.title,
                          "text": h.preview, "community": f"r/{h.extra_param_1}", "comments": h.comments_count or 0,
                          "score": h.raw_score or 0, "age_days": h.age_days, "query": q})
        await asyncio.sleep(1)  # be polite to Reddit's rate limits
    return posts, ""


async def _search_x(queries: list[str], project: dict) -> tuple[list[dict], bool]:
    from aicmo.tools.community_providers import QuerySpec, SearchQueryPlan, TwitterProvider

    provider = TwitterProvider()
    if not provider.is_enabled:
        return [], False
    specs = [QuerySpec(query=q, source="reply_finder", intent_type="opportunity", matched_terms=[q]) for q in queries[:3]]
    result = await provider.search(project["brand_name"], project.get("category", ""), SearchQueryPlan(provider_queries={"twitter": specs}))
    posts = [{"platform": "x", "id": h.detail_id, "url": h.url, "title": h.title, "text": h.preview,
              "community": f"@{h.author}" if h.author else "X", "comments": h.comments_count or 0,
              "score": h.raw_score or 0, "age_days": h.age_days, "query": h.matched_query}
             for h in getattr(result, "hits", []) if h.detail_id]
    return posts, True


async def find_reply_opportunities(project: dict, limit: int = 8) -> dict:
    """Search Reddit (and X when configured), draft replies, queue them as pending approvals."""
    from aicmo.services.approval_service import create_approval

    if not await llm.has_llm_key():
        raise llm.LLMNotConfigured()
    queries = await _reply_queries(project)
    reddit_posts, reddit_error = await _search_reddit(queries)
    x_posts, x_enabled = await _search_x(queries, project)
    notes = [reddit_error] if reddit_error else []
    if not x_enabled:
        notes.append("X search is off: add TWITTER_BEARER_TOKEN or TAVILY_API_KEY to search X.")

    existing = {a["target_url"] for a in await storage.list_approvals(limit=500) if a.get("project_id") == project["id"]}
    seen: set[str] = set()
    candidates = []
    for p in reddit_posts + x_posts:
        if p["url"] in seen or p["url"] in existing or (p["age_days"] is not None and p["age_days"] > 30):
            continue
        seen.add(p["url"])
        candidates.append(p)
    candidates.sort(key=lambda p: (p["comments"] + p["score"]), reverse=True)
    candidates = candidates[: limit * 2]
    if not candidates:
        return {"queries": queries, "found": 0, "drafted": [], "skipped": 0, "x_enabled": x_enabled, "notes": notes}

    blogs = [b for b in await gstore.list_content_items(project["id"], "blog", status="published") if b["published_url"]]
    blog_list = "\n".join(f"- {b['title']}: {b['published_url']}" for b in blogs) or "none yet"
    site = await fetch_page_text(project["url"], max_chars=2500)
    post_list = "\n\n".join(
        f"[{i}] {p['platform'].upper()} {p['community']}\nTitle: {p['title']}\nText: {p['text'][:600]}"
        for i, p in enumerate(candidates)
    )
    data = await llm.chat_json(
        _REPLY_SYSTEM,
        f"Brand: {_brand_context(project)}\nWhat the product does (from its website):\n{site}\n\n"
        f"Published blog posts you may link when they directly answer the question:\n{blog_list}\n\n"
        f"Posts:\n{post_list}",
        temperature=0.6,
        timeout=180,
    )
    items = data.get("items", []) if isinstance(data, dict) else []

    drafted, skipped = [], 0
    for item in items:
        try:
            post = candidates[int(item.get("index"))]
        except (TypeError, ValueError, IndexError):
            continue
        reply = (item.get("reply") or "").strip()
        if not item.get("relevant") or not reply or len(drafted) >= limit:
            skipped += 1
            continue
        if post["platform"] == "reddit":
            approval_type, payload = "reddit_reply", {"parent_id": post["id"], "body": reply}
        else:
            approval_type, payload = "twitter_reply", {"tweet_id": post["id"], "text": reply[:280]}
        try:
            approval = await create_approval(
                project["id"], approval_type, payload,
                title=post["title"][:200], target_label=post["community"], target_url=post["url"],
                agent_name="Reply Finder",
            )
        except ValueError as exc:
            logger.info("Skipping reply draft: %s", exc)
            skipped += 1
            continue
        drafted.append({"approval_id": approval["id"], "platform": post["platform"], "post_url": post["url"],
                        "post_title": post["title"], "mentions_product": bool(item.get("mentions_product")),
                        "link_used": item.get("link_used", "")})
    return {"queries": queries, "found": len(candidates), "drafted": drafted, "skipped": skipped,
            "x_enabled": x_enabled, "notes": notes}


# ---------------------------------------------------------------------------
# Feature 4 — LinkedIn weekly topics, posts and carousel
# ---------------------------------------------------------------------------

_TOPICS_SYSTEM = f"""You plan a weekly LinkedIn content calendar for a founder/agency.
Audience: {LINKEDIN_AUDIENCE}
Every topic must move this audience one step toward believing that podcasts and short-form video can grow
their business. Name their problem before the solution. Mix angles: contrarian takes, the repurposing math,
sales-cycle/trust, cost of ads vs owned attention, objections (camera-shy, no time), realistic expectations.
Return JSON: {{"topics": [{{"topic": "<post title>", "angle": "<core insight + carousel spine, 1-2 sentences>"}}]}}"""

_POST_SYSTEM = f"""You write one LinkedIn post plus a matching carousel.
Audience: {LINKEDIN_AUDIENCE}
Voice: operator-to-operator, plain words (grade 5-7), short lines with one idea per line and blank lines between.
Confident, not hype. Banned: game-changer, unlock, leverage, "in today's fast-paced world", "let's dive in".
Facts: do NOT invent statistics, quotes or claims about named people/companies. If a claim needs a source,
phrase it as an opinion or general observation, and list anything that should be fact-checked in claims_to_verify.

Post (180-260 words): 1) hook in lines 1-2 under 140 characters that works before "see more";
2) tension: the pain they feel now; 3) insight: the reframe; 4) how it works: 3-5 short numbered steps;
5) one-line takeaway; 6) a soft CTA that invites comments; 7) 0-3 hashtags at the end.

Carousel: 7 to 9 slides. Slide 1 kind "cover" (headline <= 10 words). Slide 2 the problem, slide 3 the reframe,
then 2-4 proof/step slides (kind "body", <= 30 words each), a summary slide, and a final kind "cta" slide.
One idea per slide. Wrap the key phrase of each slide title in **double asterisks**.

Return JSON: {{"post": "<full post text>", "alt_hooks": ["<hook>", "<hook>"],
 "slides": [{{"kind": "cover|body|cta", "kicker": "<2-4 words>", "title": "<headline>", "body": "<optional short text>"}}],
 "claims_to_verify": ["..."], "suggested_time": "<day and time>"}}"""


def _next_tuesday(after: date) -> date:
    return after + timedelta(days=((1 - after.weekday()) % 7) or 7)


async def generate_linkedin_topics(project: dict, weeks: int = 8) -> list[dict]:
    existing = await gstore.list_linkedin_topics(project["id"])
    used_titles = "\n".join(f"- {t['topic']}" for t in existing) or "none"
    data = await llm.chat_json(
        _TOPICS_SYSTEM,
        f"Brand posting these: {_brand_context(project)}\nCreate {weeks} new weekly topics.\n"
        f"Don't repeat these existing topics:\n{used_titles}",
        temperature=0.8,
    )
    topics = [t for t in (data.get("topics") if isinstance(data, dict) else []) or [] if isinstance(t, dict) and t.get("topic")]
    start = date.fromisoformat(existing[-1]["week_start"]) if existing else date.today() - timedelta(days=1)
    rows = []
    for t in topics[:weeks]:
        start = _next_tuesday(start)
        rows.append({"week_start": start.isoformat(), "topic": str(t["topic"])[:200], "angle": str(t.get("angle", ""))[:500]})
    return await gstore.add_linkedin_topics(project["id"], rows)


async def generate_linkedin_post(project: dict, *, topic_id: int | None = None, custom_topic: str = "") -> dict:
    topic = None
    if custom_topic.strip():
        topic = {"id": None, "topic": custom_topic.strip(), "angle": "", "week_start": ""}
    else:
        topics = await gstore.list_linkedin_topics(project["id"])
        if topic_id is not None:
            topic = next((t for t in topics if t["id"] == topic_id), None)
            if topic is None:
                raise ValueError("Topic not found")
        else:
            topic = next((t for t in topics if not t["content_item_id"]), None)
            if topic is None:
                topics = await generate_linkedin_topics(project)
                topic = next((t for t in topics if not t["content_item_id"]), None)
            if topic is None:
                raise ValueError("Couldn't create a topic list")

    data: dict = {}
    for _ in range(2):  # retry once if the carousel length is off
        data = await llm.chat_json(
            _POST_SYSTEM,
            f"Topic: {topic['topic']}\nAngle: {topic.get('angle') or 'your choice'}\n"
            f"Author / brand: {_brand_context(project)}",
            temperature=0.7,
            timeout=180,
        )
        if isinstance(data, dict) and 7 <= len(data.get("slides") or []) <= 9 and data.get("post"):
            break
    if not isinstance(data, dict) or not data.get("post"):
        raise ValueError("The model didn't return a post")
    slides = [s for s in data.get("slides") or [] if isinstance(s, dict) and s.get("title")][:9]
    item = await gstore.create_content_item(
        project["id"], "linkedin", topic["topic"], data["post"],
        {"slides": slides, "alt_hooks": data.get("alt_hooks", [])[:2], "claims_to_verify": data.get("claims_to_verify", []),
         "suggested_time": data.get("suggested_time", ""), "topic_id": topic["id"], "week_start": topic.get("week_start", "")},
    )
    if topic["id"]:
        await gstore.mark_topic_used(topic["id"], item["id"])
    return item


async def carousel_pdf(item: dict, project: dict) -> bytes:
    from aicmo.tools.carousel import render_carousel_pdf

    handle = (project.get("social_links") or {}).get("linkedin", "").rstrip("/").rsplit("/", 1)[-1]
    return await render_carousel_pdf(item["data"].get("slides", []), project["brand_name"], handle)


# ---------------------------------------------------------------------------
# Feature 5 — Blogs (draft -> approved -> published with link)
# ---------------------------------------------------------------------------

_BLOG_SYSTEM = """You are a senior content marketer writing an SEO blog post for a brand.
Write for the brand's ideal customer, answer the search intent fully, use clear H2/H3 headings, short paragraphs,
concrete examples and a practical checklist or steps. 1200-1800 words. Mention the brand naturally once or twice,
with a soft call to action at the end. Do not invent statistics, quotes or customer names.
Return JSON: {"title": "...", "slug": "kebab-case", "meta_description": "<= 155 chars",
 "keywords": ["..."], "body_markdown": "<full article in Markdown, starting with an intro paragraph (no H1)>"}"""


async def generate_blog(project: dict, topic: str, keywords: str = "") -> dict:
    site = await fetch_page_text(project["url"], max_chars=2500)
    data = await llm.chat_json(
        _BLOG_SYSTEM,
        f"Brand: {_brand_context(project)}\nWhat the product does:\n{site}\n\nTopic: {topic}\n"
        f"Target keywords: {keywords or 'choose sensible ones'}",
        temperature=0.6,
        timeout=240,
    )
    if not isinstance(data, dict) or not data.get("body_markdown"):
        raise ValueError("The model didn't return a blog post")
    return await gstore.create_content_item(
        project["id"], "blog", str(data.get("title") or topic)[:200], data["body_markdown"],
        {"slug": data.get("slug", ""), "meta_description": data.get("meta_description", ""),
         "keywords": data.get("keywords", []), "topic": topic},
    )


# ---------------------------------------------------------------------------
# Feature 6 — Client ICP audit
# ---------------------------------------------------------------------------

_ICP_SYSTEM = """You are a B2B/B2C go-to-market strategist. From a company's website and social content, work out
its Ideal Customer Profile and judge whether its current content speaks to that customer.
Be specific to this company, not generic. If the evidence is thin, say so in the summary.
Return JSON:
{
 "summary": "<3-4 sentences: who they should target and the biggest content gap>",
 "segments": [{"name": "...", "who": "<role/demographics/company size>", "buying_triggers": ["..."], "priority": "primary|secondary"}],
 "pains": ["<customer problem in the customer's words>", ...],
 "goals": ["..."],
 "objections": ["..."],
 "where_they_hang_out": [{"channel": "<platform or place>", "specifics": "<named subreddits, groups, podcasts, events, hashtags>", "why": "..."}],
 "messaging_angles": ["..."],
 "content_fit": {"score": <0-100>, "verdict": "<1-2 sentences>", "working": ["..."], "gaps": ["..."],
                 "recommendations": [{"title": "...", "detail": "..."}]}
}"""


async def run_icp_audit(client: dict, content_notes: str = "") -> dict:
    if not await llm.has_llm_key():
        raise llm.LLMNotConfigured()
    site = await fetch_page_text(client["url"], max_chars=7000)
    social_lines = []
    for platform, url in (client.get("social_links") or {}).items():
        try:
            m = await social_audit.fetch_metrics(platform, url)
            posts = "; ".join(p["title"] for p in m.get("top_posts", []) if p.get("title"))
            social_lines.append(f"{platform} ({url}): followers={m.get('followers')}, posts/week={m.get('posts_per_week')}, "
                                f"avg engagement={m.get('avg_engagement')}. Top posts: {posts or 'n/a'}")
        except Exception as exc:
            social_lines.append(f"{platform} ({url}): could not fetch automatically ({exc})")
    user = (
        f"Company: {client['name']} ({client['url']})\n\nWebsite text:\n{site or '(website could not be fetched)'}\n\n"
        f"Social accounts:\n" + ("\n".join(social_lines) or "none provided") +
        f"\n\nNotes / pasted recent content from the user:\n{content_notes.strip() or 'none'}"
    )
    report = await llm.chat_json(_ICP_SYSTEM, user, temperature=0.4, timeout=180)
    if not isinstance(report, dict):
        raise ValueError("Unexpected ICP report format")
    report["generated_at"] = int(time.time())
    report["inputs"] = {"website_fetched": bool(site), "social": social_lines, "content_notes": content_notes.strip()[:2000]}
    return await gstore.update_client(client["id"], icp_report=report)


def dumps(obj) -> str:
    return json.dumps(obj, default=str)
