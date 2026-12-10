# AI-CMO — Low-Level Design (LLD)

**Audience:** engineers implementing or debugging features. Read [HLD.md](HLD.md) first for the big picture.

---

## 1. Repository layout

```
aicmo/
  llm.py                  # the only LLM gateway (OpenAI / Gemini), retries, chat_json()
  monitoring.py           # 6-stage scan pipeline
  scheduler.py            # APScheduler cron jobs per project
  background/             # worker, task storage, executors (scan, report, graph)
  services/
    monitoring_service.py # create/remove monitors (+ social link discovery on create)
    approval_service.py   # approval queue, preview + publish gate
    growth_service.py     # social audit, replies, LinkedIn, blogs, ICP audit
    intelligence_service.py
  storage/
    _db.py                # schema + versioned migrations
    projects.py           # projects + social_links
    growth.py             # social_audits, content_items, linkedin_topics, clients
    approvals.py, scans.py, ...  (one module per domain)
  tools/
    social_links.py       # find profile links in homepage HTML
    social_audit.py       # Reddit / YouTube / X stats, metric maths, LLM scoring
    carousel.py           # carousel HTML + PDF (Playwright)
    publishers.py         # Reddit/X posting (dry-run unless approved + AICMO_AUTO_PUBLISH=1)
    community_providers.py, crawl.py, seo_audit.py, geo*.py, ...
  web/
    app.py                # FastAPI app, middleware, SPA hosting, startup
    routers/              # one router per domain (growth.py = new features)
frontend/src/
  api/                    # typed fetch wrappers (growth.ts = new features)
  components/growth/      # shared UI: layout, cards, SocialAuditPanel
  components/social/      # SocialLinksFields
  components/project/     # ProjectHeader, SocialLinksBar, ProjectTabs
  pages/                  # Dashboard, Project, GrowthPages (Social/Replies/LinkedIn/Blogs), Clients, Approvals, Chat
docs/                     # HLD.md, LLD.md
```

## 2. LLM gateway (`aicmo/llm.py`)

### Key resolution
`get_key_async(name)`: per-request `X-User-Keys` header (ContextVar) → env for `OPENAI_API_KEY`/`OPENAI_BASE_URL`/`AICMO_MODEL_DEFAULT` → DB `settings` table → env → default.

### Provider resolution (`_resolve_provider`)
| Condition | api_key | base_url | default model |
|---|---|---|---|
| `OPENAI_API_KEY` set | it | `OPENAI_BASE_URL` (normalised) or OpenAI | `gpt-5.4` |
| else `GEMINI_API_KEY` or `GOOGLE_AI_API_KEY` set | it | `https://generativelanguage.googleapis.com/v1beta/openai/` | `gemini-3.8-flash` |
| neither | none → `LLMNotConfigured` from `chat_json` | | |

`AICMO_MODEL_DEFAULT` always overrides the model. To run **every** feature (including the older agents/reports) on Gemini, set `OPENAI_API_KEY`=Gemini key, `OPENAI_BASE_URL`=the Gemini URL above, `AICMO_MODEL_DEFAULT=gemini-3.8-flash`.

### Functions
| Function | Use |
|---|---|
| `chat_completion(system, user, ...)` | plain text, retry with backoff (8 attempts, honours provider retry hints) |
| `chat_completion_messages(messages, ...)` | multi-turn |
| `chat_json(system, user, ...)` | appends "JSON only" instruction, parses with `extract_json` (strips fences/prose), retries once on bad JSON, raises `LLMNotConfigured` without a key |
| `has_llm_key()` | true if OpenAI or Gemini key resolves |

## 3. Data model

SQLite, WAL mode. Schema lives in `_SCHEMA`; existing databases are upgraded by `_MIGRATIONS` (version tracked in `schema_version`). New databases are stamped with the latest version.

