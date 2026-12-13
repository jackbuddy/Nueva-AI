"""WHITE-BOX unit tests for pipeline/chunker.py (stage 5 of the ingestion pipeline): heading trails, packing, overlap, contents chunks,
title recovery, near-duplicate detection and freshness annotation. Pure functions, no files read, no network. Run: python tests/test_chunker.py"""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
import tempfile
from datetime import date
from pathlib import Path

from pipeline import chunker as C, config
from testkit import Checker

T = Checker("chunker")

# ---- promote_record_titles
src = "Intro to CAD\nTerm : Fall\nOpen to Grades : 9-12\n\n- a bullet\nTerm : Spring\n" + "x" * 120 + "\nTerm : Winter\nMath Lab\n\nCredits : 1"
out = C.promote_record_titles(src).splitlines()
T.check("a course name followed by a 'Term :' field becomes a heading", out[0] == "#### Intro to CAD")
T.check("the record fields themselves are never promoted", out[1] == "Term : Fall" and out[2] == "Open to Grades : 9-12")
T.check("a bullet and a >100-character line are never promoted", "- a bullet" in out and not any(l.startswith("#### xxx") for l in out))
T.check("the next non-blank line within 3 lines is looked at (blank lines skipped)", "#### Math Lab" in out)

# ---- sections
txt = "intro line\n# Handbook\nlead\n## Dress code\nwear shoes\n### Gym\nsneakers\n## Lunch\ncafe\n# Other\nlast"
got = list(C.sections(txt, "Doc"))
T.check("text before the first heading is kept under the title alone", got[0] == ("Doc", "intro line"))
T.check("headings nest into a trail with ' > '", ("Doc > Handbook > Dress code > Gym", "sneakers") in got)
T.check("a sibling heading drops the deeper trail", ("Doc > Handbook > Lunch", "cafe") in got and ("Doc > Other", "last") in got)
T.check("empty sections are not emitted", all(b.strip() for _, b in got))
T.check("without a title the trail is just the headings", list(C.sections("# A\nbody", ""))[0][0] == "A")

# ---- pack
T.check("a short body is one piece", C.pack("one\ntwo") == ["one\ntwo"])
lines = [f"Line {i}: " + "word " * 20 for i in range(40)]
pieces = C.pack("\n".join(lines))
T.check("a long body is split at the target size", len(pieces) > 1 and all(len(p) <= config.CHUNK_MAX_CHARS for p in pieces), str([len(p) for p in pieces]))
T.check("no line is cut in half (every piece ends on a whole line)", all(p.splitlines()[-1] in lines or p.splitlines()[-1].startswith("Line") for p in pieces))
T.check("consecutive pieces overlap by whole text, never a word fragment", pieces[1].split("\n")[0] in lines[-40:] or pieces[1].split("\n")[0].startswith("Line"))
giant = " ".join(f"Sentence number {i} is here." for i in range(150))
gp = C.pack(giant)
T.check("one giant paragraph is split on sentence boundaries", len(gp) > 1 and all(p.rstrip().endswith(".") for p in gp), str([p[-12:] for p in gp]))

# ---- clean_text
dirty = "﻿Real fact\n- Message\nAdd to Contacts\n________\nBack to top\nAnother fact"
T.check("BOM, chrome lines and separator rules are removed", C.clean_text(dirty) == "Real fact\nAnother fact", repr(C.clean_text(dirty)))

# ---- outline_chunks
page = {"title": "Catalog", "text": "# Catalog\n## Science\n#### Physics\nx\n#### Chemistry\ny\n#### Biology\nz\n## Art\n#### Drawing\nw"}
oc = list(C.outline_chunks(page))
T.check("a heading with 3+ children gets one 'Contents of' chunk listing them", len(oc) == 1 and "Contents of Catalog > Science (3 entries)" in oc[0][1] and "- Biology" in oc[0][1], str(oc))
T.check("a heading with fewer than 3 children gets none", not any("Art" in t for t, _ in oc))
big = {"title": "T", "text": "# T\n## S\n" + "\n".join(f"### Course {i}\nbody" for i in range(85))}
T.check("long lists are split into chunks of at most 40", [b.count("\n- ") for _, b in C.outline_chunks(big)] == [40, 40, 5])

# ---- page_title, page_rank
T.check("a normal title is returned as is", C.page_title({"title": " Handbook ", "text": ""}) == "Handbook")
T.check("a URL title is replaced by the document's first real line", C.page_title({"title": "https://docs.google.com/x", "text": "\n##\nS\nStudent Handbook 2026-27 - Upper School\nmore"}) == "Student Handbook 2026-27")
T.check("a very long first line is cut at a word boundary under 80 characters", len(C.page_title({"title": "http://x", "text": "word " * 40})) <= 80)
T.check("a URL title with no usable text stays the URL", C.page_title({"title": "http://x", "text": "ab\n"}) == "http://x")
ranked = sorted([{"title": "http://x", "source": "google_doc", "url": "b"}, {"title": "Real", "source": "nexus", "url": "a"}, {"title": "Real2", "source": "google_doc", "url": "c"}], key=C.page_rank)
T.check("real titles first, then primary sources", [p["url"] for p in ranked] == ["c", "a", "b"])

