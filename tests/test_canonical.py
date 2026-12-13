"""SUBSYSTEM tests for pipeline/canonical.py: each list builder (clubs, courses, teams, links, sports matrix) is run end to end on small synthetic
sources, and the records it emits are checked for the properties retrieval depends on (titles, school year, ids, size limit, privacy scrub, failure
isolation). Offline, no network, temp files only. Run: python tests/test_canonical.py"""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
import tempfile
from pathlib import Path

import openpyxl

from pipeline import canonical as K, workbooks
from testkit import Checker

T = Checker("canonical")
quiet = lambda *_a, **_k: None

# ---- helpers (unit level)
r = K.record("clubs", "Head", "Doc", "body Password: hunter22 and 650-555-0123 (cell) text", "2026-10-01", "src")
T.check("record: title, school year and as-of date are written into the text", "Title: Head" in r["content"] and "Applies to: the 2026-27 school year" in r["content"] and "Last updated: 2026-10-01" in r["content"])
T.check("record: a shared password and a personal cell number are scrubbed before storing (privacy)", "hunter22" not in r["content"] and "650-555-0123" not in r["content"], r["content"][-120:])
T.check("record: id is stable for the same input and metadata marks it canonical", r["chunk_id"] == K.record("clubs", "Head", "Doc", "other", "x", "y")["chunk_id"] and r["metadata"]["source"] == "school_canonical" and r["source_file"] == "facts://canonical/clubs")
T.check("split_lines: short lists stay whole", K.split_lines(["a", "b"]) == [["a", "b"]])
parts = K.split_lines([f"line {i} " + "x" * 90 for i in range(40)], 500)
T.check("split_lines: long lists are split under the limit, nothing lost", all(sum(len(l) + 1 for l in p) <= 500 for p in parts) and sum(len(p) for p in parts) == 40)
T.check("split_lines: empty input gives no parts", K.split_lines([]) == [])
T.check("numbered: single part has no suffix, several say 'part i of n'", K.numbered("H", 0, 1) == "H" and K.numbered("H", 1, 3) == "H (part 2 of 3)")
days = ["Every other Monday", "Friday", "Tuesday lunch", "TBD", "First Wednesday"]
T.check("_day_key: real weekdays sort first, 'every other / first' later, unknown last", [d for d in sorted(days, key=K._day_key)] == ["Tuesday lunch", "Friday", "Every other Monday", "First Wednesday", "TBD"], str(sorted(days, key=K._day_key)))
T.check("team_name: strips opponent and event suffixes",
        K.team_name("US Girls Volleyball vs. Menlo") == "US Girls Volleyball" and K.team_name("MS Boys Soccer @ Harker") == "MS Boys Soccer" and K.team_name("US Boys Basketball - Practice") == "US Boys Basketball")

# ---- clubs: a real .xlsx written to a temp file
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "Clubs Catalog.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Clubs", "Description", "Leaders", "Advisor", "Day", "Time", "Room"])
    ws.append(["Robotics", "Build bots", "Sam", "Ms. Lee", "Tuesday", "Lunch", 215.0])
    ws.append(["Chess", "Play", "Ana", "", "Tuesday", "Lunch", "N/A"])
    ws.append(["Film", "Watch", "Bo", "Mr. Kim", "Every other Friday", "After school", "TBD"])
    ws.append([None, "blank name row is skipped", None, None, None, None, None])
    wb.save(p)
    rows = K.clubs_rows(p)
    T.check("clubs_rows: skips blank names, drops '.0' from numeric rooms", [c["name"] for c in rows] == ["Robotics", "Chess", "Film"] and rows[0]["room"] == "215")
    real = workbooks.find_workbooks
    workbooks.find_workbooks = lambda: {"clubs": [p]}
    recs = K.clubs_directory(quiet)
    workbooks.find_workbooks = real
    body = "\n".join(x["content"] for x in recs)
    T.check("clubs_directory: one by-day list and one alphabetical list, both mention every club", len(recs) == 2 and all(n in body for n in ("Robotics", "Chess", "Film")))
    T.check("clubs_directory: room and advisor shown only when real (N/A and TBD hidden)", "Robotics (room 215; advisor Ms. Lee)" in body and "- Chess\n" in body + "\n" and "room TBD" not in body)
    T.check("clubs_directory: groups by day and time, weekdays before 'every other'", body.index("Tuesday, Lunch") < body.index("Every other Friday"))
    workbooks.find_workbooks = lambda: {}
    T.check("clubs_directory: no workbook means no records (not an error)", K.clubs_directory(quiet) == [])
    workbooks.find_workbooks = real

