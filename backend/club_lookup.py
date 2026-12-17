"""Club questions answered straight from the Clubs Catalog records, before retrieval or any model call. No LLM, no embeddings.

Why: "What clubs meet today?" and "what clubs meet on Monday?" failed or fell back every time they were asked (Insights, December 2026), although
all 119 clubs, with day, time and room, are in the index (pipeline/workbooks.py club_chunks, source "school_clubs", kind "club", from the
Clubs Catalog 2026-27 workbook). Search plus the model handled a 45-row list badly, and when Groq was at its limit there was no answer at all.

Two question shapes are answered here; everything else (opinions, "what clubs are there?", follow-ups that do not say "club") goes to the model:
  * which clubs meet on a day: "what clubs meet today / tomorrow / on Tuesday", "after-school clubs on friday", "clubs on monday and thursday"
  * one club's details: "when does film club meet", "where is the AI/ML club", "who advises archery club", "what is the robotics club"

Honesty rules: only what the catalog says. An "every other week" or "once a month" club is listed with that note, never as weekly. A club with day
TBD/N/A is counted, not guessed. On a day the school calendar says has no classes, the answer says so instead of listing clubs. Student leader
names are left out (the canonical directory leaves them out too); the faculty advisor is the contact.
"""
import re
from datetime import date, timedelta

import settings
from cache import TTLCache

SOURCE_TITLE = "Clubs Catalog 2026-27"
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
DAY_RX = re.compile(r"\b(mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?s?\b", re.I)
_ABBR = {"mon": 0, "tue": 1, "tues": 1, "wed": 2, "wednes": 2, "thu": 3, "thur": 3, "thurs": 3, "fri": 4, "sat": 5, "satur": 5, "sun": 6}
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}

CLUB_WORD = re.compile(r"\bclubs?\b", re.I)
WHEN_WORD = re.compile(r"\b(today|tonight|tomorrow|tmrw|tmr)\b", re.I)
OPINION = re.compile(r"\b(rate|rating|best|worst|good|fun|cool|worth|should i|recommend|favou?rite|popular|join|start|create|founding|found)\b", re.I)
DETAIL = re.compile(r"\b(when|where|what time|which room|room|meet|meets|meeting|advis[oe]r|advises|what is|what's|whats|tell me about|about|info|details)\b", re.I)
LEADERS = re.compile(r"\b(who (?:leads|runs|started|founded|is in charge)|leaders?|president|captains?|in charge)\b", re.I)   # student leaders: the model has them

_cache = TTLCache(max_items=8, ttl=3600)


# ---------------------------------------------------------------- records
def parse_record(content: str, meta: dict | None = None) -> dict | None:
    """A club chunk's text -> {name, desc, advisor, day, time, room}. None when it is not a club record."""
    meta = meta or {}
    body = content.split("\n\n", 1)[-1]
    get = lambda label: (m.group(1).strip() if (m := re.search(rf"^{label}:\s*(.*)$", body, re.M)) else "")
    name = meta.get("club") or re.sub(r"\s*\(20\d\d-\d\d\)\s*$", "", get("Club"))
    meets = get("Meets")
    if not name or not meets:
        return None
    mm = re.match(r"(.*?),\s*(.*?)\s+in room\s+(.*)$", meets)
    day, time, room = (mm.group(1), mm.group(2), mm.group(3)) if mm else (meets, "", "")
    blank = lambda s: "" if s.strip().upper() in ("TBD", "N/A", "NA", "") else s.strip()
    return {"name": name.strip(), "desc": get("What it does"), "advisor": blank(get("Faculty advisor")), "day": day.strip(), "time": blank(time), "room": blank(room)}


def load_clubs(sb) -> list[dict]:
    """Every club record in the index (cached for an hour; the catalog changes once a year)."""
    hit = _cache.get("clubs")
    if hit is not None:
        return hit
    rows = sb.table(settings.CHUNKS_TABLE).select("content,metadata").eq("metadata->>source", "school_clubs").eq("metadata->>kind", "club") \
        .limit(500).execute().data or []
    out = [c for r in rows if (c := parse_record(r.get("content") or "", r.get("metadata")))]
    out.sort(key=lambda c: c["name"].lower())
    if out:
        _cache.set("clubs", out)
    return out


