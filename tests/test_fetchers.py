"""SUBSYSTEM + WHITE-BOX tests for the ingestion fetchers that used to sit at 0% coverage because they were only ever exercised by running the
pipeline against the live school site: pipeline/crawl_public.py, public_pages.py, fetch_google.py, manual_import.py, nexus_import.py, privacy.py
and the retry logic of common.Fetcher.

These stages are the supply line of the whole knowledge base (and the first privacy gate: a roster or a shared login that is saved here is
queryable through the public chat), so they are tested with a fake HTTP client, a temporary data folder and a fake Nexus scraper: no network,
no keys, no real files touched. Run: python tests/test_fetchers.py"""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="nuevai-fetchers-"))
os.environ["NUEVAI_DATA_DIR"] = str(TMP / "data")
os.environ["NEXUS_SCRAPER_DIR"] = str(TMP / "nexus-scraper")
os.environ.setdefault("ANALYTICS_DISABLED", "1")

from pipeline import common, config, crawl_public, fetch_google, manual_import, nexus_import, privacy, public_pages   # noqa: E402
from testkit import Checker                                                                                          # noqa: E402

T = Checker("fetchers")
check = T.check
PAGES = config.PAGES_DIR


def saved_pages() -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(PAGES.glob("*.json"))] if PAGES.exists() else []


def clear_pages():
    for p in PAGES.glob("*.json") if PAGES.exists() else []:
        p.unlink()


class Resp:
    def __init__(self, text="", status=200, ctype="text/html; charset=utf-8", url=""):
        self.text, self.status_code, self.headers, self.url, self.ok = text, status, {"content-type": ctype}, url, status < 400


class FakeFetcher:
    """Stands in for common.Fetcher: serves SITE[url] (a Resp), 404 for anything else, and remembers every request."""
    SITE: dict = {}
    CALLS: list = []

    def __init__(self, *a, **kw):
        pass

    def get(self, url, **kw):
        FakeFetcher.CALLS.append(url)
        r = FakeFetcher.SITE.get(url)
        if r is None:
            return Resp("not found", 404, url=url)
        if r == "network-error":
            return None
        r.url = r.url or url
        return r


def html(title, body, links=()):
    anchors = "".join(f'<a href="{h}">{t}</a> ' for h, t in links)
    return f"<html><head><title>{title} | The Nueva School</title></head><body><main><h1>{title}</h1><p>{body}</p><p>{anchors}</p></main></body></html>"


LONG = "This paragraph is long enough to be real page content rather than navigation chrome, so the crawler keeps the page. " * 2
H = f"https://{config.PUBLIC_HOST}"

# ======================================================================================================== robots.txt
R = crawl_public.Robots("""
User-agent: Googlebot
Disallow: /
User-agent: *
Disallow: /private   # trailing comment
Allow: /private/public
Disallow: /*.pdf$
Crawl-delay: 5
""")
check("robots: an ordinary page is allowed", R.allowed(f"{H}/about"))
check("robots: a disallowed prefix is blocked", not R.allowed(f"{H}/private/notes"))
check("robots: the longer Allow beats the shorter Disallow", R.allowed(f"{H}/private/public/page"))
check("robots: a wildcard rule with a $ anchor blocks the exact ending only", not R.allowed(f"{H}/files/a.pdf") and R.allowed(f"{H}/files/a.pdfx"))
check("robots: another bot's group (Googlebot Disallow: /) does not apply to us", R.allowed(f"{H}/"))
check("robots: no robots.txt (empty text) allows everything", crawl_public.Robots("").allowed(f"{H}/anything"))
G = crawl_public.Robots("User-agent: *\nUser-agent: Bingbot\nDisallow: /secret\n\nUser-agent: Other\nDisallow: /other")
check("robots: consecutive User-agent lines are one group, so '*' followed by Bingbot still applies (was ignored)", not G.allowed(f"{H}/secret/x"))
check("robots: the next group (Other) is not ours", G.allowed(f"{H}/other/x"))
check("robots: a query string is part of the matched target", not crawl_public.Robots("User-agent: *\nDisallow: /*?print=").allowed(f"{H}/page?print=1"))
check("in_scope: only the public host, http(s), and no media files",
      crawl_public.in_scope(f"{H}/a") and not crawl_public.in_scope("https://example.com/a") and not crawl_public.in_scope(f"{H}/photo.JPG")
      and not crawl_public.in_scope("mailto:a@b.c") and not crawl_public.in_scope(f"{H}/v.mp4?x=1"))

