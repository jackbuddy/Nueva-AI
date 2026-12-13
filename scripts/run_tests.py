"""One entry point for the Python tests, in two tiers (the CI workflows call this):

    python scripts/run_tests.py unit     # FAST (~1 min), fully offline: no credentials, no network, no database. Runs on every push and pull request.
    python scripts/run_tests.py slow     # SLOWER: subsystem / end-to-end checks that read the live index (Supabase, read-only) or the deployed site.
                                          # Run nightly in CI; needs SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY (steps that need them say so and skip).
    python scripts/run_tests.py all      # both
    python scripts/run_tests.py check    # only verify that every tests/test_*.py is assigned to a tier (a new test cannot be forgotten)
    add --coverage to unit/slow/all to measure line+branch coverage of the backend (needs `pip install coverage`); the combined text, HTML
    and XML reports are written to docs/coverage/ (see docs/TESTING.md)

Each test file is a stand-alone script (they share a PASS/FAIL print style, not a framework); a file passes when it exits 0. Files run one at
a time, each in its own process, so no module state leaks between them. Add a new test file to a tier below; `check` (and CI) fails if you forget.
"""
import glob
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

UNIT = [
    "test_about_me.py",            # questions about the assistant: fixed reply, no retrieval; topic-less fallbacks quote nothing
    "test_units_core.py",          # cache, qnorm, sanitize, analytics ingestion/trim, freshness, grade helpers
    "test_grounding.py",           # phone numbers, emails and [placeholders] in an answer must come from the retrieved context
    "test_groq_usage.py",          # Groq free-plan tracking: header/429 parsing, rolling 24h picture
    "test_token_breakdown.py",    # per-question token breakdown (prompt split, reasoning, wasted retries)
    "test_watch.py",               # watch list scoring and per-browser drill-down
    "test_strikes.py",             # browser wall (strikes, pauses, bans), attack classification, reserved capacity
    "test_format_lint.py",         # the answer-style linter, rule by rule and at its boundaries
    "test_event_properties.py",    # random-schedule invariants of the event merge (fixed seed)
    "test_calendar_merge.py",      # one row per event: feed / sheet / email copies, wording variants
    "test_lunchline.py",           # the lunch line answer: matching, parsing, cache, failures
    "test_api_contract.py",        # the HTTP API in process: validation, adversarial input, rate limits, metrics auth, SSE, lunch line end to end
    "test_direct_answers.py",
    "test_sports.py",
    "test_pipeline_fixes.py",
    "test_email_ingest.py",
    "test_share_ingest.py",
    "test_lunch.py",
    "test_lunch_site.py",          # lunch discovery from the cafe site's widget (real response fixture), Pre-K ignored, iCal fallback, soft failures
    "test_insights.py",
    "test_flagged.py",
    "test_data_coverage.py",
    "test_quality_fixes.py",
    "test_calendar.py",
    "test_answer_store.py",         # white box: the L2 answer cache (circuit breaker, read timeout, freshness cut-off, write queue)
    "test_embedder.py",            # white box: embedding client retries, batch splitting, auth failure (fake HTTP client)
    "test_chunker.py",             # white box: chunking, heading trails, overlap, near-duplicates, freshness annotation
    "test_canonical.py",           # subsystem: every canonical list builder on synthetic sources, incl. a real .xlsx
    "test_links.py",               # unit + subsystem: link classification, secret stripping, registry build, link cards
    "test_pipeline_run.py",        # subsystem: chunker.run() on a temp data folder (filters, dedupe, id namespaces, link cards)
    "test_fetchers.py",            # subsystem: crawl, public pages, Google docs, manual drops, Nexus import and their privacy gates, with a fake HTTP client
    "test_repo_hygiene.py",        # config drift: pinned dependencies, one Python version, every import declared
    "test_availability.py",
    "test_club_lookup.py",         # club questions answered from the Clubs Catalog before retrieval (which clubs meet when, one club)
    "test_models_report.py",       # Insights → Models: capacity per model, fallback paths, comparison, background tokens, live overlay        # Insights "AI availability": who wrote each answer that needed a model, how many got the fallback
    "test_llm_providers.py",       # extra model providers after Groq: presets, real HTTP/stream parsing (mocked), limits, chain order, _create integration
    "test_scan_secrets.py",        # scripts/scan_secrets.py: what it catches and ignores, masked output, and that the repo itself is clean
    "test_tile_answers.py",        # tile_answers.py: no-model answers behind the Today tiles (next break, next home game)
    "test_activation_report.py",   # scripts/activation_report.py: first-seen cohorts, engagement, return-rate denominators, tester exclusion (fake rows)
    "test_gap_backlog.py",         # scripts/gap_backlog.py: grouping, safety, privacy and triage of the knowledge backlog (fake rows)
    "test_knowledge_research.py",  # the researched knowledge files: sources and dates, MS vs US kept apart, uncertainty preserved, fact checker
    "test_adversarial.py",         # adversarial: attack corpus + evasions + look-alikes through guard, strikes, scrub, leak check and the API
]
# (name, command) pairs that need the live index or the deployed site
SLOW = [
    ("test_resilience.py", ["tests/test_resilience.py"]),                        # failure drills: real retrieval, faked model
    ("test_llm_failures.py", ["tests/test_llm_failures.py"]),                    # 401/403/5xx from the model degrade to a retrieved answer
    ("eval_retrieval.py", ["eval/eval_retrieval.py"]),                          # does the right fact reach the model (live index, read-only)
    ("eval_quality.py --mode retrieval", ["eval/eval_quality.py", "--mode", "retrieval"]),
]
NEEDS_DB = {"test_resilience.py", "test_llm_failures.py", "eval_retrieval.py", "eval_quality.py --mode retrieval"}
# tests/ first (for _paths and testkit; `coverage run` does not add the script folder itself), then backend/ and the root, as tests/_paths.py does
_PATH = os.pathsep.join(os.path.join(ROOT, d) for d in ("tests", "backend", "")) + (os.pathsep + os.environ["PYTHONPATH"] if os.environ.get("PYTHONPATH") else "")
ENV = {**os.environ, "PYTHONPATH": _PATH, "ANALYTICS_DISABLED": "1", "WARMUP_DISABLED": "1", "ANSWER_L2_DISABLED": "1", "GROQ_API_KEY": os.environ.get("GROQ_API_KEY", "ci-offline-dummy")}


