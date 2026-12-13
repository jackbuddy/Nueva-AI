# Operations

Everything that runs on a schedule or by hand to keep Nueva AI's data current, and how to read and rerun it. Overview and configuration: [README](../README.md).
Ingestion stages and flags: [pipeline/README.md](../pipeline/README.md).

Automations (all free: GitHub Actions + the existing Supabase/Render/Groq free plans). Secrets used are only the existing
`SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `NUEVAI_CALENDAR_URL`; none are ever echoed.

| Automation | When | What it does | Rerun it |
|---|---|---|---|
| `ci.yml` | every PR and push to main / `auto/**` | the FAST tier, no secrets and no network: compiles all Python, `python scripts/run_tests.py check` + `unit` (the offline Python tests, about 30 s), the Node logic tests (`tests/frontend/*.test.mjs`), then `tsc --noEmit` and `next build` | locally: `python scripts/run_tests.py unit`, `for f in tests/frontend/*.test.mjs; do node --experimental-strip-types $f; done`, `npx tsc --noEmit && npx next build`; on GitHub: Actions > CI > Re-run |
| `nightly-tests.yml` | daily 09:30 UTC (and by hand) | the SLOW tier: `python scripts/run_tests.py slow` (failure drills with real retrieval and a faked model, LLM 401/403/5xx degradation, `eval/eval_retrieval.py`, `eval/eval_quality.py --mode retrieval`; read-only against the live index) and `scripts/e2e-smoke.mjs` against the deployed site (pages, old-address redirect, calendar shape and no duplicate events, chat greeting / lunch line / validation / prompt injection, metrics closed). No AI quota; test traffic is marked `x-nuevai-test` | locally: `python scripts/run_tests.py slow`, `node --experimental-strip-types scripts/e2e-smoke.mjs`; on GitHub: Actions > Nightly subsystem and end-to-end tests > Run workflow |
| `nightly-quality.yml` | **schedule disabled** (manual only: Actions > Nightly quality > Run workflow, after `gh workflow enable` if GitHub has it disabled; it spends the shared Groq quota) | wakes the backend, runs `eval/eval_golden.py` serially (6 s between questions, uses Groq quota, about 30-40 min), uploads the report as the `golden-report` artifact, then `scripts/check_baseline.py` fails the run (GitHub emails the owner) if the score is below `eval/eval_baseline.json` score minus tolerance (now 0.872 - 0.05), or if fewer than 60% of questions could be graded (rate limits) | Actions > Nightly quality > Run workflow; locally `python eval/eval_golden.py <backend-url>` then `python scripts/check_baseline.py --report data/eval/golden_*.json` |
| `refresh-knowledge-base.yml` ("Refresh calendar") | daily 13:30 UTC | iCal + cafe lunch menus + live team sheets -> chunk -> index (details below). Around it: `scripts/index_guard.py before/after` fails the job if the chunk table loses more than 10% of its rows, then `scripts/audit_data.py --ci` re-checks the index against the feed and the live sheets, then a health summary is written to the run page. Fails only on a pipeline error, the guard, a real audit mismatch or a missing calendar secret; the artifact upload (retried, then ignored) never fails it | Actions > Refresh calendar > Run workflow; locally `python run_pipeline.py --stages calendar,lunch,live,chunk,index --dry-run` (look first) and `python scripts/audit_data.py --ci` (or without `--ci` for all groups) |
| `keep-warm.yml` | every 10 min | pings `/health` so Render's free plan stays awake | - |
| `scripts/weekly_digest.py` | by hand, weekly | prints a markdown digest (visitors, top questions, failures, feedback; grader traffic excluded, emails/numbers masked); read-only, sends nothing | `python scripts/weekly_digest.py --days 7` (needs `.env`) and paste the output into a chat |

## Calendar refresh: what the daily job does, how to read it
- **Sources and window.** The private iCal feed (`NUEVAI_CALENDAR_URL`) becomes one `calendar` row per event (the feed repeats events once per audience; duplicates are merged) plus one `calendar_day` digest per day; the US team sheets in `LIVE_SHEETS` become `calendar_sheet` rows. Events from the start of the current school year (Aug 1) to 430 days ahead are kept. Time zones (`Z`, any `TZID`, floating = Pacific), DST, all-day and multi-day events, recurring rules (expanded), cancelled events and "(MOVED TO ...)" placeholders are handled in `pipeline/calendar_feed.py`; each event also gets `category`, `division` (us/ms/ls) and `no_classes`.
- **What is removed.** Only calendar rows the run itself replaces: future events that were cancelled or moved, the same event edited (new time or place), rows from before the school year, and team-sheet games dropped from a sheet that was read in that run. Past events of this school year stay (so "when was X" is answerable) even if they left the feed. A run whose feed-dependent removals exceed 25% of the calendar rows is refused and reported (a truncated feed must not wipe the calendar; rows older than the school year are exempt, they go by date alone). Nothing else is ever deleted by this job; `email-*` and `lunch-*` rows keep their own exemptions.
- **The audit in CI** (`audit_data.py --ci`) runs `bell.*`, `teams.*` (live sheet tabs against the index), `ical.*`, `fresh.*`, `email.*`, `lunch.*`; `days`, `courses`, `clubs`, `index.orphan_rows` and `canon.*` need the owner's workbooks and saved pages and are listed as "skipped in CI". A `mismatch` (the index disagrees with its source) or crash fails; a `conflict` (two sources disagree: a person must decide) or an `orphan` is a warning annotation; an unreadable index or a missing calendar secret fails. Run `python scripts/audit_data.py` locally for all groups.
- **Reading the job summary.** Open the run (Actions > Refresh calendar > the run): the top of the page shows "Refresh calendar: health": index rows before/after, calendar events indexed and the window they cover, rows removed (with reason) and history kept, lunch menus and live sheets read, and the audit result with every failed or warning group. If the artifact upload fails GitHub shows an annotation; the `pipeline-report` artifact (14 days) holds `report.json` and `audit.json`.
- **Special schedules.** The master schedule's "Special Schedule Configurations" (Community 40', Community 90', full-day events) are read from the workbook cells by `pipeline/workbooks.py` and written into the affected `school_day` records; the Calendar tab shows the A/B/A'/B' badge from those records (`/api/calendar` `days`). These come from the workbook export, so they refresh when the owner re-exports it and runs `python run_pipeline.py --stages manual,chunk,index`.

## Insights: product analytics and operations dashboard (`/insights`, `backend/analytics.py`, `backend/insights.py`)
What is tracked (anonymous only: a random browser id and a session id; no accounts, no names, no stored personal data; the abuse wall keeps only a salted hash of the network address, never the address):
- **Browser events** (`lib/analytics.ts`, via `/api/track`): page/tab/feature clicks, `chat_sent` (with `via`), `chat_rendered` (time to first words and full answer as the visitor saw it), web vitals, client errors, and `session_start` with `visit_number`, `first_visit`, `days_since_first`. Every batch carries an envelope (`flags`: `i` internal, `wd` webdriver, `dev` localhost) and each event a client `eid`, so retries and double flushes are ignored.
- **Server events** (`backend/query_server.py`, one `chat_answered` per question): `route` (cache_l1, cache_l2, canned, guard, structured, llm, degraded), final `model`, `fb`/`fb_why` (fallback and why), `attempts` (each model tried: status, error kind rate_limit/overloaded/timeout/connection/server_error/other, latency, retry-after), `retries`, `pt`/`ct`/`tok_src` (provider token usage, or a labelled estimate), `tb` (the prompt split into instructions / notes / retrieved context / history / question, scaled to `pt`), `rt` (reasoning tokens), `cpt` (prompt tokens served from Groq's cache, when reported), `wt` (tokens spent on empty replies that were retried; also counted in the quota ledger), stage timings (embed/vector/calendar/rerank/llm/total), `inflight`, `rss_mb`, `cold`, `up_s`, `topic`, `alen`. Plus `server_boot`, `rate_limited{limiter}`, `dependency_error{dep}`. All of it fails silent and adds no network round-trip to the answer path.
- Events stamped before this version have none of the server fields; the dashboard says so ("Data notes") and never back-fills them.

Audiences (`backend/audience.py`): every event is stamped `user | internal | test | bot` at ingestion (`props._aud`, reserved `_` keys, no schema change), and every browser is re-classified across its whole history when the dashboard is built: your override (table `analytics_audience_overrides`) > test > internal > bot > user. `test` = ids starting `test-`, `golden-`, `redteam-`, `eval-`, `bench-`..., localhost/dev builds, or header `x-nuevai-test`; harness scripts now send `test-<harness>-<id>` and that header. `internal` = a browser marked as yours. `bot` = webdriver/headless or a UA such as python-requests, curl, Go-http, crawlers, link-preview fetchers, "Google" (a bare `node` UA is the Next proxy default and is NOT treated as a bot). Page-only visits are "no interaction", not bots. Pre-existing rows are classified by the same rules and labelled `inferred`.

Mark yourself: open `/insights` with a valid token (it sets a localStorage flag; undo on the Audience tab), or visit `/?internal=1` on another device (`?internal=0` undoes it). Already-recorded history: Insights > Audience > "Heaviest browsers" > real / me / test / bot (adds an override row; nothing is edited or deleted).

Dashboard: sticky header (token, range 24h/7d/30d/90d/All, audience selector, Pacific-time note, refresh, last updated, data-health strip) and seven tabs, some with sub-tabs: **Overview** (AI health first, then needs-attention, Groq limit, concerns, usage), **Models** (capacity per model, fallbacks, comparison, history, tokens and background use, Groq live), **Users** (overview, first visit, retention, when people use it), **Questions** (activity, answer quality, topics and gaps, features, recent), **System**, **Safety** (watch list, people: names, unpause, moderation) and **Data** (audience, data notes). The state is kept in the URL (`?range=7&aud=users&tab=system`); the default audience is real users. Wall and quota: [ABUSE_AND_QUOTA.md](ABUSE_AND_QUOTA.md). How the first-visit ladder is read: [USER_PIPELINE.md](USER_PIPELINE.md).

Aggregation (trade-off): the server loads one bounded, projected window (`ts,anon_id,session_id,event,props,ua`, newest first, paged by 1000, capped at `INSIGHTS_MAX_ROWS` = 60,000 with a visible `truncated` flag) for the range plus the previous equal period, and aggregates in Python with Pacific-time (DST aware) bucketing; results are cached 60 s. New-vs-returning, retention and funnels use an all-time per-browser profile from the SQL function `analytics_anon_profile()` (first seen, Pacific active dates, ingestion audience stamps, UAs), so they stay true outside the window. This is simple and correct up to tens of thousands of events per range; if volume grows 10x, move the heavy sums into SQL functions (the output shape of `insights.build` is the contract). Everything is testable offline (`tests/test_insights.py`).

Data health: buffer flushed every 5 s and on shutdown (FastAPI lifespan + atexit), counters for accepted/written/dropped/duplicate/rejected events, last flush time, flush errors and table status, shown in the header strip and the Data notes tab. Retention of events: all history is kept; nothing is purged (no deletion tooling exists on purpose). Privacy: no raw IPs (only a salted hash used by the abuse wall), no accounts, anonymous ids only; questions are stored truncated to 300 characters as before.

## Forwarded school emails (`email-ingest.yml`)
The owner forwards a school email (info update, schedule change) to a dedicated Gmail inbox; every 30 minutes a GitHub Action reads the unread
mail over IMAP (`imap.gmail.com`, app password) and indexes it, so the chatbot can cite it ("per the school email of Oct 28 ..."). Free: GitHub
Actions minutes only, no domain, no paid service. Secrets (repo secrets, never printed): `EMAIL_INGEST_USER`, `EMAIL_INGEST_APP_PASSWORD`,
`EMAIL_ALLOWED_SENDERS` (comma-separated); without them the script prints "not configured" and exits 0.

- **Gatekeeping:** the forwarder's From address must be on the allowlist AND Gmail's `Authentication-Results` must show `dkim=pass` or `spf=pass`
  for that address's domain; otherwise the message is logged (`rejected_sender` / `rejected_auth`) and never indexed. Mail from the inbox's own address is ignored.
- **Cleaning and privacy:** the original sender name (staff only), subject and date are taken from the forwarded block (the forwarder's own note,
  quoted replies, signatures, footers and tracking links are dropped); non-staff email addresses and phone numbers are redacted (`@nuevaschool.org`
  addresses and the two main school lines stay); anything that looks like student-level data (rosters, grade/GPA tables, student IDs, parent contact
  blocks, discipline or medical content) is NOT indexed and logged `needs_review`; instruction-like lines are scrubbed. Attachments are ignored (counted in the log).
- **Indexing:** chunks `email-<content hash>-<n>` in `document_chunks_v2` with `source_type=email`, the sent date and the sender's domain only. A
  re-forward of the same text is a `duplicate`; changed text for the same message replaces its chunks. Nothing expires or is deleted by the pipeline
  (`run_pipeline.py --prune`, the superseded flagging, `index_guard.py` and the audit all skip `email-*` rows); retrieval gives newer emails a modest
  boost, labels them `[School email, sent Oct 28, 2026]`, and the prompt tells the model to prefer the newest source and say where it came from.
- **Add or remove an allowed sender:** GitHub > Settings > Secrets and variables > Actions > update `EMAIL_ALLOWED_SENDERS` (comma-separated addresses).
  Locally put the same three variables in `.env`.
- **Review:** `python scripts/email_list.py` (last 30 log rows: status, subject, date; `--status needs_review`, `--chunks` to list indexed emails).
  The table is `email_ingest_log` (no bodies, no full addresses). `python scripts/audit_data.py` has an `email.*` group that checks metadata and privacy.
- **Remove an email:** `python scripts/email_remove.py "<subject text>"` shows what it would delete (dry run is the default); add `--yes` to delete
  it. It only ever touches `email-*` rows.
- **Rerun:** Actions > Email ingest > Run workflow. Locally: `python scripts/email_ingest.py --dry-run` (reads the mailbox, writes nothing, marks nothing read) or
  `python scripts/email_ingest.py --eml saved.eml` (offline preview of a saved message; add `--show-subjects` to print the chunk text).
  Scheduled workflows run only from the default branch, and GitHub pauses them after 60 days without repository activity.

## Auto-ingestion from nuevai.updates@gmail.com (emails + shared Google Sheets/Docs)
Anything sent to the account's inbox (the email section above) or **shared with the account in Google Drive** (a Sheet or Doc, or a folder of them) flows into the
knowledge base on the existing 30-minute workflow `email-ingest.yml`: step 1 reads new mail, step 2 (`python scripts/email_ingest.py --only google`) reads Drive.
Each run only does what is new: mail by IMAP unseen state; files by Drive id + `modifiedTime`/`version` against the manifest.

- **Architecture:** `pipeline/gapi.py` (OAuth refresh-token client over `requests`: Drive `files.list` with `sharedWithMe = true` plus recursion into shared folders,
  Sheets API v4 `spreadsheets.get` with grid data, Docs via Drive HTML export; backoff on 429/5xx, token refreshed in-process) -> `pipeline/gsheets.py` (cells, merges, hidden rows,
  stacked tables -> the same CSV-style table text as the existing Sheets path, row-aligned chunks, event records) / `pipeline/share_ingest.py` (Docs, manifest, replace, run loop) ->
  `pipeline/schedule_text.py` (dates/times/practice summaries, shared with emails). Email extensions are in `pipeline/email_ingest.py`.
- **Manifest (survives CI runs):** Supabase table `share_ingest_manifest` (one row per file, keyed by a 12-hex hash of the Drive file id: modifiedTime, version, status, retry counter,
  missing-run counter) and `share_ingest_log` (review log). Created with `supabase/share_ingest.sql` (already applied). If the tables are missing the run still works from the chunks' own
  metadata and logs to stdout. No bodies, file ids or owner addresses are stored (owner = email domain only).
- **IDs and replace:** every chunk of a file is `share-<file hash>-...` (text `...-s<tab id>t<n>-<part>` / `...-d-<n>`, events `...-e<hash>`). An edited file upserts changed chunks, then deletes the ids
  of that file's prefix that are no longer produced (rows removed from the sheet disappear). Re-sharing the same file is a no-op. Deletion is limited to the exact `share-<hash>-` prefix.
  Emails: `email-<content hash>-<n>` as before; an UPDATED announcement (same normalized subject + same original sender = thread key, stored as a hash) flags the older version
  `superseded` (kept, ignored by retrieval); identical re-forwards stay no-ops; a late-arriving older version is the one flagged.
- **Chunking rule:** by whole rows / logical tables, never by size: a table stays in one chunk up to ~1,500 characters, longer ones are cut BETWEEN rows with the header row repeated in each
  chunk; an over-long single row gets a chunk of its own; stacked tables, side-by-side tables, captions and repeated header rows are recognised; hidden rows/columns are left out and noted.
- **Events:** schedule tables (HOME TEAM/AWAY TEAM like the school's sheets, or OPPONENT + H/A + LOCATION) and email/doc game lists also produce `calendar_sheet` event records (same schema as
  `pipeline/sheets.event_chunk`: `kind` game/practice/event, `event_date`, `home_away`, team label like `US Boys Soccer Varsity`) so "next game", the Calendar tab and Happening cards see them. Recurring
  practice ("Tue/Thu 4:00-5:30 PM") is kept as a clean summary line on top of the text; dated practice events are only created when the announcement bounds them ("through Dec 12").
- **Precedence when the same game is in several places** (public team tab `sheet-*`, shared sheet `share-*`, email `email-*`): same team words + date + kind + opponent = one event; the NEWEST source wins by day
  (shared sheet: Drive last-modified; email: sent day; public tab: day last downloaded); a tie goes to the shared sheet/email. Resolved at read time in `backend/event_precedence.py`; no other feature's rows are touched.
- **Labels/prompt:** context shows `[Shared sheet: <title>, updated Nov 10, 2026]` / `[Shared doc: ...]` / `[School email, sent ...]`; newest wins; the model cites "per the varsity soccer schedule sheet updated Nov 10", never an owner or address.
- **Never indexed:** roster-like or student data (name columns with grade/position/size/contact, student/guardian columns, sign-up/response/attendance/roster file names, `guard.student_data_reason`) ->
  logged `needs_review`; a roster tab is skipped while the schedule tab of the same file is still indexed; sign-up/volunteer/parent columns are dropped; non-staff emails/phones redacted everywhere; hidden tabs are not read.
  Share rows are exempt from every prune/superseded/orphan routine (`freshness.is_share_row`, `is_ingested_row`).
- **Failures:** a bad file or message is logged with a reason and skipped; retried up to 3 times then `failed` until it changes. Exit code 1 only for systemic problems (auth/API disabled, Drive listing down, database/embedding down).
  Runs are time-boxed (`SHARE_INGEST_BUDGET_SECONDS`, 120 in the workflow): newest-changed files first, the rest wait for the next run. Caps: 25 tabs, 2,000 rows x 40 columns per tab, 150 chunks per file (truncation is logged).
  A file no longer listed for 2 complete runs in a row is flagged `superseded` (chunks kept) and the manifest says `unshared`; sharing it again restores it. An empty or incomplete listing never unshares anything.

**One-time Google setup (about 10 minutes):**
1. console.cloud.google.com -> create a project (any name). APIs & Services > Library: enable **Google Drive API** and **Google Sheets API**.
2. OAuth consent screen: user type **External**, app name, your email; scopes `.../auth/drive.readonly` and `.../auth/spreadsheets.readonly`; add `nuevai.updates@gmail.com` as a **Test user**.
3. Credentials > Create credentials > OAuth client ID > application type **Desktop app**. Copy the client id and secret.
4. **IMPORTANT, do this before step 5: set the consent screen's Publishing status to "In production" (Publish app). An External app left in "Testing" makes Google expire refresh tokens after 7 DAYS, and the Action turns red a week later.
   The app may stay unverified (you only see an "unverified app" warning once; personal-use limits apply).**
5. On your machine, signed in to the browser as nuevai.updates@gmail.com: `GOOGLE_OAUTH_CLIENT_ID=... GOOGLE_OAUTH_CLIENT_SECRET=... python scripts/google_auth_setup.py` (or run it and answer the prompts).
   It prints only the refresh token, once, and writes nothing to disk.
6. GitHub > Settings > Secrets and variables > Actions: add `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REFRESH_TOKEN`. Until they exist the step prints "Google ingestion not configured" and exits 0 (email keeps working).
If the token is ever revoked or expires, the run turns red with "Google refused the stored refresh token ... Re-authorize": repeat step 5 and update the secret.

**Review / remove / force:** `python scripts/share_list.py` (log; `--files` manifest; `--chunks` indexed files; `--status needs_review`), `python scripts/share_remove.py "<title>"` (dry run by default, `--yes` deletes that file's `share-` rows
only and marks it `removed` until it changes), `python scripts/email_ingest.py --only google --file-id <Drive id>` (re-ingest one file now), `--force`, `--dry-run`, `--limit N`, `--only email|google`;
`python scripts/email_ingest.py --sheet-json saved.json --show-subjects` analyses a saved spreadsheets.get response offline. `python scripts/audit_data.py` has `share.*` groups. Tests: `python tests/test_share_ingest.py` (offline, fake Google/Supabase).

## Cafe lunch menu (`pipeline/lunch.py`, `backend/lunch_lookup.py`, `GET /lunch`)
The cafe (Epicurean Group, <https://nuevaschoolcafe.com/#our-menu>) posts one PDF per campus per month: San Mateo ("San Mateo US and Faculty Menu", the
Upper School campus) and Hillsborough ("Lower and Middle School"; the separate PreK-K menu is not read). The daily `refresh-knowledge-base.yml` run has a
`lunch` stage: the cafe PAGE is read for its menu widget (a calendar plugin: the page gives a nonce and the calendar id), then the widget's own request
(`POST wp-admin/admin-ajax.php`, `action=pgc_ajax_get_calendar`) returns this and next month's events with each PDF attached; San Mateo and Hillsborough are
classified individually from the event title and the file name and Pre-K/K is dropped (`pipeline/lunch.py: discover_site`). The cafe calendar's public iCal feed is only
the fallback for a campus/month the site did not give (Google rate-limits it with HTTP 429 from CI). Then one GET per Drive file (by file id only; the 16 MB
December San Mateo export needed the size cap raised to 25 MB), then the PDF is parsed (pdfplumber, in `requirements-pipeline.txt`) into one record per campus per day: `lunch-<campus>-<YYYYMMDD>` with
`metadata.source=lunch`, `campus`, `event_date`, `month`, `closed`, `items` (the dishes exactly as listed, under the cafe's own section names), the PDF link,
and the usual freshness fields. Days where the PDF shows a picture instead of a menu (no school, professional day) are `closed` records. **No dietary tag is
ever inferred**: the PDF's key (vegetarian, vegan, gluten free, ...) is a row of icons that is not attached to dishes, so the assistant says so and sends
allergy questions to the cafe; every lunch answer ends with "The menu can change; check with the cafe for ingredients or allergens."

- **Answering:** `intent.parse_lunch` (lunch/menu/cafe/vegetarian... plus today, tomorrow, weekdays, "Oct 14", next week) and `rag.lunch_data` look the day record up
  directly (no vector search, no calendar block). The chat request has an optional `campus` (`"san_mateo"` | `"hillsborough"`, anything else is ignored); a campus
  named in the question ("Hillsborough lunch", "MS", "lower school", "San Mateo", "upper school", "US") wins over it; with neither, both campuses are shown, labelled.
  Weekends and closed days say there is no lunch service (reason from the school calendar data when it has one); a month with no rows says "the <Month> menu isn't posted
  yet" and never shows another month. Lunch questions skip both answer caches (they depend on the campus and on today) and the campus is never logged or stored.
- **Endpoint:** `GET /lunch?date=YYYY-MM-DD&campus=san_mateo|hillsborough` (date defaults to today, Pacific) -> `{date, campus, items, note, available, month_available,
  month_label, source_url, closed_reason}`. No LLM, 5 min memory cache, 60 requests/min per client.
- **Monthly upkeep:** normally none: when the cafe posts the next month's menus the daily run picks them up (it looks at this month and next). If the cafe calendar has no PDF yet,
  the old rows stay and the app says the next month "isn't posted yet". **Manual drop** (when the cafe emails a PDF or the calendar is wrong): save each PDF as
  `data/pipeline/manual_docs/lunch/san_mateo_2026-11.pdf` and `.../hillsborough_2026-11.pdf` (`<campus>_<YYYY>-<MM>.pdf`; a drop wins over a download; a file whose own header names a
  different campus or month is refused), then `python run_pipeline.py --stages lunch,chunk,index --only-source lunch` (add `--no-lunch-download` to skip the network; `--dry-run` first).
  Past months are never deleted automatically; `--prune` removes a campus's old months only when that run produced new menus for the same campus.
- **Checks:** `python tests/test_lunch.py` and `python tests/test_lunch_site.py` (offline; the second replays the widget's real response), the `lunch` cases in `eval/eval_retrieval.py` / `eval/eval_golden.json` (they name October 2026 facts: when that month is pruned the retrieval cases
  skip themselves; refresh the golden facts from the new PDFs), and the `lunch.*` groups of `scripts/audit_data.py` (every weekday of a posted month present, no duplicate dates, valid campus,
  freshness metadata, index equals the parsed PDF; "lunch served on a no-classes day" is listed as information only).
