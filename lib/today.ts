/**
 * Pure logic for the "Today" row on the home screen: what to show for lunch, the next home game and the next break.
 * No DOM, no storage, no fetching, so scripts/today.test.mjs can test it. Everything here reads the same records the
 * assistant answers from (the lunch menu and the school calendar); nothing is guessed. When a fact is missing the
 * function returns null and the tile says so instead of inventing something.
 */
import { appliesToCampus, cancelsClasses, parseISO, type CalEvent, type CampusId } from './calendar';

// ---------------------------------------------------------------- lunch

const SOUP = /^soup\b/i;
// the vegetarian/vegan twins and the always-on stations are not "the main dish of the day"
const NOT_MAIN = /^(plant inspired|earthly selections|sandwich favorite|superfood tossed|soup)\b/i;

/** "Baked Vegetarian Pasta Casserole- Penne Pasta, House Made Marinara…" -> "Baked Vegetarian Pasta Casserole". */
export function dishName(raw: string): string {
  let s = (raw.includes(':') ? raw.slice(raw.indexOf(':') + 1) : raw).trim();
  s = s.split(/\s*[-–—]\s+|,\s+|\s+with\s+|\s+side\s+|\s+served\s+/i)[0].trim();
  if (s.length > 46) {                                   // "Grass Fed Ground Beef Mac and Cheese and Roasted tri colored Cauliflower"
    const cut = s.lastIndexOf(' and ');
    if (cut > 14) s = s.slice(0, cut).trim();
  }
  return s;
}

export interface LunchSummary { main: string | null; soup: string | null }

/** The main dish and the soup out of a day's menu lines (one line per station). Vegetarian twins and side stations are left out. */
export function lunchSummary(items: string[] | undefined | null): LunchSummary {
  const list = (items ?? []).map((x) => String(x).trim()).filter(Boolean);
  const soup = list.find((x) => SOUP.test(x));
  const main = list.find((x) => !NOT_MAIN.test(x)) ?? list.find((x) => !SOUP.test(x));
  const soupName = soup ? soup.slice(soup.indexOf(':') + 1).replace(/\s+/g, ' ').trim() : '';   // a soup's name is the whole line ("Creamy Split Pea with Ham"), unlike a plate with sides
  return { main: main ? dishName(main) || null : null, soup: soupName || null };
}

// ---------------------------------------------------------------- dates

const dayNum = (d: string) => Math.round(parseISO(d).getTime() / 86_400_000);
export const daysBetween = (from: string, to: string) => dayNum(to) - dayNum(from);

const WEEKDAY = (d: string) => parseISO(d).toLocaleDateString('en-US', { weekday: 'short' });
const MD = (d: string) => parseISO(d).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });

/** "Today", "Tomorrow", "Fri, Dec 11". */
export function dayWord(d: string, today: string): string {
  const n = daysBetween(today, d);
  return n === 0 ? 'Today' : n === 1 ? 'Tomorrow' : `${WEEKDAY(d)}, ${MD(d)}`;
}

// ---------------------------------------------------------------- next home game

/** The next home game for the viewer's campus (San Mateo = Upper School, Hillsborough = Lower/Middle), today's games included until they have started. */
export function nextHomeGame(events: CalEvent[], campus: CampusId | null, today: string, nowHHMM: string): CalEvent | null {
  const games = events.filter((e) => e.kind === 'game' && e.home_away === 'home' && e.event_date >= today
    && (e.event_date > today || !e.start_time || e.start_time >= nowHHMM));
  const sort = (a: CalEvent, b: CalEvent) => a.event_date.localeCompare(b.event_date) || (a.start_time ?? '').localeCompare(b.start_time ?? '');
  const mine = campus ? games.filter((e) => (campus === 'san_mateo') === /^US\b/.test(e.summary.trim())) : games;
  return [...(mine.length ? mine : games)].sort(sort)[0] ?? null;
}

/** "US Boys Soccer - Game Oakwood - Home" -> { team: "US Boys Soccer", opponent: "Oakwood" }. */
export function gameLine(e: CalEvent): { team: string; opponent: string | null } {
  const m = e.summary.trim().match(/^(.*?)\s*-\s*Game\s*(.*?)\s*-\s*(?:Home|Away)\s*$/i);
  if (m) return { team: m[1].replace(/\s+/g, ' ').trim(), opponent: m[2].trim() || null };
  return { team: e.summary.replace(/\s+-\s*(Home|Away)\s*$/i, '').trim(), opponent: null };
}

// ---------------------------------------------------------------- next break

export interface Break { name: string; start: string; end: string; startsInDays: number; ongoing: boolean }

/** A break is a "…Break" no-classes event for this viewer. Neighbouring pieces separated only by a weekend merge ("Winter Break" is listed in two weeks). */
export function nextBreak(events: CalEvent[], campus: CampusId | null, today: string): Break | null {
  const pieces = events
    .filter((e) => e.category === 'no_school' && /\bbreak\b/i.test(e.summary) && cancelsClasses(e, campus) && e.end_date >= today)
    .map((e) => ({ name: e.summary.replace(/^[^:]*:\s*/, '').replace(/\s+/g, ' ').trim() || e.summary.trim(), start: e.event_date, end: e.end_date }))
    .sort((a, b) => a.start.localeCompare(b.start));
  if (!pieces.length) return null;
  let cur = { ...pieces[0] };
  for (const p of pieces.slice(1)) {
    if (p.name === cur.name && daysBetween(cur.end, p.start) <= 3) cur = { ...cur, end: p.end > cur.end ? p.end : cur.end };
    else break;
  }
  return { ...cur, startsInDays: Math.max(0, daysBetween(today, cur.start)), ongoing: cur.start <= today };
}

/** "Dec 21 – Jan 1" */
export function rangeLabel(start: string, end: string): string {
  return start === end ? MD(start) : `${MD(start)} – ${MD(end)}`;
}

/** "starts in 14 days", "starts tomorrow", "happening now". */
export function breakWhen(b: Break): string {
  if (b.ongoing) return 'happening now';
  return b.startsInDays === 1 ? 'starts tomorrow' : `starts in ${b.startsInDays} days`;
}