# ======================================================================================================== crawl_public.run
crawl_public.Fetcher = FakeFetcher
FakeFetcher.CALLS.clear()
FakeFetcher.SITE = {
    f"{H}/robots.txt": Resp("User-agent: *\nDisallow: /blocked", ctype="text/plain"),
    f"{H}/": Resp(html("Home", LONG, [("/about", "About us"), ("/blocked/x", "Blocked"), ("https://elsewhere.com/x", "External"), ("/photo.png", "Photo"),
                                      ("/gone", "Gone"), ("/thin", "Thin"), ("/doc.pdf", "PDF"), ("/redirect", "Redirect")])),
    f"{H}/about": Resp(html("About", LONG, [("/about/history", "History")])),
    f"{H}/about/history": Resp(html("History", LONG)),
    f"{H}/thin": Resp(html("Thin", "tiny")),
    f"{H}/doc.pdf": Resp("%PDF", ctype="application/pdf"),
    f"{H}/redirect": Resp(html("Moved", LONG), url="https://off-site.example.com/landing"),
}
stats = crawl_public.run(log=lambda *_: None)
pages = {p["url"]: p for p in saved_pages()}
check("crawl: pages are saved with source public_site, a cleaned title and a content hash",
      f"{H}/about" in pages and pages[f"{H}/about"]["source"] == "public_site" and pages[f"{H}/about"]["title"] == "About" and pages[f"{H}/about"]["content_hash"])
check("crawl: links are followed breadth-first (a page linked only from /about is reached)", f"{H}/about/history" in pages)
check("crawl: a robots-disallowed URL is never requested", f"{H}/blocked/x" not in FakeFetcher.CALLS and stats["robots_skipped"] == 1)
check("crawl: off-host, image and PDF links are not requested", "https://elsewhere.com/x" not in FakeFetcher.CALLS and f"{H}/photo.png" not in FakeFetcher.CALLS)
check("crawl: a 404 is counted as failed, a thin page and a non-HTML response are not saved", stats["failed"] >= 1 and f"{H}/thin" not in pages and f"{H}/doc.pdf" not in pages)
check("crawl: a redirect that leaves the public site is dropped", not any("off-site" in u for u in pages))
check("crawl: the stats say what happened", stats["saved"] == len(pages) and stats["left_in_queue"] == 0, stats)
clear_pages()
capped = crawl_public.run(max_pages=1, log=lambda *_: None)
check("crawl: max_pages stops the crawl", capped["saved"] == 1 and capped["left_in_queue"] > 0, capped)
clear_pages()
FakeFetcher.SITE = {f"{H}/robots.txt": "network-error"}
check("crawl: robots.txt unreachable -> everything is treated as allowed and a dead site saves nothing", crawl_public.run(log=lambda *_: None)["saved"] == 0)

# ======================================================================================================== public_pages.run
public_pages.Fetcher = FakeFetcher
FakeFetcher.CALLS.clear()
U1, U2, U3, U4 = f"{H}/admissions/faq", f"{H}/admissions/login", f"{H}/admissions/blocked-page", f"{H}/admissions/missing"
FakeFetcher.SITE = {
    f"{H}/robots.txt": Resp("User-agent: *\nDisallow: /admissions/blocked-page", ctype="text/plain"),
    U1: Resp(html("FAQ", LONG + "Are application fee waivers available? Yes, fee waivers are available on request.")),
    U2: Resp(html("Login", LONG)),
}
st = public_pages.run(log=lambda *_: None, urls=[U1, U2, U3, U4])
rec = json.loads(public_pages.page_path(common.norm_url(U1)).read_text(encoding="utf-8"))
check("public_pages: a page is fetched and saved under its own id namespace (url#public), never overwriting the crawl copy",
      rec["id_seed"] == U1 + "#public" and rec["category"] == "public_pages" and rec["source"] == "public_site" and "fee waivers" in rec["text"], rec.get("id_seed"))
