#!/usr/bin/env python
"""Did the home-screen change work? A before/after look at first-time activation and repeat use, by the day each browser FIRST appeared.

    python scripts/activation_report.py --cutover 2026-12-09            # compare the 4 weeks before the release with everything since
    python scripts/activation_report.py --cutover 2026-12-09 --before-days 14

Why cohorts by first-seen date: a visitor is judged by the page they met first, so everyone whose first event is before the cutover is "before"
and everyone after is "after"; mixing days (a returning browser who saw both pages) would blur the comparison.

Who is counted: only browsers classified as real users (audience.classify_anon: the owner-managed overrides, the ingestion-time stamps, test ids,
bot user-agents). People you ask to test the site are only excluded if their browser was marked (the "Mark this browser as me" switch on /insights,
or an override), so mark them first, and read the small-number warning below: with a few dozen browsers per side, a 10 point difference is noise.

Definitions (each is a subset of the one before it, except the habit line):
  new browsers     first event in the window
  engaged          asked a question, tapped a Today tile or Happening card, picked a campus, or opened Calendar/Resources (page loads do not count)
  asked            sent at least one question
  came back        active on 2 or more different school-calendar days. Only browsers at least RETURN_AFTER days old count in the denominator, because a
                   browser that is one day old cannot have come back yet
  lunch habit      used a lunch feature (asked about lunch, or tapped the lunch tile or card) on 2 or more different days
Read-only: prints markdown, writes nothing.
"""
import argparse
import os
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

PACIFIC = ZoneInfo("America/Los_Angeles")
RETURN_AFTER = 7           # days of age before "did not come back" means something
MIN_N = 30                 # fewer browsers than this per side: say the numbers are too small to compare
PASSIVE = {"session_start", "page_view", "perf_load", "web_vitals", "backend_warm", "server_boot", "rate_limited", "dependency_error", "client_error",
           "chat_error", "onboarding_shown", "hint_shown", "install_prompt_shown", "first_answer_seen", "chat_rendered", "answer_fallback", "today_view",
           "chat_answered", "onboarding_dismiss"}


def parse_ts(ts):
    from insights import parse_ts as _p          # the dashboard's tolerant parser (fractions of any length, Z or offsets)
    return _p(ts)


def pacific_day(ts: str) -> date | None:
    t = parse_ts(ts)
    return t.astimezone(PACIFIC).date() if t else None


def is_engaged(ev: dict) -> bool:
    n, p = ev.get("event", ""), ev.get("props") or {}
    if n in PASSIVE:
        return False
    if n == "tab_view":
        return p.get("source") not in ("load", "url")
    return True


def is_lunch(ev: dict) -> bool:
    n, p = ev.get("event", ""), ev.get("props") or {}
    return (n == "today_click" and p.get("tile") == "lunch") or (n == "happening_click" and p.get("card") == "lunch") \
        or (n == "chat_answered" and p.get("topic") == "lunch") or (n == "chat_sent" and "lunch" in str(p.get("label", "")).lower())


def profiles(rows: list[dict], classify) -> dict:
    """{anon: {first: date, days: set, engaged, asked, today_tap, lunch_days: set, saw_today, src, t_first_q}} for real users only."""
    by = defaultdict(list)
    for r in rows:
        by[r["anon_id"]].append(r)
    out = {}
    for a, evs in by.items():
        if classify(a, evs) != "user":
            continue
        evs.sort(key=lambda e: e["ts"])
        days = {d for d in (pacific_day(e["ts"]) for e in evs) if d}
        if not days:
            continue
        first_ts = parse_ts(evs[0]["ts"])
        q = next((e for e in evs if e["event"] == "chat_sent"), None)
        out[a] = {
            "first": min(days), "days": days,
            "engaged": any(is_engaged(e) for e in evs),
            "asked": any(e["event"] in ("chat_sent", "chat_answered") for e in evs),
            "today_tap": any(e["event"] in ("today_click", "today_campus") for e in evs),
            "saw_today": any(e["event"] == "today_view" and (e.get("props") or {}).get("lunch") for e in evs),
            "lunch_days": {d for e in evs if is_lunch(e) and (d := pacific_day(e["ts"]))},
            "src": next((str((e.get("props") or {}).get("first_src")) for e in evs if (e.get("props") or {}).get("first_src")), "none"),
            "t_first_q": (parse_ts(q["ts"]) - first_ts).total_seconds() if q and first_ts and parse_ts(q["ts"]) else None,
        }
    return out


def rate(n: int, d: int) -> str:
    return "n/a" if not d else f"{n}/{d} = {100 * n / d:.0f}%"


