# First visit, return visits and how to measure them

Written 2026-12-07 from the live event table (real users only, since the welcome events began on 2026-11-09: 130 browsers).

## What the funnel showed
- 53% of browsers asked a question. Of the 61 who did not, 53 only loaded the page. The ones who ask decide fast (median 10 s to the first question).
- 28% of askers came back on another day (19 of 69); 6 browsers reached three or more days.
- Lunch is the most common first question and most people type it themselves. Questions peak at 3 pm and 10-11 am. Returning browsers ask about lunch (32), the calendar (30) and games (12).
- First answers: median 2.2 s, 90th percentile 9.2 s.

## What changed (home screen)
- A "Today at Nueva" row under the question box shows the three most-asked answers without anyone asking: lunch (main dish and soup; both campuses until one is picked, tap to keep it), the next home game, the next break. Tapping a tile asks the full question.
- The tiles' questions are answered from the calendar with no model (`tile_answers.py`), so the tap is instant, identical to the tile and works when the model is rate limited. They are never shared through the answer cache because the answer depends on the campus (an older cached answer showed Upper School games to Hillsborough).
- The headline now says what the page is for. Starter pills dropped lunch, games and breaks (the tiles cover them) and lead with clubs and this week's games.
- New chat is a labelled button under the box. Thumbs up and down have their own quiet colours. Follow-ups after a break or a general "next home game" answer are specific.
- Freshness: the row re-reads when the day changes or the page returns to the foreground after 10 minutes. `/api/lunch` and `/api/calendar` are cached for 5 minutes.

## Why there is no role and campus gate
The data says people decide in about ten seconds, so a question before the page does anything costs more than it earns. Campus is asked inside the lunch tile instead, where the reason is obvious (it picks your menu); role is still in Personalize.

## Measuring it
`python scripts/activation_report.py --cutover YYYY-MM-DD` compares browsers first seen before and after the release (engaged, asked, tapped a Today tile, saw lunch, came back on another day among browsers 7+ days old, lunch on 2+ days, source table for `?src=` links). Mark the browsers of the people you asked to test (the "Mark this browser as me" switch on /insights) before reading it; unmarked testers count as users. With under 30 browsers a side the report says it is too early to tell.
New events: `today_view` (the row loaded; passive), `today_click` (tile, campus known), `today_campus`.
Poster, TV and QR links: add `?src=<place>` (for example `/?src=tv-lunch`); the Today row means the link needs no deep link, because today's lunch is already on the first screen.

## Not built (needs a decision)
Push reminders ("lunch is up"): needs web-push permissions and a sender; the install prompt and QR placements are the lighter routes to a daily habit.
