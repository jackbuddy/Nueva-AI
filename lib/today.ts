/**
 * Pure logic for the lunch card in Happening: just the main dish and the soup out of a day's menu lines.
 * (The server builds the same summary for the chat answer, tile_answers.py, so the card and the answer agree.)
 * No DOM, no storage, no fetching, so tests/frontend/today.test.mjs can test it.
 */

// ---------------------------------------------------------------- lunch

const SOUP = /^soup\b/i;
// the vegetarian/vegan twins and the always-on stations are not "the main dish of the day"
const NOT_MAIN = /^(plant inspired|earthly selections|sandwich favorite|superfood tossed|soup)\b/i;

/** "Baked Vegetarian Pasta Casserole- Penne Pasta, House Made Marinara…" -> "Baked Vegetarian Pasta Casserole". */
export function dishName(raw: string): string {
  let s = (raw.includes(':') ? raw.slice(raw.indexOf(':') + 1) : raw).trim();
  s = s.split(/\s*[-–—]\s+|-(?=[A-Z])|,\s+|\s+[Ww]ith\s+|\s+[Ss]ide\s+|\s+[Ss]erved\s+/)[0].trim();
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
