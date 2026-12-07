'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { CalendarDays, ChevronRight, Trophy, UtensilsCrossed } from 'lucide-react';
import { CalEvent, SCHOOL_TZ, nowLA, parseISO, iso } from '@/lib/calendar';
import { CAMPUSES, Campus } from '@/lib/chat';
import { track } from '@/lib/analytics';
import { Break, LunchSummary, breakWhen, dayWord, gameLine, lunchSummary, nextBreak, nextHomeGame, rangeLabel } from '@/lib/today';
import { timeLabel } from '@/lib/calendar';

/**
 * "Today at Nueva": the three things people ask most (lunch, the next home game, the next break) answered on the home screen itself, from the
 * same lunch menu and school calendar the assistant uses. Nothing is generated. Tapping a tile asks the full question in the chat.
 * Data is re-read when the day changes or the page comes back to the foreground, so a tab left open overnight never shows yesterday.
 */
interface LunchData { items?: string[]; available?: boolean; month_available?: boolean; month_label?: string; closed_reason?: string | null }
type Slot<T> = { state: 'loading' } | { state: 'error' } | { state: 'ok'; value: T };

const addDays = (d: string, n: number) => { const x = parseISO(d); x.setDate(x.getDate() + n); return iso(x); };
const lunchDay = (today: string) => { const w = parseISO(today).getDay(); return w === 6 ? addDays(today, 2) : w === 0 ? addDays(today, 1) : today; };   // weekends show Monday's menu
const hhmm = () => new Intl.DateTimeFormat('en-GB', { timeZone: SCHOOL_TZ, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(new Date());
const STALE_MS = 10 * 60_000;

async function getJson(url: string, signal: AbortSignal) {
  const r = await fetch(url, { signal });
  if (!r.ok) throw new Error(String(r.status));
  return r.json();
}

export function TodayRow({ campus, onCampus, onAsk, firstRun }: { campus: Campus | null; onCampus: (c: Campus) => void; onAsk: (q: string) => void; firstRun: boolean }) {
  const [today, setToday] = useState(() => nowLA().date);
  const [events, setEvents] = useState<Slot<CalEvent[]>>({ state: 'loading' });
  const [breaks, setBreaks] = useState<Slot<CalEvent[]>>({ state: 'loading' });
  const [lunch, setLunch] = useState<Record<Campus, Slot<LunchData>>>({ san_mateo: { state: 'loading' }, hillsborough: { state: 'loading' } });
  const [stamp, setStamp] = useState(0);
  const loadedAt = useRef(0);
  const viewed = useRef(false);

  // a new school day, or the page returning to the foreground after a while: read everything again
  useEffect(() => {
    const check = () => {
      if (document.visibilityState === 'hidden') return;
      const d = nowLA().date;
      if (d !== today) { setToday(d); return; }
      if (loadedAt.current && Date.now() - loadedAt.current > STALE_MS) setStamp((s) => s + 1);
    };
    const iv = setInterval(check, 60_000);
    document.addEventListener('visibilitychange', check);
    window.addEventListener('focus', check);
    return () => { clearInterval(iv); document.removeEventListener('visibilitychange', check); window.removeEventListener('focus', check); };
  }, [today]);

  useEffect(() => {
    const ac = new AbortController();
    loadedAt.current = Date.now();
    const keep = <T,>(prev: Slot<T>): Slot<T> => (prev.state === 'ok' ? prev : { state: 'loading' });   // a refresh keeps what is on screen
    setEvents(keep); setBreaks(keep);
    getJson(`/api/calendar?from=${today}&to=${addDays(today, 21)}&limit=500`, ac.signal).then((j) => setEvents({ state: 'ok', value: j?.events ?? [] })).catch((e) => { if (e?.name !== 'AbortError') setEvents((p) => (p.state === 'ok' ? p : { state: 'error' })); });
    getJson(`/api/calendar?from=${today}&to=${addDays(today, 200)}&category=no_school&limit=300`, ac.signal).then((j) => setBreaks({ state: 'ok', value: j?.events ?? [] })).catch((e) => { if (e?.name !== 'AbortError') setBreaks((p) => (p.state === 'ok' ? p : { state: 'error' })); });
    return () => ac.abort();
  }, [today, stamp]);

  useEffect(() => {
    const ac = new AbortController();
    const wanted: Campus[] = campus ? [campus] : ['san_mateo', 'hillsborough'];
    for (const c of wanted) {
      getJson(`/api/lunch?campus=${c}&date=${lunchDay(today)}`, ac.signal).then((j) => setLunch((p) => ({ ...p, [c]: j && !j.error ? { state: 'ok', value: j } : { state: 'error' } })))
        .catch((e) => { if (e?.name !== 'AbortError') setLunch((p) => ({ ...p, [c]: p[c].state === 'ok' ? p[c] : { state: 'error' } })); });
    }
    return () => ac.abort();
  }, [today, campus, stamp]);

  // one "the row was shown with data" event per page load, so the funnel can tell people who saw answers from people who saw a spinner
  useEffect(() => {
    if (viewed.current) return;
    const settled = [events, breaks, lunch.san_mateo, lunch.hillsborough].every((s) => s.state !== 'loading') || (campus && [events, breaks, lunch[campus]].every((s) => s.state !== 'loading'));
    if (!settled) return;
    viewed.current = true;
    const ok = (s: Slot<unknown>) => s.state === 'ok';
    track('today_view', { lunch: ok(lunch[campus ?? 'san_mateo']), game: ok(events), brk: ok(breaks), campus: !!campus, first_run: firstRun });
  }, [events, breaks, lunch, campus, firstRun]);

  const click = useCallback((tile: string, q: string) => { track('today_click', { tile, campus: !!campus, first_run: firstRun }); onAsk(q); }, [campus, firstRun, onAsk]);

  const game = events.state === 'ok' ? nextHomeGame(events.value, campus, today, hhmm()) : null;
  const brk: Break | null = breaks.state === 'ok' ? nextBreak(breaks.value, campus, today) : null;

  const tile = 'surface shadow-soft group flex w-full flex-col gap-1.5 rounded-2xl p-3 text-left transition hover:-translate-y-0.5 hover:shadow-lift sm:p-3.5';
  const wide = 'col-span-2 sm:col-span-1';
  const label = 'text-[11px] font-bold uppercase tracking-wider';
  const chip = (cls: string) => `grid h-7 w-7 shrink-0 place-items-center rounded-full ${cls}`;
  const shimmer = <span className="block space-y-1.5" aria-busy><span className="shimmer block h-3.5 w-4/5 rounded-full" /><span className="shimmer block h-3 w-1/2 rounded-full" /></span>;
  const go = <ChevronRight className="ml-auto h-4 w-4 shrink-0 text-brand-300 transition group-hover:translate-x-0.5 group-hover:text-brand-600" aria-hidden />;
  const lunchLabel = lunchDay(today) !== today ? `Lunch · ${dayWord(lunchDay(today), today)}` : 'Lunch today';

  const lunchLine = (s: Slot<LunchData>): { head: string; sub?: string } => {
    if (s.state !== 'ok') return { head: s.state === 'error' ? 'Menu unavailable right now' : '' };
    const d = s.value;
    if (d.available && d.items?.length) {
      const l: LunchSummary = lunchSummary(d.items);
      return { head: l.main ?? 'See the full menu', sub: l.soup ? `Soup: ${l.soup}` : undefined };
    }
    return { head: d.closed_reason || (d.month_available === false ? `The ${d.month_label ?? 'new'} menu isn’t posted yet` : 'No menu listed') };
  };

  return (
    <section aria-label="Today at Nueva" className="animate-rise mt-5" style={{ animationDelay: '90ms' }}>
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
        {/* lunch: one campus when known, otherwise both, each one a tap that saves the choice */}
        {campus ? (
          <button type="button" onClick={() => click('lunch', 'What’s for lunch today?')} className={`${tile} ${wide}`}>
            <span className="flex items-center gap-2"><span className={chip('bg-amber-100 text-amber-800')}><UtensilsCrossed className="h-3.5 w-3.5" aria-hidden /></span><span className={`${label} text-amber-800`}>{lunchLabel} · {CAMPUSES.find((c) => c.id === campus)?.label}</span>{go}</span>
            {lunch[campus].state === 'loading' ? shimmer : (() => { const l = lunchLine(lunch[campus]); return <><span className="wrap-any text-[15px] font-semibold leading-snug">{l.head}</span>{l.sub && <span className="ink-2 text-xs">{l.sub}</span>}</>; })()}
          </button>
        ) : (
          <div className={`${tile} ${wide} cursor-default hover:translate-y-0 hover:shadow-soft`}>
            <span className="flex items-center gap-2"><span className={chip('bg-amber-100 text-amber-800')}><UtensilsCrossed className="h-3.5 w-3.5" aria-hidden /></span><span className={`${label} text-amber-800`}>{lunchLabel}</span></span>
            {CAMPUSES.map((c) => {
              const s = lunch[c.id];
              const l = lunchLine(s);
              return (
                <button key={c.id} type="button" onClick={() => { track('today_campus', { campus: c.id, from: 'tile' }); track('today_click', { tile: 'lunch', campus: false, first_run: firstRun }); onCampus(c.id); }}
                        className="tap-h -mx-1.5 rounded-xl px-1.5 py-0.5 text-left transition hover:bg-amber-50" aria-label={`${c.label} lunch: ${l.head || 'loading'}${l.sub ? `, ${l.sub}` : ''}. Choose ${c.label} as my campus`}>
                  <span className="ink-2 block text-[11px] font-semibold">{c.label}</span>
                  {s.state === 'loading' ? <span className="shimmer mt-1 block h-3.5 w-4/5 rounded-full" aria-busy /> : <><span className="wrap-any block text-sm font-semibold leading-snug">{l.head}</span>{l.sub && <span className="ink-2 block text-xs leading-snug">{l.sub}</span>}</>}
                </button>
              );
            })}
            <span className="ink-2 text-[11px] leading-snug">Tap your campus to keep it. Used only for lunch and games, stays on this device.</span>
          </div>
        )}

        <button type="button" onClick={() => click('game', 'When is the next home game?')} className={tile}>
          <span className="flex items-center gap-2"><span className={chip('bg-teal-100 text-teal-700')}><Trophy className="h-3.5 w-3.5" aria-hidden /></span><span className={`${label} text-teal-700`}>Next home game</span>{go}</span>
          {events.state === 'loading' ? shimmer : game ? (() => { const g = gameLine(game); return (
            <><span className="wrap-any text-sm font-semibold leading-snug sm:text-[15px]">{g.team}{g.opponent ? ` vs ${g.opponent}` : ''}</span>
              <span className="ink-2 text-xs">{dayWord(game.event_date, today)}{game.start_time ? ` · ${timeLabel(game)}` : ''}</span></>); })()
            : <span className="ink-2 text-sm">{events.state === 'error' ? 'Schedule unavailable right now' : 'No home games in the next three weeks'}</span>}
        </button>

        <button type="button" onClick={() => click('break', 'When is the next school break?')} className={tile}>
          <span className="flex items-center gap-2"><span className={chip('bg-sky-100 text-sky-700')}><CalendarDays className="h-3.5 w-3.5" aria-hidden /></span><span className={`${label} text-sky-700`}>Next break</span>{go}</span>
          {breaks.state === 'loading' ? shimmer : brk ? (
            <><span className="wrap-any text-[15px] font-semibold leading-snug">{brk.name}</span>
              <span className="ink-2 text-xs">{rangeLabel(brk.start, brk.end)} · {breakWhen(brk)}</span></>)
            : <span className="ink-2 text-sm">{breaks.state === 'error' ? 'Calendar unavailable right now' : 'No more breaks on the calendar'}</span>}
        </button>
      </div>
    </section>
  );
}
