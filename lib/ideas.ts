import { lunchQuestion } from './starters';

/** Real questions the assistant answers well, grouped for the "What can I ask?" sheet. Policy, courses and breaks live here rather than on the home screen. */
export interface IdeaGroup { id: string; label: string; prompts: string[] }

export const IDEAS: IdeaGroup[] = [
  { id: 'today', label: 'Today', prompts: ['What’s for lunch today?', 'What games are today?', 'Is there school tomorrow?', 'What kind of day is it today?', 'What’s happening on campus this week?'] },
  { id: 'sports', label: 'Sports', prompts: ['What games are this week?', 'When is the next home game?', 'What’s the Varsity Boys Basketball schedule?', 'When does girls basketball play at home?', 'Are there any away games this week?'] },
  { id: 'clubs', label: 'Clubs', prompts: ['What clubs meet today?', 'What clubs meet at lunch?', 'How do I start a club?', 'Which clubs are about coding or robotics?'] },
  { id: 'lunch', label: 'Lunch', prompts: ['What’s for lunch tomorrow?', 'What’s for lunch at San Mateo?', 'What’s for lunch at Hillsborough?', 'What’s for lunch on Friday?', 'How many people are in the lunch line?'] },
  { id: 'calendar', label: 'Calendar & days', prompts: ['When is the next no-school day?', 'When is Thanksgiving break?', 'When is winter break?', 'Is tomorrow an A day or a B day?', "What does an A' day mean?", 'When are the next PD days?'] },
  { id: 'classes', label: 'Classes & teachers', prompts: ['Does Mara Ballmer teach Biology?', 'Who teaches Math 3?', 'What does Max Cowan teach?', 'Who teaches Physics?', 'Where do I find course offerings?'] },
  { id: 'handbook', label: 'Handbook & policies', prompts: ['What’s the dress code?', 'What’s the attendance policy?', 'What’s the phone policy?', 'What are the graduation requirements?'] },
  { id: 'resources', label: 'Resources', prompts: ['How do I book a campus tour?', 'Where can I find the student handbook?', 'Where do I find course offerings?'] },
];

export type IdeaRole = 'student' | 'parent' | 'staff' | null;
export interface RightNow { label: string; group: string }

const dow = (iso: string) => new Date(Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10))).getUTCDay();

/**
 * A few questions that make sense at this moment (all phrasings the assistant answers well): the lunch that is still ahead, then what is on today,
 * then what is coming. San Mateo (Upper School) has A/B days; Hillsborough does not, so it is only offered there or when no campus is chosen.
 */
export function rightNow(todayIso: string, hour: number, campus: 'san_mateo' | 'hillsborough' | null): RightNow[] {
  const d = dow(todayIso);
  const weekend = d === 0 || d === 6;
  const late = hour >= 14;
  const out: RightNow[] = [{ label: lunchQuestion(todayIso, hour), group: 'lunch' }];
  if (weekend || (d === 5 && late)) {
    out.push({ label: 'What games are this week?', group: 'sports' }, { label: 'What’s happening on campus this week?', group: 'today' }, { label: 'When is the next no-school day?', group: 'calendar' });
  } else if (late) {
    out.push({ label: 'Is there school tomorrow?', group: 'today' });
    if (campus !== 'hillsborough') out.push({ label: 'Is tomorrow an A day or a B day?', group: 'calendar' });
    out.push({ label: 'What’s happening on campus this week?', group: 'today' });
  } else {
    out.push({ label: 'What games are today?', group: 'sports' }, { label: 'What clubs meet today?', group: 'clubs' });
    out.push(campus === 'hillsborough' ? { label: 'What’s happening on campus this week?', group: 'today' } : { label: 'What kind of day is it today?', group: 'today' });
  }
  return out.slice(0, 4);
}

/** Topic order for the browse grid: what each kind of visitor reaches for first. The rest keep their usual order. */
const ROLE_FIRST: Record<string, string[]> = {
  student: ['lunch', 'sports', 'clubs', 'calendar'],
  parent: ['calendar', 'handbook', 'resources', 'lunch'],
  staff: ['calendar', 'classes', 'handbook', 'today'],
};
export function orderGroups(role: IdeaRole): IdeaGroup[] {
  const first = (role && ROLE_FIRST[role]) || [];
  const rank = (g: IdeaGroup) => { const i = first.indexOf(g.id); return i < 0 ? first.length + IDEAS.indexOf(g) : i; };
  return [...IDEAS].sort((a, b) => rank(a) - rank(b));
}

const fold = (s: string) => s.toLowerCase().replace(/[’']/g, '').replace(/[^a-z0-9 ]+/g, ' ').replace(/\s+/g, ' ').trim();

/** Search every idea: each typed word must begin a word in the question or its topic name. Best matches (earlier, in a topic named like the query) first. */
export function searchIdeas(query: string, limit = 8): { prompt: string; group: string }[] {
  const toks = fold(query).split(' ').filter(Boolean);
  if (!toks.length) return [];
  const seen = new Set<string>();
  const hits: { prompt: string; group: string; score: number }[] = [];
  for (const g of IDEAS) {
    for (const p of g.prompts) {
      const key = fold(p);
      if (seen.has(key)) continue;
      const words = (key + ' ' + fold(g.label)).split(' ');
      if (!toks.every((t) => words.some((w) => w.startsWith(t)))) continue;
      seen.add(key);
      const first = key.split(' ').findIndex((w) => w.startsWith(toks[0]));
      hits.push({ prompt: p, group: g.id, score: (first < 0 ? 20 : first) + (key.startsWith(toks.join(' ')) ? -5 : 0) });
    }
  }
  return hits.sort((a, b) => a.score - b.score).slice(0, limit).map(({ prompt, group }) => ({ prompt, group }));
}

/** Real example questions that rotate in the empty composer. Short enough for a phone. */
export const PLACEHOLDERS = [
  'Ask about lunch, games, clubs…',
  'What’s for lunch tomorrow?',
  'Is there a home game this week?',
  'Which clubs meet today?',
  'Who teaches Physics?',
  'When is the next no-school day?',
  'What’s the dress code?',
  'How do I book a campus tour?',
];
