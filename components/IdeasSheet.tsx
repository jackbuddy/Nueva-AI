'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, BookOpen, CalendarDays, ChevronRight, Clock, GraduationCap, Link2, Search, Star, Sun, Trophy, UtensilsCrossed, Users, X, History, Sparkles } from 'lucide-react';
import { IDEAS, orderGroups, rightNow, searchIdeas, type IdeaRole } from '@/lib/ideas';
import { nowLA } from '@/lib/calendar';
import { getSaved, recents, toggleSaved } from '@/lib/visit';

const ICON: Record<string, typeof Sun> = { today: Sun, sports: Trophy, clubs: Users, lunch: UtensilsCrossed, calendar: CalendarDays, classes: GraduationCap, handbook: BookOpen, resources: Link2 };
/** Same colors as the home-screen pills for lunch, games and calendar; the rest stay in the brand blue. */
const TONE: Record<string, string> = { lunch: 'bg-amber-100 text-amber-800', sports: 'bg-teal-100 text-teal-800', calendar: 'bg-violet-100 text-violet-800' };
const tone = (id: string) => TONE[id] ?? 'bg-brand-100 text-brand-800';
const label = (id: string) => IDEAS.find((g) => g.id === id)?.label ?? id;

/**
 * "What can I ask?": search, what fits right now, your saved and recent questions, then every topic. A bottom sheet on phones, a centered panel on larger screens.
 * Every row is a real question: tapping asks it. The typed search can also be asked as it is.
 */