check("public_pages: a login page, a robots-disallowed page and a missing page are skipped, not saved",
      st["fetched"] == 2 and st["skipped"] == 2 and st["failed"] == 1 and not public_pages.page_path(common.norm_url(U2)).exists()
      and not public_pages.page_path(common.norm_url(U3)).exists(), st)
FakeFetcher.CALLS.clear()
st2 = public_pages.run(log=lambda *_: None, urls=[U1])
check("public_pages: a second run inside CACHE_HOURS reads the cached HTML and makes no request", st2["from_cache"] == 1 and st2["fetched"] == 0 and not FakeFetcher.CALLS, (st2, FakeFetcher.CALLS))
old = public_pages.CACHE_DIR / f"{common.slug(common.norm_url(U1))}.html"
os.utime(old, (1, 1))
st3 = public_pages.run(log=lambda *_: None, urls=[U1])
check("public_pages: an expired cache entry is fetched again", st3["fetched"] == 1 and st3["from_cache"] == 0, st3)
clear_pages()

# ======================================================================================================== fetch_google
GID = lambda c: f"1{c * 24}"                      # ids are 20+ characters
D1, D2, S1, S2, S3, SL, PRIV = GID("a"), GID("b"), GID("c"), GID("d"), GID("e"), GID("f"), GID("g")
g = fetch_google.parse_google
check("google: document, spreadsheet, presentation and drive urls are recognised",
      g(f"https://docs.google.com/document/d/{D1}/edit") == ("doc", D1) and g(f"https://docs.google.com/spreadsheets/u/0/d/{S1}/edit#gid=0") == ("sheet", S1)
      and g(f"https://docs.google.com/presentation/d/{SL}/edit") == ("slides", SL) and g(f"https://drive.google.com/file/d/{D1}/view") == ("file", D1)
      and g(f"https://drive.google.com/open?id={D1}") == ("file", D1))
check("google: other hosts and short ids are not Google files", g("https://example.com/document/d/" + D1) is None and g("https://docs.google.com/document/d/short/edit") is None)
check("google: good_label rejects raw urls and 'click here'", not fetch_google.good_label("https://x.y") and not fetch_google.good_label("Click here") and fetch_google.good_label("Student Forms"))
check("google: the title people use on the linking page wins, then the doc's own title, then its first line",
      fetch_google.pick_title("Doc title", "Course Catalog (opens in new window/tab)", "x", "u") == "Course Catalog"
      and fetch_google.pick_title("Doc title", "here", "x", "u") == "Doc title"
      and fetch_google.pick_title("", "", "# First line\nbody", "u") == "First line" and fetch_google.pick_title("", "", "", "https://u") == "https://u")

