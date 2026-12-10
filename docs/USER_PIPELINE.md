# The user pipeline: where people come from, where they are lost, and what to do about it

Written 2026-12-10 from the live event table, real users only (internal, test and bot browsers excluded), all time unless a line says
otherwise. Numbers will move; the live versions are on **Insights → Users → First visit** and **Insights → Questions → Activity**.
Earlier write-up, for the December 7 home-screen changes: [ACTIVATION.md](ACTIVATION.md).

## 1. The ladder

Every new browser is placed on the highest rung it reached. Each rung is a subset of the one before (`insights.first_time_section`).

| # | Rung | Browsers | Of new | Of the rung before | Lost here |
|---|---|---:|---:|---:|---:|
| 1 | New visitor (first event ever) | 157 | 100% | | |
| 2 | Did something (any real interaction) | 110 | 70% | 70% | 47 |
| 3 | Asked a question | 95 | 61% | 86% | 15 |
| 4 | Got an answer | 95 | 61% | 100% | 0 |
| 5 | The answer held up (not a fallback, not "not found", had sources) | 71 | 45% | 75% | 24 |
| 6 | Rated it or asked again | 69 | 44% | 97% | 2 |
| 7 | Came back another day | 27 | 17% | 39% | **42** |
| 8 | Became a regular (active 3+ days in their first 14) | 9 | 6% | 33% | 18 |

Supporting numbers (last 30 days unless noted):
- **Return rates:** came back the next day 5.7%; within 7 days 16.5%; regular rate among browsers old enough to count 1 of 70 (1.4%).
- **Asking:** people who ask decide fast (median 10 s from arrival to the first question). They ask 5 questions on average, and 54% of sessions with a question include a follow-up.
- **Speed and delivery:** median 1.9 s until the answer is on screen; the slowest 5% take about 10 s. 99% of answers are delivered; 2.6% show an error.
- **Devices:** 67% of active users are on laptops, not phones.
- **First actions:** typed a question 52, did nothing 50, tapped a starter 20, opened Calendar 16, set role or campus 9, opened Resources 5.

## 2. Which rungs actually matter

**Matters most: rung 7 (came back) and rung 8 (regular).** This is where the product either becomes a habit or doesn't.
- 42 people had a good first session (an answer that held up, and usually a follow-up) and never came back. That is the single largest loss on the ladder.
- These are not unhappy people: their sessions went well.
- **Recommended north-star metric: weekly returning askers** (browsers that asked on two or more distinct days in a 7-day window). Every other metric explains this one.

**Matters, with a caveat: rung 5 (answer held up), 75%.** A quarter of first answers are a fallback or "not found". But:
- **Most misses have no data behind them:** live scores, enrollment statistics, IQ, the nearest coffee shop. "I don't have that" is the right answer.
- **A bad first answer did not predict leaving.** People whose first answer missed came back at least as often as the rest (50% of 10 people, against 31% of 59).
- **So this rung matters for trust and for specific topics,** not as the retention lever. Fix it topic by topic where the data exists (clubs, below).

**Matters less than it looks: rung 2 (did something), 70%.**
- 34 of the 50 browsers that did nothing left in under 3 seconds: link previews, accidental opens, tab restores. That is too fast to have read anything.
- Real bounces are about 16 browsers, roughly 10% of new visitors.
- The welcome screen: 64% of those who saw it did something, against 75% of those who didn't. But who sees it isn't random, so this does not show the welcome screen causes bounces.

**Misleading: rung 3 (asked).** Of the 15 who did something but never asked, most used Calendar or Resources. Those people found what they needed, so this isn't a loss. A better rung would be "found something useful" (asked a question **or** opened a calendar event **or** opened a resource).

**Saturated, so carries no signal: rung 4 (got an answer, 100%) and rung 6 (rated or asked again, 97%).**
- Every question gets a reply, so rung 4 can't fail.
- Rung 6 is passed by the follow-up alone. Ratings are rare (votes on about 3% of answers), so they can't carry it.
- **Better replacements:**
  - for rung 4: the delivery numbers (the answer reached the screen, how long it took, errors)
  - for rung 6: the follow-up rate

## 3. Where users are being lost, ranked

