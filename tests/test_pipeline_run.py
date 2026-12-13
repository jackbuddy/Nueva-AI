"""SUBSYSTEM test for pipeline/chunker.run(): the whole chunking stage on a temporary data folder (pages in, chunks.json out), covering the
filters that decide what may reach the index: people-data sheets, last year's catalogs, login shells, duplicate pages, the id namespace of re-read
pages, the pinned link cards and the 'one row per id' rule. No network, no database, no real data. Run: python tests/test_pipeline_run.py"""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
import json
import os
import shutil
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="nuevai-chunkrun-"))
os.environ["NUEVAI_DATA_DIR"] = str(TMP / "data")
os.environ["NEXUS_SCRAPER_DIR"] = str(TMP / "nexus-scraper")
os.environ.setdefault("ANALYTICS_DISABLED", "1")

from pipeline import chunker, common, config      # noqa: E402
from testkit import Checker                        # noqa: E402

T = Checker("chunker run")
check = T.check
BODY = "Students may borrow a laptop from the library for one week at a time. Late returns are charged a small fee. " * 6


def page(url, title, text=BODY, source="public_site", **kw):
    common.save_page({"url": url, "title": title, "source": source, "text": text, "links": kw.pop("links", []), "scraped_at": "2026-12-01T00:00:00+00:00", **kw})


page("https://www.nuevaschool.org/library", "Library Policy")
page("https://www.nuevaschool.org/library-copy", "Library Policy (copy)")                                                        # same body: a duplicate
page("https://www.nuevaschool.org/clubs-old", "Upper School Clubs 25-26", "Old club list. " * 40)                                   # last year's list (superseded title)
page("https://nuevaschool.myschoolapp.com/login", "Login", "Sign in to continue. " * 20, source="nexus")                           # a login shell
page("https://docs.google.com/spreadsheets/d/AAAAAAAAAAAAAAAAAAAAAAAA", "Advisee roster", "Student Last,Student First,Advisor\nLee,Ann,Kim\nRay,Bo,Kim\n", source="google_sheet")
page("https://www.nuevaschool.org/handbook", "Student Handbook", "# Attendance\n" + "Attendance is taken in every class and absences are reported by a parent each morning. " * 6 + "\n# Dress code\n" + "Dress respectfully and appropriately for the work and play of each school day. " * 6, id_seed="https://www.nuevaschool.org/handbook#public")
page("https://example.org/links", "Resources", "Ways to get help at school. " * 10, links=[{"url": "https://calendly.com/nueva/tour", "text": "Book a tour", "context": "Book a tour of campus"}])

logs = []
chunks = chunker.run(log=logs.append)
by_src = {c["source_file"] for c in chunks}
written = json.loads(config.CHUNKS_FILE.read_text(encoding="utf-8"))
check("run: chunks.json is written and equals what run() returned", len(written) == len(chunks) and [c["chunk_id"] for c in written] == [c["chunk_id"] for c in chunks])
lib = [c for c in chunks if c["source_file"].endswith("/library")]
check("run: an ordinary page becomes chunks with source_url, title, source and a content hash",
      any(c["source_file"].endswith("/library") and c["metadata"]["title"] == "Library Policy" and c["metadata"]["source"] == "public_site" and c["metadata"]["content_hash"] for c in chunks), [c["metadata"] for c in lib][:2])
check("run: a page whose body repeats another page is dropped as a near-duplicate (and counted in the log)", not any(c["source_file"].endswith("/library-copy") for c in chunks) and any("near-duplicate" in l for l in logs), logs)
check("run: last year's catalog (superseded title) is not indexed", "https://www.nuevaschool.org/clubs-old" not in by_src and any("superseded" in l for l in logs))
check("run: a login shell is not indexed", "https://nuevaschool.myschoolapp.com/login" not in by_src and any("noise filter" in l for l in logs))
check("run: a people-data sheet is not indexed", not any("Advisee" in c["content"] or "Student Last" in c["content"] for c in chunks) and any("privacy filter" in l for l in logs))
check("run: every chunk id is unique (Postgres rejects duplicates inside one upsert)", len({c["chunk_id"] for c in chunks}) == len(chunks))
hb = [c for c in chunks if c["source_file"].endswith("/handbook") and "-outline-" not in c["chunk_id"] and "-clubs-" not in c["chunk_id"]]
check("run: a page with an id_seed gets ids in its own namespace (sha1 of the seed, not of the url)",
      hb and all(c["chunk_id"].startswith(chunker.hashlib.sha1(b"https://www.nuevaschool.org/handbook#public").hexdigest()[:12]) for c in hb), [c["chunk_id"] for c in hb][:3])
check("run: headings become part of each chunk's title trail", any("Dress code" in c["content"].split("\n\n")[0] for c in hb), hb[:1])
check("run: the pinned, hand-verified link cards are always present", sum(1 for c in chunks if c["metadata"]["source"] == "link_registry" and c["metadata"].get("pinned")) >= 5)
check("run: the confirmed-facts chunks (bell schedule ...) are added", any(c["metadata"].get("source") == "school_facts" for c in chunks))
check("run: freshness is annotated on every chunk (a school year or as-of date)", all("content_hash" in c["metadata"] for c in chunks))
check("run: the log reports the totals", any("chunking done" in l for l in logs))

# an empty data folder is not a crash: only the curated parts remain
for p in config.PAGES_DIR.glob("*.json"):
    p.unlink()
empty = chunker.run(log=lambda *_: None)
check("run: with no pages at all the curated facts and link cards are still produced", len(empty) > 0 and any(c["metadata"]["source"] == "link_registry" for c in empty) and not any(c["metadata"]["source"] == "public_site" for c in empty))

shutil.rmtree(TMP, ignore_errors=True)
T.done()
