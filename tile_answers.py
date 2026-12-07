"""No-model answers for the four recommended questions on the home screen: what's for lunch today/tomorrow, the next home game, the next school
break, and tomorrow's day type. They are what most first-time visitors tap, so they must be instant, identical to what the Happening cards
show, and independent of the model's rate limit. They are answered from the lunch menu and the school calendar before any retrieval or model
call. Only these exact phrasings match (a short closed set); any follow-up (history), any other wording, or any missing or doubtful data returns
None and the normal path (retrieval, then the model) answers exactly as before.

    tile_answer(query, today, campus, fetch, history, now_hhmm, lunch) -> {"answer", "sources", "kind", "suggestions"} | None
    `fetch(start_iso, end_iso, category_or_"")` returns the /api/calendar payload ({"events": [...], "days": {...}}); `lunch(campus, date)` the /lunch payload.
"""
import re
from datetime import date, datetime, timedelta

BREAK_Q = re.compile(r"^\s*(?:when(?:'s| is)|what(?:'s| is))\s+(?:the\s+)?next\s+(?:school\s+)?break\s*\??\s*$", re.I)
GAME_Q = re.compile(r"^\s*(?:when(?:'s| is)|what(?:'s| is))\s+(?:the\s+)?next\s+home\s+game\s*\??\s*$", re.I)
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday"]
LUNCH_Q = re.compile(r"^\s*what(?:'s| is|s)\s+(?:for\s+)?lunch\s+(?:on\s+)?(today|tomorrow|monday|tuesday|wednesday|thursday|friday)\s*\??\s*$", re.I)
DAY_Q = re.compile(r"^\s*(?:is there school (today|tomorrow)|is (today|tomorrow) an? a day or (?:a )?b day|what kind of day is it (today|tomorrow)|is there school (?:on )?(today|tomorrow))\s*\??\s*$", re.I)
DIVISION = {"san_mateo": "Upper School", "hillsborough": "Middle School"}
CAMPUS_NAME = {"san_mateo": "San Mateo", "hillsborough": "Hillsborough"}
BLOCKS = {"A": "1, 2, 3, 4", "A'": "1, 2, 4, 3", "B": "5, 6, 7, 8", "B'": "5, 6, 8, 7"}
_TWIN = re.compile(r"^(plant inspired|earthly selections)\b", re.I)
_SIDE = re.compile(r"^(sandwich favorite|superfood tossed|soup)\b", re.I)


def _norm_q(q: str) -> str:
    return (q or "").replace("\u2019", "'").replace("\u2018", "'")


def dish_name(raw: str) -> str:
    """"Baked Vegetarian Pasta Casserole- Penne Pasta, House Made Marinara..." -> "Baked Vegetarian Pasta Casserole" (same rule as lib/today.ts)."""
    t = (raw.split(":", 1)[1] if ":" in raw else raw).strip()
    t = re.split(r"\s*[-\u2013\u2014]\s+|-(?=[A-Z])|,\s+|\s+[Ww]ith\s+|\s+[Ss]ide\s+|\s+[Ss]erved\s+", t, maxsplit=1)[0].strip()
    if len(t) > 46 and t.rfind(" and ") > 14:
        t = t[:t.rfind(" and ")].strip()
    return t


def lunch_summary(items) -> dict:
    """{"main", "soup", "also": [..], "plant": str|None} from a day's menu lines (one per station); vegetarian twins are not repeated."""
    lines = [str(x).strip() for x in (items or []) if str(x).strip()]
    soup = next((x for x in lines if re.match(r"soup\b", x, re.I)), None)
    main = next((x for x in lines if not _TWIN.match(x) and not _SIDE.match(x)), None) or next((x for x in lines if not re.match(r"soup\b", x, re.I)), None)
    plant = next((x for x in lines if re.match(r"plant inspired\b", x, re.I)), None)
    also = []
    for x in lines:
        if x is main or x is soup or _TWIN.match(x):
            continue
        n = dish_name(x)
        if n and n not in also and n != (dish_name(main) if main else ""):
            also.append(n)
    return {"main": dish_name(main) if main else None, "soup": re.sub(r"\s+", " ", soup.split(":", 1)[1]).strip() if soup else None,
            "also": also[:3], "plant": dish_name(plant) if plant else None}


