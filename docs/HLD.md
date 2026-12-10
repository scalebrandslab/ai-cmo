# AI-CMO — High-Level Design (HLD)

**Audience:** engineers and technical reviewers who need to understand how AI-CMO is put together before changing or operating it.
**Scope:** the system as it exists in this repository (single-node deployment). For module-level detail see [LLD.md](LLD.md).

---

## 1. What the system does

AI-CMO is an "AI marketing department" for a company. You give it a website; it:

| Capability | What the user gets |
|---|---|
| **Monitoring scans** | SEO audit, AI-search (GEO) visibility, Google rankings (SERP), community mentions, competitors, and a prioritised action list. Runs on a schedule. |
| **Social links** | Website + LinkedIn/X/Reddit/Instagram/YouTube links per company; links are also discovered from the website. |
| **Social media audit** | Per account: followers, posting frequency, engagement, best posts, a 0–100 score, main problems and top 3 fixes. Manual entry where platforms block access. |
| **Reddit & X replies** | Finds relevant posts and drafts helpful replies (product/blog mentioned only when it fits). Every reply waits for human approval. |
| **LinkedIn** | Weekly topic list, a detailed post and a 7–9 slide carousel PDF for business owners new to podcasting/short-form video. |
| **Blogs** | Long-form posts with draft → approved → published (with live link) workflow; published links feed the reply drafts. |
| **Client ICP audit** | For agency clients: ideal customer, their problems, where they hang out, and whether the client's content fits them. |
| **Review & Publish** | One approval queue. Nothing is posted without an explicit approve click *and* `AICMO_AUTO_PUBLISH=1`. |
| **AI Chat** | A CMO agent that routes to specialist agents (SEO, GEO, community, blog, social). |

## 2. System context

```mermaid
graph LR
    User((Marketer / Agency)) -->|browser| AICMO[AI-CMO<br/>single container]
    AICMO -->|LLM calls| LLM[(OpenAI or Gemini<br/>OpenAI-compatible API)]
    AICMO -->|crawl / fetch| Web[(Company & client websites)]
    AICMO -->|public / OAuth APIs| Social[(Reddit, YouTube, X)]
    AICMO -->|optional| Search[(Tavily, PageSpeed, DataForSEO)]
    AICMO -->|only after approval| Publish[(Reddit / X posting)]
```

## 3. Architecture

AI-CMO is a **modular monolith**: one Python process serves the API, the built React app, a background worker and a scheduler, all backed by one SQLite file.

```mermaid
graph TD
    subgraph Browser
        SPA[React 19 SPA<br/>TanStack Query]
    end
    subgraph "Python process (FastAPI / Uvicorn)"
        MW[Middleware<br/>BYOK keys · optional token auth]
        R[Routers /api/v1/*]
        S[Services<br/>monitoring · approvals · growth · intelligence]
        T[Tools<br/>crawl · seo · geo · community · social audit · carousel · publishers]
        A[Agents<br/>CMO + specialists]
        W[Background worker<br/>polls background_tasks]
        SCH[Scheduler<br/>APScheduler cron jobs]
        LLM[llm.py<br/>single LLM gateway]
    end
    DB[(SQLite + WAL<br/>~/.aicmo/data.db or /data/data.db)]

    SPA -->|REST + SSE| MW --> R --> S --> T
    R --> A --> T
    S --> DB
    W --> S
    SCH --> W
    T --> LLM
    S --> LLM
    A --> LLM
```

### Components

| Component | Responsibility | Where |
|---|---|---|
| **React SPA** | All UI. Built by Vite into `frontend/dist`, served by FastAPI at `/workspace`, `/projects/:id/...`, `/clients`, `/approvals`, `/chat`. | `frontend/src` |
| **FastAPI app** | REST API under `/api/v1`, SSE task events, SPA hosting, startup of worker + scheduler. | `aicmo/web/app.py` |
| **Routers** | Thin HTTP layer, validation, error mapping. | `aicmo/web/routers/*.py` |
| **Services** | Business logic per domain. | `aicmo/services/*.py`, `aicmo/monitoring.py` |
| **Tools** | Integrations and pure helpers (crawling, scoring, social stats, PDF rendering, publishing). | `aicmo/tools/*.py` |
| **Agents** | Chat orchestration (OpenAI Agents SDK). | `aicmo/agents/*.py` |
| **Background worker** | Runs long jobs (scans, reports, graph expansion) from the `background_tasks` table with concurrency limits; streams progress over SSE. | `aicmo/background/` |
| **Scheduler** | Cron-based recurring scans per project. | `aicmo/scheduler.py` |
| **LLM gateway** | The only place that talks to a model provider. Retries/backoff, per-request keys, OpenAI→Gemini fallback, JSON helper. | `aicmo/llm.py` |
| **Storage** | SQLite with versioned migrations; one module per domain. | `aicmo/storage/` |