### Core tables (abridged)
| Table | Purpose |
|---|---|
| `projects` | company: `brand_name`, `url`, `category`, **`social_links` JSON** (v14) |
| `scheduled_jobs` | cron monitors per project |
| `seo_scans`, `geo_scans`, `community_scans`, `serp_snapshots`, `tracked_keywords` | scan results |
| `scan_runs`, `scan_run_steps`, `scan_findings`, `scan_recommendations` | monitoring pipeline output |
| `approvals` | review queue: `channel`, `approval_type`, `status` (pending/approved/rejected/failed), `content`, `payload_json`, `target_url` |
| `background_tasks`, `background_task_events` | worker queue + progress events |
| `settings` | locally stored keys entered in Settings |

### Growth tables (migration v15)
```mermaid
erDiagram
    projects ||--o{ social_audits : "project_id"
    clients  ||--o{ social_audits : "client_id"
    projects ||--o{ content_items : has
    projects ||--o{ linkedin_topics : plans
    linkedin_topics |o--o| content_items : "content_item_id"
    projects ||--o{ approvals : queues
```

| Table | Columns | Notes |
|---|---|---|
| `social_audits` | `project_id` or `client_id`, `platform`, `url`, `source` (`auto`/`manual`/`needs_manual`), `metrics_json`, `report_json`, `error`, `created_at` | append-only; latest row per platform is "current" |
| `content_items` | `project_id`, `kind` (`blog`/`linkedin`), `title`, `body`, `data_json`, `status` (`draft`/`approved`/`published`), `published_url` | blogs and LinkedIn posts |
| `linkedin_topics` | `project_id`, `week_start` (a Tuesday), `topic`, `angle`, `content_item_id` | `content_item_id` set = used |
| `clients` | `name`, `url`, `social_links` JSON, `icp_report_json` | agency clients for ICP audits |

`delete_project` also removes the project's growth rows; `delete_client` removes its audits.

### JSON shapes
**`projects.social_links` / `clients.social_links`**: `{"linkedin": url, "x": url, "reddit": url, "instagram": url, "youtube": url}` — unknown keys and blanks are dropped.

**`social_audits.metrics_json`** (same for fetched and manual data):
```json
{"followers": 5000, "posts_last_30d": 8, "posts_per_week": 2.33, "avg_engagement": 49.5,
 "engagement_rate": 0.99, "top_posts": [{"title": "...", "url": "...", "likes": 80, "comments": 8, "views": null, "date": "2026-11-02"}],
 "sample_size": 8, "notes": "Subreddit r/acme"}
```
`engagement_rate` = avg (likes + comments) / followers × 100. `posts_per_week` = posts in sample / weeks spanned.

**`social_audits.report_json`**: `{"score": 0-100, "summary": "...", "problems": [≤4], "fixes": [{"title","detail"} ×3]}`

**`content_items.data_json`**: LinkedIn → `slides[{kind: cover|body|cta, kicker, title, body}]`, `alt_hooks`, `claims_to_verify`, `suggested_time`, `topic_id`, `week_start`. Blog → `slug`, `meta_description`, `keywords`, `topic`.

**`clients.icp_report_json`**: `summary`, `segments[{name, who, buying_triggers, priority}]`, `pains`, `goals`, `objections`, `where_they_hang_out[{channel, specifics, why}]`, `messaging_angles`, `content_fit{score, verdict, working, gaps, recommendations[{title, detail}]}`, `generated_at`, `inputs`.

## 4. API reference — growth features

All under `/api/v1`. Errors: `{"error": "..."}` with 400 (validation / no AI key), 404, or 500.

