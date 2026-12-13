#!/usr/bin/env python
"""Turn the questions the bot could not answer into a ranked, triaged knowledge backlog. Read-only; prints markdown, writes nothing.

    python scripts/gap_backlog.py                 # last 14 days, top 40 questions, re-checked against the CURRENT index
    python scripts/gap_backlog.py --days 30 --top 60
    python scripts/gap_backlog.py --no-retrieval  # only count and group (no index lookups)

The Insights dashboard already lists the questions that got a "not found" style answer. This script adds the step that decides what to DO about each:
every question is run again through today's retrieval (free: no model call) and put in one bucket:
  fixed_since   the current index now holds a record that covers the question's words: the gap was closed by newer data, check the answer wording
  partial       some of the words are covered: a record exists but may not carry the detail asked for
  no_record     nothing in the index covers it: research it, or write "not published" down so the bot can say so
  structured    answered from a structured lookup (lunch menu, calendar, teaching records), so word overlap with documents means nothing: a gap there means
                that day's data was missing, so check the pipeline stage that feeds it
  needs_context a one or two word message ("varsity only", "why not") that only makes sense after the previous turn; not a knowledge gap
  infra         the answer failed because a model or the database was unavailable, not for lack of knowledge (listed separately, never a research task)
Questions that trip the safety wall (attacks, private data) are dropped. Anonymous ids are only counted; question text is cut short and has
emails and phone numbers masked before printing. The coverage test is a heuristic (word overlap with the best retrieved record), so treat a bucket as a
starting point for a human, not a verdict.
"""
import argparse
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))     # the server modules
sys.path.insert(0, str(ROOT / "scripts"))

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
PHONE = re.compile(r"\+?\d[\d\s().-]{8,}\d")
FIXED, PARTIAL = 0.67, 0.34         # share of the question's content words found in the best retrieved record


def scrub(text: str, n: int = 120) -> str:
    t = PHONE.sub("[number]", EMAIL.sub("[email]", str(text))).replace("\n", " ").replace("|", "/").strip()
    return t[:n] + ("..." if len(t) > n else "")