def is_tile_question(query: str) -> bool:
    """These answers depend on the asker's campus and on today's date, so they must never be shared through the answer cache."""
    q = _norm_q(query)
    return bool(BREAK_Q.match(q) or GAME_Q.match(q) or LUNCH_Q.match(q) or DAY_Q.match(q))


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


SRC_CAL = [{"title": "School calendar", "type": "calendar"}]
NOTE = "\n\nSource: the school calendar."
DOT = " \u00b7 "
CAFE_NOTE = "The menu can change; check with the cafe for ingredients or allergens."


def _lunch_block(info: dict, campus: str, label: str, heading: bool) -> str:
    name = CAMPUS_NAME[campus]
    if not (info.get("available") and info.get("items")):
        return f"**{name}**: {info.get('closed_reason') or 'No menu listed for that day.'}" if heading else (info.get("closed_reason") or "No menu listed for that day.")
    l = lunch_summary(info["items"])
    rows = [f"- Main: {l['main']}" if l["main"] else None, f"- Soup: {l['soup']}" if l["soup"] else None,
            ("- Also: " + DOT.join(l["also"])) if l["also"] else None, f"- Plant-based: {l['plant']}" if l["plant"] and l["plant"] != l["main"] else None]
    return (f"**{name}**\n" if heading else "") + "\n".join(r for r in rows if r)


def _lunch_answer(day_word: str, d: date, campus: str | None, lunch) -> dict | None:
    if d.weekday() >= 5:
        return None                                   # weekend: the normal path knows how to say "next school day"
    campuses = [campus] if campus in CAMPUS_NAME else ["san_mateo", "hillsborough"]
    infos = {c: lunch(c, d) for c in campuses}
    if not any(i.get("available") for i in infos.values()) and not all(i.get("closed_reason") for i in infos.values()):
        return None
    when = f"{day_word} ({d.strftime('%a, %b')} {d.day})"
    if len(campuses) == 1:
        body = f"**Lunch {when} at {CAMPUS_NAME[campuses[0]]}**\n\n" + _lunch_block(infos[campuses[0]], campuses[0], when, False)
    else:
        body = f"**Lunch {when}**\n\n" + "\n\n".join(_lunch_block(infos[c], c, when, True) for c in campuses) + "\n\nTell me your campus (the Personalize button) and I will show just yours."
    src = next((i.get("source_url") for i in infos.values() if i.get("source_url")), None)
    nxt = ({"today": ("Lunch tomorrow", "What\u2019s for lunch tomorrow?"), "tomorrow": ("Lunch today", "What\u2019s for lunch today?")}
           .get(day_word) or ("Lunch the day after", f"What\u2019s for lunch on {(d + timedelta(days=1 if d.weekday() < 4 else 3)).strftime('%A')}?"))
    return {"answer": body + "\n\n" + CAFE_NOTE, "sources": [{"title": "Cafe lunch menu", "url": src, "type": "lunch"}], "kind": "tile_lunch",
            "suggestions": [{"label": nxt[0], "query": nxt[1]}, {"label": "Lunch next week", "query": "What\u2019s the lunch menu next week?"}]}


def _day_answer(day_word: str, d: date, campus: str | None, payload: dict) -> dict | None:
    """Upper School A/B day from the master schedule's record for that date. Anything unusual (no record, not a class day, a no-classes
    event that day, the Hillsborough campus, which has no A/B days) returns None so the normal path weighs it."""
    if campus == "hillsborough" or d.weekday() >= 5:
        return None
    rec = (payload.get("days") or {}).get(d.isoformat()) or {}
    t = rec.get("day_type")
    if rec.get("kind") != "class_day" or t not in BLOCKS:
        return None
    if any(e.get("category") == "no_school" and _d(e["event_date"]) <= d <= _d(e["end_date"]) and _cancels(e, campus or "san_mateo") for e in payload.get("events") or []):
        return None
    return {"answer": f"Yes, there is school {day_word}, {_long(d)}. It is a **{t} day**: blocks {BLOCKS[t]} meet, in that order.\n\nSource: the school calendar (Upper School master schedule).",
            "sources": SRC_CAL, "kind": "tile_day",
            "suggestions": [{"label": "What time is each block?", "query": "What time is each block?"}, {"label": "When is the next school break?", "query": "When is the next school break?"}]}


