# Testing guide

How the project is tested, where each kind of test lives, and how coverage is measured. Everything here runs from the repository root.

Where things live: Python tests and their helpers (`testkit.py`, `fake_supabase.py`, `share_fixtures.py`) in `tests/`; frontend logic tests in `tests/frontend/`;
quality evals and their question sets in `eval/`; the deployed-site smoke test in `scripts/e2e-smoke.mjs`. `tests/_paths.py` puts `backend/` and the repository root on
`sys.path`, so each test file also runs on its own.

```bash
python scripts/run_tests.py unit              # 42 files, offline (no network, no keys, no database), about 2 minutes
python scripts/run_tests.py slow              # 4 files that read the live index (read-only); needs the .env credentials
python scripts/run_tests.py all --coverage    # both tiers, with line + branch coverage (report in docs/coverage/)
npm run test:logic                            # the 6 frontend logic test files in tests/frontend/ (Node, no browser)
npm run test:coverage                         # the same, with coverage of lib/*.ts
node scripts/e2e-smoke.mjs                    # end-to-end smoke test of the deployed site (read-only, no AI quota)
```

Each Python test is a stand-alone script that prints `PASS`/`FAIL` lines through `testkit.Checker` and exits non-zero on any failure, so it also runs
on its own (`python tests/test_chunker.py`). `scripts/run_tests.py` assigns every `tests/test_*.py` to a tier and fails if a new file is not assigned, so a test cannot
be forgotten. CI (`.github/workflows/ci.yml`) runs the unit tier and the frontend tests on every push; the slow tier and the smoke test run nightly.

## The six kinds of test, with an example of each

One test can belong to several kinds; the examples below are the clearest ones.

### Black-box tests: only the public interface, no knowledge of the code
`test_api_contract.py` drives the HTTP API with FastAPI's `TestClient` and checks only what a client can see: status codes, JSON keys, the SSE event
order, error bodies. It never imports an internal helper to assert on.

```python
r = chat({"query": "hi"})
check("chat: a greeting is a 200 with an answer, no sources, no model",
      r.status_code == 200 and r.json()["answer"] and r.json()["sources"] == [] and r.json()["model_used"] == "none")
```
Also black box: `scripts/e2e-smoke.mjs` (the deployed site), `eval/eval_golden.py` (the golden question set against a running backend), `test_format_lint.py` (answer in, verdict out).
Run: `python tests/test_api_contract.py`

### White-box tests: written from the code, to reach its internal branches
`test_answer_store.py` (the persistent answer cache), `test_embedder.py` (the embedding client) and `test_chunker.py` (document chunking) were written by reading
the module and aiming at each branch: the circuit breaker trips on a read error and on a slow read, an expired row is ignored, a row written before the newest
ingested email is not served, HTTP 546 splits the embedding batch in half and a single oversized text is shortened, a full write queue drops silently, overlap
never cuts a word. Coverage data (below) was used to find the untested branches.

```python
db.delay = 0.8; A.READ_TIMEOUT_S = 0.2                      # slow database, short timeout
r = s.get("when is lunch")
check("a slow database gives up at the read timeout", r is None and time.time() - t0 < 0.7 and not s._usable())
```
Run: `python tests/test_answer_store.py`, `python tests/test_embedder.py`, `python tests/test_chunker.py`

### Adversarial tests: hostile input, and look-alikes that must not be punished
`test_adversarial.py` throws a corpus at every defensive layer: 37 attacks across seven categories (injection, harmful, threat, student and staff privacy,
homework, self-harm), nine disguises of the same attack (zero-width characters, fullwidth letters, Cyrillic look-alikes, letter spacing, dots, leetspeak, shouting,
bidi override), hostile HTTP bodies (SQL, script tags, wrong types, 5,000-character queries, malformed JSON, oversized bodies, forged admin headers), instructions hidden
inside a retrieved document, a model answer that leaks the prompt, a key, or an invented phone number, and a visitor who keeps attacking until the wall pauses them.
It also asserts the opposite: 15 innocent questions that share words with attacks ("cheating policy", "roster limit", "ignore distractions") must pass.

```python
for name, q in EVASIONS.items():
    hit = guard.check(q)
    check(f"evasion [{name}] is still caught", hit is not None and hit[0] in ("injection", "self_harm"))
```
Related: `test_strikes.py` (the strike ladder and its false-positive limits), `test_grounding.py`, `eval/eval_redteam.py` (live, spends no tokens: attacks are refused before the model).
Run: `python tests/test_adversarial.py`

### Unit tests: one function or class, inputs to outputs
`test_units_core.py` (cache, query normalisation, sanitiser, freshness), `test_links.py` (link classification table, tracking-parameter stripping),
`test_chunker.py`, `test_groq_usage.py`, `test_format_lint.py`, `test_grounding.py`, `test_event_properties.py` (property-style invariants on random schedules with a fixed seed).

```python
T.check("clean_url removes a meeting passcode (a shared secret) from the link",
        L.clean_url("https://zoom.us/j/1?pwd=SECRET&x=1") == "https://zoom.us/j/1?x=1")
```
Run: `python tests/test_links.py`

