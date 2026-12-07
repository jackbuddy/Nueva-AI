# Architecture review (2026-12-06)

What a whole-system look found, what was changed, and what is still open. Companion to `docs/TESTING.md` and `docs/PROMPT.md`.

## Why the network fetchers exist, and why they showed 0% coverage

The five fetchers (`crawl_public`, `public_pages`, `fetch_google`, `nexus_import`, `manual_import`) are the only code that turns the school's pages, Google files and manual drops into the files the chunker reads. Without them the knowledge base cannot refresh, so they are essential. They were at 0% because they could only be run against the live site and Google, so no test exercised them. Decision: keep them, add test seams (a fake HTTP client, temp data folders), and test them offline. Result: 96-100% coverage on the fetchers (`test_fetchers.py`, `test_pipeline_run.py`).

The review also found real defects while testing them:
- `robots.txt` handling applied the wrong rule group when several `User-agent` lines shared one block (fixed, tested).
- Privacy gates existed in one fetcher but not the others. They are now one module, `pipeline/privacy.py`, used by the manual, Google and Nexus importers; roster sheets and private terms are never saved. The chunker's older `sheets.is_sensitive` stays as the last gate. Applying the student-data detector to whole web pages was tried and rejected (68 of 564 pages flagged, mostly handbook text).

## Decisions made because one small choice hurt an answer

| Symptom | Cause | Change |
|---|---|---|
| Phone numbers with unusual dashes slipped past the grounding check | separator list too narrow | one shared separator class in `guard.py`; local 7-digit numbers covered; en and em dashes deliberately not separators |
| "Schedule" or "pay" in any sentence produced a booking or payment link card | link intents matched bare verbs | verbs now need an object (`rag.py` LINK_INTENTS) |
| "When does practice start" found ordinary practice rows, not the "First Day of Practice" event | wording mismatch with the calendar title | one synonym rule, narrowed after it hurt another question |
| "Who is the opponent" after a game answer lost the game | follow-up rewriting did not know the question | `followup.py` rule plus tests |
| Club questions answered from the calendar when Groq was limited | degraded answer ignored club rows | club rows now used first in `degraded_answer` |
| JCHS answers mentioning Kehillah | an alias treated two separate schools as one | alias removed; a test asserts it stays removed |
| Dependencies drifted between production, CI and the pipeline | loose version ranges, mixed Python versions | exact pins, Python 3.11 everywhere, a hygiene test, a CI coverage floor of 78% |

## Researched outside knowledge (new)

Goal: answer questions from people who know nothing about Nueva, without inventing anything.
- The school's own pages are the authority. nuevaschool.org and Niche both refuse automated fetching (HTTP 403); this was not worked around. Official facts came from the school pages already stored by the pipeline (captured 2026-09-04 to 2026-11-11).
- Four new curated files in `knowledge/`: `about_nueva.md` (history, mission, size, accreditation, awards, what makes Nueva different, AP guidance, where families live), `divisions_overview.md` (Lower, Middle and Upper School kept apart, with a comparison record), `admissions_faq.md` (IQ guidance, siblings, shadow days, international, decisions), and `outside_view.md` (third-party counts, ratios, diversity, rankings).
- Every record names its source URL, the date it was captured or read, and the school year it applies to. Official records carry `verify:` checks against stored pages; outside records are marked `verify: external` and say each figure's survey year.
- Conflicts are kept, not averaged: student count 967 (school, 2026) against 946, 921, 853, 930 and 965 from older or undated sources; staff 260 (History page) against 236 (Faculty page); student-teacher ratio 6:1 against 8:1 from different years.
- Deliberately left out as unverified: the alumni list, a 2020 matter described only as "controversial", who paid for the early sites, and any current Niche rank. These are named in `outside_view.md` as unverified so the bot says so rather than guessing.
- Not published anywhere read: acceptance rate, average class size, and test scores. The bot should say that.
- Outside-in retrieval: two synonym rules (enrollment and selectivity questions); `test_knowledge_research.py` checks sources, dates, division separation, uncertainty wording and the fact checker.

## Still open

- `club-08` (an outdated club catalog ranks first), `trap-09` (Spring 2027 course schedule), `camp-08` (weak check), `club-12`: known retrieval misses in the eval.
- About a third of answers use the backup model because of Groq per-minute limits; the trimmed prompt has not yet been checked against the real model.
- Not reachable, so not cross-checked: MaxPreps, GreatSchools, Niche, Wayback copy of the History page, ed.gov Blue Ribbon records, press coverage of the 2014 campus opening. Add them to `outside_view.md` with dates if access appears.
- `scripts/check_facts.py` reports 15 athletics checks that need the sports source-data pages, which exist only after a local `sports` stage run; they pass where that data is present.
- Owner action items: PROXY_KEY on Vercel and Render, private WALL_SALT and WALL_BYPASS_KEY, Google OAuth "In production", the owner email in the pipeline `USER_AGENT` (public repository).