export function IdeasSheet({ open, onClose, onPick, onNavigate, role, campus }: {
  open: boolean; onClose: () => void; onPick: (q: string, category: string) => void; onNavigate: (to: 'calendar' | 'resources') => void;
  role: IdeaRole; campus: 'san_mateo' | 'hillsborough' | null;
}) {
  const [view, setView] = useState<string | null>(null);     // null = home, else a topic id
  const [query, setQuery] = useState('');
  const [saved, setSaved] = useState<string[]>([]);
  const [recent, setRecent] = useState<string[]>([]);
  const panel = useRef<HTMLDivElement>(null);
  const closeBtn = useRef<HTMLButtonElement>(null);
  const body = useRef<HTMLDivElement>(null);

  useEffect(() => { if (open) { setView(null); setQuery(''); setSaved(getSaved()); setRecent(recents().slice(0, 3)); } }, [open]);
  useEffect(() => { body.current?.scrollTo({ top: 0 }); }, [view, query === '']);

  useEffect(() => {
    if (!open) return;
    const opener = document.activeElement as HTMLElement | null;
    closeBtn.current?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); onClose(); return; }
      if (e.key !== 'Tab' || !panel.current) return;
      const f = [...panel.current.querySelectorAll<HTMLElement>('button, input')].filter((b) => !b.hasAttribute('disabled'));
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    };
    document.addEventListener('keydown', key);
    return () => { document.removeEventListener('keydown', key); opener?.focus?.(); };
  }, [open, onClose]);

  const groups = useMemo(() => orderGroups(role), [role]);
  const now = useMemo(() => (open ? rightNow(nowLA().date, nowLA().hour, campus) : []), [open, campus]);
  const results = useMemo(() => searchIdeas(query), [query]);
  if (!open) return null;

  const q = query.trim();
  const group = view ? IDEAS.find((g) => g.id === view) : null;
  const star = (p: string) => { toggleSaved(p); setSaved([...getSaved()]); };   // the side effect stays out of the state updater (strict mode runs updaters twice)

  const row = (p: string, cat: string, icon?: React.ReactNode) => (
    <li key={cat + p} className="flex items-center gap-1">
      <button type="button" onClick={() => onPick(p, label(cat))}
              className="tap-h wrap-any flex min-w-0 flex-1 items-center gap-3 rounded-2xl px-3 py-2.5 text-left text-[15px] font-medium text-brand-900 transition hover:bg-brand-50">
        {icon}<span className="min-w-0">{p}</span>
      </button>
      <button type="button" onClick={() => star(p)} aria-pressed={saved.includes(p)} aria-label={saved.includes(p) ? `Remove “${p}” from saved` : `Save “${p}”`}
              className="tap-box h-11 w-11 shrink-0 rounded-full text-brand-500 transition hover:bg-brand-50">
        <Star className={`h-4 w-4 ${saved.includes(p) ? 'fill-amber-400 text-amber-500' : ''}`} aria-hidden />
      </button>
    </li>
  );
  const chip = (id: string) => { const I = ICON[id] ?? Sparkles; return <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-full ${tone(id)}`}><I className="h-4 w-4" aria-hidden /></span>; };
  const head = (icon: React.ReactNode, text: string) => <h3 className="ink-2 flex items-center gap-1.5 px-3 pb-1 pt-3 text-[11px] font-bold uppercase tracking-wider">{icon}{text}</h3>;

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center sm:items-center sm:p-6">
      <div className="absolute inset-0 bg-brand-950/30" onClick={onClose} aria-hidden />
      <div ref={panel} role="dialog" aria-modal="true" aria-labelledby="ideas-title"
           className="surface shadow-lift animate-rise relative flex h-[min(40rem,88dvh)] w-full max-w-lg flex-col rounded-t-3xl bg-white sm:rounded-3xl">
        <div className="flex items-center justify-between gap-3 px-5 pb-2 pt-4">
          <div className="min-w-0">
            <h2 id="ideas-title" className="text-base font-bold text-brand-900">What can I ask?</h2>
            <p className="ink-2 text-xs">Tap one to ask it, star the ones you reuse, or search.</p>
          </div>
          <button ref={closeBtn} type="button" onClick={onClose} aria-label="Close ideas" className="tap-box h-11 w-11 shrink-0 rounded-full hover:bg-[var(--surface-2)]"><X className="h-4 w-4" aria-hidden /></button>
        </div>
        <div className="px-5 pb-2">
          <label className="surface-2 flex items-center gap-2 rounded-full px-3.5 py-2 focus-within:ring-2 focus-within:ring-brand-400/40">
            <Search className="ink-2 h-4 w-4 shrink-0" aria-hidden />
            <input value={query} onChange={(e) => setQuery(e.target.value)} maxLength={140} placeholder="Search ideas, or type a question" aria-label="Search ideas"
                   onKeyDown={(e) => { if (e.key === 'Enter' && q) { e.preventDefault(); onPick(q, 'Search'); } }}
                   className="min-w-0 flex-1 bg-transparent text-[15px] text-brand-900 outline-none focus-visible:!outline-none focus-visible:!shadow-none placeholder:text-[var(--ink-2)]" />
            {query && <button type="button" onClick={() => setQuery('')} aria-label="Clear search" className="ink-2 shrink-0"><X className="h-4 w-4" aria-hidden /></button>}
          </label>
        </div>

        <div ref={body} className="scroll-thin min-h-0 flex-1 overflow-y-auto px-2 pb-safe">
          {q ? (
            <ul aria-label="Search results">
              <li><button type="button" onClick={() => onPick(q, 'Search')} className="tap-h wrap-any flex w-full items-center gap-3 rounded-2xl bg-brand-50 px-3 py-2.5 text-left text-[15px] font-semibold text-brand-900 transition hover:bg-brand-100"><Search className="h-4 w-4 shrink-0" aria-hidden /><span className="min-w-0">Ask “{q}”</span></button></li>
              {results.map((r) => row(r.prompt, r.group, chip(r.group)))}
              {!results.length && <li className="ink-2 px-3 py-3 text-sm">No ready-made question matches. Ask it in your own words above.</li>}
            </ul>
          ) : group ? (
            <>
              <button type="button" onClick={() => setView(null)} className="tap-h ml-1 inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[13px] font-semibold text-brand-700 hover:bg-brand-50"><ArrowLeft className="h-4 w-4" aria-hidden />All topics</button>
              <ul aria-label={group.label}>{group.prompts.map((p) => row(p, group.id, chip(group.id)))}</ul>
            </>
          ) : (
            <>
              {head(<Clock className="h-3.5 w-3.5" aria-hidden />, 'Right now')}
              <ul aria-label="Right now">{now.map((r) => row(r.label, r.group, chip(r.group)))}</ul>
              {saved.length > 0 && (<>{head(<Star className="h-3.5 w-3.5" aria-hidden />, 'Saved')}<ul aria-label="Saved questions">{saved.map((p) => row(p, 'saved'))}</ul></>)}
              {recent.filter((p) => !saved.includes(p)).length > 0 && (<>{head(<History className="h-3.5 w-3.5" aria-hidden />, 'Recently asked')}<ul aria-label="Recently asked">{recent.filter((p) => !saved.includes(p)).map((p) => row(p, 'recent'))}</ul></>)}
              {head(<Sparkles className="h-3.5 w-3.5" aria-hidden />, 'Browse by topic')}
              <ul aria-label="Topics" className="grid grid-cols-2 gap-2 px-1 pb-2">
                {groups.map((g) => (
                  <li key={g.id}>
                    <button type="button" onClick={() => setView(g.id)} className="surface-2 tap-h flex w-full items-center gap-2.5 rounded-2xl px-3 py-2.5 text-left transition hover:bg-brand-100">
                      {chip(g.id)}
                      <span className="min-w-0 flex-1"><span className="block text-[13px] font-semibold leading-tight text-brand-900">{g.label}</span><span className="ink-2 block text-[11px]">{g.prompts.length} questions</span></span>
                      <ChevronRight className="ink-2 h-4 w-4 shrink-0" aria-hidden />
                    </button>
                  </li>
                ))}
              </ul>
              <div className="flex flex-wrap items-center justify-center gap-x-1 gap-y-0 border-t border-[var(--line)] px-2 py-2 text-[13px]">
                <span className="ink-2">Not a question?</span>
                <button type="button" onClick={() => onNavigate('calendar')} className="tap-h rounded-full px-2.5 py-1.5 font-semibold text-brand-600 hover:bg-brand-50">Open the calendar</button>
                <button type="button" onClick={() => onNavigate('resources')} className="tap-h rounded-full px-2.5 py-1.5 font-semibold text-brand-600 hover:bg-brand-50">Browse resources</button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
