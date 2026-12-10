# Social Media Audit module — analysis, design and API permissions

Status: implemented on branch `feat/social-media-audit`. This document covers stage 1 (analysis) and the design that was built.

## 1. Existing architecture (what was already there)

| Area | What exists | Where |
|---|---|---|
| Web/API | FastAPI app, one router per domain under `/api/v1`, SPA catch-all | `aicmo/web/app.py`, `aicmo/web/routers/*` |
| Background jobs | SQLite-backed queue, in-process worker, per-kind executors, progress events streamed over SSE, BYOK keys carried into the worker | `aicmo/background/*`, `GET /api/v1/tasks/{id}/events` |
| AI engine | One LLM client with retries and ContextVar key isolation; `chat_json()` for JSON answers; any OpenAI-compatible provider | `aicmo/llm.py`, `aicmo/config.py` |
| Settings/credentials | Keys saved in the `settings` table from the Settings dialog, masked on read, injected into `os.environ` | `aicmo/web/routers/settings.py`, `SettingsDialog.tsx` |
| Social links | `projects.social_links` / `clients.social_links` (linkedin, x, reddit, instagram, youtube), auto-discovered from the homepage | `aicmo/tools/social_links.py`, `aicmo/storage/projects.py` |
| Simple social audit | Per-account fetch (Reddit public/OAuth, YouTube, X with bearer token) + manual entry + one LLM score per account | `aicmo/tools/social_audit.py`, `growth_service.run_social_audit`, `social_audits` table, `SocialAuditPanel.tsx` |
| Reddit client | App-only OAuth (`REDDIT_CLIENT_ID/SECRET`) with token cache, public-JSON fallback | `social_audit.reddit_get` |
| X client | Publishing via tweepy with the 4 user keys (`TWITTER_API_KEY/SECRET`, `TWITTER_ACCESS_TOKEN/SECRET`) | `aicmo/tools/publishers.py` |
| LinkedIn | Content generation + carousel PDF only. No API integration (provider is a stub) | `growth_service`, `community_providers.LinkedInProvider` |
| PDF rendering | Playwright/Chromium in the Docker image | `aicmo/tools/carousel.py` |
| Charts/UI | React 19, Tailwind, Recharts, shared growth UI kit (`Card`, `Button`, `Note`, `ScoreBadge`) | `frontend/src/components/growth/ui.tsx`, `components/charts/*` |
| Tests | None (removed upstream). `pytest` config still in `pyproject.toml` | — |

## 2. Reused, not rebuilt

- **Reddit API client** (`reddit_get`, OAuth token cache) for own and competitor Reddit data.
- **X credentials** from Settings (same keys as publishing) plus an optional `TWITTER_BEARER_TOKEN`.
- **`llm.chat_json`** for AI analysis; provider-agnostic.
- **Background worker** (new task kind `social_media_audit`) and the existing task progress UI.
- **Settings table** for credentials and LinkedIn OAuth tokens (masked; never returned by GET).
- **Project social links** as the list of accounts to audit; **manual metrics normaliser** for platforms without API access.
- **Playwright** for PDF export; **Recharts** + growth UI kit for the dashboard.

## 3. Missing before this work

- Per-post data (top/bottom posts, formats, shares, impressions), date ranges, weekly trends, posting gaps.
- Deterministic, weighted scoring with explanations and provisional flags.
- Competitor profiles (up to 5) and comparison.
- Structured AI recommendations (pillars, schedule, 5 actions, 30-day plan, assumptions).
- Audit history, comparison with the previous audit, sync timestamps, caching.
- LinkedIn API connection (OAuth) and token-expiry handling.
- Export, and tests.

## 4. Design

```
POST /projects/{id}/social-media-audit/run ──► background task "social_media_audit"
   │                                             │
   │                                 for each linked account (linkedin, x, reddit):
   │                                   snapshot cache (< 6h, unless "force") ──► fetchers (official APIs)
   │                                   manual entry fallback (source = "manual")
   │                                 for each competitor (≤ 5): public fetch (no private analytics)
   │                                 metrics.py  (pure maths: engagement, top/bottom, formats, trends, gaps)
   │                                 AI (chat_json): topics, audience relevance, recommendations, competitor themes
   │                                 scoring.py  (weighted score, provisional when data is missing)
   └──────────────────────────────────── sma_audits row (history) ◄──┘
```

### Data provenance (shown on every number in the UI)
`api` official API data · `public` publicly observable · `manual` entered by the user · `ai` AI-generated qualitative analysis · `unavailable` not accessible with current permissions.

### Scoring (out of 100)
| Category | Weight | How it is calculated |
|---|---|---|
| Content Quality | 25% | Engagement consistency across posts (median vs mean), share of posts above the account average, format variety. Needs ≥ 5 posts, else provisional |
| Engagement | 25% | Engagement rate per post vs platform benchmarks (LinkedIn 2%, X 0.5%, Reddit upvote-based) and comment share |
| Consistency | 20% | Posts/week vs recommended cadence, longest gap, week-to-week regularity |
| Audience Relevance | 15% | AI judgement of how well recent topics fit the brand's audience (labelled `ai`) |
| Profile Optimisation | 15% | Checklist from profile fields the API returns (bio, link, image, name, verified) |

Missing categories are **excluded and the remaining weights re-normalised**; the overall score is then marked **provisional** with the reason. Missing data is never scored as zero.

### Storage (migration 16)
- `sma_snapshots` — latest fetched data per project + platform + account (cache, `synced_at`).
- `sma_audits` — every audit run: range, status, scores, metrics, competitors, recommendations, task id.
- `sma_competitors` — up to 5 competitor profile URLs per project.

## 5. Required API permissions

| Platform | What we read | Credentials / permissions | Notes |
|---|---|---|---|
| **Reddit** | Subreddit subscribers, user karma, posts (score, comments, crossposts, format, timestamps) | Reddit app (`script` or `web`) → `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET` (app-only OAuth, read) | Free. Follower counts of user profiles and impressions are not exposed by Reddit |
| **X** | Profile (followers, posts, bio, verified), last tweets with public metrics (likes, replies, reposts, quotes, impressions) | `TWITTER_BEARER_TOKEN` (app-only) **or** the 4 user keys already used for publishing. Own-account non-public metrics (profile clicks, URL clicks) via user context, last 30 days only | Requires a paid X API tier for meaningful read volume; free tier is heavily rate-limited (429s are reported in the UI) |
| **LinkedIn** | Company page followers, page views, post list, per-post impressions/clicks/likes/comments/shares | LinkedIn app with **Community Management API** access; OAuth scopes `r_organization_social`, `rw_organization_admin`; the connecting member must be a page admin. `LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET`, redirect `http://localhost:8080/api/v1/linkedin/callback` | Community Management API requires LinkedIn approval. Tokens expire after ~60 days; the UI shows expiry and asks to reconnect. Personal-profile analytics are not available via API |
| Competitors | Public profile + public posts only | Same as above | LinkedIn does not expose other companies' analytics; LinkedIn competitors are marked `unavailable` for metrics |