def norm(q: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", str(q).lower()).strip()[:160]


def collect(rows: list[dict], is_unsafe=lambda q: False) -> dict:
    """-> {key: {q, n, users, reasons, down, infra}} for questions with at least one gap answer. `rows` are analytics_events rows."""
    out = defaultdict(lambda: {"q": "", "n": 0, "users": set(), "reasons": Counter(), "down": 0, "gap": 0, "infra": 0})
    for r in rows:
        if str(r.get("anon_id", "")).startswith("golden-"):
            continue
        e, p = r.get("event"), r.get("props") or {}
        q = norm(p.get("query", ""))
        if not q or len(q) < 4:
            continue
        if e == "feedback" and p.get("value") == "down":
            out[q]["down"] += 1
            out[q]["q"] = out[q]["q"] or str(p.get("query", ""))
            continue
        if e != "chat_answered":
            continue
        d = out[q]
        d["q"] = d["q"] or str(p.get("query", ""))
        d["n"] += 1
        d["users"].add(r.get("anon_id"))
        if p.get("degraded"):
            d["infra"] += 1
        elif p.get("no_context"):
            d["gap"] += 1
            d["reasons"]["no sources"] += 1
        elif p.get("refusal") or p.get("fallback"):
            d["gap"] += 1
            d["reasons"]["answered 'not found'"] += 1
        elif p.get("hedged"):
            d["gap"] += 1
            d["reasons"]["led with a limit"] += 1
    keep = {}
    for k, d in out.items():
        if (d["gap"] or d["down"] or d["infra"]) and not is_unsafe(d["q"]):
            keep[k] = d
    return keep


def coverage(question: str, records: list[dict], words) -> float:
    """Share of the question's content words found in the single best record (title + text)."""
    qw = set(words(question))
    if not qw:
        return 0.0
    best = 0.0
    for rec in records:
        m = rec.get("metadata") or {}
        hay = set(words(f"{m.get('title', '')} {rec.get('content', '')}"))
        best = max(best, len(qw & hay) / len(qw))
    return best


def triage(item: dict, records: list[dict] | None, words, route: str | None = None) -> str:
    if item["gap"] == 0 and item["infra"] and not item["down"]:
        return "infra"
    if len(item["q"].split()) <= 3 and len(set(words(item["q"]))) <= 2 and not route:
        return "needs_context"
    if route:
        return "structured"
    if records is None:
        return "unchecked"
    c = coverage(item["q"], records, words)
    return "fixed_since" if c >= FIXED else "partial" if c >= PARTIAL else "no_record"


ACTION = {
    "fixed_since": "Re-ask it. If the answer is still wrong, it is an answer or ranking problem, not missing knowledge.",
    "partial": "Open the closest record and check whether the detail asked for is stated; add it, or state that it is not published.",
    "no_record": "Research it from an official page; if nothing official exists, add a 'not published' record so the bot says so.",
    "structured": "Answered from a structured lookup. A gap means that day's or that team's data was missing: check the lunch, calendar or sports stage and its last run.",
    "needs_context": "Only meaningful after the previous message. Not a knowledge gap; useful only as a sign people expect follow-ups to work.",
    "infra": "Not a knowledge gap (a model or database was down). Ignore unless it repeats.",
    "unchecked": "Run without --no-retrieval to triage.",
}


def build(items: dict, retrieve=None, words=None, top: int = 40) -> list[dict]:
    ranked = sorted(items.values(), key=lambda d: (-(d["gap"] + 2 * d["down"]), -len(d["users"]), -d["n"]))[:top]
    out = []
    for d in ranked:
        recs, route = None, None
        if retrieve is not None:
            try:
                recs, route = retrieve(d["q"])
            except Exception:
                recs, route = None, None
        out.append({**d, "users": len(d["users"]), "bucket": triage(d, recs, words, route)})
    return out


def render(rows: list[dict], days: int) -> str:
    counts = Counter(r["bucket"] for r in rows)
    lines = [f"# Knowledge backlog (last {days} days)", "",
             "Questions that got a gap-style answer or a thumbs-down, re-checked against today's index. " + ", ".join(f"{b}: {n}" for b, n in sorted(counts.items())), ""]
    for bucket in ("no_record", "partial", "structured", "fixed_since", "needs_context", "unchecked", "infra"):
        sel = [r for r in rows if r["bucket"] == bucket]
        if not sel:
            continue
        lines += [f"## {bucket} ({len(sel)})", ACTION[bucket], "", "| question | asked | people | thumbs down | why it failed |", "|---|---|---|---|---|"]
        for r in sel:
            why = ", ".join(f"{k} x{v}" for k, v in r["reasons"].most_common()) or ("model/database unavailable" if r["infra"] else "")
            lines.append(f"| {scrub(r['q'])} | {r['n']} | {r['users']} | {r['down']} | {why} |")
        lines.append("")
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
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--no-retrieval", action="store_true")
    a = ap.parse_args()
    load_env()
    os.environ.setdefault("ANALYTICS_DISABLED", "1")
    os.environ.setdefault("GROQ_API_KEY", "offline-no-model-calls")
    import guard
    import query_server as qs
    import rag
    from weekly_digest import fetch
    since = (datetime.now(timezone.utc) - timedelta(days=a.days)).isoformat()
    rows = fetch(qs.get_supabase(), since)
    items = collect(rows, is_unsafe=lambda q: bool(guard.check(q)))

    def retrieve(q):
        res = qs.retriever.retrieve(q, [], top_k=5)
        route = "lunch" if res.get("lunch") else "calendar" if res.get("intent") is not None else "entity" if res.get("entities") else None
        return list(res.get("pinned") or []) + list(res.get("docs") or []), route
    generic = {"nueva", "school", "student", "students", "nuevas"}          # in every record, so they say nothing about coverage
    words = lambda t: [w for w in rag.stokens(t) if w not in generic]
    print(render(build(items, None if a.no_retrieval else retrieve, words, a.top), a.days))
    return 0


if __name__ == "__main__":
    sys.exit(main())
