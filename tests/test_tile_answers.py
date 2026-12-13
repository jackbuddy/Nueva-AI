"""tile_answers.py: the no-model answers behind the four recommended home-screen questions (lunch, next home game, next break, tomorrow's day type).
Fake calendar and lunch payloads from December 2026; offline."""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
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
DAYS = {"2026-12-08": {"day_type": "B", "kind": "class_day"}, "2026-12-09": {"kind": "full_day_event"}, "2026-12-10": {"day_type": "A'", "kind": "class_day"},
        "2026-12-21": {"kind": "no_classes"}}
fetch = lambda a, b, c: {"events": CAL if c == "no_school" else GAMES, "days": DAYS}
TODAY = date(2026, 12, 7)

SM = ["Soup: Creamy Split Pea with Ham",
      "Meatless Monday: Baked Vegetarian Pasta Casserole- Penne Pasta, House Made Marinara, Mozzarella and Ricotta Cheese side Caesar Salad",
      "Earthly Selections: Baked Vegetarian Pasta Casserole- Penne Pasta, House Made Marinara, Mozzarella and Ricotta Cheese side Caesar Salad",
      "Plant Inspired: Baked Vegan Pasta Casserole- Penne Pasta, Winter Veggies and Tofu, House Made Marinara, side Vegan Caesar Salad",
      "Sandwich Favorite: Classic French Dip Sandwich with Melted Mozzarella with Beef Au Jus",
      "Superfood Tossed: Vegetarian Caprese Salad-Organic Little Gem Lettuce, Vine Ripened Tomatoes"]
HB = ["Kitchen Table: Grass Fed Ground Beef Mac and Cheese and Roasted tri colored Cauliflower",
      "Earthly Selections: Grass Fed Ground Beef Mac and Cheese and Roasted tri colored Cauliflower",
      "Plant Inspired: Baked Vegan Pasta Casserole- Penne Pasta, Winter Veggies and Tofu", "Sandwich Favorite: Classic French Dip Sandwich with Melted Mozzarella with Beef Au Jus"]
MENU = {"san_mateo": {"available": True, "items": SM, "source_url": "https://example.test/sm"}, "hillsborough": {"available": True, "items": HB}}
lunch = lambda c, d: MENU[c]

# ---- lunch
l = TA.lunch_summary(SM)
T.check("lunch summary: main skips the vegetarian twin, soup keeps its full name", l["main"] == "Baked Vegetarian Pasta Casserole" and l["soup"] == "Creamy Split Pea with Ham")
T.check("lunch summary: Mac and Cheese is not cut in half, no soup -> None", TA.lunch_summary(HB)["main"] == "Grass Fed Ground Beef Mac and Cheese" and TA.lunch_summary(HB)["soup"] is None)
a = TA.tile_answer("What’s for lunch today?", TODAY, "san_mateo", fetch, lunch=lunch)
T.check("lunch with a campus: one campus, main and soup first, the cafe note last", a and "at San Mateo" in a["answer"] and "- Main: Baked Vegetarian Pasta Casserole" in a["answer"] and "- Soup: Creamy Split Pea with Ham" in a["answer"] and a["answer"].rstrip().endswith("allergens.") and "Hillsborough" not in a["answer"])
T.check("lunch: a dash with no space is a separator too (Salad-Organic Little Gem)", TA.dish_name("Superfood Tossed: Vegetarian Caprese Salad-Organic Little Gem Lettuce") == "Vegetarian Caprese Salad")
T.check("lunch: a hyphen inside a dish name is kept (Stir-fry, Gluten-free)", TA.dish_name("Asian Inspired: Veggie Stir-fry with Rice") == "Veggie Stir-fry" and TA.dish_name("Gluten-free Pasta, Marinara") == "Gluten-free Pasta")
T.check("lunch: the long raw station lines are not dumped", "House Made Marinara" not in a["answer"] and "Earthly Selections" not in a["answer"])
b = TA.tile_answer("What's for lunch today?", TODAY, None, fetch, lunch=lunch)
T.check("lunch without a campus: both campuses, each with its own main dish, and how to narrow it", b and "San Mateo" in b["answer"] and "Hillsborough" in b["answer"] and "Mac and Cheese" in b["answer"] and "Personalize" in b["answer"])
T.check("lunch tomorrow works and the follow-up offers today", "tomorrow" in TA.tile_answer("What's for lunch tomorrow?", TODAY, "san_mateo", fetch, lunch=lunch)["answer"].lower() and a["suggestions"][0]["query"].endswith("tomorrow?"))
mon = TA.tile_answer("What\u2019s for lunch on Monday?", date(2026, 12, 12), "san_mateo", fetch, lunch=lunch)   # a Saturday asking about Monday
T.check("lunch on a weekday name: the next one, dated, with a useful follow-up", mon and "Lunch on Monday (Mon, Dec 14)" in mon["answer"] and "- Main:" in mon["answer"] and mon["suggestions"][0]["query"].endswith("Tuesday?"))
T.check("lunch on a weekday name that is today reads as today", "Lunch today" in TA.tile_answer("What's for lunch on Monday?", TODAY, "san_mateo", fetch, lunch=lunch)["answer"])
T.check("lunch: a weekend day is left to the normal path", TA.tile_answer("What's for lunch tomorrow?", date(2026, 12, 11), "san_mateo", fetch, lunch=lunch) is None)
closed = lambda c, d: {"available": False, "items": [], "closed_reason": "No lunch service: Winter Break."}
T.check("lunch: a closed day says why", "No lunch service" in TA.tile_answer("What's for lunch today?", TODAY, "san_mateo", fetch, lunch=closed)["answer"])
unknown = lambda c, d: {"available": False, "items": [], "closed_reason": None}
T.check("lunch: no data and no reason -> None, never a guess", TA.tile_answer("What's for lunch today?", TODAY, "san_mateo", fetch, lunch=unknown) is None)

