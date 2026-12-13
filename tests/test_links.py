"""UNIT + SUBSYSTEM tests for pipeline/links.py (stage 4, the important-links registry): URL/text classification, tracking-parameter and shared-secret
stripping, registry building from crawled pages (temp output file, fake page loader) and the link-card chunks that make "how do I book a tour?"
retrievable. Offline. Run: python tests/test_links.py"""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
import json
import tempfile
from pathlib import Path

from pipeline import config, links as L
from testkit import Checker

T = Checker("links")

# ---- classify: the table of (url, anchor text, context) -> category
CASES = [
    ("https://calendly.com/nueva/tour", "Pick a time", "", "booking"),
    ("https://forms.gle/abc", "", "", "form"),
    ("https://www.paypal.com/donate", "Give", "", "payment"),
    ("https://docs.google.com/document/d/1/edit", "Student handbook", "", "document"),
    ("https://nuevaschool.myschoolapp.com/app", "Nexus login portal", "", "portal"),
    ("mailto:office@nuevaschool.org", "Email us", "", "contact"),
    ("https://www.nuevaschool.org/admissions", "Book a tour", "", "booking"),                 # same-site wording-only case
    ("https://newtool.example.com/x", "Register for the open house meeting", "", "booking"),   # unseen host, intent wording
    ("https://www.facebook.com/nueva", "Register for the open house meeting", "", None),       # social hosts never count
    ("https://www.nuevaschool.org/about", "About us", "", None),
    ("https://example.com/", "click here", "", None),
]
for url, text, ctx, want in CASES:
    T.check(f"classify {url[:44]!r} {text[:20]!r} -> {want}", L.classify(url, text, ctx) == want, str(L.classify(url, text, ctx)))

# ---- clean_url
T.check("clean_url strips tracking parameters and keeps real ones", L.clean_url("https://x.org/p?utm_source=a&id=7&fbclid=z") == "https://x.org/p?id=7")
T.check("clean_url removes a meeting passcode (a shared secret) from the link", L.clean_url("https://zoom.us/j/1?pwd=SECRET&x=1") == "https://zoom.us/j/1?x=1" and "SECRET" not in L.clean_url("https://zoom.us/j/1?passcode=SECRET"))
T.check("clean_url leaves a link without a query alone", L.clean_url("https://x.org/a/b") == "https://x.org/a/b")

# ---- build: a registry from fake crawled pages
pages = [
    {"url": "https://www.nuevaschool.org/admissions", "title": "Admissions", "source": "public_site", "links": [
        {"url": "https://calendly.com/nueva/tour?utm_source=x", "text": "Book a tour", "context": "Families can book a campus tour here."},
        {"url": "https://forms.gle/abc", "text": "click here", "context": "Fill out the visit form"},
        {"url": "https://www.nuevaschool.org/2019ilc-schedule", "text": "old", "context": ""},          # past-year address
        {"url": "mailto:admissions@nuevaschool.org", "text": "Email admissions", "context": ""},
        {"url": "https://example.com/nothing", "text": "random", "context": ""}]},
    {"url": "https://docs.google.com/document/d/9", "title": "Staff doc", "source": "google_doc", "links": [
        {"url": "mailto:someone@nuevaschool.org", "text": "Email", "context": ""},                       # mailto from a non-public page is dropped
        {"url": "https://calendly.com/nueva/tour", "text": "Schedule your visit", "context": "Book a tour with the office on Calendly."}]},
]
with tempfile.TemporaryDirectory() as d:
    real_load, real_file = L.load_pages, config.LINKS_FILE
    L.load_pages = lambda: pages
    config.LINKS_FILE = Path(d) / "links.json"
    logs = []
    reg = L.build(logs.append)
    written = json.loads(config.LINKS_FILE.read_text())
    L.load_pages, config.LINKS_FILE = real_load, real_file
by = {r["url"]: r for r in reg}
tour = by["https://calendly.com/nueva/tour"]
T.check("build: the same link found on two pages is one record listing both pages", len(tour["found_on"]) == 2)
T.check("build: the tracking parameter is gone and the longest real anchor text becomes the label", tour["label"] == "Schedule your visit" and "Book a tour" in tour["alt_labels"], str(tour["label"]))
T.check("build: the longest context wins", "Calendly" in tour["context"])
T.check("build: a boring anchor ('click here') falls back to the page title as label", by["https://forms.gle/abc"]["label"] == "Admissions")
T.check("build: past-year addresses, unclassifiable links and non-public mailto links are dropped", all("2019" not in u and "example.com" not in u and "someone@" not in u for u in by))
T.check("build: public-site mailto links are kept as contacts", by["mailto:admissions@nuevaschool.org"]["category"] == "contact")
T.check("build: every pinned link is present and marked pinned", all(by[p["url"]].get("pinned") for p in config.PINNED_LINKS))
T.check("build: output is sorted by category and written to disk as the same data", len(written) == len(reg) and [r["category"] for r in reg] == sorted(r["category"] for r in reg))
T.check("build: a summary is logged", logs and "important links" in logs[0])

# ---- link cards
cards = list(L.link_cards(reg))
T.check("link_cards: no card for contacts (not a card category)", all(c["link_category"] != "contact" for c in cards))
card = next(c for c in cards if c["source_url"] == "https://calendly.com/nueva/tour")
T.check("link_cards: the card says what the link is for and shows the exact URL", "Booking / sign-up link" in card["text"] and "URL: https://calendly.com/nueva/tour" in card["text"] and "book, schedule" in card["text"])
T.check("link_cards: alternative labels and context are included, source is link_registry", "Also called:" in card["text"] and "Context:" in card["text"] and card["source"] == "link_registry")
pinned = next(c for c in cards if c["pinned"])
T.check("link_cards: a pinned link is flagged in its card", pinned["pinned"] is True and pinned["found_on"].startswith("https://www.nuevaschool.org"))

T.done()