# ---------------------------------------------------------------- when a club meets
def schedule(day_text: str) -> dict:
    """'Every Other Tuesday' -> {weekdays: {1}, note: 'every other week'}; 'First Thursday of every month' -> {weekdays: {3}, first_week: True, ...};
    'Friday (in Jan and Feb)' -> {weekdays: {4}, months: {1, 2}, ...}; 'TBD' -> {weekdays: set()}."""
    t = day_text.lower()
    weekdays = {i for i, d in enumerate(DAYS) if d in t}
    note = ""
    first_week = bool(re.search(r"\bfirst\b.*\bmonth\b", t))
    months = {MONTHS[m[:3]] for m in re.findall(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", t)} if "(in " in t else set()
    if "every other" in t or "biweekly" in t:
        note = "every other week"
    if "once a month" in t:
        note = "once a month" if "biweekly" not in t else "once a month or every other week"
    if first_week:
        note = "first " + DAYS[min(weekdays)].title() + " of the month" if weekdays else "once a month"
    if months:
        note = "only in " + " and ".join(date(2000, m, 1).strftime("%B") for m in sorted(months))
    return {"weekdays": weekdays, "note": note, "first_week": first_week, "months": months}


def meets_on(club: dict, weekday: int, on: date | None = None) -> bool:
    s = schedule(club["day"])
    if weekday not in s["weekdays"]:
        return False
    if on is not None:
        if s["months"] and on.month not in s["months"]:
            return False
        if s["first_week"] and on.day > 7:
            return False
    return True


def where(club: dict) -> str:
    r = re.sub(r"^N/?A\s*\(?\s*|\)\s*$", "", club["room"]).strip() if club["room"].upper().startswith("N/A") else club["room"]
    if not r:
        return ""
    return f"room {r}" if re.match(r"\d", r) else r


def when(club: dict) -> str:
    """'Tuesday at lunch', 'every other Friday after school', 'day not set yet'."""
    day = club["day"]
    if not schedule(day)["weekdays"]:
        return "day not set yet"
    t = club["time"].lower()
    slot = "at lunch" if t == "lunch" else "after school" if t == "after school" else (f"at {club['time']}" if club["time"] else "")
    d = re.sub(r"\bEvery Other\b", "every other", day)
    return f"{d} {slot}".strip()


# ---------------------------------------------------------------- reading the question
def _norm(q: str) -> str:
    return (q or "").replace("’", "'").replace("‘", "'").strip()


def asked_days(q: str, today: date) -> list[tuple[int, date | None, str]]:
    """[(weekday, the exact date or None, label)] the question asks about, in the order asked."""
    out = []
    for m in WHEN_WORD.finditer(q):
        w = m.group(1).lower()
        d = today if w in ("today", "tonight") else today + timedelta(days=1)
        if not any(x[1] == d for x in out):
            out.append((d.weekday(), d, "today" if d == today else "tomorrow"))
    for m in DAY_RX.finditer(q):
        k = m.group(1).lower()
        wd = _ABBR.get(k, _ABBR.get(k[:3]))
        if wd is None or any(x[0] == wd for x in out):
            continue
        out.append((wd, None, DAYS[wd].title()))
    return out


_FILLER = {"club", "clubs", "team", "the", "and", "of", "for", "nueva", "society", "group"}


def _core(name: str) -> str:
    return re.sub(r"[^a-z0-9/+&]+", " ", re.sub(r"\([^)]*\)", " ", name.lower())).strip()


def find_club(q: str, clubs: list[dict]) -> dict | None:
    """The one club the question names. Its whole name (without 'club', 'team', a bracketed abbreviation or a team number) must appear;
    failing that, a bracketed abbreviation ("MedR", "SIFC") or a distinctive first word that only one club starts with ("robotics")."""
    ql = " " + re.sub(r"[^a-z0-9/+&]+", " ", q.lower()) + " "
    words = set(ql.split())
    best = None
    for c in clubs:
        toks = [t for t in _core(c["name"]).split() if t not in _FILLER and not t.isdigit()]
        core = " ".join(toks)
        if len(core) >= 3 and f" {core} " in ql and (best is None or len(core) > len(best[0])):
            best = (core, c)
    if best:
        return best[1]
    for c in clubs:                                  # abbreviations in brackets: "Medical Research (MedR) Club"
        for ab in re.findall(r"\(([^)]+)\)", c["name"]):
            if len(ab) >= 3 and ab.lower() in words:
                return c
    firsts = {}
    for c in clubs:
        toks = [t for t in _core(c["name"]).split() if t not in _FILLER]
        if toks and len(toks[0]) >= 5:
            firsts.setdefault(toks[0], []).append(c)
    hits = [cs[0] for w, cs in firsts.items() if len(cs) == 1 and w in words]
    return hits[0] if len(hits) == 1 else None


def is_club_question(q: str) -> bool:
    q = _norm(q)
    return bool(CLUB_WORD.search(q)) and not OPINION.search(q)


# "When is Thanksgiving break, what clubs are about robotics, and who is the head of school?" asks three things: the catalog can answer only the club
# part, so a club question joined to another topic goes to retrieval and the model, which answer all of it
SECOND_PART = re.compile(r"\?.+\?|,\s*(?:and\s+)?(?:who|what|when|where|which|how)\b|\band\s+(?:who|what|when|where|which|how)\s+(?:is|are|was|does|do)\b", re.I)
OTHER_TOPIC = re.compile(r"\b(break|vacation|holidays?|head of school|principal|dean|menu|tuition|admissions?|polic(?:y|ies)|bell schedule|finals|exams?)\b", re.I)


def is_compound(q: str) -> bool:
    return bool(SECOND_PART.search(q) and OTHER_TOPIC.search(q))


# ---------------------------------------------------------------- answers
def _day_head(label: str, d: date | None) -> str:
    if d is None:
        return f"Clubs that meet on {label}s"
    return f"Clubs that meet {label} ({d.strftime('%a, %b')} {d.day})"


def _list_day(clubs: list[dict], weekday: int, d: date | None, slot: str | None) -> list[str]:
    hits = [c for c in clubs if meets_on(c, weekday, d) and (slot is None or c["time"].lower() == slot)]
    groups = [("Lunch", [c for c in hits if c["time"].lower() == "lunch"]), ("After school", [c for c in hits if c["time"].lower() == "after school"]),
              ("Other times", [c for c in hits if c["time"].lower() not in ("lunch", "after school")])]
    lines = []
    for title, cs in groups:
        if not cs:
            continue
        lines.append(f"**{title}** ({len(cs)})")
        for c in cs:
            extra = [x for x in (where(c), schedule(c["day"])["note"]) if x]
            lines.append(f"- {c['name']}" + (f" ({'; '.join(extra)})" if extra else ""))
    return lines


def day_answer(q: str, today: date, clubs: list[dict], no_class=None) -> dict | None:
    days = asked_days(q, today)
    if not days:
        return None
    slot = "lunch" if re.search(r"\blunch\b", q, re.I) else "after school" if re.search(r"\bafter[- ]?school\b", q, re.I) else None
    parts = []
    for wd, d, label in days:
        head = _day_head(label, d) + (f", {slot}" if slot else "")
        why = no_class(d) if (d is not None and no_class) else None
        if why:
            parts.append(f"**{head}**\n\n{why} on that day, so clubs do not meet.")
            continue
        lines = _list_day(clubs, wd, d, slot)
        if not lines:
            parts.append(f"**{head}**\n\nNo clubs in the catalog meet on {DAYS[wd].title()}s" + (f" {'at lunch' if slot == 'lunch' else 'after school'}" if slot else "") + ".")
            continue
        parts.append(f"**{head}**\n\n" + "\n".join(lines))
    unset = sum(1 for c in clubs if not schedule(c["day"])["weekdays"])
    tail = ["Upper School clubs from the 2026-27 Clubs Catalog. A club marked every other week may be off this week; its advisor knows."]
    if unset:
        tail.append(f"{unset} clubs have not set a day yet.")
    sugg = []
    if not any(d == today for _, d, _ in days):
        sugg.append({"label": "Clubs today", "query": "What clubs meet today?"})
    if not any(d == today + timedelta(days=1) for _, d, _ in days):
        sugg.append({"label": "Clubs tomorrow", "query": "What clubs meet tomorrow?"})
    if slot != "after school":
        sugg.append({"label": "After-school clubs", "query": f"What clubs meet after school {days[0][2].lower() if days[0][1] else 'on ' + days[0][2]}?"})
    return {"answer": "\n\n".join(parts) + "\n\n" + " ".join(tail), "kind": "club_day", "suggestions": sugg[:3],
            "sources": [{"title": SOURCE_TITLE, "type": "clubs"}]}


def one_answer(q: str, club: dict) -> dict:
    w = when(club)
    loc = where(club)
    if w == "day not set yet":
        first = f"**{club['name']}** has not set a meeting day yet" + (f" (planned for {loc})" if loc else "") + "."
    else:
        first = f"**{club['name']}** meets **{w}**" + (f" in {loc}" if loc else "") + "."
    lines = [first]
    if club["advisor"]:
        lines.append(f"Faculty advisor: {club['advisor']}. Ask them about joining.")
    if club["desc"]:
        lines.append(f"What it does: {club['desc']}")
    note = schedule(club["day"])["note"]
    wd = sorted(schedule(club["day"])["weekdays"])
    sugg = [{"label": f"Other {DAYS[wd[0]].title()} clubs", "query": f"What clubs meet on {DAYS[wd[0]].title()}?"}] if wd else []
    sugg.append({"label": "Clubs today", "query": "What clubs meet today?"})
    return {"answer": "\n\n".join(lines) + "\n\nFrom the 2026-27 Clubs Catalog" + (f"; it meets {note}, so check with the advisor which weeks" if note else "") + ".",
            "kind": "club_one", "suggestions": sugg, "sources": [{"title": SOURCE_TITLE, "type": "clubs"}]}


def club_answer(query: str, today: date, clubs: list[dict], no_class=None) -> dict | None:
    """The answer dict {answer, kind, suggestions, sources}, or None to let retrieval and the model answer."""
    q = _norm(query)
    if not clubs or not is_club_question(q) or is_compound(q):
        return None
    club = find_club(q, clubs)
    if club and LEADERS.search(q):
        return None
    if club and DETAIL.search(q):
        return one_answer(q, club)
    if club is None and asked_days(q, today):
        return day_answer(q, today, clubs, no_class)
    return None