# ---- day type
d = TA.tile_answer("Is tomorrow an A day or a B day?", TODAY, None, fetch)
T.check("day: B day with its blocks", d and "**B day**" in d["answer"] and "5, 6, 7, 8" in d["answer"] and "Tuesday, December 8, 2026" in d["answer"])
T.check("day: 'is there school tomorrow' gives the same answer", "**B day**" in TA.tile_answer("Is there school tomorrow?", TODAY, "san_mateo", fetch)["answer"])
T.check("day: Hillsborough has no A/B days -> normal path", TA.tile_answer("Is there school tomorrow?", TODAY, "hillsborough", fetch) is None)
T.check("day: a date with no class-day record -> normal path", TA.tile_answer("Is there school tomorrow?", date(2026, 12, 8), None, fetch) is None)
T.check("day: a no-classes event that day -> normal path", TA.tile_answer("Is there school tomorrow?", date(2026, 12, 20), None, lambda a, b, c: {"events": CAL, "days": {"2026-12-21": {"day_type": "A", "kind": "class_day"}}}) is None)

# ---- break
b = TA.tile_answer("When is the next school break?", TODAY, None, fetch)
T.check("break: merged Winter Break with both ends and the countdown", b and "Winter Break" in b["answer"] and "Monday, December 21, 2026" in b["answer"] and "Friday, January 1, 2027" in b["answer"] and "in 14 days" in b["answer"])
T.check("break: a one-day LS/MS event is not a break", "Admissions" not in b["answer"])
T.check("break: follow-ups name the break and what comes after", [s.get("query") for s in b["suggestions"][:2]] == ["When does school resume after winter break?", "When is February break?"])
T.check("break: phrasing variants match", all(TA.tile_answer(q, TODAY, None, fetch) for q in ["when is the next break", "When's the next school break?", "what is the next break"]))
T.check("break: only the tile phrasing matches", all(TA.tile_answer(q, TODAY, None, fetch, lunch=lunch) is None for q in ["When is winter break?", "next break for the upper school and why", "When is the next break after thanksgiving?"]))
T.check("a follow-up in a conversation is left to the model", TA.tile_answer("When is the next school break?", TODAY, None, fetch, history=[{"role": "user", "content": "hi"}]) is None)
T.check("break: during the break it says happening now", "happening now" in TA.tile_answer("When is the next school break?", date(2026, 12, 23), None, fetch)["answer"])
T.check("break: nothing left -> None", TA.tile_answer("When is the next school break?", date(2027, 6, 1), None, fetch) is None)

# ---- games
g = TA.tile_answer("When is the next home game?", TODAY, "san_mateo", fetch, now_hhmm="12:00")
T.check("game: Upper School answer names team, opponent, day, time and place", g and "US Boys Soccer vs Oakwood" in g["answer"] and "today, 3:30 PM" in g["answer"] and "Skyline College" in g["answer"] and "Upper School" in g["answer"])
g2 = TA.tile_answer("When is the next home game?", TODAY, "hillsborough", fetch, now_hhmm="12:00")
T.check("game: Hillsborough gets the Middle School game", g2 and "Castilleja" in g2["answer"] and "Middle School" in g2["answer"] and "Oakwood" not in g2["answer"])
g3 = TA.tile_answer("When is the next home game?", TODAY, None, fetch, now_hhmm="12:00")
T.check("game: without a campus both divisions are listed", g3 and "Oakwood" in g3["answer"] and "Castilleja" in g3["answer"] and "Personalize" in g3["answer"])
T.check("game: a game already started today is skipped", TA.tile_answer("When is the next home game?", TODAY, "san_mateo", fetch, now_hhmm="16:00") is None)
T.check("game: away games never count", TA.tile_answer("When is the next home game?", TODAY, None, lambda a, b, c: {"events": [GAMES[2]], "days": {}}) is None)
T.check("game: follow-ups are this week's games, not practice for an unnamed team", [s.get("query") for s in g["suggestions"][:1]] == ["What games are this week?"])

# ---- safety and cache
T.check("a calendar error returns None instead of breaking the chat", TA.tile_answer("When is the next school break?", TODAY, None, lambda a, b, c: 1 / 0) is None)
T.check("tile questions are marked so the shared answer cache skips them (the answer depends on campus)", all(TA.is_tile_question(q) for q in ["When is the next home game?", "when is the next break", "What’s for lunch today?", "Is tomorrow an A day or a B day?"]) and not TA.is_tile_question("When is winter break?"))
T.done()