fetch_google.Fetcher = FakeFetcher
FakeFetcher.CALLS.clear()
redirect = f"https://www.google.com/url?q=https%3A%2F%2Fdocs.google.com%2Fdocument%2Fd%2F{D2}%2Fedit&sa=D"
FakeFetcher.SITE = {
    f"https://docs.google.com/document/d/{D1}/export?format=html": Resp(f"<html><head><title>Handbook</title></head><body><h1>Handbook</h1><p>{LONG}</p><a href='{redirect}'>Second doc</a><style>.x{{}}</style></body></html>"),
    f"https://docs.google.com/document/d/{D2}/export?format=html": Resp(f"<html><head><title>Second</title></head><body><h2>Second doc heading</h2><p>{LONG}</p></body></html>"),
    f"https://docs.google.com/spreadsheets/d/{S1}/export?format=csv": Resp("Club,Day,Room\n" + "\n".join(f"Chess {i},Mon,10{i}" for i in range(6)), ctype="text/csv"),
    f"https://docs.google.com/spreadsheets/d/{S2}/export?format=csv": Resp("Student Last,Student First,Advisor\nLee,Ann,Kim\nRay,Bo,Kim\nLopez,Cy,Kim\n", ctype="text/csv"),
    f"https://docs.google.com/spreadsheets/d/{S3}/export?format=csv": Resp("Name,Note\n" + "Zebra Student was absent today\n" * 4, ctype="text/csv"),
    f"https://docs.google.com/presentation/d/{SL}/export/txt": Resp("Slide one: welcome to the school year. " * 3, ctype="text/plain"),
    f"https://docs.google.com/document/d/{PRIV}/export?format=html": Resp("sign in", url="https://accounts.google.com/signin"),
}
(config.DATA_DIR).mkdir(parents=True, exist_ok=True)
(config.DATA_DIR / "private_terms.txt").write_text("zebra student\n\n", encoding="utf-8")
seed = {"url": f"{H}/resources", "title": "Resources", "source": "public_site", "scraped_at": "", "links": [
    {"url": f"https://docs.google.com/document/d/{D1}/edit", "text": "Student Handbook", "context": ""},
    {"url": f"https://docs.google.com/spreadsheets/d/{S1}/edit", "text": "Clubs", "context": ""},
    {"url": f"https://docs.google.com/spreadsheets/d/{S2}/edit", "text": "Advisee list", "context": ""},
    {"url": f"https://docs.google.com/spreadsheets/d/{S3}/edit", "text": "Daily notes", "context": ""},
    {"url": f"https://docs.google.com/presentation/d/{SL}/edit", "text": "Welcome slides", "context": ""},
    {"url": f"https://docs.google.com/document/d/{PRIV}/edit", "text": "Private plans", "context": ""},
    {"url": f"https://drive.google.com/file/d/{GID('h')}/view", "text": "A PDF upload", "context": ""},
], "text": f"also see https://docs.google.com/spreadsheets/d/{GID('i')}/edit in the text"}
common.save_page(seed)
extra = TMP / "extra_links.json"
extra.write_text(json.dumps([{"url": f"https://docs.google.com/document/d/{GID('j')}/edit", "text": "From an old scrape", "found_on": ["https://old.example/page"]}, "not-a-google-url"]), encoding="utf-8")
FakeFetcher.SITE[f"https://docs.google.com/document/d/{GID('j')}/export?format=html"] = Resp(f"<html><head><title>Old</title></head><body><p>{LONG}</p></body></html>")
FakeFetcher.SITE[f"https://docs.google.com/spreadsheets/d/{GID('i')}/export?format=csv"] = Resp("x", ctype="text/csv")
cands = fetch_google.candidate_urls([extra, TMP / "missing.json"])
check("google: candidates come from page links, urls inside page text and older scrape files (a missing file is ignored)",
      any(D1 in u for u in cands) and any(GID("i") in u for u in cands) and any(GID("j") in u for u in cands))
stats = fetch_google.run([extra])
by_title = {p["title"]: p for p in saved_pages() if p["source"].startswith("google_")}
check("google: a doc is saved with the title people call it, markdown text and no <style> noise",
      "Student Handbook" in by_title and "Handbook" in by_title["Student Handbook"]["text"] and ".x{" not in by_title["Student Handbook"]["text"])
check("google: a doc linked from a doc is followed one hop (through Google's url redirector)", any("Second" in t or "Second doc" in t for t in by_title), list(by_title))
check("google: a clubs sheet and a slide deck are saved", "Clubs" in by_title and by_title["Clubs"]["source"] == "google_sheet" and "Welcome slides" in by_title and by_title["Welcome slides"]["source"] == "google_slides")
check("google privacy: a sheet whose header lists students is NEVER saved", "Advisee list" not in by_title and not any("Student Last" in p["text"] for p in saved_pages()))
check("google privacy: a page containing a term from private_terms.txt is NEVER saved", "Daily notes" not in by_title and not any("Zebra Student" in p["text"] for p in saved_pages()))
check("google: the stats count what was filtered", stats["filtered_private"] == 2, stats)
na = json.loads(config.NEEDS_ACCESS_FILE.read_text(encoding="utf-8"))
check("google: a private doc and a drive upload go to needs_access.json with a reason", any("Private plans" == n["anchor_text"] and "not publicly readable" in n["reason"] for n in na)
      and any("drive file" in n["reason"] for n in na), na)
