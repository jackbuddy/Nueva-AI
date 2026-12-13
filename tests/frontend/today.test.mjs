// Unit tests for lib/today.ts (the lunch card in Happening: main dish and soup). `node tests/frontend/today.test.mjs`. Fixtures are real menu lines from December 2026.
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
const { dishName, lunchSummary } = await import('../../lib/today.ts');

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
t('dish name: a dash with no space separates too', () => assert.equal(dishName('Superfood Tossed: Vegetarian Caprese Salad-Organic Little Gem Lettuce'), 'Vegetarian Caprese Salad'));
t('dish name: hyphens inside a name are kept', () => { assert.equal(dishName('Asian Inspired: Veggie Stir-fry with Rice'), 'Veggie Stir-fry'); assert.equal(dishName('Gluten-free Pasta, Marinara'), 'Gluten-free Pasta'); });
t('dish name: no station prefix', () => assert.equal(dishName('Orange Chicken, Steamed Rice and Veggies'), 'Orange Chicken'));

console.log(`today.test.mjs: ${passed} passed`);