def tile_answer(query: str, today: date, campus: str | None, fetch, history=None, now_hhmm: str = "00:00", lunch=None) -> dict | None:
    if history:
        return None
    q = _norm_q(query)
    try:
        if m := LUNCH_Q.match(q):
            if lunch is None:
                return None
            word = m.group(1).lower()
            if word in WEEKDAYS:       # "on Monday": the next one, today included
                d = today + timedelta(days=(WEEKDAYS.index(word) - today.weekday()) % 7)
                return _lunch_answer("today" if d == today else f"on {word.capitalize()}", d, campus, lunch)
            d = today if word == "today" else today + timedelta(days=1)
            return _lunch_answer(word, d, campus, lunch)
        if m := DAY_Q.match(q):
            word = next(g for g in m.groups() if g).lower()
            d = today if word == "today" else today + timedelta(days=1)
            payload = fetch(d.isoformat(), d.isoformat(), "")
            return _day_answer(word, d, campus, payload)
        if BREAK_Q.match(q):
            b = next_break(fetch(today.isoformat(), (today + timedelta(days=200)).isoformat(), "no_school")["events"], campus, today)
            if not b:
                return None
            if b["start"] <= today:
                head = f"**{b['name']}** is happening now: no classes through {_long(b['end'])}."
            else:
                n = (b["start"] - today).days
                head = f"The next break is **{b['name']}**: no classes from {_long(b['start'])} through {_long(b['end'])} (starts {'tomorrow' if n == 1 else f'in {n} days'})."
            name = re.search(r"\b(winter|spring|thanksgiving|february|summer)\b", b["name"], re.I)
            nxt = {"thanksgiving": ("Winter break", "When is winter break?"), "winter": ("February break", "When is February break?"),
                   "february": ("Spring break", "When is spring break?"), "spring": ("Last day of school", "When is the last day of school?")}.get(name.group(1).lower()) if name else None
            sugg = ([{"label": "When does school resume?", "query": f"When does school resume after {name.group(1).lower()} break?"}] if name else []) + ([{"label": nxt[0] + "?", "query": nxt[1]}] if nxt else [])
            return {"answer": head + NOTE, "sources": SRC_CAL, "kind": "tile_break", "suggestions": sugg + [{"label": "Open the calendar", "action": "calendar"}]}
        if GAME_Q.match(q):
            ev = fetch(today.isoformat(), (today + timedelta(days=21)).isoformat(), "")["events"]
            sugg = [{"label": "What games are this week?", "query": "What games are this week?"}, {"label": "Show all home games", "query": "What are all the home games?"}, {"label": "Open the calendar", "action": "calendar"}]
            if campus in DIVISION:
                g = next_home_game(ev, campus, today, now_hhmm)
                if not g:
                    return None
                return {"answer": f"The next home game for the {DIVISION[campus]} is {_game_text(g, today)}." + NOTE, "sources": SRC_CAL, "kind": "tile_game", "suggestions": sugg}
            us, ms = next_home_game(ev, "san_mateo", today, now_hhmm), next_home_game(ev, "hillsborough", today, now_hhmm)
            lines = [f"- **Upper School (San Mateo)**: {_game_text(us, today)}" if us and re.match(r"US\b", us["summary"].strip()) else None,
                     f"- **Middle School (Hillsborough)**: {_game_text(ms, today)}" if ms and not re.match(r"US\b", ms["summary"].strip()) else None]
            lines = [x for x in lines if x]
            if not lines:
                return None
            return {"answer": "The next home games:\n\n" + "\n".join(lines) + "\n\nTell me your campus (the Personalize button) and I will show just yours." + NOTE,
                    "sources": SRC_CAL, "kind": "tile_game", "suggestions": sugg}
    except Exception as e:                 # a shortcut must never break a chat
        print(f"tile answer skipped ({type(e).__name__}: {str(e)[:80]})", flush=True)
    return None