| Rank | Loss | Size | Fixable by the product? |
|---|---|---|---|
| 1 | Good session, never came back | 42 people (rung 6→7) | Yes: the product has no way to bring people back yet |
| 2 | Came back once, never became regular | 18 people (rung 7→8) | Yes: same lever, and give returners something new to see |
| 3 | First answer missed | 24 people (rung 4→5) | Partly: only where the data exists |
| 4 | Real bounces | about 16 people | Unknown: needs an experiment, not a guess |
| 5 | Slow first answers when the server wakes | slowest 5% take about 10 s | Yes: hosting (Render's free plan sleeps) |

A detail worth noticing: of the 27 browsers that came back, 8 did nothing on their second day. They opened the site, which is probably a restored tab or a bookmark visit, and left. **Giving a returning visitor something new on the first screen is its own opportunity.**

## 4. What has been changed because of the pipeline

Each change, the rung it targets, and whether its effect has been measured yet.

| When | Change (commit) | Rung | Status |
|---|---|---|---|
| Dec 2 | First-visit pipeline gains "Became a regular" and a maturity-adjusted regular rate, so recent visitors don't drag the rate down (`cc9e1f6`) | 8 (measurement) | done |
| Dec 2 | Answers no longer contain made-up phone numbers or emails (`49565a8`) | 5 | done |
| Dec 7 | No role or campus gate before the page does anything (people decide in about 10 s); campus asked inside the lunch card instead ([ACTIVATION.md](ACTIVATION.md)) | 2, 3 | done |
| Dec 7 | Three compact starter questions (lunch adapts to the time of day, next home game, next break), answered instantly without a model (`712b322`, `7a574a0`) | 3, 4, 5 | done; starter taps are 20 of 157 first actions |
| Dec 7 | Ideas sheet with search, "Right now", saved and recent questions (`1268f33`) | 3, 6 | done |
| Dec 7 | "What can you answer?" questions answered without retrieval or a model; a failed answer offers "Browse Resources" and "What can I ask?" (`76161e7`) | 5 | done |
| Dec 7 | Backup model providers after Groq, so fewer answers fall back to the facts-and-links fallback (`1e84c23`, `375b450`) | 5 | done; fallback share visible on Insights → Models |
| Dec 7 | Insights: delivery rate, tab hidden while waiting, stopped answers, response-time distributions, follow-up rate (`ed96a93`) | measurement for 4 and 6 | done |
| Dec 7 | Warm-up answers logged; a wake of the same deploy within 12 h skips the warm-up, which saves Groq budget for real visitors (`ed96a93`) | 5 (fewer fallbacks at peak) | waiting for data |
| Dec 10 | **Install offer right under a finished answer**, not only on the empty home screen; desktop Chrome and Edge included; re-checks when the browser's install offer arrives late (`974cd84`). Before: shown 7 times in 157 browsers, 0 installs, 0 home-screen launches | **7, 8** | waiting for data: watch `install_prompt_shown` (where = answer), `install_accept`, `session_start.standalone` |
| Dec 10 | **Club questions answered from the Clubs Catalog directly** (`club_lookup.py`): which clubs meet today, tomorrow or on a weekday (grouped lunch / after school, with rooms, every-other-week notes, and "no classes that day" from the school calendar), and one club's day, room, advisor and description. Before: 22 club answers, 5 missed; day questions failed 3 of 5 times. Now about 0.5 s, no model, and they work when Groq is at its limit | 5 | shipped in this change |
| Dec 10 | Fix: an "LS/MS students only" no-classes day was treated as no classes for the Upper School; this also affected why lunch was "closed" (`lunch_lookup.closure_reason`) | 5 | shipped in this change |
| Dec 10 | **Home is one click away:** the logo and New chat both return to the start screen, and the start screen offers "Back to your conversation", so going Home loses nothing | 7 (returners land on a usable first screen), 6 | shipped in this change; measure with `chat_cleared` (via logo / new_chat) and `chat_restored` |

## 5. Future ideas

Grouped by the rung they move. Each says how obvious it is and what it would take.

### Bringing people back (rungs 7 and 8: the biggest loss)

**Obvious:**
- **Posters and TV slides with a QR code for one question.** `?src=` links are already tracked per poster. Lunch is the daily hook: "What's for lunch? Scan." Cheap, and it reaches people while they have the question.
- **A daily "today" line at the top of the home screen** (today's lunch main, today's games, clubs meeting at lunch). It answers before anyone asks and gives a returning visitor something new each day. The data and the lookups already exist (Happening, `tile_answers.py`, `club_lookup.py`).
- **Follow a club or team, then see it first.** Teams can already be followed. Add clubs, so a returning visitor's first screen says "Robotics meets today after school, I-Lab".

**Creative:**
- **"Remind me" on an answer.** "Remind me at 11:30" on a lunch answer, or "the day before" on a game. This could go to the calendar (an .ics file needs no permissions) or, later, to web push. It turns a single answer into the reason for the next visit.
- **A weekly digest people choose to get** (Sunday evening: this week's games, breaks, club changes, lunch highlights), by email or a calendar subscription. Needs a sender and an opt-in, so it's an owner decision.
- **A "what's new since you last came" strip for returning visitors:** new calendar events, a changed lunch menu, a newly posted document. It uses the visit counter that already exists.
- **Announcement-style answers for school moments:** finals week, spirit days, the first day back. A seasonal starter replaces one of the three pills during those weeks.

### Better answers (rung 5)

**Obvious:**
- **The same treatment clubs just got, for the next most-asked structured topics.** Practice times are in the athletics sheets. Open gyms and season starts are next. Each is a small lookup with tests, and each removes model use and fallbacks.
- **A weekly "missed questions" review** with `scripts/gap_backlog.py`. For each miss, decide whether it is a data gap (add a source), a retrieval miss (fix the routing), or out of scope (leave the honest "I don't have that").
- **Paid Groq as the last step** (`GROQ_PAID_API_KEY`, about $0.60 per 1,000 answers). It is the only thing that removes fallbacks entirely at the busiest hours.

**Creative:**
- **When the answer is "I don't have that", say who does,** and offer to write the email: the registrar, the athletics office, a club's advisor. It turns a dead end into a next step.
- **Let students fill gaps:** a "suggest a correction or a missing fact" link that goes into a review queue, not straight into the index. The club catalog itself came from a student-maintained form.

### First visit (rungs 2 and 3)

**Obvious:**
- **Test the welcome screen with a random split** (half see it). Then the 64% vs 75% difference becomes an answer instead of a guess.
- **Count "found something useful"** (a question, a calendar event opened or a resource opened) as rung 3, so Calendar-only visitors stop looking like losses.

**Creative:**
- **Context-aware first screen by time and day:** before school, "today's schedule"; around 11 am, lunch; after 3 pm, games and clubs. The lunch pill already does this; extend it to the whole first screen.
- **A one-tap demo answer for link-preview visitors:** if the page loads from a shared link with a question (`?q=`), show that question already answered. The person who shared it chose the hook.

### Speed (affects every rung)

- **Stop the server from sleeping:** Render's $7 plan, or a scheduled ping every 10 minutes during school hours. A wake costs about 5 s, and it happened 15–27 times a day. Either option also cuts warm-up token use.
- **Show the start screen's instant answers first and the model's later.** The structured answers (lunch, games, breaks, clubs) already skip the model; keep moving common questions onto that path.

## 6. How to measure it

- **Insights → Users → First visit:** the ladder above, live, for any date range.
- **Insights → Questions → Activity:** delivery, errors, follow-ups, response-time distributions, tab hidden while waiting.
- **Insights → Models:** fallbacks, and which model or provider wrote each answer.
- **Before/after comparison for a release:** `python scripts/activation_report.py --cutover YYYY-MM-DD`. Mark testers' browsers as internal first. Under 30 browsers on a side, it says it's too early to tell.
- **Events added for the changes on December 10:**
  - `install_available`
  - `install_prompt_shown` / `install_accept` / `install_dismiss`, now with `where`
  - `session_start.standalone`
  - `chat_cleared.via`
  - `chat_restored`
  - club answers show as route `direct`, kind `club_day` / `club_one`
- **Traffic:** about 5 new browsers a day, so a change needs 2–3 weeks before its return rates mean much. Read the rungs together, not one in isolation.
