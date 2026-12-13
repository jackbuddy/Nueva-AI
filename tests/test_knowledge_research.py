"""The researched-knowledge files (about_nueva, divisions_overview, admissions_faq, outside_view): every record names its source and date,
official and third-party statements stay apart, the Middle School and Upper School are never merged, uncertainty is stated, and the fact
checker understands both stored-page and external sources. Offline."""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
import os, re, sys, tempfile
import testkit
from pipeline import facts

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import check_facts

T = testkit.Checker("researched knowledge files")
KD = facts.DIR
FILES = ["about_nueva.md", "divisions_overview.md", "admissions_faq.md", "outside_view.md"]
secs = {f: facts.split_file(KD / f) for f in FILES}
OFFICIAL = [f for f in FILES if f != "outside_view.md"]

for f in FILES:
    title, as_of, rows = secs[f]
    T.check(f"{f}: dated and has records", bool(as_of) and len(rows) >= 4, (as_of, len(rows)))
    T.check(f"{f}: every record states its Source and the date read or captured",
            all(re.search(r"Source: .*(captured|read) \d{4}-\d{2}-\d{2}", b, re.I) for _, b, _ in rows))
    T.check(f"{f}: every record has a verify line (stored pages or 'external')", all(s.strip() for _, _, s in rows))

for f in OFFICIAL:
    T.check(f"{f}: official records say which school year or period they apply to", all("Applies to:" in b for _, b, _ in secs[f][2]))
T.check("outside_view: every record is marked external, so it cannot pass as a school-page fact", all("external" in s for _, _, s in secs["outside_view.md"][2]))
T.check("official files never use 'external' (they must be provable against stored pages)",
        all("external" not in s for f in OFFICIAL for _, _, s in secs[f][2]))

# Middle School and Upper School stay separate
ds = {h: b for h, b, _ in secs["divisions_overview.md"][2]}
ms = next(b for h, b in ds.items() if "Middle School (grades 5-8" in h)
us = next(b for h, b in ds.items() if "Upper School (grades 9-12" in h)
ls = next(b for h, b in ds.items() if "Lower School (PreK-4" in h)
T.check("each division record says which grades it describes", "grades 5-8 only" in ms and "grades 9-12 only" in us and "grades PreK-4 only" in ls)
T.check("Middle School record has no Upper School programs", not re.search(r"Quest|Internship|college counsel|San Mateo", ms))
T.check("Upper School record has no Middle School programs", not re.search(r"Drama Conservatory|Tech-free|Hillside", us))
T.check("Lower School record has no Upper School programs", not re.search(r"Quest|Internship|college counsel|San Mateo", ls))
T.check("a comparison record exists and warns against mixing divisions", any("do not mix" in h for h in ds))

# facts that must not drift between files
about = "\n".join(b for _, b, _ in secs["about_nueva.md"][2])
T.check("history: founder, 1967, 1971, 2013 and 2014 are all stated", all(x in about for x in ("Karen Stone McCown", "1967", "1971", "Fall 2013", "August 2014")))
T.check("size: the two official staff counts are both quoted and flagged as disagreeing", "260" in about and "236" in about and "do not agree" in about)
T.check("awards: Blue Ribbon years follow the school's wording", "1987-88, 1996-97 and 2010" in about)
T.check("a separate school is never merged in", not re.search(r"Kehillah|JCHS|Jewish Community", "\n".join(open(KD / f).read() for f in FILES)))

# uncertainty is preserved
out = "\n".join(b for _, b, _ in secs["outside_view.md"][2])
T.check("outside view: says the school's page wins on disagreement", "school's pages win" in open(KD / "outside_view.md").read())
T.check("outside view: Niche rank is stated as unverified and never as current", "Never state a rank as current" in out and "single-source" in out)
T.check("outside view: unverified alumni are not named", not re.search(r"Brennan|Goeddel|Shemar|Thorne|Jesse Thorn", out))
T.check("outside view: each older count is tied to its survey year", all(x in out for x in ("946 in 2021-22", "921 in 2019-20")))
T.check("outside view: no single student-teacher ratio is presented as official", "Do not give a single ratio as an official number" in out)
T.check("outside view: lists what the pages do not publish", "Not published on the pages read" in out)

# size limit: nothing is cut when shown
chunks = [c for c in facts.build_chunks(log=lambda *a: None) if any(c["source_file"].endswith(f) or f in str(c["source_file"]) for f in FILES)]
T.check("records stay under the chunk limit and keep their as-of date", chunks and all(len(c["content"]) <= 1600 and c["metadata"]["as_of"] for c in chunks), len(chunks))
T.check("record ids are unique", len({c["chunk_id"] for c in chunks}) == len(chunks))

# the fact checker: stored pages and external sources
pages = [{"url": "https://x.org/about/history", "title": "History", "text": check_facts.norm("In 1967, the school opened")}]
with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "t.md")
    open(p, "w").write("# T\n\nLast updated: 2026-01-01\n\n## A\nSource: x.\n<!-- verify: url~about/history :: In 1967, the school opened -->\n\n## B\nSource: y.\n<!-- verify: external -->\n\n## C\nSource: z.\n<!-- verify: url~about/history :: never written -->\n")
    orig = facts.DIR
    from pathlib import Path
    facts.DIR = Path(d)
    n, problems = check_facts.check(pages)
    facts.DIR = orig
T.check("checker: a present token passes, an external section is accepted, a missing token fails", n == 2 and len(problems) == 1 and "never written" in problems[0], (n, problems))

T.done()