dl = config.MANUAL_LIST_FILE.read_text(encoding="utf-8")
check("google: DOWNLOAD_THESE.md lists each unreadable file with where it was linked from", "Private plans" in dl and "A PDF upload" in dl and "## Private Google Docs" in dl and "## Drive files" in dl)
FakeFetcher.SITE = {}
FakeFetcher.CALLS.clear()
clear_pages()
common.save_page(seed)
st = fetch_google.run([])
check("google: a document that cannot be fetched (404) is reported, not a crash", st["fetched"] == 0 and st["needs_access"] >= 5, st)
r = fetch_google.fetch_one(FakeFetcher(), "doc", D1, "u")
check("google: fetch_one reports an HTTP error as 'not publicly readable'", r[0] is None and "not publicly readable" in r[1], r)
FakeFetcher.SITE = {f"https://docs.google.com/document/d/{D1}/export?format=html": "network-error"}
check("google: fetch_one reports a network error", fetch_google.fetch_one(FakeFetcher(), "doc", D1, "u")[1] == "network error")
check("google: a non-Google drive file is skipped with its own reason", fetch_google.fetch_one(FakeFetcher(), "file", D1, "u")[1].startswith("drive file"))
(config.DATA_DIR / "private_terms.txt").unlink()

# ======================================================================================================== privacy.py
check("privacy: a title or header row that names students marks a table as a roster",
      privacy.roster_table([["Student Last", "Student First"]]) and privacy.roster_table([["a"]], "Class List") and privacy.roster_table([["x"], ["y"], ["Advisee", "Room"]])
      and not privacy.roster_table([["Club", "Day"], ["Chess", "Mon"]], "Clubs") and not privacy.roster_table([["a"], ["b"], ["c"], ["Student Name"]]))
check("privacy: private_terms are lowercase, blank lines ignored, absent file -> none", privacy.private_terms() == [])
(config.DATA_DIR / "private_terms.txt").write_text("Ann Lee\n  \n 4829\n", encoding="utf-8")
check("privacy: private_terms are read and matched case-insensitively", privacy.private_terms() == ["ann lee", "4829"] and privacy.has_private_term("Notes about ANN LEE", ["ann lee"])
      and not privacy.has_private_term("nothing here", ["ann lee"]) and not privacy.has_private_term("", ["x"]))
(config.DATA_DIR / "private_terms.txt").unlink()
check("privacy: csv_rows drops empty rows and survives a malformed file", privacy.csv_rows("a,b\n\n,\nc,d\n") == [["a", "b"], ["c", "d"]] and privacy.csv_rows('a,"b\nc') is not None)

# ======================================================================================================== manual_import
md = manual_import.MANUAL_DIR
md.mkdir(parents=True, exist_ok=True)
(md / "Dress_code.txt").write_text("Dress code\n" + "Students wear clothing that is comfortable and safe for school activities. " * 3, encoding="utf-8")
(md / "page.html").write_text("<html><body><script>x()</script><h2>Parking</h2><p>" + LONG + "</p></body></html>", encoding="utf-8")
(md / "Clubs_list.csv").write_text("Club,Day,Room\n" + "\n".join(f"Robotics {i},Tue,20{i}" for i in range(8)), encoding="utf-8")
(md / "Class_roster.csv").write_text("Student Last,Student First,Advisor\n" + "\n".join(f"Name{i},Kid{i},Kim" for i in range(8)), encoding="utf-8")
(md / "Secret_notes.txt").write_text("Meeting notes that mention Zebra Student by name. " * 4, encoding="utf-8")
(md / ".hidden.txt").write_text("hidden file that must be ignored " * 5, encoding="utf-8")
(md / "weird.xyz").write_bytes(b"data")
(md / "tiny.txt").write_text("too short", encoding="utf-8")
import docx           # noqa: E402
d = docx.Document()
d.add_heading("Teaching Fellows", 1)
d.add_paragraph("Teaching fellows assist teachers in the classroom and learn how courses are designed. " * 2)
t = d.add_table(rows=2, cols=2)
t.cell(0, 0).text, t.cell(0, 1).text, t.cell(1, 0).text, t.cell(1, 1).text = "Role", "Hours", "Fellow", "5"
d.save(str(md / "Fellows.docx"))
import openpyxl         # noqa: E402
wb = openpyxl.Workbook()
ws = wb.active
ws.title = "Rooms"
for row in [["Room", "Building"]] + [[f"R{i}", "North"] for i in range(10)]:
    ws.append(row)
