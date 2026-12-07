# First visit, return visits and how to measure them

Written 2026-12-07 from the live event table (real users only, since the welcome events began on 2026-11-09: 130 browsers).

## What the funnel showed
- 53% of browsers asked a question. Of the 61 who did not, 53 only loaded the page. The ones who ask decide fast (median 10 s to the first question).
- 28% of askers came back on another day (19 of 69); 6 browsers reached three or more days.
- Lunch is the most common first question and most people type it themselves. Questions peak at 3 pm and 10-11 am. Returning browsers ask about lunch (32), the calendar (30) and games (12).
- First answers: median 2.2 s, 90th percentile 9.2 s.

## What changed (home screen)
- The old four starters are replaced by three compact pills (amber lunch, teal games, violet school break) directly under the question box: What's for lunch today? / When is the next home game? / When is the next school break? The lunch pill adapts: after 2 pm it asks about tomorrow, and on Friday afternoon or a weekend about Monday. Teacher lookups and the rotating dated slots are gone from the home screen; they remain in Ideas.
- All three are answered instantly from the lunch menu and the school calendar, with no retrieval and no model (`tile_answers.py`, 90-450 ms the first time, a few ms after). They never wait on the model's rate limit and never go through the shared answer cache, because the answer depends on the campus (an older cached answer showed Upper School games to Hillsborough). Any other wording, any follow-up, and any missing or doubtful data falls through to the normal path unchanged. After the first question, New chat becomes a labelled pill next to Personalize.
- Lunch answers are now short: main dish, soup, other stations, the plant-based option; both campuses when none is saved. The Happening lunch card shows just the main dish and the soup.
- The Happening block is otherwise as before; it now rolls over at midnight and re-reads its data when the page returns to the foreground after 10 minutes.
- New chat is a labelled button under the box. Thumbs up and down have their own quiet colours. Follow-ups after a break or a general "next home game" answer are specific.
- Not added: no new subline, no extra blocks.

## Why there is no role and campus gate
The data says people decide in about ten seconds, so a question before the page does anything costs more than it earns. Campus is asked inside the Happening lunch card, where the reason is obvious (it picks your menu); role is still in Personalize.

## Measuring it
`python scripts/activation_report.py --cutover YYYY-MM-DD` compares browsers first seen before and after the release (engaged, asked, tapped a recommended question or Happening card, came back on another day among browsers 7+ days old, lunch on 2+ days, source table for `?src=` links). Mark the browsers of the people you asked to test (the "Mark this browser as me" switch on /insights) before reading it; unmarked testers count as users. With under 30 browsers a side the report says it is too early to tell.
The recommended-question taps are the existing `starter_click` events; instant answers are tagged `tile: true` and route `direct` on the server.
Poster, TV and QR links: add `?src=<place>` (for example `/?src=tv-lunch`); the lunch starter means the link needs no deep link, because the lunch question is one tap on the first screen.

## Not built (needs a decision)
Push reminders ("lunch is up"): needs web-push permissions and a sender; the install prompt and QR placements are the lighter routes to a daily habit.