| Method & path | Body | Returns |
|---|---|---|
| `POST /monitors` | `{url, social_links?}` | creates project; discovers links (typed links win) |
| `PUT /projects/{id}/social-links` | `{social_links}` | replaces links |
| `POST /projects/{id}/social-links/discover` | – | fills empty platforms only; `{social_links, found_new}` |
| `GET /{projects\|clients}/{id}/social-audit` | – | `{audits: [latest per platform]}` |
| `POST /{projects\|clients}/{id}/social-audit/run` | – | fetch + score every linked account |
| `POST /{projects\|clients}/{id}/social-audit/manual` | `{platform, metrics:{followers, posts_per_week, posts_last_30d, avg_engagement, top_posts[], notes}}` | `{audit}` (scored) |
| `POST /projects/{id}/replies/find` | `{limit?: 1-15}` | `{queries, found, drafted[], skipped, x_enabled, notes[]}` |
| `GET /projects/{id}/replies` | – | reply approvals for the project |
| `GET /projects/{id}/linkedin` | – | `{topics, posts}` |
| `POST /projects/{id}/linkedin/topics` | `{weeks?: 1-12}` | appends weekly topics |
| `POST /projects/{id}/linkedin/generate` | `{topic_id?}` or `{topic?}` or `{}` (= next unused) | `{post}` |
| `GET /content/{id}/carousel.pdf` | – | `application/pdf` attachment |
| `GET /projects/{id}/blogs` · `POST /projects/{id}/blogs` | `{topic, keywords?}` | blog list / new draft |
| `PATCH /content/{id}` | any of `{title, body, status, published_url}` | `published` needs a valid http(s) link; setting a link implies `published` |
| `DELETE /content/{id}` | – | |
| `GET/POST /clients`, `GET/DELETE /clients/{id}`, `PUT /clients/{id}/social-links` | `{url, name?, social_links?}` | client CRUD (POST also discovers links) |
| `POST /clients/{id}/icp-audit` | `{content_notes?}` | `{client}` with `icp_report` |

## 5. Feature internals

### 5.1 Social link discovery (`tools/social_links.py`)
- `httpx` GET of the homepage (10 s timeout, never raises).
- Regex finds URLs for the five domains anywhere in the HTML (anchors, JSON-LD `sameAs`, escaped `\/` JSON).
- Per-platform path rules accept profiles only: LinkedIn `/company|in|school|showcase/…`; X `/{handle}` excluding `intent|share|home|i|search|hashtag`; Reddit `/r|u|user/…`; Instagram `/{handle}` excluding `p/ reel/ explore/`; YouTube `/@…|channel/|c/|user/`.
- Most frequent profile per platform wins. `merge_social_links(manual, discovered)`: manual always wins.

### 5.2 Social audit (`tools/social_audit.py`, `growth_service.run_social_audit`)
| Platform | Auto source | Fallback |
|---|---|---|
| Reddit | `reddit_get()`: official OAuth (`client_credentials`) when `REDDIT_CLIENT_ID/SECRET` exist, else one public JSON request; subreddit `about` + `new`, or user `about` + `submitted` | `RedditBlocked` → manual |
| YouTube | Data API v3 when `YOUTUBE_API_KEY` exists (channel stats + last 30 uploads); else channel page (canonical channel id, subscriber text) + public RSS feed (15 videos, views, likes) | manual |
| X | API v2 with `TWITTER_BEARER_TOKEN` | manual |
| LinkedIn, Instagram | – | manual |

Run logic per linked platform: fetch → `score_account()` (LLM, temperature 0.3) → save. If the platform is manual-only and the last audit was manual for the same URL, its numbers are re-scored; otherwise a `needs_manual` row is saved with the reason. A missing AI key saves the metrics with `error` set, so data is never lost.

### 5.3 Reply finder (`growth_service.find_reply_opportunities`)
1. `chat_json` plans 4–6 problem-language queries from website text + tracked keywords.
2. Reddit: `/search` (sort relevance, last month, 10 per query, 1 s between queries). X: `TwitterProvider` (bearer token or Tavily) when enabled.
3. Drop posts older than 30 days, duplicates, and posts that already have an approval (`target_url`). Rank by comments + score, keep `limit × 2`.
4. One `chat_json` call judges relevance and drafts replies. Rules in the prompt: help first; mention the product or **one** published blog link only when it directly answers; disclose affiliation; Reddit 40–150 words, X ≤ 260 chars.
5. Each relevant draft → `approval_service.create_approval` as `reddit_reply` (`payload {parent_id, body}`) or `twitter_reply` (`payload {tweet_id, text}`), status `pending`, `agent_name="Reply Finder"`.

