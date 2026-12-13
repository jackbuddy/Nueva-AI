# Nueva AI

A question-answering assistant for The Nueva School community at [nuevaai.org](https://nuevaai.org): courses and teachers, the school calendar and game
schedules, lunch menus, clubs, policies and campus resources. No accounts; anonymous usage analytics only.

## How it fits together

```
browser ──> Next.js app (Vercel)  ──/api proxy──>  FastAPI server (Render, Docker)  ──>  Supabase: document_chunks_v2 (pgvector + keyword search),
            app/ components/ lib/                   backend/query_server.py                     analytics_events, answer cache, embed Edge Function
                                                         │
                                                         └──> Groq free models, then backup providers (Gemini first), then a facts-and-links answer
GitHub Actions ──> run_pipeline.py + pipeline/ (daily calendar, lunch and team sheets; email and shared-sheet ingest every 30 min) ──> Supabase
```

Many questions never reach a model: greetings, lunch, today's tiles, club days and rooms, teacher/day lookups and cached answers are answered directly.

## Repository layout

| Folder | What is in it |
|---|---|
| `app/`, `components/`, `lib/`, `public/` | the Next.js frontend: Chat, Calendar, Resources, the `/insights` dashboard, and the `/api` proxy to the backend |
| `backend/` | the FastAPI server and everything it imports, flat modules (the Docker image contains only this folder). Start at `query_server.py`; retrieval in `rag.py`, `intent.py`, `understand.py`; no-model answers in `direct.py`, `lunch_lookup.py`, `club_lookup.py`, `tile_answers.py`; model chain in `llm_providers.py`; safety in `guard.py`, `strikes.py`, `quota.py`; analytics and the dashboard in `analytics.py`, `insights.py`, `models_report.py` |
| `pipeline/`, `run_pipeline.py` | knowledge-base ingestion: crawl, Google files, calendar feed, lunch PDFs, team sheets, emails, chunk and index ([pipeline/README.md](pipeline/README.md)) |
| `knowledge/` | curated, source-quoted fact files indexed as records |
| `supabase/` | SQL for the tables and functions, and the `embed` Edge Function |
| `tests/` | Python tests (one stand-alone script each) and their helpers; `tests/frontend/` has the Node logic tests for `lib/` |
| `eval/` | answer-quality harnesses (golden set, quality set, natural wording, red team, retrieval) with their question sets and baselines |
| `scripts/` | operations: the test runner, data audit, index guard, ingest and review tools, reports, secret scan, deployed-site smoke test |
| `docs/` | guides (below), privacy and terms text, coverage summaries |
| `marketing/` | brand kit, print and TV ads (older versions in `marketing/archive/`) |

## Run it locally

```bash
npm ci && BACKEND_URL=http://localhost:8765 npm run dev                                   # frontend on :3000
pip install -r requirements.txt && uvicorn query_server:app --app-dir backend --port 8765   # backend (needs .env)
```

Set `WARMUP_DISABLED=1` on the backend so it does not spend model tokens pre-computing answers at boot. Python 3.11 (same as the Dockerfile), Node 22+.

`.env` (repository root) needs `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` (the **service / secret** key, never the anon key) and `GROQ_API_KEY`;
optionally `METRICS_TOKEN` and `NUEVAI_CALENDAR_URL`. `GET /health` reports `data_ok`; if it is `false` the backend cannot read the knowledge base and chat
answers with an explicit error.

## Tests

```bash
python scripts/run_tests.py unit      # offline Python tests (no keys, no network), about 2 minutes; `slow` reads the live index, `check` verifies tiers
npm run test:logic                    # frontend logic tests
npx tsc --noEmit && npx next build    # types and build
```

CI runs all of these on every push. Details, the kinds of test and coverage: [docs/TESTING.md](docs/TESTING.md).

## Configuration and defaults
Everything is optional except the first three. "Unset" shows what the system does when you make no choice.

| Variable (where) | Default / when unset | Effect |
|---|---|---|
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` (Render, GitHub) | required | knowledge base, embeddings, analytics. Missing/invalid: `/health` says `data_ok:false` and chat answers with an explicit error |
| `GROQ_API_KEY` (Render) | required | model access. Missing or rejected (401/403): chat degrades to the facts-and-links answer, no crash |
| `LLM_MODEL` (Render) | `openai/gpt-oss-120b` | primary model |
| `LLM_FALLBACKS` (Render) | `openai/gpt-oss-20b,qwen/qwen3.8-27b` | tried in order on rate limit, overload, timeout or empty reply |
| `GEMINI_API_KEY`, other provider keys, `LLM_PROVIDER_ORDER` (Render) | unset = Groq only | backup providers after the Groq chain, each used only if its key is set; Gemini is the first backup. See [docs/LLM_PROVIDERS.md](docs/LLM_PROVIDERS.md) |
| `LLM_BUDGET_S` | 25 | total seconds the model chain may take before the degraded answer |
| `METRICS_TOKEN` (Render) | unset = Insights off | every `/api/metrics*` returns 503 without it |
| `RATE_PER_USER_PER_MIN`, `RATE_GLOBAL_PER_MIN` | 20, 150 | chat rate limits (HTTP 429) |
| `RATE_LUNCH_PER_IP_PER_MIN`, `RATE_LUNCH_GLOBAL_PER_MIN` | 60, 600 | `/lunch` limits |
| `GROQ_LIMIT_TPD`, `GROQ_LIMIT_TPM`, `GROQ_LIMIT_RPD` | 200000, 8000, 1000 | the free-plan limits Insights measures against; change when the plan changes |
| `QUOTA_BROWSER_CAP`, `QUOTA_HEAVY`, `QUOTA_RESERVE_PCT` | 100000, 40000, 88 | per-browser ceiling, "heavy user" line, capacity share after which only light users get model answers |
| `PROXY_KEY` (Vercel **and** Render) | unset = proxy address header trusted as-is | shared secret so only the Next.js proxy can supply the visitor address |
| `WALL_SALT` | `nuevai-wall` (public) | salt for hashed addresses; set a private value |
| `WALL_BYPASS_KEY`, `WALL_EXEMPT_IDS` | unset = nobody exempt | owner testing without earning strikes |
| `DB_TIMEOUT_S`, `VECTOR_BUDGET_S`, `EMBED_QUERY_TIMEOUT` | 10, 14, 8 | database / vector / embedding time limits; on timeout the answer degrades instead of hanging |
| `WARM_TOP`, `WARMUP_DISABLED` | 30, off | answers pre-computed on boot; set `WARMUP_DISABLED=1` for local eval so no tokens are spent |
| `ANSWER_L2_DISABLED`, `DIRECT_ANSWERS`, `FTS_ENABLED`, `MULTI_QUERY`, `STRUCT_DOCS` | L2 on, 1, 1, 1, 2 | persistent answer cache; no-LLM direct answers; keyword search; second vector query; documents kept beside a structured answer |
| `CHUNKS_TABLE`, `MATCH_RPC` | `document_chunks_v2`, `match_chunks_v2` | knowledge-base table and vector function |
| `INSIGHTS_MAX_ROWS`, `SCHOOL_YEAR_START`, `ANALYTICS_DISABLED` | 60000, derived (Aug 1), off | dashboard row cap; school-year boundary; tests only |
| `BACKEND_URL` / `CHAT_API_URL` (Vercel) | `https://nuevai-backend.onrender.com` | where the frontend sends API calls |

**What a visitor gets when things fail** (no choice made, no error page): a model failure or timeout -> next fallback model -> a degraded answer built from
retrieved text with Try again / calendar chips; a held browser (quota) -> the same degraded answer plus an explanation; refused or hedged answers are never
cached; answers from a non-primary model are cached 5 min in memory only. The visitor is not told which model wrote the answer (Insights shows it; `SHOW_MODEL_NOTICE=1`
brings back the old "switched to a backup model" line); a model Groq just refused is skipped for up to 5 minutes while a sibling can answer; if every model is at its limit the degraded answer opens with **Limit reached** and how long until it frees up. Details: [docs/ABUSE_AND_QUOTA.md](docs/ABUSE_AND_QUOTA.md).

**Sessions and memory:** there are no accounts. The browser keeps in localStorage a random `anon_id` (`nuevai.uid`), the conversation (`nuevai.chat.v2`), the grade/campus choice (`nuevai.grade`) and calendar filters; the server stores no conversation state, only the anonymous analytics events. Server memory (wall state, quota ledger, caches) is rebuilt or refilled after a restart; the wall is replayed from analytics events.

**Human approval points:** the owner (via Insights) decides bans/forgiveness, flags and audience overrides; data corrections and deletions of indexed rows
are never automatic (`--prune`, `scripts/flag_rows.py --apply` and the SQL printed by `--sql` are run by a person); forwarded emails are accepted only from
allow-listed senders.

## Abuse protection and capacity
Clear attacks (prompt injection, threats, harmful requests) get a warning, then a 1 h pause, a 24 h pause, then a ban; the last 12% of the free daily
capacity is reserved for light users, and one browser cannot use more than 100k tokens a day. Silly questions are never penalised. Full spec,
defaults and failure behaviour: [docs/ABUSE_AND_QUOTA.md](docs/ABUSE_AND_QUOTA.md).

## Hosting
- **Frontend:** Vercel (`BACKEND_URL` or `CHAT_API_URL` points at the backend).
- **Backend:** Render free plan (512 MB RAM). No ML runs on it: questions and documents are embedded by the `embed` Supabase
  Edge Function (gte-small, 384-d; source in `supabase/functions/embed`), and results are re-ranked with a cheap lexical
  score, so the server needs ~100 MB. Chunks live in `document_chunks_v2`; set `SUPABASE_SERVICE_ROLE_KEY` to the
  *secret* key (the Edge Function accepts only callers holding it).
- A keep-warm GitHub job pings the backend every 10 minutes so the free plan does not sleep.
- The Render service builds the root `Dockerfile`, which copies `requirements.txt` and `backend/` and runs `uvicorn query_server:app`.

## Documentation

| Need | Read |
|---|---|
| Scheduled jobs, calendar refresh, Insights dashboard, email and shared-sheet ingest, lunch menus | [docs/OPERATIONS.md](docs/OPERATIONS.md) |
| Ingestion stages and flags | [pipeline/README.md](pipeline/README.md) |
| Model providers, free-plan limits, fallbacks | [docs/LLM_PROVIDERS.md](docs/LLM_PROVIDERS.md) |
| Abuse wall (strikes), reserved capacity, Groq limit, watch list | [docs/ABUSE_AND_QUOTA.md](docs/ABUSE_AND_QUOTA.md) |
| Quality evals, natural-language understanding, canonical lists | [docs/ANSWER_QUALITY.md](docs/ANSWER_QUALITY.md) |
| The system prompt and why each rule exists | [docs/PROMPT.md](docs/PROMPT.md) |
| How visitors move from first visit to regular use, and what was changed because of it | [docs/USER_PIPELINE.md](docs/USER_PIPELINE.md), [docs/ACTIVATION.md](docs/ACTIVATION.md) |
| Test kinds, how to run them, coverage | [docs/TESTING.md](docs/TESTING.md) |
| Whole-system review (December 2026) | [docs/ARCHITECTURE_REVIEW.md](docs/ARCHITECTURE_REVIEW.md) |
| Open owner to-dos and content gaps | [docs/NEEDS_USER.md](docs/NEEDS_USER.md) |
| Privacy and terms text | [docs/PRIVACY.md](docs/PRIVACY.md), [docs/TERMS.md](docs/TERMS.md) |
