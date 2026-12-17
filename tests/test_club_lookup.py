"""club_lookup.py: club questions answered from the Clubs Catalog records before retrieval or a model. Offline, made-up records."""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
from datetime import date
import testkit
import club_lookup as C
import lunch_lookup as L

T = testkit.Checker("club_lookup")
THU = date(2026, 12, 10)          # a Thursday


def rec(name, day, time, room, advisor="A. Teacher", desc="Does things."):
    return f"Title: {name} (club)\nSection: Clubs catalog 2026-27\nSource: Clubs Catalog 2026-27\n\nClub: {name} (2026-27)\nWhat it does: {desc}\nStudent leaders: Some Student\nFaculty advisor: {advisor}\nMeets: {day}, {time} in room {room}"


RAW = [rec("Film Club", "Tuesday", "Lunch", "318"), rec("Chess Club", "Thursday", "After School", "112"), rec("Archery", "Every Other Thursday", "Lunch", "Rosenberg Lawn"),
       rec("Math Circle", "First Thursday of every month", "After School", "317"), rec("Winter Debate", "Friday (in Jan and Feb)", "Lunch", "240"),
       rec("Garden Club", "TBD", "TBD", "TBD"), rec("Robotics Team 4904", "Friday", "After School", "I-Lab"), rec("Medical Research (MedR) Club", "Tuesday and Thursday", "Lunch", "1105"),
       rec("Volunteers", "Sunday", "N/A", "N/A (senior homes)")]
CLUBS = [C.parse_record(r) for r in RAW]
ans = lambda q, today=THU, nc=None: C.club_answer(q, today, CLUBS, nc)

T.check("records parse: day, time, room, advisor; student leaders are not kept", CLUBS[0] == {"name": "Film Club", "desc": "Does things.", "advisor": "A. Teacher", "day": "Tuesday", "time": "Lunch", "room": "318"})
T.check("TBD / N/A fields are blank, never shown as a value", CLUBS[5]["time"] == "" and CLUBS[5]["room"] == "" and C.where(CLUBS[8]) == "senior homes")

d = ans("What clubs meet today?")
T.check("today: weekly and every-other-week clubs are listed, grouped by lunch / after school", d and d["kind"] == "club_day" and "Chess Club (room 112)" in d["answer"]
        and "Archery (Rosenberg Lawn; every other week)" in d["answer"] and "**Lunch** (2)" in d["answer"], d and d["answer"])
T.check("today: clubs on other days are not listed", "Film Club" not in d["answer"] and "Robotics" not in d["answer"])
T.check("first Thursday of the month: listed in the first week only", "Math Circle (room 317; first Thursday of the month)" in ans("clubs today", date(2026, 12, 3))["answer"] and "Math Circle" not in d["answer"])
T.check("…but on a named weekday without a date it is listed with its note", "Winter Debate (room 240; only in January and February)" in ans("what clubs meet on friday")["answer"])
T.check("tomorrow in December leaves out the January-February club", "Winter Debate" not in ans("clubs tomorrow")["answer"])
T.check("lunch / after school filter", "Chess Club" not in ans("what clubs meet today at lunch")["answer"] and "Archery" not in ans("after school clubs today")["answer"])
multi = ans("what clubs meet on monday, tuesday and thursday")["answer"]
T.check("several days: one section each, in the order asked", multi.index("Mondays") < multi.index("Tuesdays") < multi.index("Thursdays") and "No clubs in the catalog meet on Mondays" in multi)
T.check("a day with no classes says so instead of listing clubs", "No classes (Faculty Work Day) on that day, so clubs do not meet." in ans("clubs today", nc=lambda d: "No classes (Faculty Work Day)")["answer"])
T.check("clubs without a day are counted, not guessed", "1 clubs have not set a day yet" in d["answer"])

one = ans("When does film club meet?")
T.check("one club: when, where, advisor, what it does", one["kind"] == "club_one" and "**Film Club** meets **Tuesday at lunch** in room 318." in one["answer"] and "A. Teacher" in one["answer"] and "Some Student" not in one["answer"])
T.check("one club: every-other-week note", "check with the advisor which weeks" in ans("who advises archery club")["answer"])
T.check("one club: 'robotics club' finds Robotics Team 4904 (unique first word)", "Robotics Team 4904" in ans("when does the robotics club meet")["answer"])
T.check("one club: bracketed abbreviation", "Medical Research" in ans("where does the MedR club meet")["answer"])
T.check("one club without a day says so", "has not set a meeting day yet" in ans("when does garden club meet")["answer"])

T.check("opinions, 'what clubs are there', unknown clubs and non-club questions go to the model",
        all(ans(q) is None for q in ["How would you rate film club?", "what clubs are there", "is there a fencing club", "what club should I join", "when is lunch today", "best clubs on tuesday",
                                                     "who leads film club", "who runs the chess club"]))
T.check("short questions work: 'clubs saturday'", "No clubs in the catalog meet on Saturdays." in ans("clubs saturday")["answer"])

T.check("school-day check: an LS/MS-only no-classes line is a school day for San Mateo", L._other_division_only("No Classes for LS/MS Students ONLY: LS & MS Admissions Event (All Day)", "san_mateo")
        and not L._other_division_only("No School - All Divisions (Winter Break)", "san_mateo") and not L._other_division_only("No classes (Faculty Work Day)", "san_mateo"))
T.check("…and a US-only line is a school day for Hillsborough", L._other_division_only("No classes for US students (Exams)", "hillsborough") and not L._other_division_only("No classes for US students (Exams)", "san_mateo"))
T.check("compound: a club question joined to another topic goes to the model, so every part is answered",
        C.is_compound("when is the thanksgiving break and what clubs are about robotics, and who is the head of school?")
        and not C.is_compound("which clubs meet on tuesday and where?") and not C.is_compound("where does the robotics club meet and when?")
        and not C.is_compound("which clubs meet at lunch?") and not C.is_compound("which clubs meet after school on friday, and where?"))
T.done()