### 5.4 Approval and publish gate (`services/approval_service.py`)
`create_approval` builds a dry-run preview (validates payload) → stored as `pending`. `approve_approval` refuses with `auto_publish_disabled` unless `AICMO_AUTO_PUBLISH=1`; when enabled it calls `publishers` (`praw` for Reddit, `tweepy` with `in_reply_to_tweet_id` for X) and records `approved` or `failed` with the result.

### 5.5 LinkedIn (`growth_service.generate_linkedin_*`, `tools/carousel.py`)
- Topics: `chat_json` returns N topics; dates are consecutive Tuesdays after the last existing topic (or after today).
- Post: next topic without `content_item_id` (topics auto-created if none). Prompt fixes audience, voice, structure (hook ≤ 140 chars, tension, insight, 3–5 steps, takeaway, soft CTA, 0–3 hashtags) and bans invented stats/quotes; anything that needs a source goes to `claims_to_verify`. Retries once if the carousel is not 7–9 slides.
- PDF: HTML template (1080×1350 pages, `**phrase**` highlight, slide counter, brand + LinkedIn handle footer) rendered with Playwright Chromium `page.pdf(prefer_css_page_size=True)`. One page per slide.

### 5.6 Blogs
`chat_json` returns `{title, slug, meta_description, keywords, body_markdown}` (1,200–1,800 words). Status machine: `draft → approved → published(published_url)`. Only `published` items with a link are offered to the reply drafter.

### 5.7 Client ICP audit
`fetch_page_text` (title/meta + visible text, 7,000 chars) + `fetch_metrics` per client social link (failures noted, not fatal) + user `content_notes` → one `chat_json` call → stored on `clients.icp_report_json` with the inputs used.

## 6. Frontend

| Route | Page | Data |
|---|---|---|
| `/workspace` | Dashboard + "Add another company" (website + collapsible social links) | `/projects`, `/overview`, `POST /monitors` |
| `/projects/:id` | Overview; header shows social link tags with Edit / Find on website | `/projects/:id/summary` |
| `/projects/:id/social` | Social audit cards, manual entry form | social-audit endpoints |
| `/projects/:id/replies` | Find + list of drafted replies (status pills) | replies endpoints |
| `/projects/:id/linkedin` | Next-week button, custom topic, posts with slide preview + PDF download, topic table | linkedin endpoints |
| `/projects/:id/blogs` | Write, read/edit Markdown, approve, save published link | blogs + content endpoints |
| `/clients` | Add client, client list, ICP report, client social audit | clients endpoints |
| `/approvals` | Review & Publish queue (existing) | `/approvals` |

State is fetched with TanStack Query; mutations invalidate the matching query keys (`["social-audit", kind, id]`, `["replies", id]`, `["linkedin", id]`, `["blogs", id]`, `["clients"]`). Long operations show an inline progress note; errors from the API (`error` field) are shown under the action.

## 7. Configuration reference

