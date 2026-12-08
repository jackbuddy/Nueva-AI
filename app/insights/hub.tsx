'use client';

import { Card, Delta, Dot, fmtInt, fmtMs, fmtPct, fmtTok, Group, Kpi, Lines, Meter, Pill, PAL, useApi } from './ui';
import { rangeLabel, type Ctx } from './sections';
import { OPEN_KEY } from './watch';
import { attentionItems } from './availability';
import { ChainStrip, STATUS } from './models';

/* eslint-disable @typescript-eslint/no-explicit-any */
// The Overview: AI health first (can people get answers, how much model capacity is left), then how Nueva AI is being used, then anything that needs a look.

type Item = { tone: 'bad' | 'warn' | 'info' | 'good'; title: string; detail?: string; tab?: string; cta?: string };
const TONE_BAR: Record<string, string> = { bad: 'border-rose-500', warn: 'border-amber-500', info: 'border-brand-700', good: 'border-emerald-500' };

const Link = ({ go, to, children }: { go?: (t: string) => void; to: string; children: React.ReactNode }) =>
  go ? <button type="button" onClick={() => go(to)} className="tap-box rounded-lg px-2 py-1 text-xs font-semibold text-brand-800 underline-offset-2 hover:underline">{children} →</button> : null;

export function Hub(ctx: Ctx) {
  const { m, api, days, aud, go } = ctx;
  const md = useApi<any>(api, '/api/metrics/models');
  const watch = useApi<any>(api, '/api/metrics/watch?days=7', 60_000);
  const flaggedQ = useApi<any>(api, `/api/metrics/flagged?days=${days}&aud=${aud}`, 60_000);
  const flagged: number | null = flaggedQ.data ? flaggedQ.data.total_main ?? 0 : null;
  const w = watch.data;

  const c = m.kpis.cur, p = m.kpis.prev;
  const av = m.availability;
  const d = md.data;
  const browsers: any[] = w?.browsers ?? [];
  const high = browsers.filter((b) => b.level === 'high' && !(b.wall && b.wall.state !== 'ok'));
  const wallAll: any[] = [...browsers.map((b) => b.wall).filter(Boolean), ...(w?.wall_only ?? [])];
  const paused = wallAll.filter((x) => x.state === 'timeout').length;
  const banned = wallAll.filter((x) => x.state === 'ban').length;
  const waiting = wallAll.filter((x) => x.notice_pending).length;
  const reserve = w?.quota && w.quota.pool_pct >= w.quota.reserve_at;
  const tight = d?.capacity?.length ? [...d.capacity].sort((a: any, b: any) => (b.pct ?? 0) - (a.pct ?? 0))[0] : null;
  const degradedRate = c.chats ? c.degraded / c.chats : 0;

  const items: Item[] = [];
  for (const x of attentionItems(m)) items.push({ ...x, tab: 'models', cta: 'Open Models' });
  if (tight && (tight.pct ?? 0) >= 0.8) items.push({ tone: 'warn', title: `${tight.model} is at ${fmtPct(tight.pct)} of its daily token limit`, detail: tight.exhaust_eta ? 'At the last hour’s pace it runs out within 24 hours.' : undefined, tab: 'models', cta: 'Open Models' });
  if (reserve) items.push({ tone: 'warn', title: 'Reserve mode is on', detail: 'Capacity is nearly used, so only light users in good standing get model answers.', tab: 'safety', cta: 'Open Safety' });
  if (high.length) items.push({ tone: 'warn', title: `${high.length} browser${high.length === 1 ? '' : 's'} on high watch, no action taken yet`, detail: high.slice(0, 3).map((b) => `${b.id} (${fmtInt(b.questions)} questions)`).join(' · '), tab: 'safety', cta: 'Review' });
  if (flagged) items.push({ tone: 'warn', title: `${flagged} answer${flagged === 1 ? '' : 's'} flagged or rated down`, tab: 'questions:quality', cta: 'Review answers' });
  if (c.chats >= 20 && degradedRate >= 0.1) items.push({ tone: 'warn', title: `${fmtPct(degradedRate)} of answers in this range were fallback answers`, detail: 'No model was available, so a facts-and-links reply was shown.', tab: 'models:fallbacks', cta: 'See why' });
  if (c.sent >= 10 && (c.error_rate ?? 0) >= 0.05) items.push({ tone: 'warn', title: `${fmtPct(c.error_rate)} of questions ended in an error on screen`, tab: 'questions', cta: 'Open Activity' });
  if (paused || banned) items.push({ tone: 'info', title: `${banned} banned, ${paused} paused right now`, tab: 'safety', cta: 'Open Safety' });
  if (waiting) items.push({ tone: 'info', title: `${waiting} wall message${waiting === 1 ? '' : 's'} waiting`, detail: 'Shown when the person next sends a message.', tab: 'safety' });
  if (watch.err) items.push({ tone: 'info', title: 'The watch list could not be loaded', detail: 'Everything else on this page is current.' });
  const urgent = items.filter((x) => x.tone === 'bad');          // only 'people are getting fallback answers right now' earns the top of the page
  const rest = items.filter((x) => x.tone !== 'bad');
  const open = (t?: string) => t && go?.(t);

  const avLevel = av?.level === 'ok' ? 'good' : av?.level === 'bad' ? 'bad' : 'warn';
  const series = m.series as any[];
  return (
    <div className="space-y-6">
      {urgent.length > 0 && (
        <ul className="space-y-2" aria-label="Urgent">
          {urgent.map((it, i) => (
            <li key={i} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border-l-4 border-rose-500 bg-rose-500/10 px-3 py-2">
              <p className="text-sm"><b>{it.title}</b>{it.detail && <span className="ink-2"> · {it.detail}</span>}</p>
              {it.tab && <button type="button" onClick={() => open(it.tab)} className="tap-box rounded-lg bg-brand-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-brand-700">{it.cta ?? 'Open'} →</button>}
            </li>
          ))}
        </ul>
      )}

      <Group title="AI health" sub="Can people get real answers, and how much model capacity is left. Rolling 24 hours, every audience." right={<Link go={go} to="models">All model details</Link>}>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Kpi label="Got a real answer, 24h" value={av?.last_24h?.availability == null ? '—' : fmtPct(av.last_24h.availability)} help="Of questions that needed a model, the share a model or provider answered (not the facts-and-links fallback)."
            sub={av ? <><Pill tone={avLevel}>{av.level === 'ok' ? 'everyone got an answer' : av.level === 'bad' ? 'fallbacks right now' : `${av.last_24h.degraded} fallbacks today`}</Pill> · 7 days {fmtPct(av.last_7d.availability)}</> : undefined} />
          <Kpi label="Groq free plan used, 24h" value={d ? fmtPct(d.summary.groq_pct) : '…'} sub={d ? `${fmtTok(d.summary.groq_tokens_24h)} of ${fmtTok(d.summary.groq_cap_24h)} tokens` : 'loading'} help="Tokens this site logged against the free models' combined daily limits." />
          <Kpi label="Tightest model" value={tight ? fmtPct(tight.pct) : '…'} sub={tight ? <span className="wrap-any">{tight.model}{tight.relief_80 ? ' · easing soon' : ''}</span> : 'loading'} help="The model closest to its own daily limit. Each model has a separate limit." />
          <Kpi label="Answers moved to a backup" value={d ? fmtPct(d.summary.fallback_share_7d) : '…'} sub={d ? `last 7 days · ${fmtInt(d.summary.cutoffs_24h)} cut-offs in 24h` : 'loading'} help="Share of model answers not written by the first-choice model, because it was limited, resting or failing." />
        </div>
        <Card title="Model capacity right now" right={<Link go={go} to="models">Capacity</Link>}>
          {!d ? <div className="shimmer h-24 rounded-xl" aria-busy="true" /> : (
            <>
              <ChainStrip capacity={d.capacity} providers={d.providers} />
              <ul className="mt-4 grid gap-x-6 gap-y-3 md:grid-cols-2">
                {d.capacity.filter((x: any) => x.in_chain).map((x: any) => (
                  <li key={x.model}>
                    <div className="mb-1 flex items-baseline justify-between gap-2 text-sm"><span className="flex min-w-0 items-center gap-1.5"><Dot tone={(STATUS[x.status] ?? STATUS.ok).tone} /><span className="wrap-any font-semibold">{x.model}</span></span>
                      <span className="shrink-0 tabular-nums">{fmtPct(x.pct)} <span className="ink-2 text-xs">{fmtTok(x.tokens_24h)}/{fmtTok(x.cap)}</span></span></div>
                    <Meter value={x.tokens_24h} max={x.cap} label={`${x.model} daily tokens used`} />
                    <p className="ink-2 mt-0.5 text-xs">{x.answers_left == null ? 'no answers yet today' : `about ${fmtInt(x.answers_left)} answers left`}{x.cutoffs_24h ? ` · ${x.cutoffs_24h} cut-offs` : ''}{x.status === 'resting' ? ` · resting ${Math.ceil(x.resting_s / 60)} min` : ''}</p>
                  </li>
                ))}
                {d.providers.map((x: any) => (
                  <li key={x.label}>
                    <div className="mb-1 flex items-baseline justify-between gap-2 text-sm"><span className="flex items-center gap-1.5"><Dot tone={(STATUS[x.status] ?? STATUS.ok).tone} /><span className="font-semibold">{x.title}</span> <span className="ink-2 text-xs">backup</span></span>
                      <span className="tabular-nums">{fmtPct(x.pct)} <span className="ink-2 text-xs">{fmtInt(x.used_24h)}/{fmtInt(x.daily_cap)} calls</span></span></div>
                    <Meter value={x.used_24h} max={x.daily_cap || 1} label={`${x.title} calls used`} />
                  </li>
                ))}
              </ul>
            </>
          )}
          {av?.hours?.length > 0 && (
            <div className="mt-4">
              <p className="ink-2 mb-1 text-xs">Questions that needed a model, per hour (24h); red = fallback answers</p>
              <div className="flex h-8 items-end gap-0.5" role="img" aria-label={`Per hour: ${av.hours.map((h: any) => `${h.needed} needed, ${h.degraded} fallback`).join('; ')}`}>
                {(() => { const mx = Math.max(1, ...av.hours.map((h: any) => h.needed)); return av.hours.map((h: any, i: number) => (
                  <div key={i} className="flex flex-1 flex-col justify-end" title={`${h.needed} questions, ${h.degraded} fallbacks`}>
                    {h.degraded > 0 && <div className="rounded-t-sm bg-rose-500" style={{ height: `${(h.degraded / mx) * 32}px` }} />}
                    <div className={`${h.degraded ? '' : 'rounded-t-sm'} bg-brand-300`} style={{ height: `${((h.needed - h.degraded) / mx) * 32}px` }} />
                  </div>)); })()}
              </div>
            </div>
          )}
        </Card>
      </Group>

      <Group title="Usage" sub={`Last ${rangeLabel(days)}, compared with the ${rangeLabel(days)} before.`} right={<span className="flex gap-1"><Link go={go} to="users">Users</Link><Link go={go} to="questions">Questions</Link></span>}>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Kpi label="Active users" value={fmtInt(c.active)} delta={<Delta cur={c.active} prev={p?.active} />} sub={`${fmtInt(c.new)} new · ${fmtInt(c.returning)} returning`} spark={series.map((s) => s.active)} sparkLabel="Active users" help="Browsers that did something (asked, tapped, opened a link), not just loaded the page." />
          <Kpi label="Questions answered" value={fmtInt(c.chats)} delta={<Delta cur={c.chats} prev={p?.chats} />} sub={`${fmtInt(c.askers)} people asked · ${c.q_per_asker ?? '—'} each`} spark={series.map((s) => s.chats)} sparkLabel="Questions" />
          <Kpi label="Answered well" value={fmtPct(c.well_rate)} delta={<Delta cur={c.well_rate} prev={p?.well_rate} rate />} sub={`helpful ${fmtPct(c.helpful)} (${c.up} up · ${c.down} down)`} help="Not a fallback, had sources, did not say 'not found'. An automatic proxy; thumbs are what people said." />
          <Kpi label="Answer on screen (median)" value={fmtMs(c.p50_seen ?? c.p50_total)} delta={<Delta cur={c.p50_seen} prev={p?.p50_seen} better="down" />} sub={`first words ${fmtMs(c.p50_first_seen)} · delivered ${fmtPct(c.delivery_rate)}`} spark={series.map((s) => s.seen_p50)} sparkLabel="Median time on screen" help="Measured in the visitor's browser: time until the full answer finished showing. Delivered = questions sent that rendered an answer." />
        </div>
        <Card title={`Questions and active users per ${m.meta.granularity}`}>
          <Lines title="Questions and active users" labels={series.map((s) => s.label)} series={[{ name: 'Questions', values: series.map((s) => s.chats), color: PAL[0] }, { name: 'Active users', values: series.map((s) => s.active), color: PAL[1] }, { name: 'Fallback answers', values: series.map((s) => s.degraded), color: '#b5607a', dashed: true }]} />
        </Card>
      </Group>

      <Group title="Alerts and notes" right={<Link go={go} to="safety">Safety</Link>}>
        <Card title={rest.length ? `${rest.length} to look at` : 'Nothing else needs attention'}>
          {!rest.length ? <p className="ink-2 text-sm">No limits close to full, nobody on high watch, no answers waiting for review.</p> : (
            <ul className="space-y-1.5">
              {rest.map((it, i) => (
                <li key={i} className={`flex flex-wrap items-center justify-between gap-2 border-l-4 py-1 pl-3 ${TONE_BAR[it.tone]}`}>
                  <p className="min-w-0 text-sm"><span className="font-semibold">{it.title}</span>{it.detail && <span className="ink-2 text-xs"> · {it.detail}</span>}</p>
                  {it.tab && go && <button type="button" onClick={() => open(it.tab)} className="tap-box rounded-lg px-2 py-1 text-xs font-semibold text-brand-800 hover:bg-[var(--surface-2)]">{it.cta ?? 'Open'} →</button>}
                </li>
              ))}
            </ul>
          )}
          {browsers.length > 0 && (
            <details className="mt-3">
              <summary className="cursor-pointer text-xs font-semibold">Browsers worth a look this week ({browsers.length}){w?.quota ? ` · capacity used ${fmtPct(w.quota.pool_pct)}` : ''}</summary>
              <ul className="mt-2 space-y-1.5">
                {browsers.slice(0, 5).map((b) => (
                  <li key={b.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
                    <span className="min-w-0"><Pill tone={b.level === 'high' ? 'bad' : b.level === 'watch' ? 'warn' : 'info'}>{b.level}</Pill> {b.name && <strong>{b.name} </strong>}<span className="ink-2 text-xs">{fmtInt(b.questions)} questions · {fmtInt(b.tokens)} tokens · score {b.score}</span></span>
                    {go && <button type="button" onClick={() => { try { sessionStorage.setItem(OPEN_KEY, b.id); } catch {} go('safety'); }} className="tap-box rounded-lg px-2 py-1 text-xs font-semibold text-brand-800 hover:bg-[var(--surface-2)]">History →</button>}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </Card>
      </Group>
    </div>
  );
}