COVERAGE = "--coverage" in sys.argv
if COVERAGE:
    sys.argv.remove("--coverage")


def coverage_reports() -> None:
    """Merge the per-process data files and write the text, HTML and XML reports."""
    cov = [sys.executable, "-m", "coverage"]
    os.makedirs(os.path.join(ROOT, "docs", "coverage"), exist_ok=True)
    subprocess.run([*cov, "combine", "--rcfile=.coveragerc", "--keep", "data/coverage"], cwd=ROOT, capture_output=True)
    with open(os.path.join(ROOT, "docs", "coverage", "report.txt"), "w") as f:
        subprocess.run([*cov, "report", "--rcfile=.coveragerc", "--sort=cover"], cwd=ROOT, stdout=f)
    subprocess.run([*cov, "html", "--rcfile=.coveragerc", "-q"], cwd=ROOT, capture_output=True)
    subprocess.run([*cov, "xml", "--rcfile=.coveragerc", "-q", "-o", "docs/coverage/coverage.xml"], cwd=ROOT, capture_output=True)
    print(open(os.path.join(ROOT, "docs", "coverage", "report.txt")).read().splitlines()[-1], flush=True)


def unassigned() -> list[str]:
    known = set(UNIT) | {os.path.basename(c[0]) for _, c in SLOW}
    return sorted(os.path.basename(f) for f in glob.glob(os.path.join(ROOT, "tests", "test_*.py")) if os.path.basename(f) not in known)


def run(label: str, argv: list[str], skip_reason: str = "") -> bool:
    if skip_reason:
        print(f"SKIP  {label}: {skip_reason}", flush=True)
        return True
    t = time.time()
    cmd = [sys.executable, "-m", "coverage", "run", "--rcfile=.coveragerc", *argv] if COVERAGE else [sys.executable, *argv]
    p = subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True)
    ok = p.returncode == 0
    print(f"{'PASS' if ok else 'FAIL'}  {label}  ({time.time() - t:.0f}s)", flush=True)
    if not ok:
        print("\n".join((p.stdout + p.stderr).strip().splitlines()[-25:]), flush=True)
    return ok


def main() -> int:
    tier = sys.argv[1] if len(sys.argv) > 1 else "unit"
    if tier not in ("unit", "slow", "all", "check"):
        print(__doc__)
        return 2
    missing = unassigned()
    if missing:
        print(f"FAIL  test files not assigned to a tier in scripts/run_tests.py: {missing}")
        return 1
    if tier == "check":
        print("ok: every tests/test_*.py is assigned to a tier")
        return 0
    have_db = bool(os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_SERVICE_ROLE_KEY")) or os.path.exists(os.path.join(ROOT, ".env"))
    results = []
    if COVERAGE:
        subprocess.run([sys.executable, "-m", "coverage", "erase", "--rcfile=.coveragerc"], cwd=ROOT, capture_output=True)
    if tier in ("unit", "all"):
        results += [run(f, [os.path.join("tests", f)]) for f in UNIT]
    if tier in ("slow", "all"):
        results += [run(label, argv, "" if (have_db or label not in NEEDS_DB) else "no Supabase credentials") for label, argv in SLOW]
    if COVERAGE:
        coverage_reports()
    bad = results.count(False)
    print(f"\n{len(results) - bad}/{len(results)} test files passed" + (f", {bad} FAILED" if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