| Variable | Purpose |
|---|---|
| `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `AICMO_MODEL_DEFAULT` | primary LLM (any OpenAI-compatible provider) |
| `GEMINI_API_KEY` / `GOOGLE_AI_API_KEY` | Gemini fallback for `llm.py` when no OpenAI key |
| `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET` | Reddit official API (audit + reply search) |
| `REDDIT_USERNAME`, `REDDIT_PASSWORD` | Reddit posting (approved replies only) |
| `TWITTER_BEARER_TOKEN` | X stats + X search; Social Media Audit public X metrics |
| `LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET` | LinkedIn app for the Social Media Audit (Community Management API, OAuth) |
| `LINKEDIN_REDIRECT_URI`, `LINKEDIN_SCOPES`, `LINKEDIN_API_VERSION` | optional overrides (defaults: `<host>/api/v1/linkedin/callback`, `r_organization_social rw_organization_admin`, `202611`) |
| `TWITTER_API_KEY/SECRET`, `TWITTER_ACCESS_TOKEN/SECRET` | X posting (approved replies only) |
| `YOUTUBE_API_KEY` | richer YouTube stats |
| `TAVILY_API_KEY` | web search; X search fallback |
| `AICMO_AUTO_PUBLISH` | must be `1` for approved items to actually post |
| `AICMO_DB_PATH` | SQLite path (Docker: `/data/data.db`) |
| `AICMO_WEB_TOKEN`, `AICMO_WEB_HOST` | optional token auth; bind address |

Secrets live in `.env` (gitignored) or the Settings dialog (stored in the local DB). Never in code.

## 8. Testing approach

Run the automated suite with `pip install -e ".[dev]"` then `pytest` (uses a throwaway SQLite DB and no real keys).
Current suite: `tests/test_sma_*.py` — Social Media Audit maths, scoring, service (cache, manual fallback,
unavailable platforms, competitors, export) and API (validation, competitor limit, run queuing, LinkedIn state checks).

- **Unit:** social link extraction (profile vs share links, JSON-LD), metric maths, JSON extraction from model output, provider resolution.
- **API:** FastAPI `TestClient` against a temp SQLite DB, with `llm.chat_completion` and network fetchers replaced by fakes; covers migrations from an old schema, every growth endpoint, the "no AI key" error, de-duplication of reply drafts, and that approving without `AICMO_AUTO_PUBLISH` leaves the reply pending.
- **UI:** Playwright drives the built SPA against a fake-LLM server: add company with links, audit + manual entry, blog approve/publish, reply drafting → Review & Publish, LinkedIn PDF download (page count = slides), client ICP audit.
- **Live checks:** link discovery and YouTube stats on public sites.

## 9. Social Media Audit module

Full analysis, design, scoring rules and required API permissions: [social-media-audit.md](social-media-audit.md).

| Layer | Files |
|---|---|
| Pure maths / scoring | `aicmo/sma/metrics.py`, `aicmo/sma/scoring.py` |
| Data collection (official APIs) | `aicmo/sma/fetchers.py` (Reddit via the existing `reddit_get` client, X v2, LinkedIn Rest.li) |
| LinkedIn OAuth | `aicmo/sma/linkedin.py` |
| Orchestration + AI | `aicmo/sma/service.py` (6-hour snapshot cache, manual fallback, one grounded `chat_json` call) |
| Export | `aicmo/sma/report.py` (Markdown, HTML, PDF via Playwright) |
| Background task | `aicmo/background/executors/sma.py` (kind `social_media_audit`) |
| Storage | `aicmo/storage/sma.py`; tables `sma_snapshots`, `sma_audits`, `sma_competitors` (migration 16) |
| API | `aicmo/web/routers/social_media_audit.py` |
| UI | `frontend/src/pages/SocialMediaAuditPage.tsx`, `frontend/src/components/sma/*`, `frontend/src/api/sma.ts` |

API:

| Method & path | Purpose |
|---|---|
| `GET /api/v1/projects/{id}/social-media-audit` | latest audit, running audit, history, competitors, connection status |
| `POST /api/v1/projects/{id}/social-media-audit/run` | `{range_days: 7\|30\|90, force_refresh}` → queues a background audit (202) |
| `GET /api/v1/social-media-audit/{audit_id}` | one audit with full result |
| `GET /api/v1/social-media-audit/{audit_id}/export?format=pdf\|md\|json` | download report |
| `POST /api/v1/projects/{id}/social-media-audit/manual` | manual numbers for a platform without API access |
| `GET/POST/DELETE /api/v1/projects/{id}/social-media-audit/competitors[/{cid}]` | up to 5 competitor profile URLs |
| `GET /api/v1/social-media-audit/connections` | per-platform connection state |
| `GET /api/v1/linkedin/connect`, `GET /api/v1/linkedin/callback`, `POST /api/v1/linkedin/disconnect` | LinkedIn OAuth |

The project tab **Grow → Social Audit** now opens this dashboard. Client pages keep the earlier simple per-account audit.