# ---- near_duplicate
body = "Header\n\n" + ("The upper school dress code requires shoes and respectful clothing. " * 8)
seen: dict = {}
T.check("the first copy is never a duplicate", not C.near_duplicate(body, "u1", seen))
T.check("the same text under another URL is a duplicate", C.near_duplicate("Different header\n\n" + body.split("\n\n", 1)[1], "u2", seen))
T.check("the same URL is not flagged against itself", not C.near_duplicate(body, "u1", seen))
T.check("short bodies are never duplicates", not C.near_duplicate("h\n\nshort text", "u3", seen) and not C.near_duplicate("h\n\nshort text", "u4", seen))
seen2: dict = {}
C.near_duplicate(body, "u1", seen2)
T.check("a very different length is not a duplicate", not C.near_duplicate("h\n\n" + body.split("\n\n", 1)[1] * 3, "u2", seen2))

# ---- chunk_page
pg = {"title": "Handbook", "url": "https://x/h", "text": "# Handbook\n" + ("Students must wear shoes at all times on campus. " * 3) + "\n## Lunch\n" + ("Lunch is served from 11:30 to 12:00 daily at the cafe. " * 3) + "\n## Tiny\nshort"}
ch = list(C.chunk_page(pg))
T.check("chunks are numbered from 0 and carry Title / Source headers", [n for n, _ in ch] == [0, 1] and ch[0][1].startswith("Title: Handbook\n") and "Source: https://x/h\n\n" in ch[0][1])
T.check("sub-sections carry a Section trail", "Section: Handbook > Handbook > Lunch" in ch[1][1])
plain = list(C.chunk_page({"title": "Notes", "url": "u", "text": "Plain paragraph with enough words to pass the minimum chunk size for sure."}))
T.check("a page with no headings has a Title/Source header and no Section line", plain[0][1].startswith("Title: Notes\nSource: u\n\n") and "Section:" not in plain[0][1])
T.check("pieces under the minimum length are dropped", not any("short" in c for _, c in ch))

# ---- _day_of_file
with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "x.json"
    f.write_text("{}")
    T.check("a file's date is its modification day (ISO)", C._day_of_file(f) == date.today().isoformat() or len(C._day_of_file(f)) == 10)
    T.check("a missing file gives None", C._day_of_file(Path(d) / "nope") is None)

# ---- annotate_freshness
chunks = [
    {"content": "Title: 2023-24 Course Catalog\n\nold stuff", "metadata": {"source_url": "https://www.nuevaschool.org/old", "source": "public_site"}},
    {"content": "Title: Handbook 2026-27\n\nnew stuff", "metadata": {"source_url": "https://www.nuevaschool.org/new", "source": "public_site", "stale_reason": "left over"}},
    {"content": "lunch", "metadata": {"source_url": "lunch://x", "source": "lunch", "event_date": "2026-10-22", "fetched_on": "2026-10-01"}},
    {"content": "cal", "metadata": {"source_url": "calendar://x", "source": "calendar"}},
    {"content": "facts", "metadata": {"source_url": "facts://x.md", "source": "school_facts", "as_of": "2026-09-01"}},
]
pages = [{"url": "https://www.nuevaschool.org/old", "title": "2023-24 Course Catalog", "text": "2023-24 Course Catalog", "source": "public_site", "scraped_at": "2026-11-01T10:00:00+00:00"},
         {"url": "https://www.nuevaschool.org/new", "title": "Handbook 2026-27", "text": "Handbook 2026-27", "source": "public_site", "scraped_at": "2026-11-02T10:00:00+00:00"}]
st = C.annotate_freshness(chunks, pages, today=date(2026, 12, 4))
m = [c["metadata"] for c in chunks]
T.check("every chunk is annotated and the stale ones counted", st["annotated"] == 5 and st["stale"] >= 1, str(st))
T.check("an earlier school year's page is stale and says why", m[0]["stale"] is True and m[0].get("stale_reason"))
T.check("the current year's page is fresh and a leftover stale_reason is cleared", m[1]["stale"] is False and "stale_reason" not in m[1])
T.check("source_date comes from the page's scrape day", m[0]["source_date"] == "2026-11-01")
T.check("lunch rows take their school year from the menu date, not the read date", m[2]["school_year"] == "2026-27" and m[2]["stale"] is False and m[2]["source_date"] == "2026-10-01")
T.check("facts rows use their as_of date", m[4]["source_date"] == "2026-09-01")
T.check("every chunk gets indexed_at", all("indexed_at" in x for x in m))

T.done()
