// Unit tests for lib/today.ts (the Today row: lunch main + soup, next home game, next break). `node scripts/today.test.mjs`.
// Fixtures are real menu lines and calendar rows from December 2026.
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { existsSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';

registerHooks({
  resolve(spec, ctx, next) {
    if (spec.startsWith('.') && !/\.[a-z]+$/.test(spec) && ctx.parentURL) {
      const p = fileURLToPath(new URL(spec + '.ts', ctx.parentURL));
      if (existsSync(p)) return next(pathToFileURL(p).href, ctx);
    }
    return next(spec, ctx);
  },
});
const { dishName, lunchSummary, nextHomeGame, gameLine, nextBreak, breakWhen, rangeLabel, dayWord, daysBetween } = await import('../lib/today.ts');

let passed = 0;
const t = (name, fn) => { try { fn(); passed++; } catch (e) { console.error('FAIL', name, '\n ', e.message); process.exitCode = 1; } };

// ---- lunch
const SM = [
  'Soup: Creamy Split Pea with Ham',
  'Meatless Monday: Baked Vegetarian Pasta Casserole- Penne Pasta, House Made Marinara, Mozzarella and Ricotta Cheese side Caesar Salad',
  'Earthly Selections: Baked Vegetarian Pasta Casserole- Penne Pasta, House Made Marinara, Mozzarella and Ricotta Cheese side Caesar Salad',
  'Plant Inspired: Baked Vegan Pasta Casserole- Penne Pasta, Winter Veggies and Tofu, House Made Marinara, side Vegan Caesar Salad',
  'Sandwich Favorite: Classic French Dip Sandwich with Melted Mozzarella with Beef Au Jus',
  'Superfood Tossed: Vegetarian Caprese Salad-Organic Little Gem Lettuce, Vine Ripened Tomatoes',
];
const HB = [
  'Kitchen Table: Grass Fed Ground Beef Mac and Cheese and Roasted tri colored Cauliflower',
  'Earthly Selections: Grass Fed Ground Beef Mac and Cheese and Roasted tri colored Cauliflower',
  'Plant Inspired: Baked Vegan Pasta Casserole- Penne Pasta, Winter Veggies and Tofu',
  'Sandwich Favorite: Classic French Dip Sandwich with Melted Mozzarella with Beef Au Jus',
];
t('lunch: San Mateo main and soup together', () => assert.deepEqual(lunchSummary(SM), { main: 'Baked Vegetarian Pasta Casserole', soup: 'Creamy Split Pea with Ham' }));
t('lunch: soup keeps its full name', () => assert.equal(lunchSummary(SM).soup, 'Creamy Split Pea with Ham'));
t('lunch: main skips the vegetarian twin and side stations', () => assert.equal(lunchSummary(SM).main, 'Baked Vegetarian Pasta Casserole'));
t('lunch: Mac and Cheese is not cut in half', () => assert.equal(lunchSummary(HB).main, 'Grass Fed Ground Beef Mac and Cheese'));
t('lunch: no soup listed -> soup null', () => assert.equal(lunchSummary(HB).soup, null));
t('lunch: only side stations -> falls back to the first non-soup line', () => assert.equal(lunchSummary(['Sandwich Favorite: Turkey Club']).main, 'Turkey Club'));
t('lunch: empty and junk', () => { assert.deepEqual(lunchSummary([]), { main: null, soup: null }); assert.deepEqual(lunchSummary(undefined), { main: null, soup: null }); assert.deepEqual(lunchSummary(['', '  ']), { main: null, soup: null }); });
t('dish name: no station prefix', () => assert.equal(dishName('Orange Chicken, Steamed Rice and Veggies'), 'Orange Chicken'));

// ---- dates
t('days between', () => { assert.equal(daysBetween('2026-12-07', '2026-12-21'), 14); assert.equal(daysBetween('2026-12-31', '2027-01-01'), 1); });
t('day word', () => { assert.equal(dayWord('2026-12-07', '2026-12-07'), 'Today'); assert.equal(dayWord('2026-12-08', '2026-12-07'), 'Tomorrow'); assert.match(dayWord('2026-12-11', '2026-12-07'), /^Fri, Dec 11$/); });

// ---- games
const g = (date, start, summary, home = 'home') => ({ summary, event_date: date, end_date: date, kind: 'game', home_away: home, start_time: start, category: 'athletics', all_day: false });
const GAMES = [
  g('2026-12-07', '15:30', 'US Boys Soccer - Game Oakwood - Home'),
  g('2026-12-07', '16:00', 'US Girls Basketball - Game University Prep Academy - Home'),
  g('2026-12-07', '15:45', "MS (5th/6th - JVA) Girls' Soccer  - Game Castilleja School - Home"),
  g('2026-12-09', '16:00', "MS (7th/8th - VB) Boys' Basketball  - Game Menlo School - Home"),
  g('2026-12-08', '16:00', 'US Boys Basketball - Game Somewhere - Away', 'away'),
];
t('game: San Mateo gets the next Upper School home game', () => assert.equal(nextHomeGame(GAMES, 'san_mateo', '2026-12-07', '12:00').summary, 'US Boys Soccer - Game Oakwood - Home'));
t('game: a game that already started today is skipped', () => assert.equal(nextHomeGame(GAMES, 'san_mateo', '2026-12-07', '15:45').summary, 'US Girls Basketball - Game University Prep Academy - Home'));
t('game: Hillsborough gets the Middle School game, not the US one', () => assert.match(nextHomeGame(GAMES, 'hillsborough', '2026-12-07', '12:00').summary, /^MS/));
t('game: no campus -> soonest of all', () => assert.equal(nextHomeGame(GAMES, null, '2026-12-07', '12:00').summary, 'US Boys Soccer - Game Oakwood - Home'));
t('game: away games never count', () => assert.equal(nextHomeGame([g('2026-12-08', '16:00', 'US Boys Basketball - Game X - Away', 'away')], null, '2026-12-07', '09:00'), null));
t('game: campus with no games falls back to the other division rather than nothing', () => assert.ok(nextHomeGame([GAMES[3]], 'san_mateo', '2026-12-07', '09:00')));
t('game line', () => { assert.deepEqual(gameLine(GAMES[0]), { team: 'US Boys Soccer', opponent: 'Oakwood' }); assert.equal(gameLine(GAMES[2]).opponent, 'Castilleja School'); });

// ---- breaks
const nb = (summary, start, end, no = ['all']) => ({ summary, event_date: start, end_date: end, category: 'no_school', kind: 'event', no_classes: no, all_day: true });
const CAL = [
  nb('No Classes for LS/MS Students ONLY: LS & MS Admissions Event (All Day)', '2026-12-11', '2026-12-11', ['ls', 'ms']),
  nb('No Classes: Winter Break', '2026-12-21', '2026-12-25'),
  nb('No Classes: Winter Break', '2026-12-28', '2027-01-01'),
  nb('No School: Professional Development Day', '2027-01-04', '2027-01-04'),
  nb('No Classes: February Break', '2027-02-15', '2027-02-19'),
  nb('No School: Presidents\' Day', '2027-02-15', '2027-02-15'),
  nb('No School: Spring Break', '2027-03-29', '2027-04-02'),
];
t('break: the two Winter Break pieces merge into one', () => { const b = nextBreak(CAL, 'san_mateo', '2026-12-07'); assert.equal(b.name, 'Winter Break'); assert.equal(b.start, '2026-12-21'); assert.equal(b.end, '2027-01-01'); assert.equal(b.startsInDays, 14); });
t('break: a one-day admissions event is not a break', () => assert.notEqual(nextBreak(CAL, 'san_mateo', '2026-12-07').name, 'LS & MS Admissions Event (All Day)'));
t('break: during the break it is happening now', () => { const b = nextBreak(CAL, null, '2026-12-23'); assert.equal(b.ongoing, true); assert.equal(breakWhen(b), 'happening now'); });
t('break: after winter, February is next', () => assert.equal(nextBreak(CAL, 'hillsborough', '2027-01-10').name, 'February Break'));
t('break: nothing left -> null', () => assert.equal(nextBreak(CAL, null, '2027-06-01'), null));
t('break: wording', () => { assert.equal(breakWhen({ ongoing: false, startsInDays: 1 }), 'starts tomorrow'); assert.equal(breakWhen({ ongoing: false, startsInDays: 14 }), 'starts in 14 days'); });
t('range label', () => { assert.equal(rangeLabel('2026-12-21', '2027-01-01'), 'Dec 21 – Jan 1'); assert.equal(rangeLabel('2027-01-04', '2027-01-04'), 'Jan 4'); });

console.log(`today.test.mjs: ${passed} passed`);