# ---- courses by department
cat = {"title": "2026-27 Course Catalog", "source": "google_doc", "scraped_at": "2026-10-05T00:00:00+00:00",
       "text": "# Table of Contents\n#### Hidden\n# Science\nPhysics\nTerm : Fall\nChemistry\nTerm : Spring\nPhysics\nTerm : Fall\n# Art\nDrawing\nTerm : Fall\n# Empty Dept\nno courses"}
recs = K.courses_by_dept([cat], quiet)
text = "\n".join(x["content"] for x in recs)
T.check("courses_by_dept: an overview record plus one record per department", len(recs) == 3 and "2 departments" in recs[0]["content"])
T.check("courses_by_dept: duplicate courses listed once, skipped sections and empty departments dropped", text.count("- Physics") == 1 and "Hidden" not in text and "Empty Dept" not in text)
T.check("courses_by_dept: as-of date is the page's capture day", "Last updated: 2026-10-05" in recs[0]["content"])
T.check("courses_by_dept: no catalog page, no records", K.courses_by_dept([{"title": "Other", "text": "x"}], quiet) == [])

# ---- teams with schedules
def ev(summary, kind, date_, source="calendar"):
    return {"metadata": {"source": source, "kind": kind, "summary": summary, "event_date": date_}}
chunks = [ev("US Girls Volleyball vs. Menlo", "game", "2026-10-02"), ev("US Girls Volleyball vs. Harker", "game", "2026-10-09", "calendar_sheet"),
          ev("US Girls Volleyball - Practice", "practice", "2026-10-01"), ev("Back to School Night", "event", "2026-09-01"), ev("Staff Meeting", "game", "2026-09-02")]
recs = K.teams_with_schedules(chunks, quiet)
c = recs[0]["content"]
T.check("teams: counts games and practices per team and spans first to last date", "US Girls Volleyball: 2 games, 1 practices scheduled, 2026-10-01 to 2026-10-09" in c, c[-300:])
T.check("teams: both sources named, non-team events ignored", "school calendar feed" in c and "team schedule sheet" in c and "Staff Meeting" not in c and "Back to School" not in c)
T.check("teams: nothing scheduled gives no record", K.teams_with_schedules([], quiet) == [])

# ---- links directory
links = [{"category": "form", "label": "Field trip form", "url": "https://x.org/a"}, {"category": "form", "label": "  Field   trip form ", "url": "https://x.org/a"},
         {"category": "form", "label": "Old form", "url": "https://x.org/2019ilc"}, {"category": "booking", "label": "Book a tour", "url": "https://x.org/tour"}]
recs = K.links_directory(links, quiet)
t = "\n".join(x["content"] for x in recs)
T.check("links: one record per non-empty category, duplicates (after whitespace cleanup) once, past-year addresses dropped", len(recs) == 2 and t.count("Field trip form") == 1 and "2019" not in t)
T.check("links: empty registry gives nothing", K.links_directory([], quiet) == [])

# ---- sports matrix (deterministic catalog) and coverage
recs = K.us_sports_matrix(quiet)
t = "\n".join(x["content"] for x in recs)
T.check("sports matrix: every season present and the unconfirmed-sports record exists", all(s in t for s in ("Fall:", "Winter:", "Spring:")) and "NOT confirmed" in recs[-1]["content"])
recs = K.us_schedule_coverage([], quiet)
T.check("schedule coverage: with no schedules every team says none published yet", recs and "no game schedule published yet" in recs[0]["content"] and recs[0]["content"].count("0 of") == 1)

# ---- failure isolation
def boom(*_a, **_k): raise RuntimeError("source missing")
orig = K.clubs_directory
K.clubs_directory = boom
logged = []
out = K.build_chunks([], [cat], links, logged.append)
K.clubs_directory = orig
T.check("build_chunks: one failing builder is logged and skipped, the rest still run", any("skipped" in l and "source missing" in l for l in logged) and len(out) > 0)

T.done()