w2 = wb.create_sheet("Advisee List")
for row in [["Name", "Advisor"]] + [[f"Kid{i}", "Kim"] for i in range(5)]:
    w2.append(row)
w3 = wb.create_sheet("Contacts")
for row in [["Student Last", "Student First"], ["Lee", "Ann"]]:
    w3.append(row)
wb.save(str(md / "Misc notes.xlsx"))
from pypdf import PdfWriter    # noqa: E402
pw = PdfWriter()
pw.add_blank_page(200, 200)
with open(md / "scanned.pdf", "wb") as fh:
    pw.write(fh)
legacy = manual_import.LEGACY_DIR
legacy.mkdir(parents=True, exist_ok=True)
(legacy / "old_page.txt").write_text("Legacy scraped page title\n" + "Text pulled by the old scraper that is long enough to import. " * 3, encoding="utf-8")
(config.DATA_DIR / "private_terms.txt").write_text("zebra student\n", encoding="utf-8")
manual_import.SKIPPED_TABS.clear()
clear_pages()
st = manual_import.run(log=lambda *_: None)
mp = {p["title"]: p for p in saved_pages() if p["source"] == "manual"}
check("manual: txt, html, csv, docx, xlsx and a legacy scraper file are imported", {"Dress code", "page", "Clubs list", "Fellows", "Misc notes", "Legacy scraped page title"} <= set(mp), sorted(mp))
check("manual: the file name becomes the title (underscores to spaces); a legacy file takes its first line", "Dress code" in mp and "Legacy scraped page title" in mp)
check("manual: html is converted to markdown and its <script> is dropped", "## Parking" in mp["page"]["text"] and "x()" not in mp["page"]["text"])
check("manual: docx headings and tables are kept", "# Teaching Fellows" in mp["Fellows"]["text"] and "| Role | Hours |" in mp["Fellows"]["text"])
check("manual privacy: an xlsx keeps its ordinary tab and drops the advisee and student-header tabs",
      "## Rooms" in mp["Misc notes"]["text"] and "Advisee" not in mp["Misc notes"]["text"] and "Lee" not in mp["Misc notes"]["text"], mp["Misc notes"]["text"][:200])
check("manual privacy: a roster saved as CSV is never imported (was imported before privacy.py)", "Class roster" not in mp and not any("Name0" in p["text"] for p in saved_pages()))
check("manual privacy: a file containing a private term is never imported", "Secret notes" not in mp and st["filtered_private_terms"] == ["Secret_notes.txt"], st)
check("manual: skipped rosters are reported by name, never silently", any("Class_roster.csv" in s for s in st["skipped_private_tabs"]) and any("Advisee List" in s for s in st["skipped_private_tabs"]), st["skipped_private_tabs"])
check("manual: hidden files are ignored; an unsupported type, a too-short file and a scanned pdf are reported as failed",
      ".hidden" not in " ".join(mp) and any("unsupported file type" in f for f in st["failed"]) and any(f.startswith("tiny.txt") for f in st["failed"])
      and any(f.startswith("scanned.pdf") and "no readable text" in f for f in st["failed"]), st["failed"])
T.raises("manual: read_file refuses an unknown extension", lambda: manual_import.read_file(md / "weird.xyz"), ValueError)
(config.DATA_DIR / "private_terms.txt").unlink()

# ======================================================================================================== nexus_import
scraper = config.NEXUS_SCRAPER_DIR
check("nexus refresh: no scraper folder -> skipped with a reason", nexus_import.refresh().startswith("skipped: nexus-scraper not found"))
scraper.mkdir(parents=True, exist_ok=True)
(scraper / "scrape_nexus.py").write_text("# fake scraper\n", encoding="utf-8")
check("nexus refresh: no saved session -> skipped, tells the owner to log in", "no saved Nexus session" in nexus_import.refresh())
(scraper / "data").mkdir(exist_ok=True)
(scraper / "data" / "auth.json").write_text("{}", encoding="utf-8")


class Proc:
    def __init__(self, code, out="", err=""):
        self.returncode, self.stdout, self.stderr = code, out, err