def cohort_stats(profs: dict, lo: date, hi: date, today: date) -> dict:
    mine = {a: p for a, p in profs.items() if lo <= p["first"] <= hi}
    mature = {a: p for a, p in mine.items() if (today - p["first"]).days >= RETURN_AFTER}
    tq = [p["t_first_q"] for p in mine.values() if p["t_first_q"] is not None]
    return {
        "n": len(mine),
        "engaged": sum(p["engaged"] or p["asked"] for p in mine.values()),
        "asked": sum(p["asked"] for p in mine.values()),
        "today_tap": sum(p["today_tap"] for p in mine.values()),
        "saw_today": sum(p["saw_today"] for p in mine.values()),
        "median_s_to_question": round(median(tq)) if tq else None,
        "mature": len(mature),
        "came_back": sum(len(p["days"]) >= 2 for p in mature.values()),
        "mature_askers": sum(p["asked"] for p in mature.values()),
        "askers_came_back": sum(p["asked"] and len(p["days"]) >= 2 for p in mature.values()),
        "lunch_habit": sum(len(p["lunch_days"]) >= 2 for p in mature.values()),
        "days_per_returner": round(sum(len(p["days"]) for p in mature.values() if len(p["days"]) >= 2) / max(1, sum(len(p["days"]) >= 2 for p in mature.values())), 1) if any(len(p["days"]) >= 2 for p in mature.values()) else None,
    }


def render(before: dict, after: dict, cut: date, lo: date, today: date) -> str:
    rows = [
        ("New browsers", str(before["n"]), str(after["n"])),
        ("Engaged on the first visit (did more than load the page)", rate(before["engaged"], before["n"]), rate(after["engaged"], after["n"])),
        ("Asked a question", rate(before["asked"], before["n"]), rate(after["asked"], after["n"])),
        ("Tapped a Today tile or picked a campus there", "-", rate(after["today_tap"], after["n"])),
        ("Today row loaded with lunch showing", "-", rate(after["saw_today"], after["n"])),
        ("Median seconds from first event to first question", str(before["median_s_to_question"]), str(after["median_s_to_question"])),
        (f"Came back on another day (browsers {RETURN_AFTER}+ days old)", rate(before["came_back"], before["mature"]), rate(after["came_back"], after["mature"])),
        ("... among those who asked", rate(before["askers_came_back"], before["mature_askers"]), rate(after["askers_came_back"], after["mature_askers"])),
        ("Used lunch on 2+ different days", rate(before["lunch_habit"], before["mature"]), rate(after["lunch_habit"], after["mature"])),
        ("Active days per returning browser", str(before["days_per_returner"]), str(after["days_per_returner"])),
    ]
    out = [f"# Activation: before {lo} to {cut - timedelta(days=1)} vs after {cut} (as of {today})", "",
           "| measure | before | after |", "|---|---|---|"] + [f"| {a} | {b} | {c} |" for a, b, c in rows] + [""]
    small = [n for n, c in (("before", before), ("after", after)) if c["n"] < MIN_N]
    if small:
        out += [f"**Too few browsers to compare** on the {' and '.join(small)} side (fewer than {MIN_N}): differences of ten points or so can be chance. Keep collecting before concluding anything.", ""]
    if after["mature"] < MIN_N:
        out += [f"Return rates for the after side rest on only {after['mature']} browsers old enough to have come back; wait until a few more are {RETURN_AFTER}+ days old.", ""]
    out += ["Testers: browsers you marked (or that identified as test, internal or bot) are excluded; anyone you asked to try the site who was not marked is counted as a real user."]
    return "\n".join(out)


def by_source(profs: dict, lo: date, today: date) -> str:
    """Poster / TV / QR sources (?src=): how many browsers each brought and how many of those came back."""
    g = defaultdict(list)
    for p in profs.values():
        if p["first"] >= lo:
            g[p["src"]].append(p)
    lines = ["", "## By first-touch source (?src= on a poster, TV or QR link)", "", "| source | browsers | asked | came back (7+ days old) |", "|---|---|---|---|"]
    for k, v in sorted(g.items(), key=lambda kv: -len(kv[1])):
        mature = [p for p in v if (today - p["first"]).days >= RETURN_AFTER]
        lines.append(f"| {k} | {len(v)} | {sum(p['asked'] for p in v)} | {rate(sum(len(p['days']) >= 2 for p in mature), len(mature))} |")
    return "\n".join(lines)


def load_env():
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cutover", required=True, help="YYYY-MM-DD: the first day with the new home screen")
    ap.add_argument("--before-days", type=int, default=28)
    a = ap.parse_args()
    cut = date.fromisoformat(a.cutover)
    lo = cut - timedelta(days=a.before_days)
    load_env()
    os.environ.setdefault("ANALYTICS_DISABLED", "1")
    os.environ.setdefault("GROQ_API_KEY", "offline-no-model-calls")
    import audience
    import query_server as qs
    from weekly_digest import fetch
    rows = fetch(qs.get_supabase(), "2026-01-01T00:00:00+00:00")        # all history: a browser's FIRST event decides its cohort, so older events must be seen
    over = qs.analytics.overrides()

    def classify(anon: str, evs: list[dict]) -> str:
        stamped = [(e.get("props") or {}).get("_aud") for e in evs]
        o = (over.get(anon) or {}).get("audience") if isinstance(over.get(anon), dict) else over.get(anon)
        return audience.classify_anon(anon, stamped=[s for s in stamped if s], override=o)[0]

    # a browser that started before the window has already been seen: only count browsers whose FIRST event is in the window
    profs = profiles(rows, classify)
    today = datetime.now(PACIFIC).date()
    before = cohort_stats(profs, lo, cut - timedelta(days=1), today)
    after = cohort_stats(profs, cut, today, today)
    print(render(before, after, cut, lo, today))
    print(by_source(profs, lo, today))
    return 0


if __name__ == "__main__":
    sys.exit(main())
