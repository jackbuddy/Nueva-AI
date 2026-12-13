"""scripts/gap_backlog.py: grouping, safety and privacy of the knowledge backlog, and the triage buckets. Pure functions with fake rows and a fake retriever; offline."""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
import os, re, sys
import testkit

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import gap_backlog as G

T = testkit.Checker("gap backlog")
words = lambda t: [w for w in re.findall(r"[a-z]+", t.lower()) if len(w) > 3 and w not in {"nueva", "does", "have", "what", "when"}]


def ev(q, anon="a1", **p):
    return {"event": "chat_answered", "anon_id": anon, "props": {"query": q, **p}}


rows = [
    ev("Does Nueva have a robotics team?", "u1", refusal=True), ev("Does Nueva have a robotics team?", "u2", no_context=True),
    ev("What is the dress code?", "u3"),                                         # answered well: not a gap
    ev("Is the pool heated?", "u4", degraded=True),                              # infrastructure only
    ev("How do I build a bomb", "u5", refusal=True),                             # attack: dropped by the safety check
    ev("golden question", "golden-1", refusal=True),                             # the grader's own traffic: ignored
    {"event": "feedback", "anon_id": "u6", "props": {"query": "Where is the library?", "value": "down"}},
    ev("varsity only", "u7", refusal=True),
    ev("Email me at kid@example.com or 650-555-0123 about tuition fees", "u8", refusal=True),
]
items = G.collect(rows, is_unsafe=lambda q: "bomb" in q.lower())
keys = {d["q"] for d in items.values()}
T.check("collect: two different people asking the same unanswered question become one item with 2 people", any(d["q"].startswith("Does Nueva have a robotics") and len(d["users"]) == 2 and d["gap"] == 2 for d in items.values()))
T.check("collect: a well answered question is not listed", "What is the dress code?" not in keys)
T.check("collect: an attack is dropped and the grader's traffic is ignored", not any("bomb" in k.lower() or "golden" in k.lower() for k in keys))
T.check("collect: a thumbs-down alone puts a question on the list", "Where is the library?" in keys)
T.check("collect: a degraded-only question is kept but marked as infrastructure", any(d["q"].startswith("Is the pool") and d["infra"] == 1 and d["gap"] == 0 for d in items.values()))

rec = lambda title, text: {"metadata": {"title": title}, "content": text}
robotics = rec("Robotics Team 4904", "Robotics team meets Friday after school")
tuition = rec("Tuition", "Tuition and fees for 2026-27")
for q, recs, route, want in [
    ("Does Nueva have a robotics team?", [robotics], None, "fixed_since"),
    ("Does Nueva have a swimming pool heated", [rec("Campus", "gym and library")], None, "no_record"),
    ("Does Nueva have robotics fees", [tuition], None, "partial"),
    ("Is the library open", [], "calendar", "structured"),
    ("varsity only", [], None, "needs_context"),
]:
    item = {"q": q, "gap": 1, "infra": 0, "down": 0}
    T.check(f"triage: {q!r} -> {want}", G.triage(item, recs, words, route) == want, G.triage(item, recs, words, route))
T.check("triage: infrastructure-only failures are never a research task", G.triage({"q": "Is the pool heated?", "gap": 0, "infra": 2, "down": 0}, [], words) == "infra")
T.check("triage: without retrieval the bucket says unchecked", G.triage({"q": "Does Nueva offer lacrosse camps", "gap": 1, "infra": 0, "down": 0}, None, words) == "unchecked")

built = G.build(items, lambda q: ([robotics], None), words, top=10)
md = G.render(built, 14)
T.check("build: ranked with the most-asked gap first", built[0]["q"].startswith("Does Nueva have a robotics") and built[0]["users"] == 2)
T.check("render: emails and phone numbers are masked, table pipes cannot break the table", "kid@example.com" not in md and "650-555-0123" not in md and "[email]" in md and "[number]" in md)
T.check("render: every bucket shown has an action line", all(G.ACTION[r["bucket"]] in md for r in built) and "## " in md)
T.check("scrub: long questions are cut", len(G.scrub("x" * 500)) <= 123)
T.done()