real_run = nexus_import.subprocess.run
calls = []
for code, out, err, expect, label in [(0, "ok", "", "refreshed", "success"), (1, "", "Please login again, session expired", "SESSION EXPIRED", "an expired session is named as such"),
                                      (2, "", "boom: disk full", "failed (exit 2)", "any other failure keeps the tail of its output")]:
    nexus_import.subprocess.run = lambda *a, _c=(code, out, err), **k: (calls.append(a), Proc(*_c))[1]
    res = nexus_import.refresh()
    check(f"nexus refresh: {label}", res.startswith(expect) or expect in res, res)


def timeout(*a, **k):
    raise subprocess.TimeoutExpired("x", 1)


nexus_import.subprocess.run = timeout
check("nexus refresh: a timeout is reported, not raised", nexus_import.refresh() == "failed: nexus refresh timed out")
nexus_import.subprocess.run = real_run

pages_dir = scraper / "data" / "pages"
pages_dir.mkdir(parents=True, exist_ok=True)
rows = {
    "ok.json": {"url": "https://nuevaschool.myschoolapp.com/app/page/1", "title": "Course Request Guide", "raw_text": "How to request courses for next year. " * 5, "category": "guides"},
    "card.json": {"url": "https://nuevaschool.myschoolapp.com/app/core#contactcard/55", "title": "A person", "raw_text": "Contact card text that is long enough. " * 5},
    "profile.json": {"url": "https://nuevaschool.myschoolapp.com/app/#profile/9", "title": "A profile", "raw_text": "Profile text that is long enough to count. " * 5},
    "private.json": {"url": "https://nuevaschool.myschoolapp.com/app/page/2", "title": "Notes", "raw_text": "Mentions Zebra Student by name in a long note. " * 5},
    "short.json": {"url": "https://nuevaschool.myschoolapp.com/app/page/3", "title": "Short", "raw_text": "tiny"},
}
for name, rec in rows.items():
    (pages_dir / name).write_text(json.dumps(rec), encoding="utf-8")
(pages_dir / "broken.json").write_text("{not json", encoding="utf-8")
(config.DATA_DIR / "private_terms.txt").write_text("zebra student\n", encoding="utf-8")
clear_pages()
st = nexus_import.run(False, log=lambda *_: None)
nx = saved_pages()
check("nexus: an ordinary page is imported with source nexus and its category", len(nx) == 1 and nx[0]["source"] == "nexus" and nx[0]["category"] == "guides", nx)
check("nexus privacy: contact cards, profiles and pages with a private term are filtered and counted; short and broken files are skipped",
      st["imported"] == 1 and st["filtered_private"] == 3 and st["private_terms_loaded"] == 1 and "not refreshed" in st["refresh"], st)
check("nexus: private_terms is the shared privacy.private_terms", nexus_import.private_terms() == ["zebra student"])
(config.DATA_DIR / "private_terms.txt").unlink()
check("nexus: no scraper pages folder -> imports nothing, no crash",
      (lambda: (__import__("shutil").rmtree(pages_dir), nexus_import.run(False, log=lambda *_: None))[1])()["imported"] == 0)

# ======================================================================================================== common.Fetcher retry logic
import time as _time        # noqa: E402
import requests            # noqa: E402
slept = []
_time.sleep = lambda s: slept.append(s)
f = common.Fetcher(min_delay=0)
seq = [Resp(status=429), Resp(status=503), Resp("fine", 200)]
f.s.get = lambda url, **kw: seq.pop(0)
r = f.get("https://x.test/a")
check("Fetcher: 429 and 503 are retried with a growing wait, then the good response is returned", r.status_code == 200 and slept[:2] == [10, 20], slept)


def boom(url, **kw):
    raise requests.ConnectionError("down")


f.s.get = boom
slept.clear()
check("Fetcher: a connection error is retried three times, then None (never raises)", f.get("https://x.test/b") is None and slept.count(3) == 1 and len(slept) == 3, slept)
f.s.get = lambda url, **kw: Resp("gone", 404)
check("Fetcher: a 404 is returned as is (the caller decides)", f.get("https://x.test/c").status_code == 404)
check("Fetcher: every request identifies itself with the project user agent", f.s.headers["User-Agent"] == config.USER_AGENT)

import shutil           # noqa: E402
shutil.rmtree(TMP, ignore_errors=True)
T.done()