## 4. Key flows

### 4.1 Add a company → first scan

```mermaid
sequenceDiagram
    participant U as User
    participant API as POST /monitors
    participant SL as social_links tool
    participant DB as SQLite
    participant W as Worker
    U->>API: website (+ optional social links)
    API->>DB: create project + scheduled job
    API->>SL: discover links on homepage
    SL-->>API: profile links (share buttons ignored)
    API->>DB: save links (typed links win)
    API->>DB: enqueue scan task
    W->>DB: claim task
    W->>W: context build → signal collection → review → synthesis
    W-->>U: progress via SSE, results on project page
```

### 4.2 Reply drafting → approval → (optional) publish

```mermaid
sequenceDiagram
    participant U as User
    participant G as growth_service
    participant R as Reddit / X
    participant L as llm.py
    participant Q as approvals table
    U->>G: Find posts and draft replies
    G->>L: plan search queries from site + keywords
    G->>R: search recent posts (last 30 days)
    G->>L: judge relevance + draft replies (published blogs offered as links)
    G->>Q: insert each draft as status=pending
    U->>Q: Review & Publish → Approve
    Q->>Q: blocked unless AICMO_AUTO_PUBLISH=1
    Q->>R: post reply (only then)
```

### 4.3 LinkedIn weekly post

Topic list (8 Tuesdays) is generated on first use → "Generate next week's post" takes the next unused topic → LLM returns post, 2 alternative hooks, 7–9 slides and claims to fact-check → the carousel is rendered to a 1080×1350 PDF with headless Chromium on download.

### 4.4 Client ICP audit

Client website text + fetchable social stats + optional pasted content notes → one LLM call that returns segments, pains, goals, objections, watering holes, messaging angles and a content-fit score with gaps and recommendations.

## 5. Safety rules built into the design

1. **Human approval for anything public.** Generated replies are stored as `pending` approvals. Approve is a separate click, and even then publishing is refused unless `AICMO_AUTO_PUBLISH=1`.
2. **No secrets in code or git.** Keys come from `.env` (gitignored), the local DB settings table (entered in Settings), or a per-browser `X-User-Keys` header (BYOK). Social account logins (Reddit username/password, X tokens) use the same mechanism.
3. **Respect platform access rules.** Reddit uses its official OAuth API when credentials exist; if anonymous access is refused, the app asks for manual numbers rather than working around the block. LinkedIn and Instagram are manual-entry only.
4. **One LLM gateway.** All model calls go through `aicmo/llm.py`, so provider choice, retries and key isolation are enforced in one place.

## 6. Deployment

```mermaid
graph LR
    subgraph "Docker host"
        C[aicmo container<br/>python:3.11-slim + Chromium<br/>port 8080]
        V[(volume aicmo_data<br/>/data/data.db)]
        C --- V
    end
    ENV[.env file] -.env_file.-> C
    Browser -->|http://localhost:8080/workspace| C
```

- **Image:** two-stage build — Node 20 builds the SPA, Python 3.11 runs `aicmo-web` with Playwright Chromium installed for crawling and PDF rendering.
- **Data:** SQLite on the `aicmo_data` volume (`AICMO_DB_PATH=/data/data.db`), so it survives rebuilds.
- **Config:** `.env` via `env_file`; `AICMO_WEB_HOST=0.0.0.0` inside the container.
- **Run:** `docker compose up --build -d`, open `http://localhost:8080/workspace`.
- **Local dev:** `pip install -e ".[all]"` + `aicmo-web` (port 8080) and optionally `npm run dev` in `frontend/` (port 5173).

## 7. Quality attributes and limits

| Attribute | Current approach | Limit |
|---|---|---|
| Concurrency | asyncio; worker semaphores per task kind | One process; heavy crawls share CPU with the API |
| Storage | SQLite WAL | Single writer; fine for one team, not for many tenants |
| Long LLM requests | Growth endpoints run inline (30 s – 2 min) with UI spinners; scans use the worker | A proxy with short timeouts in front would cut these off |
| Resilience | LLM retries with backoff (up to 8 tries); fetchers fail soft to manual entry | No distributed queue |
| Observability | Python logging, task events table | No metrics/tracing stack |

Scaling path (see README "Scaling to 100k DAU"): Postgres, a real queue (Celery/Temporal), separate worker and browser fleets, object storage for artifacts, and an LLM proxy.

## Social Media Audit module

An AI-powered audit of a company's LinkedIn, X and Reddit presence. It runs as a background task, reads official APIs only (with a 6-hour cache), compares up to 5 competitors using public data, scores the presence out of 100 across five weighted categories (provisional when data is missing), asks the AI engine for grounded recommendations and a 30-day plan, keeps an audit history, and exports PDF/Markdown/JSON. See [social-media-audit.md](social-media-audit.md) and LLD §9.
