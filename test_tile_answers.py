"""tile_answers.py: the no-model answers behind the Today tiles (next break, next home game). Fake calendar rows from December 2026; offline."""
from datetime import date
import testkit
import tile_answers as TA

T = testkit.Checker("tile answers")


def nb(summary, start, end, no=("all",)):
    return {"summary": summary, "event_date": start, "end_date": end, "category": "no_school", "kind": "event", "no_classes": list(no), "time": "All day"}


def game(day, start, summary, time, loc=None, home="home"):
    return {"summary": summary, "event_date": day, "end_date": day, "category": "athletics", "kind": "game", "home_away": home, "start_time": start, "time": time, "location": loc}


CAL = [nb("No Classes for LS/MS Students ONLY: LS & MS Admissions Event (All Day)", "2026-12-11", "2026-12-11", ("ls", "ms")),
       nb("No Classes: Winter Break", "2026-12-21", "2026-12-25"), nb("No Classes: Winter Break", "2026-12-28", "2027-01-01"),
       nb("No School: Spring Break", "2027-03-29", "2027-04-02")]
GAMES = [game("2026-12-07", "15:30", "US Boys Soccer - Game Oakwood - Home", "3:30 PM", "Skyline College"),
         game("2026-12-07", "15:45", "MS (5th/6th - JVA) Girls' Soccer  - Game Castilleja School - Home", "3:45 PM to 4:40 PM"),
         game("2026-12-08", "16:00", "US Boys Basketball - Game X - Away", "4 PM", None, "away")]
fetch = lambda a, b, c: CAL if c == "no_school" else GAMES
TODAY = date(2026, 12, 7)

b = TA.tile_answer("When is the next school break?", TODAY, None, fetch)
T.check("break: merged Winter Break with both ends and the countdown", b and "Winter Break" in b["answer"] and "Monday, December 21, 2026" in b["answer"] and "Friday, January 1, 2027" in b["answer"] and "in 14 days" in b["answer"])
T.check("break: a one-day LS/MS event is not a break", "Admissions" not in b["answer"])
T.check("break: sources point at the calendar", b["sources"][0]["type"] == "calendar" and b["kind"] == "tile")
T.check("break: phrasing variants match", all(TA.tile_answer(q, TODAY, None, fetch) for q in ["when is the next break", "When's the next school break?", "what is the next break"]))
T.check("break: only the tile phrasing matches (anything else goes to the model)", all(TA.tile_answer(q, TODAY, None, fetch) is None for q in ["When is winter break?", "next break for the upper school and why", "When is the next break after thanksgiving?"]))
T.check("break: a follow-up in a conversation is left to the model", TA.tile_answer("When is the next school break?", TODAY, None, fetch, history=[{"role": "user", "content": "hi"}]) is None)
T.check("break: during the break it says happening now", "happening now" in TA.tile_answer("When is the next school break?", date(2026, 12, 23), None, fetch)["answer"])
T.check("break: nothing left -> None, never a guess", TA.tile_answer("When is the next school break?", date(2027, 6, 1), None, fetch) is None)

g = TA.tile_answer("When is the next home game?", TODAY, "san_mateo", fetch, now_hhmm="12:00")
T.check("game: Upper School answer names the team, opponent, day, time and place", g and "US Boys Soccer vs Oakwood" in g["answer"] and "today, 3:30 PM" in g["answer"] and "Skyline College" in g["answer"] and "Upper School" in g["answer"])
g2 = TA.tile_answer("When is the next home game?", TODAY, "hillsborough", fetch, now_hhmm="12:00")
T.check("game: Hillsborough gets the Middle School game", g2 and "Castilleja" in g2["answer"] and "Middle School" in g2["answer"] and "Oakwood" not in g2["answer"])
g3 = TA.tile_answer("When is the next home game?", TODAY, None, fetch, now_hhmm="12:00")
T.check("game: without a campus both divisions are listed and the reader is told how to narrow it", g3 and "Oakwood" in g3["answer"] and "Castilleja" in g3["answer"] and "Personalize" in g3["answer"])
g4 = TA.tile_answer("When is the next home game?", TODAY, "san_mateo", fetch, now_hhmm="16:00")
T.check("game: a game that already started today is skipped (nothing later -> None, the model answers)", g4 is None)
T.check("game: away games never count", TA.tile_answer("When is the next home game?", TODAY, None, lambda a, b, c: [GAMES[2]]) is None)
T.check("failure: a calendar error returns None instead of breaking the chat", TA.tile_answer("When is the next school break?", TODAY, None, lambda a, b, c: 1 / 0) is None)
T.check("cache: tile questions are marked so the shared answer cache skips them (the answer depends on campus)", TA.is_tile_question("When is the next home game?") and TA.is_tile_question("when is the next break") and not TA.is_tile_question("When is winter break?"))
T.done()
