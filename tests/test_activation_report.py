"""scripts/activation_report.py: cohorts by first-seen day, what counts as engaged, return-rate denominators, lunch habit, tester exclusion. Pure functions on fake rows; offline."""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
import os, sys
from datetime import date
import testkit

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import activation_report as A

T = testkit.Checker("activation report")


def ev(anon, day, event, hh=17, **props):          # 17:00 UTC is 09:00 Pacific the same day (winter)
    return {"anon_id": anon, "ts": f"{day}T{hh:02d}:00:00+00:00", "event": event, "props": props}


rows = [
    # bounced: only loaded the page
    ev("a", "2026-12-01", "session_start"), ev("a", "2026-12-01", "tab_view", source="load"), ev("a", "2026-12-01", "web_vitals"),
    # asked, came back, uses lunch on two days
    ev("b", "2026-12-01", "session_start"), ev("b", "2026-12-01", "chat_sent", via="typed"), ev("b", "2026-12-01", "chat_answered", topic="lunch"),
    ev("b", "2026-12-03", "session_start"), ev("b", "2026-12-03", "chat_answered", topic="lunch"),
    # after the cutover: tapped a recommended question, never typed one
    ev("c", "2026-12-10", "session_start"), ev("c", "2026-12-10", "starter_click", label="What\u2019s for lunch today?"),
    # a tester that the audience check rejects
    ev("t", "2026-12-10", "chat_sent", via="typed"),
    # opened the calendar tab
    ev("d", "2026-12-02", "tab_view", source="nav", tab="calendar"),
    # first seen late on 2026-12-01 Pacific but a UTC date of the 2nd: must land on the Pacific day
    ev("e", "2026-12-02", "chat_sent", hh=3, via="typed"),
]
classify = lambda a, evs: "test" if a == "t" else "user"
P = A.profiles(rows, classify)
T.check("testers are excluded", "t" not in P and set(P) == {"a", "b", "c", "d", "e"})
T.check("loading the page is not engagement", not P["a"]["engaged"] and not P["a"]["asked"])
T.check("opening Calendar is engagement but not a question", P["d"]["engaged"] and not P["d"]["asked"])
T.check("tapping a recommended question is engagement and is counted separately", P["c"]["engaged"] and P["c"]["tapped"] and not P["c"]["asked"])
T.check("a lunch starter tap counts toward the lunch habit day", len(P["c"]["lunch_days"]) == 1)
T.check("days are Pacific calendar days, not UTC", P["e"]["first"] == date(2026, 12, 1))
T.check("lunch habit needs lunch on two different days", len(P["b"]["lunch_days"]) == 2)
T.check("seconds to first question measured from the first event", P["b"]["t_first_q"] == 0 and P["a"]["t_first_q"] is None)

today = date(2026, 12, 20)
before = A.cohort_stats(P, date(2026, 11, 1), date(2026, 12, 9), today)
after = A.cohort_stats(P, date(2026, 12, 10), today, today)
T.check("cohort split by first-seen date", before["n"] == 4 and after["n"] == 1)
T.check("before: b and e asked, d opened Calendar, so 3 of 4 engaged", before["engaged"] == 3 and before["asked"] == 2)
T.check("return rate uses only browsers old enough, and counts b as returned", before["mature"] == 4 and before["came_back"] == 1 and before["askers_came_back"] == 1)
T.check("lunch habit counted among mature browsers", before["lunch_habit"] == 1)
T.check("a browser younger than the return window is left out of the return denominator", A.cohort_stats(P, date(2026, 12, 10), date(2026, 12, 20), date(2026, 12, 12))["mature"] == 0)
T.check("rate text", A.rate(1, 4) == "1/4 = 25%" and A.rate(0, 0) == "n/a")
text = A.render(before, after, date(2026, 12, 10), date(2026, 11, 1), today)
T.check("small numbers get a warning instead of a verdict", "Too few browsers" in text)
T.check("report is plain markdown with both sides", "| measure | before | after |" in text and "Tapped a recommended question" in text)
src = A.by_source({**P, "b": {**P["b"], "src": "lunch-tv"}}, date(2026, 11, 1), today)
T.check("source table lists the poster source", "lunch-tv" in src)
T.done()
