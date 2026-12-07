"""No-model answers for the questions the home screen's Today tiles ask ("When is the next school break?", "When is the next home game?").

The tiles show these facts from the school calendar; tapping one asks the same question in the chat. Answering it from the same records, with
no model, makes the tap instant, identical to the tile, and independent of the model's rate limit. Only the exact tile phrasings match
(a short, closed set); anything else, any follow-up (history), or any missing data returns None and the model answers as before.

    tile_answer(query, today, campus, fetch, history=None) -> {"answer", "sources", "kind"} | None
    `fetch(start_iso, end_iso, category_or_"")` returns calendar events (the /api/calendar shape) or raises.
"""
import re
from datetime import date, datetime, timedelta

BREAK_Q = re.compile(r"^\s*(?:when(?:'s| is)|what(?:'s| is))\s+(?:the\s+)?next\s+(?:school\s+)?break\s*\??\s*$", re.I)
GAME_Q = re.compile(r"^\s*(?:when(?:'s| is)|what(?:'s| is))\s+(?:the\s+)?next\s+home\s+game\s*\??\s*$", re.I)
DIVISION = {"san_mateo": "Upper School", "hillsborough": "Middle School"}


def is_tile_question(query: str) -> bool:
    """These answers depend on the asker's campus and on today's date, so they must never be shared through the answer cache."""
    return bool(BREAK_Q.match(query) or GAME_Q.match(query))


def _d(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


def _long(d: date) -> str:
    return f"{d.strftime('%A, %B')} {d.day}, {d.year}"


def _day_word(d: date, today: date) -> str:
    n = (d - today).days
    return "today" if n == 0 else "tomorrow" if n == 1 else f"on {d.strftime('%A, %B')} {d.day}"


def _time(e: dict) -> str:
    t = (e.get("time") or "").strip()
    return t or ""


def _cancels(e: dict, campus: str | None) -> bool:
    n = [str(x).lower() for x in (e.get("no_classes") or [])]
    if "all" in n:
        return True
    mine = {"san_mateo": {"us"}, "hillsborough": {"ls", "ms"}}.get(campus or "", set())
    return bool(mine & set(n))


def next_break(events: list[dict], campus: str | None, today: date) -> dict | None:
    pieces = sorted(
        ({"name": re.sub(r"\s+", " ", re.sub(r"^[^:]*:\s*", "", e["summary"])).strip() or e["summary"].strip(), "start": _d(e["event_date"]), "end": _d(e["end_date"])}
         for e in events if e.get("category") == "no_school" and re.search(r"\bbreak\b", e.get("summary") or "", re.I) and _cancels(e, campus) and _d(e["end_date"]) >= today),
        key=lambda p: p["start"])
    if not pieces:
        return None
    cur = dict(pieces[0])
    for p in pieces[1:]:
        if p["name"] == cur["name"] and (p["start"] - cur["end"]).days <= 3:        # "Winter Break" is listed as two weeks: merge pieces separated by a weekend
            cur["end"] = max(cur["end"], p["end"])
        else:
            break
    return cur


def next_home_game(events: list[dict], campus: str | None, today: date, now_hhmm: str) -> dict | None:
    games = [e for e in events if e.get("kind") == "game" and e.get("home_away") == "home" and e.get("event_date") and _d(e["event_date"]) >= today
             and (_d(e["event_date"]) > today or not e.get("start_time") or e["start_time"] >= now_hhmm)]
    if campus:
        mine = [e for e in games if (campus == "san_mateo") == bool(re.match(r"US\b", (e.get("summary") or "").strip()))]
        games = mine or games
    games.sort(key=lambda e: (e["event_date"], e.get("start_time") or ""))
    return games[0] if games else None


def _game_text(e: dict, today: date) -> str:
    m = re.match(r"^(.*?)\s*-\s*Game\s*(.*?)\s*-\s*(?:Home|Away)\s*$", (e.get("summary") or "").strip(), re.I)
    team, opp = (re.sub(r"\s+", " ", m.group(1)).strip(), m.group(2).strip()) if m else (e["summary"].strip(), "")
    when = _day_word(_d(e["event_date"]), today)
    t = _time(e)
    where = (e.get("location") or "").strip()
    return f"**{team}{' vs ' + opp if opp else ''}**, {when}{', ' + t if t else ''}{' (' + where + ')' if where else ''}"


SRC = [{"title": "School calendar", "type": "calendar"}]
NOTE = "\n\nSource: the school calendar."


def tile_answer(query: str, today: date, campus: str | None, fetch, history=None, now_hhmm: str = "00:00") -> dict | None:
    if history:
        return None
    try:
        if BREAK_Q.match(query):
            b = next_break(fetch(today.isoformat(), (today + timedelta(days=200)).isoformat(), "no_school"), campus, today)
            if not b:
                return None
            if b["start"] <= today:
                span = f"no classes through {_long(b['end'])}"
                head = f"**{b['name']}** is happening now: {span}."
            else:
                n = (b["start"] - today).days
                head = f"The next break is **{b['name']}**: no classes from {_long(b['start'])} through {_long(b['end'])} (starts {'tomorrow' if n == 1 else f'in {n} days'})."
            return {"answer": head + NOTE, "sources": SRC, "kind": "tile"}
        if GAME_Q.match(query):
            ev = fetch(today.isoformat(), (today + timedelta(days=21)).isoformat(), "")
            if campus in DIVISION:
                g = next_home_game(ev, campus, today, now_hhmm)
                if not g:
                    return None
                return {"answer": f"The next home game for the {DIVISION[campus]} is {_game_text(g, today)}." + NOTE, "sources": SRC, "kind": "tile"}
            us, ms = next_home_game(ev, "san_mateo", today, now_hhmm), next_home_game(ev, "hillsborough", today, now_hhmm)
            lines = [f"- **Upper School (San Mateo)**: {_game_text(us, today)}" if us and re.match(r"US\b", us["summary"].strip()) else None,
                     f"- **Middle School (Hillsborough)**: {_game_text(ms, today)}" if ms and not re.match(r"US\b", ms["summary"].strip()) else None]
            lines = [x for x in lines if x]
            if not lines:
                return None
            return {"answer": "The next home games:\n\n" + "\n".join(lines) + "\n\nTell me your campus (the Personalize button) and I will show just yours." + NOTE, "sources": SRC, "kind": "tile"}
    except Exception as e:                 # a shortcut must never break a chat
        print(f"tile answer skipped ({type(e).__name__}: {str(e)[:80]})", flush=True)
    return None