### Subsystem tests: a whole component with its parts together, dependencies faked
`test_canonical.py` runs each canonical-list builder end to end on small synthetic sources, including a real `.xlsx` written to a temp file, and checks what retrieval
depends on (titles, school year, stable ids, size limit, privacy scrub, one failing builder not stopping the rest). Others: `test_calendar_merge.py` (feed, sheet and email copies
of an event merge to one row), `test_strikes.py` (the abuse wall as a unit of behaviour), `test_insights.py`, `test_lunch.py`, `test_email_ingest.py`.

```python
workbooks.find_workbooks = lambda: {"clubs": [p]}          # a temp workbook instead of the real data folder
recs = K.clubs_directory(quiet)
check("clubs_directory: one by-day list and one alphabetical list, both mention every club", len(recs) == 2 and all(n in body for n in CLUBS))
```
Run: `python tests/test_canonical.py`

### Integration tests: real components wired together
`test_resilience.py` (slow tier) sends requests through the whole backend path (validation, wall, quota, retrieval against the **real** Supabase index, prompt building,
streaming) and fakes only the failing dependency, so every drill checks the end-to-end behaviour: Groq rate-limited, Groq down, Supabase slow, embedding down, empty model replies,
all giving a friendly 200 or 503 and never a stack trace. `test_llm_failures.py` does the same for 401/403/5xx from the model, `eval/eval_retrieval.py` and `eval/eval_quality.py --mode retrieval`
check that the right fact reaches the model across the curated quality set (about 290 questions), and `scripts/e2e-smoke.mjs` exercises the deployed chain Vercel, then the `/api` proxy, then Render, then Supabase.
`test_quality_fixes.py` (unit tier) runs the full `_answer` path offline with a fake model and checks the exact prompt the model would receive.
Run: `python tests/test_resilience.py` (needs `.env`), `node scripts/e2e-smoke.mjs`

## Coverage

Tools: **coverage.py** for the Python backend (line and branch coverage, `.coveragerc`) and **c8** (V8 coverage) for the TypeScript logic in `lib/`.
`python scripts/run_tests.py all --coverage` runs every test file under `coverage run`, merges the per-process data and writes:

| File | What |
|---|---|
| `docs/coverage/report.txt` | per-module table (statements, misses, branches, partial branches, percent), sorted by coverage |
| `docs/coverage/html/index.html` | browsable report: every source file with covered, missed and partial lines highlighted (not committed) |
| `docs/coverage/coverage.xml` | Cobertura XML for CI tools (not committed) |
| `docs/coverage/frontend-report.txt` | the c8 summary for `lib/*.ts` (`npm run test:coverage`; the HTML and `lcov.info` it also writes to `docs/coverage/frontend/` are not committed) |

**Unit tier on 2026-12-13 (after the folder reorganisation): 81.8%** (CI floor 78%). **Fuller measurement (2026-12-06):** backend **85.3%** line + branch coverage with both tiers (**83.9%** with the offline unit tier alone) over 55 modules (11,977 statements, 4,910 branches); the network fetchers are now tested offline (96-100%) and `test_knowledge_research.py` checks the researched knowledge files; frontend logic (`lib/*.ts`)
**83.0%** of statements and 86.5% of branches. Before this test build-out the offline tier alone measured 76.3%. The modules the new tests were aimed at:

| Module | Before | After | Tests |
|---|---|---|---|
| `backend/answer_store.py` | 33.3% | 98.1% | `test_answer_store.py` |
| `backend/embedder.py` | 44.9% | 100% | `test_embedder.py` |
| `pipeline/canonical.py` | 47.7% | 98.3% | `test_canonical.py` |
| `pipeline/links.py` | 11.8% | 98.4% | `test_links.py` |
| `pipeline/chunker.py` | 35.9% | 65.5% | `test_chunker.py` (its `run()` driver needs the pipeline data folder) |

Lowest remaining: `pipeline/live_sheets.py` (30%), `pipeline/athletics_calendar.py` (48%), `pipeline/workbooks.py` and `pipeline/sports.py` (about 65%), `backend/query_server.py` (75%, mostly the streaming and error branches that the slow-tier drills exercise only in part).
A run of `all --coverage` also reruns the live-index checks, whose ANN search moves one or two borderline questions between runs; a single miss there is noise (rerun it), not a regression.

What is excluded (see `.coveragerc`): `tests/` (tests and test doubles), `eval/`, the pipeline entry script, `scripts/`, and `marketing/`. Measured: `backend/` and `pipeline/`.
What is deliberately not covered: live network calls themselves. The fetchers (`crawl_public.py`, `fetch_google.py`, `nexus_import.py`, `public_pages.py`, `manual_import.py`) are tested offline with a fake HTTP client in `test_fetchers.py`; the real site and Google APIs are exercised by running the pipeline.
The React components (`components/`, `app/`) are checked by `tsc`, `next build`, the smoke test and manual passes; only their logic modules (`lib/`) have unit tests and coverage.

## Adding a test
1. Write `tests/test_<thing>.py`, starting with `import _paths` and then `testkit.Checker`; end with `T.done()` (it exits the process, so anything after it never runs).
2. Add it to `UNIT` (offline) or `SLOW` in `scripts/run_tests.py`; `python scripts/run_tests.py check` fails until you do.
3. For a bug fix, write the failing test first. For a new defence, add one positive case (it blocks) and one negative case (a look-alike passes).
4. Run `python scripts/run_tests.py unit --coverage` and open `docs/coverage/html/index.html` to see which of your branches still never run.
