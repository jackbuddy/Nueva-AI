'use client';

import { useCallback, useEffect, useState } from 'react';
import { Flagged } from './flagged';
import { Bars, Card, DataTable, Delta, Distribution, Dot, Empty, fmtInt, fmtMs, fmtPct, HBars, Heat, Kpi, Lines, Notice, pac, Pie, Pill, SimpleTable, Stacked, ago, PAL, type Tone } from './ui';

// The payload is built by insights.py; it is typed loosely here on purpose (the server owns the shape, empty states handle gaps).
/* eslint-disable @typescript-eslint/no-explicit-any */
export type M = any;
export type Api = (path: string, init?: RequestInit) => Promise<any>;
export interface Ctx { m: M; api: Api; days: number; aud: string; setAud: (a: string) => void; reload: () => void; go?: (tab: string) => void }

const RANGE_LABEL: Record<number, string> = { 1: '24 hours', 7: '7 days', 30: '30 days', 90: '90 days', 0: 'all time' };
export const rangeLabel = (d: number) => RANGE_LABEL[d] ?? `${d} days`;
const prevLabel = (m: M) => (m.kpis.prev ? undefined : 'all time has no previous period');
const seriesOf = (m: M, k: string): number[] => m.series.map((s: any) => s[k] ?? 0);
const barData = (m: M, k: string, noun: string) => m.series.map((s: any) => ({ label: s.label, value: s[k] ?? 0, tip: `${s.label}: ${s[k] ?? 0} ${noun}` }));
const DOW = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const HOURS = Array.from({ length: 24 }, (_, h) => (h === 0 ? '12a' : h < 12 ? `${h}a` : h === 12 ? '12p' : `${h - 12}p`));

// ------------------------------------------------------------------ Users → Overview
export function UsersOverview({ m, aud, days, setAud }: Ctx) {
  const c = m.kpis.cur, p = m.kpis.prev, a = m.adoption, r = m.retention;
  const small = m.meta.selector === 'users' && c.active < 10;
  const hidden = m.audiences.window;
  const hid = (['internal', 'test', 'bot'] as const).filter((k) => hidden[k]?.ids).map((k) => `${hidden[k].ids} ${k}`).join(', ');
  const labels = m.series.map((s: any) => s.label);
  return (
    <div className="space-y-4">
      {aud === 'users' && hid && <Notice>Showing real users only. Hidden in this range: {hid} browsers. <button className="font-semibold underline" onClick={() => setAud('all')}>Show everything</button></Notice>}
      {small && <Notice tone="warn">Very small numbers ({c.active} active in this range): treat percentages and trends as anecdotes, not signals.</Notice>}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Active users" value={fmtInt(c.active)} help="Browsers that did something (asked, tapped a tab, opened a link), not just loaded the page. One browser = one person, roughly: nobody logs in." delta={<Delta cur={c.active} prev={p?.active} label={prevLabel(m)} />} sub={`${fmtInt(c.visitors)} visitors incl. page-loads only`} spark={seriesOf(m, 'active')} sparkLabel="Active users per bucket" />
        <Kpi label="New / returning" value={`${fmtInt(c.new)} / ${fmtInt(c.returning)}`} help="New = this browser's first-ever event is inside the range (checked against the whole history). Returning = seen before the range started." delta={<Delta cur={c.returning} prev={p?.returning} label={prevLabel(m)} />} sub="delta is returning users" spark={seriesOf(m, 'returning')} sparkLabel="Returning visitors per bucket" />
        <Kpi label="Daily / weekly / monthly" value={`${fmtInt(a.dau_today)} / ${fmtInt(a.wau)} / ${fmtInt(a.mau)}`} help={`Visitors today, in the last 7 days and in the last 30 days (${a.basis}). Always anchored to today, whatever range is selected.`} sub={`7-day daily average ${a.dau_avg_7 ?? '—'} · stickiness ${fmtPct(a.stickiness_wau)}`} small />
        <Kpi label="Came back within 7 days" value={fmtPct(r.ret7.rate)} help="Of browsers old enough to have had the chance, the share seen again on another day within their first week (Pacific calendar days)." sub={`${r.ret7.hit} of ${r.ret7.n} · next day ${fmtPct(r.d1.rate)}`} />
        <Kpi label="Questions answered" value={fmtInt(c.chats)} delta={<Delta cur={c.chats} prev={p?.chats} label={prevLabel(m)} />} sub={`${fmtInt(c.askers)} people asked`} spark={seriesOf(m, 'chats')} sparkLabel="Questions per bucket" />
        <Kpi label="Questions per person" value={c.q_per_asker ?? '—'} help="Answers divided by the browsers that got at least one." sub={`${fmtPct(c.followup_rate)} of sessions asked a follow-up`} small />
        <Kpi label="Sessions per user" value={a.sessions_per_user ?? '—'} help="Distinct sessions (30 minutes of inactivity starts a new one) per browser active in the range, over its whole history." sub={`median ${a.days_to_return_median ?? '—'} days to return (n=${a.days_to_return_n})`} small />
        <Kpi label="Only loaded the page" value={fmtPct(m.no_interaction.of ? m.no_interaction.browsers / m.no_interaction.of : null)} help="Browsers in the range that loaded a page and did nothing else. Counted as visitors, not as active users; not assumed to be bots." sub={`${m.no_interaction.browsers} of ${m.no_interaction.of} browsers`} small />
      </div>
      <Card title={`Active users per ${m.meta.granularity}`} help="Visitors = any event; active = did something; asked = sent at least one question.">
        <Lines title="Visitors, active users and askers" labels={labels} series={[{ name: 'Visitors', values: seriesOf(m, 'visitors'), color: '#9aa7bd' }, { name: 'Active', values: seriesOf(m, 'active'), color: PAL[0] }, { name: 'Asked a question', values: seriesOf(m, 'askers'), color: PAL[1] }]} />
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title={`New vs returning per ${m.meta.granularity}`} help="New = the browser's first-ever event falls in that bucket. Returning = it had been seen before.">
          <Stacked title="New and returning visitors" data={m.series.map((s: any) => ({ label: s.label, parts: { New: s.new, Returning: s.returning } }))} order={['New', 'Returning']} height={110} />
        </Card>
        <Card title={`Questions per ${m.meta.granularity}`} help="Questions the assistant answered (server-recorded), bucketed in Pacific time.">
          <Bars data={barData(m, 'chats', 'questions')} title="Questions answered" tableHead={['Bucket', 'Questions']} height={110} />
        </Card>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ Questions → Activity
export function Activity({ m }: Ctx) {
  const c = m.kpis.cur, p = m.kpis.prev, L = m.latency;
  const labels = m.series.map((s: any) => s.label);
  const visSince = m.notes.find((n: any) => n.metric.startsWith('Tab visibility'))?.since;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Questions answered" value={fmtInt(c.chats)} delta={<Delta cur={c.chats} prev={p?.chats} label={prevLabel(m)} />} sub={`${fmtInt(c.sent)} sent from browsers · ${fmtInt(c.cached)} from saved answers`} spark={seriesOf(m, 'chats')} sparkLabel="Questions per bucket" />
        <Kpi label="Delivered on screen" value={fmtPct(c.delivery_rate)} help="Questions sent from a browser that finished rendering an answer there (chat_rendered ÷ chat_sent). The rest errored, were stopped, or the page closed first." delta={<Delta cur={c.delivery_rate} prev={p?.delivery_rate} rate label={prevLabel(m)} />} sub={`${fmtInt(c.rendered)} of ${fmtInt(c.sent)} · ${fmtInt(c.stopped)} stopped`} />
        <Kpi label="Errors on screen" value={fmtPct(c.error_rate, 1)} help="Questions that ended in an error message in the browser (could not reach the server, timed out, or the model was busy and the quiet retry also failed)." delta={<Delta cur={c.error_rate} prev={p?.error_rate} rate better="down" label={prevLabel(m)} />} sub={`${fmtInt(c.errors_ui)} errors · ${fmtInt(c.auto_retry)} quiet retries`} />
        <Kpi label="Fallback answers" value={fmtPct(c.chats ? c.degraded / c.chats : null, 1)} help="No model was available, so a facts-and-links reply was shown." delta={<Delta cur={p ? c.degraded : null} prev={p?.degraded} better="down" label={prevLabel(m)} />} sub={`${fmtInt(c.degraded)} of ${fmtInt(c.chats)}`} />
        <Kpi label="On screen, median" value={fmtMs(c.p50_seen)} help="In the visitor's browser: from pressing send until the full answer finished showing, over the real network." delta={<Delta cur={c.p50_seen} prev={p?.p50_seen} better="down" label={prevLabel(m)} />} sub={`p95 ${fmtMs(c.p95_seen)} · first words ${fmtMs(c.p50_first_seen)}`} />
        <Kpi label="Server time, median" value={fmtMs(c.p50_total)} help="Server time from question to full answer, including instant saved answers. Model-written answers only: see the distribution below." delta={<Delta cur={c.p50_total} prev={p?.p50_total} better="down" label={prevLabel(m)} />} sub={`p95 ${fmtMs(c.p95_total)} · model answers ${fmtMs(c.p50_llm_total)}`} />
        <Kpi label="Follow-ups" value={fmtPct(c.followup_rate)} help="Sessions with an answer that went on to a second question." sub={`${c.q_per_asker ?? '—'} questions per person`} small />
        <Kpi label="Tab hidden while waiting" value={c.vis_n ? fmtPct(c.hidden_rate) : '—'} help="Answers that finished while the visitor had switched to another tab or app at some point during the wait: a sign the wait felt long. Collected from this version on." sub={c.vis_n ? `${fmtInt(c.hidden_n)} of ${fmtInt(c.vis_n)} answers` : visSince ? `since ${pac(visSince)}` : 'collected from this version on'} small />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title={`Questions, errors and fallbacks per ${m.meta.granularity}`}>
          <Lines title="Questions, errors and fallback answers" labels={labels} series={[{ name: 'Questions', values: seriesOf(m, 'chats'), color: PAL[0] }, { name: 'Errors on screen', values: seriesOf(m, 'errors'), color: '#b5607a' }, { name: 'Fallback answers', values: seriesOf(m, 'degraded'), color: '#c08a2b', dashed: true }]} />
        </Card>
        <Card title={`Response time per ${m.meta.granularity}`} help="Medians and 95th percentiles. On screen = the visitor's browser; model answers = server time for answers a model wrote (saved answers excluded).">
          <Lines title="Response time" labels={labels} fmt={fmtMs} series={[{ name: 'On screen p50', values: m.series.map((s: any) => s.seen_p50), color: PAL[0] }, { name: 'Model answers p50', values: m.series.map((s: any) => s.llm_p50), color: PAL[1] }, { name: 'Model answers p95', values: m.series.map((s: any) => s.llm_p95), color: PAL[1], dashed: true }]} />
        </Card>
      </div>
      <Card title="How long answers take" help="Share of answers in each time band. Shorter is better; the right-hand colours are the waits people notice.">
        <div className="space-y-4">
          {([['On screen (browser)', L.browser], ['First words on screen', L.first_words], ['Model-written answers (server)', L.server_model], ['All answers incl. saved (server)', L.server_all]] as const).map(([t, counts]) => (
            <div key={t}><p className="mb-1 text-xs font-semibold">{t} <span className="ink-2 font-normal">n={fmtInt((counts as number[]).reduce((x, y) => x + y, 0))}</span></p><Distribution buckets={L.buckets} counts={counts as number[]} title={t} /></div>
          ))}
        </div>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Server time by how the answer was made" help="cache = a saved answer; canned = greeting and similar; structured = exact lunch or calendar records; llm = a model wrote it; degraded = the fallback.">
          <SimpleTable head={['Route', 'Answers', 'p50', 'p95']} rows={L.by_route.map((r: any) => [r.route, fmtInt(r.n), fmtMs(r.p50), fmtMs(r.p95)])} />
        </Card>
        <Card title="From question to answer on screen" help="Browser events: chat_sent, then either chat_rendered (answer shown), chat_error_ui (error shown) or chat_stopped (the visitor pressed stop). Server answers include saved and instant replies.">
          <HBars rows={[{ label: 'Sent from a browser', value: c.sent }, { label: 'Answered by the server', value: c.chats }, { label: 'Shown on screen', value: c.rendered }, { label: 'Error shown', value: c.errors_ui }, { label: 'Stopped by the visitor', value: c.stopped }]} max={Math.max(1, c.sent, c.chats)} color={PAL[5]} />
          <p className="ink-2 mt-2 text-xs">Votes on {fmtPct(c.vote_rate)} of answers · sources opened {fmtInt(c.sources_opened)}× · answers copied {fmtInt(c.copied)}×</p>
        </Card>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ First visit (first-time users)
export function FirstVisit({ m, days }: Ctx) {
  const f = m.first_time;
  if (!f) return <Empty>This server version does not send first-time data yet.</Empty>;
  const p = f.pipeline as { step: string; n: number; of_first: number | null; of_prev: number | null }[];
  const pick = (s: string) => p.find((x) => x.step === s);
  const asked = pick('Asked a question'), back = pick('Came back another day'), did = pick('Did something');
  const top = Math.max(1, f.n);
  const small = f.n > 0 && f.n < 20;
  return (
    <div className="space-y-4">
      {f.n === 0 ? <Notice>No browsers saw Nueva AI for the first time in the last {rangeLabel(days)}. Try a longer range.</Notice> : small && <Notice tone="warn">Only {f.n} first-time {f.n === 1 ? 'browser' : 'browsers'} in this range: read the rates as anecdotes, not trends.</Notice>}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="First-time visitors" value={fmtInt(f.n)} help={`Browsers whose very first event (ever) falls in the last ${rangeLabel(days)}. Checked against the whole history, so a returning person is not counted as new.`} sub="first ever visit in this range" />
        <Kpi label="Asked a question" value={fmtPct(asked?.of_first)} sub={`${fmtInt(asked?.n)} of ${fmtInt(f.n)}`} help="Share of first-time visitors who asked at least one question. This is the activation rate: the number to push up." />
        <Kpi label="Saw the welcome screen" value={fmtPct(f.saw_welcome_rate)} sub={`${fmtInt(f.saw_welcome)} of ${fmtInt(f.n)}`} help="The first-visit screen only shows when someone has no saved role or campus, and it has only been tracked since it shipped. Browsers that came earlier are not counted here." />
        <Kpi label="Came back another day" value={fmtPct(back?.of_first)} sub={`${fmtInt(back?.n)} of ${fmtInt(f.n)}`} help="Share seen on a second calendar day (Pacific). Recent visitors have not had time to come back yet, so this undercounts for short ranges." />
      </div>

      <Card title="First-time user pipeline" help="Each bar is first-time visitors who reached that step, scaled to the first bar. The grey text is the step-to-step rate. Steps are counted independently from their own events, so a step can look larger than the one before it if an event was collected unevenly.">
        {f.n ? (
          <ol className="space-y-2.5">
            {p.map((s, i) => (
              <li key={s.step}>
                <div className="flex items-baseline justify-between gap-3 text-sm">
                  <span>{s.step}</span>
                  <span className="tabular-nums"><b>{fmtInt(s.n)}</b> <span className="ink-2 text-xs">{fmtPct(s.of_first)}{i > 0 && s.of_prev != null ? ` · ${fmtPct(s.of_prev)} of previous` : ''}</span></span>
                </div>
                <div className="surface-2 mt-0.5 h-2.5 overflow-hidden rounded-full"><div className="h-full rounded-full" style={{ width: `${Math.min(100, (s.n / top) * 100)}%`, background: PAL[0], opacity: 1 - i * 0.09 }} /></div>
              </li>
            ))}
          </ol>
        ) : <Empty />}
        {f.worst_drop && <p className="mt-3 rounded-xl bg-brand-50 p-2.5 text-xs text-brand-800"><b>Biggest drop:</b> {fmtPct(f.worst_drop.lost)} of people stopped between “{f.worst_drop.from}” and “{f.worst_drop.to}”. That is the step to work on first.</p>}
        <DataTable head={['Step', 'Browsers', '% of first-time', '% of previous step']} rows={p.map((s) => [s.step, s.n, fmtPct(s.of_first), s.of_prev == null ? '—' : fmtPct(s.of_prev)])} />
      </Card>

      {m.sources && (
        <Card title="Where visitors came from" help="Posters, TV ads and QR codes point to the site with ?src=something (for example ?tab=chat&src=tv). 'This visit' is the source of a session in the range; 'First ever' is the first source the browser ever arrived with. Counts are distinct browsers; 'none' means no source tag (typed address, shared link, saved app).">
          <div className="grid gap-4 md:grid-cols-2">
            {([['This visit', m.sources.src], ['First ever', m.sources.first_src]] as const).map(([t, list]) => (
              <div key={t}>
                <p className="ink-2 mb-1.5 text-[11px] font-bold uppercase tracking-wider">{t}</p>
                <HBars rows={(list as { src: string; n: number }[]).filter((r) => r.n > 0).map((r) => ({ label: r.src, value: r.n }))} max={Math.max(1, m.sources.n)} />
              </div>
            ))}
          </div>
        </Card>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        <Card title="What first-time visitors do first" help="The first real action each new browser took: tapping a starter, typing, tapping a Happening card, opening Ideas, Calendar or Resources, setting a role or campus, or nothing at all. Page loads and automatic events do not count as an action.">
          <Pie data={(f.pie as { label: string; n: number }[]).map((x) => ({ label: x.label, value: x.n }))} title="First action of first-time visitors" tableHead={['First action', 'Browsers']} />
        </Card>
        <Card title="How fast the first visit goes" help="Median seconds from the first thing a new browser did until its first question, and the median time from asking to seeing the full first answer (the first_answer_seen event).">
          <ul className="space-y-2 text-sm">
            <li className="flex items-baseline justify-between gap-3"><span>Time to first question</span><b className="tabular-nums">{f.median_s_to_first_question == null ? '—' : f.median_s_to_first_question >= 60 ? `${(f.median_s_to_first_question / 60).toFixed(1)} min` : `${Math.round(f.median_s_to_first_question)} s`} <span className="ink-2 text-xs font-normal">n={f.n_first_question}</span></b></li>
            <li className="flex items-baseline justify-between gap-3"><span>First answer on screen</span><b className="tabular-nums">{fmtMs(f.median_ms_first_answer)} <span className="ink-2 text-xs font-normal">n={f.n_first_answer}</span></b></li>
            <li className="flex items-baseline justify-between gap-3"><span>Did something at all</span><b className="tabular-nums">{fmtPct(did?.of_first)} <span className="ink-2 text-xs font-normal">{fmtInt(did?.n)} of {fmtInt(f.n)}</span></b></li>
          </ul>
          <p className="ink-2 mt-3 text-xs">{f.note}</p>
        </Card>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ Adoption & retention
export function Adoption({ m }: Ctx) {
  const a = m.adoption, r = m.retention;
  const f = m.funnel;
  const top = Math.max(1, f[0]?.n ?? 1);
  const wk = Math.max(0, ...m.cohorts.map((c: any) => c.weeks.length));
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Visitors today" value={fmtInt(a.dau_today)} sub={`7-day daily average ${a.dau_avg_7 ?? '—'}`} help={`Counts ${a.basis}. Always anchored to today, whatever range is selected.`} />
        <Kpi label="Visitors, last 7 days" value={fmtInt(a.wau)} sub="weekly (WAU)" />
        <Kpi label="Visitors, last 30 days" value={fmtInt(a.mau)} sub="monthly (MAU)" />
        <Kpi label="Stickiness" value={fmtPct(a.stickiness_wau)} help="Average daily visitors divided by weekly visitors (DAU/WAU): of the people who show up in a week, how many are there on a typical day. Monthly version: DAU/MAU." sub={`DAU/MAU ${fmtPct(a.stickiness_mau)}`} />
      </div>
      <Card title="Activation funnel" help="Browsers seen in the selected range, step by step: loaded the app, did something, asked a question, got an answer, asked at least two questions, and were seen on a second calendar day (any time in history).">
        {f[0]?.n ? (
          <ol className="space-y-2">
            {f.map((s: any, i: number) => (
              <li key={s.step}>
                <div className="flex items-baseline justify-between gap-3 text-sm"><span>{s.step}</span><span className="tabular-nums"><b>{fmtInt(s.n)}</b> <span className="ink-2 text-xs">{fmtPct(s.n / top)}{i > 0 && f[i - 1].n ? ` · ${fmtPct(s.n / f[i - 1].n)} of previous` : ''}</span></span></div>
                <div className="surface-2 mt-0.5 h-2 overflow-hidden rounded-full"><div className="h-full rounded-full" style={{ width: `${(s.n / top) * 100}%`, background: PAL[0], opacity: 1 - i * 0.12 }} /></div>
              </li>
            ))}
          </ol>
        ) : <Empty />}
      </Card>
      <div className="grid gap-4 md:grid-cols-2">
        <Card title="Retention" help="Of browsers old enough to have had the chance (maturity), how many came back. D1 = on the next calendar day; D7 = exactly 7 days later; within 7 days = any later day in the first week. Calendar days, Pacific time.">
          <ul className="space-y-2 text-sm">
            {(['d1', 'ret7', 'd7'] as const).map((k) => (
              <li key={k} className="flex items-baseline justify-between gap-3"><span>{r.labels[k]}</span><span className="tabular-nums"><b>{fmtPct(r[k].rate, 1)}</b> <span className="ink-2 text-xs">{r[k].hit}/{r[k].n}</span> {r[k].small_n && <Pill tone="warn">small n</Pill>}</span></li>
            ))}
          </ul>
        </Card>
        <Card title="Returning behaviour" help="Sessions per user counts distinct sessions (30 minutes of inactivity starts a new one). Days to return is the gap between a browser's first two active days.">
          <ul className="space-y-1.5 text-sm">
            <li className="flex justify-between"><span>Sessions per user</span><b className="tabular-nums">{a.sessions_per_user ?? '—'}</b></li>
            <li className="flex justify-between"><span>Median days to return</span><b className="tabular-nums">{a.days_to_return_median ?? '—'} <span className="ink-2 text-xs font-normal">n={a.days_to_return_n}</span></b></li>
          </ul>
          {a.days_to_return_n > 0 && <div className="mt-3"><HBars rows={Object.entries(a.days_to_return_buckets).map(([k, v]) => ({ label: k, value: v as number }))} color={PAL[1]} /></div>}
        </Card>
      </div>
      <Card title="Weekly cohorts" help="Each row is the group of browsers first seen in that week (Monday start, Pacific). Columns show the share active in week 0, 1, 2… after it. Rows with fewer than 20 browsers are flagged: one person moves them a lot.">
        {m.cohorts.length ? (
          <div className="scroll-thin overflow-x-auto">
            <table className="w-full min-w-max text-left text-sm">
              <thead><tr><th scope="col" className="ink-2 py-1 pr-3 text-xs font-medium">First seen week of</th><th scope="col" className="ink-2 py-1 pr-3 text-xs font-medium">Browsers</th>{Array.from({ length: wk }, (_, i) => <th scope="col" key={i} className="ink-2 py-1 pr-3 text-xs font-medium">Week {i}</th>)}</tr></thead>
              <tbody>{m.cohorts.map((c: any) => (
                <tr key={c.week} className="border-t border-[var(--line)]">
                  <td className="py-1.5 pr-3">{pac(c.week + 'T12:00:00Z', { month: 'short', day: 'numeric' })}</td>
                  <td className="py-1.5 pr-3 tabular-nums">{c.n} {c.small_n && <Pill tone="warn">small n</Pill>}</td>
                  {Array.from({ length: wk }, (_, i) => <td key={i} className="py-1.5 pr-3 tabular-nums" style={c.weeks[i] != null ? { background: `rgba(27,65,119,${0.06 + 0.5 * c.weeks[i]})`, color: c.weeks[i] > 0.6 ? '#fff' : undefined } : undefined}>{c.weeks[i] == null ? '' : fmtPct(c.weeks[i])}</td>)}
                </tr>))}
              </tbody>
            </table>
          </div>
        ) : <Empty />}
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------ Usage patterns
export function Usage({ m, api, aud }: Ctx) {
  const u = m.usage;
  const [date, setDate] = useState<string>(m.today.date);
  const [tl, setTl] = useState<any>(m.today);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  useEffect(() => { setDate(m.today.date); setTl(m.today); }, [m.today]);
  const pick = useCallback(async (d: string) => {
    setDate(d); setErr('');
    if (!d) return;
    if (d === m.today.date) { setTl(m.today); return; }
    setBusy(true);
    try { setTl(await api(`/api/metrics/day?date=${d}&aud=${aud}`)); } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  }, [api, aud, m.today]);
  const total = u.weekday + u.weekend;
  return (
    <div className="space-y-4">
      <Card title="Questions by hour of day (Pacific)" help="When people ask, over the selected range. Hours are America/Los_Angeles.">
        <Bars data={u.by_hour.map((v: number, h: number) => ({ label: HOURS[h], value: v, tip: `${HOURS[h]}: ${v} questions` }))} title="Questions by hour of day" color={PAL[0]} />
      </Card>
      <Card title="Day of week × hour" help="Questions per cell. Darker = more.">
        <Heat matrix={u.heatmap} rows={DOW} cols={HOURS} title="Questions by day of week and hour (Pacific)" />
      </Card>
      <div className="grid gap-4 md:grid-cols-2">
        <Card title="Weekdays vs weekends" help={u.note}>
          {total ? <HBars rows={[{ label: 'Mon-Fri', value: u.weekday, right: `${u.weekday} · ${fmtPct(u.weekday / total)}` }, { label: 'Sat-Sun', value: u.weekend, right: `${u.weekend} · ${fmtPct(u.weekend / total)}` }]} max={total} color={PAL[1]} /> : <Empty />}
        </Card>
        <Card title="Pick a day" right={<label className="text-xs"><span className="sr-only">Date</span><input type="date" value={date} max={m.today.date} onChange={(e) => pick(e.target.value)} className="surface rounded-lg px-2 py-1 text-base sm:text-sm" /></label>}>
          {err && <p role="alert" className="mb-2 text-sm text-rose-700">{err}</p>}
          <p className="ink-2 mb-1 text-xs">{busy ? 'Loading…' : `${date === m.today.date ? 'Today so far' : date}: ${tl?.total_chats ?? 0} questions`}</p>
          {tl?.hours?.length ? <Bars data={tl.hours.map((h: any) => ({ label: HOURS[h.h], value: h.chats, tip: `${HOURS[h.h]}: ${h.chats} questions, ${h.active} active users` }))} title={`Questions by hour on ${date}`} color={PAL[2]} height={90} /> : <Empty>No events that day.</Empty>}
        </Card>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ Engagement
export function Engagement({ m }: Ctx) {
  const e = m.engagement;
  const ev = e.discovery;
  return (
    <div className="space-y-4">
      <div className="grid gap-4 md:grid-cols-2">
        <Card title="Tab usage" help="Taps on the Chat / Calendar / Resources tabs. Page loads and deep links are not counted as a choice.">
          <HBars rows={e.tabs.map((t: any) => ({ label: t.tab, value: t.views, right: `${t.views} views · ${t.users} users` }))} />
        </Card>
        <Card title="How questions get asked" help="chat_sent.via: typed by hand, picked from starters/suggestions, asked from another tab, or a retry.">
          <HBars rows={Object.entries(e.chat_via).map(([k, v]) => ({ label: k, value: v as number }))} color={PAL[1]} empty="No questions in this range." />
        </Card>
      </div>
      <Card title="Feature adoption" help={`Share = people who used the feature divided by active users in this range (${e.n_active}).`}>
        <HBars rows={e.features.map((f: any) => ({ label: f.feature, value: f.users, right: `${f.users} users · ${f.events} uses${f.share != null ? ` · ${fmtPct(f.share)}` : ''}` }))} max={Math.max(1, e.n_active)} color={PAL[0]} />
      </Card>
      <Card title="Onboarding and discovery" help="Events from the first-time experience. 'Not collected yet' means the app has not sent that event in any audience since tracking began.">
        <SimpleTable head={['Event', 'Users', 'Events', 'Top values', 'Status']} rows={ev.map((d: any) => [
          <code key="e" className="text-xs">{d.event}</code>, d.users, d.events, d.top.map(([k, v]: [string, number]) => `${k} (${v})`).join(', ') || '—',
          d.collected ? <Pill key="s" tone="good">since {pac(d.since, { month: 'short', day: 'numeric' })}</Pill> : <Pill key="s">not collected yet</Pill>])} />
      </Card>
      <Diagnostics m={m} />
    </div>
  );
}

function Diagnostics({ m }: { m: M }) {
  return (
    <details className="surface shadow-soft rounded-2xl p-4 sm:p-5">
      <summary className="cursor-pointer text-sm font-semibold">Diagnostics: every event type in this range ({m.diagnostics.length})</summary>
      <div className="mt-3"><HBars rows={m.diagnostics.map(([k, v]: [string, number]) => ({ label: k, value: v }))} color={PAL[7]} /></div>
    </details>
  );
}

// ------------------------------------------------------------------ Questions & content
function Occurrences({ k, api, days, aud }: { k: string; api: Api; days: number; aud: string }) {
  const [rows, setRows] = useState<any[] | null>(null);
  const [err, setErr] = useState('');
  useEffect(() => { let on = true; api(`/api/metrics/inspect?key=${encodeURIComponent(k)}&days=${days}&aud=${aud}`).then((j) => on && setRows(j.rows)).catch((e) => on && setErr(e.message)); return () => { on = false; }; }, [k, api, days, aud]);
  if (err) return <p role="alert" className="py-1 text-xs text-rose-700">{err}</p>;
  if (!rows) return <p className="ink-2 py-1 text-xs">Loading…</p>;
  return <div className="surface-2 mb-1 rounded-lg p-2"><SimpleTable head={['When (PT)', 'Audience', 'Route', 'Model', 'Time', 'Outcome']} rows={rows.map((r) => [pac(r.ts), r.aud, r.route + (r.route_inferred ? ' *' : ''), r.model ?? '—', fmtMs(r.ms), r.outcome])} empty="No occurrences in range." />{rows.some((r) => r.route_inferred) && <p className="ink-2 mt-1 text-[11px]">* route inferred from older flags (recorded before route tracking)</p>}</div>;
}

function QList({ rows, ctx, empty, extra }: { rows: any[]; ctx: Ctx; empty: string; extra?: (r: any) => string }) {
  const [open, setOpen] = useState<string>('');
  return <HBars empty={empty} rows={rows.map((r) => ({ label: r.q, value: r.n || r.thumbs_down, right: `${r.n}×${r.users ? ` · ${r.users} user${r.users > 1 ? 's' : ''}` : ''}`, sub: [r.topic, extra?.(r)].filter(Boolean).join(' · '),
    onClick: () => setOpen(open === r.key ? '' : r.key), expanded: open === r.key, children: open === r.key ? <Occurrences k={r.key} api={ctx.api} days={ctx.days} aud={ctx.aud} /> : null }))} />;
}

export function Questions(ctx: Ctx) {
  const c = ctx.m.content;
  return (
    <div className="space-y-4">
      <Card title="Topics" help={c.topic_note}>
        <HBars rows={c.topics.map((t: any) => ({ label: t.topic.replace(/_/g, ' '), value: t.n, right: `${t.n} · ${fmtPct(t.well_rate)} well`, sub: t.inferred ? `${t.inferred} classified from the question text (before server-side topics)` : undefined }))} />
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title={`Top questions (${c.distinct_questions} distinct)`} help="Same wording, ignoring case and punctuation. Tap a row to see recent occurrences with their route, model and outcome."><QList rows={c.top_questions.slice(0, 15)} ctx={ctx} empty="No questions in this range." /></Card>
        <Card title="Content gaps" help="Questions that got a degraded reply, had no sources, or were answered with 'not found'. These are the best candidates for new or fixed knowledge-base content."><QList rows={c.gaps.slice(0, 15)} ctx={ctx} empty="No gaps in this range." extra={(r) => Object.entries(r.reasons).map(([k, v]) => `${k} ×${v}`).join(', ')} /></Card>
        <Card title="Marked not helpful (thumbs down)"><QList rows={c.thumbs_down} ctx={ctx} empty="No thumbs-down in this range." extra={(r) => `${r.thumbs_down} 👎`} /></Card>
        <Card title={`Written feedback (${c.feedback_messages.length})`}>
          {c.feedback_messages.length === 0 ? <Empty>None in this range.</Empty> : (
            <ul className="space-y-3">{c.feedback_messages.map((f: any, i: number) => (
              <li key={i} className="text-sm"><Pill>{f.kind || 'Other'}</Pill> <span className="ink-2 text-xs">{pac(f.ts)} · {f.tab} · {f.aud}</span><p className="wrap-any mt-1">{f.text}</p></li>))}</ul>
          )}
        </Card>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ Quality
export function Quality({ m, api, days, aud }: Ctx) {
  const q = m.quality;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Answered well" value={fmtPct(q.well_rate)} sub={`${q.n} answers`} help="Not degraded, had sources, did not say 'not found'. A proxy, not proof of correctness." />
        <Kpi label="Helpful (thumbs)" value={fmtPct(q.helpful)} sub={`${q.up} up · ${q.down} down`} />
        <Kpi label="Degraded" value={fmtPct(q.degraded_rate, 1)} help="The AI was unavailable (rate limit, overload, timeout); a facts-and-links reply was shown." />
        <Kpi label="No sources / not found" value={`${fmtPct(q.no_context_rate)} / ${fmtPct(q.not_found_rate)}`} help="No sources: retrieval found nothing to ground the answer. Not found: the answer said the information is not available." small />
      </div>
      <Flagged api={api} days={days} aud={aud} />
      <Card title="By topic">
        <SimpleTable head={['Topic', 'Answers', 'Well', 'Degraded']} rows={q.by_topic.map((t: any) => [t.topic.replace(/_/g, ' '), t.n, fmtPct(t.well_rate), t.degraded])} />
      </Card>
      <Card title="By serving route" help="How the answer was produced: cache (memory or database), canned (greeting and similar), guard (safety reply), structured (exact lunch records), llm, degraded. * = inferred from older flags.">
        <SimpleTable head={['Route', 'Answers', 'Well', 'Degraded', 'No sources']} rows={q.by_route.map((r: any) => [r.route + (r.inferred ? ' *' : ''), r.n, fmtPct(r.well_rate), r.degraded, r.no_context])} />
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------ System
function statusOf(v: number | null | undefined, warn: number, bad: number): Tone {
  if (v == null) return 'neutral';
  return v >= bad ? 'bad' : v >= warn ? 'warn' : 'good';
}

export function System({ m, go }: Ctx) {
  const s = m.system, c = m.kpis.cur;
  const since = m.notes.find((n: any) => n.metric.startsWith('Answering model'))?.since;
  const labels = m.series.map((x: any) => x.label);
  const errTotal: number = s.errors_by_bucket.reduce((a: number, b: any) => a + (Object.values(b.kinds) as number[]).reduce((x, y) => x + y, 0), 0);
  const depTotal = s.dependency_errors.by_bucket.reduce((a: number, b: any) => a + b.n, 0);
  const lcp = s.vitals.length ? Math.max(...s.vitals.map((v: any) => v.lcp_p75 ?? 0)) : null;
  const restarts = s.boot_count ?? s.boots.length;
  const checks: { label: string; tone: Tone; value: string; help: string }[] = [
    { label: 'Answers on screen', tone: statusOf(c.p50_seen, 4000, 8000), value: fmtMs(c.p50_seen), help: 'median, browser; amber over 4s, red over 8s' },
    { label: 'Model answers p95', tone: statusOf(c.p95_total, 10000, 20000), value: fmtMs(c.p95_total), help: 'server; amber over 10s, red over 20s' },
    { label: 'Errors on screen', tone: statusOf(c.error_rate, 0.02, 0.08), value: fmtPct(c.error_rate, 1), help: 'share of questions; amber over 2%, red over 8%' },
    { label: 'Fallback answers', tone: statusOf(c.chats ? c.degraded / c.chats : null, 0.05, 0.15), value: fmtPct(c.chats ? c.degraded / c.chats : null, 1), help: 'share of answers; amber over 5%, red over 15%' },
    { label: 'Dependency errors', tone: depTotal ? (depTotal > 10 ? 'bad' : 'warn') : 'good', value: fmtInt(depTotal), help: 'embedding, search, calendar or link lookups that failed' },
    { label: 'Peak memory', tone: statusOf(s.memory.max_mb, 400, 480), value: s.memory.max_mb != null ? `${Math.round(s.memory.max_mb)} MB` : '—', help: 'of 512 MB on the free plan; amber over 400, red over 480' },
    { label: 'Page load (LCP p75)', tone: statusOf(lcp, 2500, 4000), value: fmtMs(lcp), help: 'slowest device group; good under 2.5s' },
    { label: 'Server restarts', tone: restarts > 30 ? 'warn' : 'good', value: fmtInt(restarts), help: 'in range; the free plan sleeps when idle, so each wake is a restart (and a warm-up)' },
  ];
  return (
    <div className="space-y-4">
      {s.model_known === 0 && <Notice>Model, route-level and attempt data start with the first request after this version was deployed ({since ? pac(since) : 'not collected yet'}). Older events show as “unknown (older event)”. Nothing is back-filled.</Notice>}
      <Card title="Health at a glance" help="Each check uses the selected range. Dots: green fine, amber worth watching, red needs attention, grey no data.">
        <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {checks.map((k) => (
            <li key={k.label} className="surface-2 rounded-xl px-3 py-2" title={k.help}>
              <p className="ink-2 flex items-center gap-1.5 text-xs"><Dot tone={k.tone} />{k.label}</p>
              <p className="text-lg font-bold tabular-nums">{k.value}</p>
              <p className="ink-2 text-[11px] leading-tight">{k.help}</p>
            </li>
          ))}
        </ul>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title={`Server latency per ${m.meta.granularity}`} help="Model-written answers only (saved answers excluded): median and 95th percentile of question to full answer, and the median time to the first token.">
          <Lines title="Server latency" labels={labels} fmt={fmtMs} series={[{ name: 'p50', values: m.series.map((x: any) => x.llm_p50), color: PAL[0] }, { name: 'p95', values: m.series.map((x: any) => x.llm_p95), color: PAL[0], dashed: true }, { name: 'first token p50', values: m.series.map((x: any) => x.ttft_p50), color: PAL[1] }]} />
        </Card>
        <Card title={`Model call errors per ${m.meta.granularity} (${fmtInt(errTotal)})`} help="Each failed model attempt, by kind (429 = rate limit). Most are absorbed by a fallback; see Models → Fallbacks.">
          <Stacked title="LLM attempt errors" data={s.errors_by_bucket.map((b: any) => ({ label: b.label, parts: b.kinds }))} height={110} />
          {s.old_rate_limit_degraded > 0 && <p className="ink-2 mt-1 text-xs">{s.old_rate_limit_degraded} fallback answers from older events were rate limits (429).</p>}
        </Card>
        <Card title={`Peak memory per ${m.meta.granularity}`} help="Highest process memory reported with an answer. The free plan restarts the server at 512 MB.">
          <Lines title="Peak memory (MB)" labels={labels} fmt={(v) => (v == null ? '—' : `${Math.round(v)} MB`)} max={512} series={[{ name: 'peak MB', values: s.memory.by_bucket.map((x: any) => x.mb ?? null), color: PAL[4] }]} />
        </Card>
        <Card title={`Dependency errors per ${m.meta.granularity}`} help="Embedding, vector search, calendar or link lookups that failed during a question (all audiences). The answer still went out using whatever else worked.">
          <Bars title="Dependency errors" data={s.dependency_errors.by_bucket.map((x: any) => ({ label: x.label, value: x.n }))} color={PAL[3]} height={90} />
          {Object.keys(s.dependency_errors.by_dep).length > 0 && <div className="mt-2"><HBars rows={Object.entries(s.dependency_errors.by_dep).map(([k, v]) => ({ label: k, value: v as number }))} color={PAL[3]} /></div>}
        </Card>
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Cache hit rate" value={fmtPct(s.cache.hit_rate)} sub={`L1 ${s.cache.l1} · L2 ${s.cache.l2}${s.cache.unknown_layer ? ` · layer unknown ${s.cache.unknown_layer}` : ''}`} help="Answers served without calling the model, by layer: L1 memory, L2 Supabase." />
        <Kpi label="Cold vs warm (median)" value={`${fmtMs(s.cold.cold_p50)} / ${fmtMs(s.cold.warm_p50)}`} sub={`${s.cold.cold_n} cold · ${s.cold.warm_n} warm`} help="Cold = the first chat request after the server booted (Render free sleeps when idle)." small />
        <Kpi label="Concurrency / memory" value={`${s.inflight.max ?? '—'} / ${s.memory.max_mb != null ? Math.round(s.memory.max_mb) : '—'}${s.memory.max_mb ? ' MB' : ''}`} sub={`median in-flight ${s.inflight.p50 ?? '—'}`} help="Peak simultaneous chat requests and peak process memory (512 MB limit on the free plan)." small />
        <Kpi label="Retried after a short wait" value={fmtInt(s.fallback.retried)} sub={`of ${fmtInt(s.fallback.llm_requests)} model requests`} help="Every model was at a per-minute limit, so the server waited the few seconds Groq asked for and tried again." small />
      </div>
      <Card title="Models and providers" right={go && <button type="button" onClick={() => go('models')} className="tap-box rounded-lg px-2 py-1 text-xs font-semibold text-brand-800 hover:underline">Open Models →</button>}>
        <p className="ink-2 text-sm">Which model answered, fallback reasons, latency and errors per model, and every limit now live on the Models tab.</p>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Latency by stage" help="Median / 95th percentile of server-side time, uncached answers only.">
          <SimpleTable head={['Stage', 'n', 'p50', 'p95']} rows={Object.values(s.stages).filter((x: any) => x.n).map((x: any) => [x.label, x.n, fmtMs(x.p50), fmtMs(x.p95)])} />
        </Card>
        <Card title="Rate limits, restarts, client errors">
          <ul className="space-y-1 text-sm">
            <li>Rate-limited requests: {Object.keys(s.rate_limited).length ? Object.entries(s.rate_limited).map(([k, v]) => `${k} ${v}`).join(', ') : 'none'}</li>
            <li>Server restarts: {s.boots.length ? <details className="inline"><summary className="inline cursor-pointer">{restarts} (latest {pac(s.boots[s.boots.length - 1].ts)})</summary><span className="ink-2 block text-xs">{s.boots.map((b: any) => `${pac(b.ts)}${b.version ? ` (${b.version})` : ''}`).join('; ')}</span></details> : 'none recorded'}</li>
          </ul>
          <p className="ink-2 mb-1 mt-3 text-xs font-semibold">Client errors (shown audience)</p>
          <HBars rows={s.client_errors.map(([k, v]: [string, number]) => ({ label: k || '(empty)', value: v }))} color={PAL[3]} empty="None." />
        </Card>
      </div>
      <Card title="Web vitals by device" help="LCP (largest contentful paint, lower is better; under 2.5 s is good) and CLS (layout shift; under 0.1 is good), from the visitor's browser.">
        <SimpleTable head={['Device', 'Page loads', 'LCP p50', 'LCP p75', 'CLS p75']} rows={s.vitals.map((v: any) => [<span key="d" className="flex items-center gap-1.5"><Dot tone={statusOf(v.lcp_p75, 2500, 4000)} />{v.device}</span>, v.n, fmtMs(v.lcp_p50), fmtMs(v.lcp_p75), v.cls_p75 ?? '—'])} empty="No web-vitals events in this range." />
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------ Recent
export function Recent({ m }: Ctx) {
  return (
    <Card title="Last 50 questions" help="Questions are truncated to 90 characters; no IPs or ids are shown. * = route inferred from older flags.">
      <SimpleTable caption="Recent chat requests" head={['When (PT)', 'Audience', 'Question', 'Route', 'Model', 'Time', 'Outcome']} empty="No questions in this range."
        rows={m.recent.map((r: any) => [pac(r.ts), r.aud, <span key="q" className="wrap-any block max-w-[22rem] whitespace-normal">{r.q}</span>, r.route + (r.route_inferred ? ' *' : ''), r.model ?? '—', fmtMs(r.ms), <Pill key="o" tone={r.outcome === 'ok' ? 'good' : 'warn'}>{r.outcome}</Pill>])} />
    </Card>
  );
}

// ------------------------------------------------------------------ Audience management
export function AudiencePanel({ m, api, reload, internal, onInternal }: Ctx & { internal: boolean; onInternal: (on: boolean) => void }) {
  const [rows, setRows] = useState<any[] | null>(null);
  const [state, setState] = useState<{ overrides_ok?: boolean | null; profiles_ok?: boolean | null }>({});
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState('');
  const load = useCallback(async () => { try { const j = await api('/api/metrics/ids'); setRows(j.ids); setState({ overrides_ok: j.overrides_ok, profiles_ok: j.profiles_ok }); setErr(''); } catch (e: any) { setErr(e.message); } }, [api]);
  useEffect(() => { load(); }, [load]);
  const mark = async (id: string, audience: string | null) => {
    setBusy(id); setErr('');
    try { const j = await api('/api/metrics/mark', { method: 'POST', body: JSON.stringify({ id, audience }) }); if (!j.persisted) setErr('Saved in server memory only: the overrides table is missing, so this is lost on restart. See docs/NEEDS_USER.md.'); await load(); reload(); }
    catch (e: any) { setErr(e.message); } finally { setBusy(''); }
  };
  const w = m.audiences.all_time;
  return (
    <div className="space-y-4">
      <Card title="Who is in the data" help="Every browser (anonymous id) is classified once, across its whole history: your override > test > internal > bot > user. 'measured' = decided when the event arrived; 'inferred' = derived afterwards from the id prefix or user-agent for older rows.">
        <SimpleTable head={['Audience', 'Browsers', 'Events', 'Questions']} rows={(['user', 'internal', 'test', 'bot'] as const).map((k) => [k, w[k]?.ids ?? 0, w[k]?.events ?? 0, w[k]?.chats ?? 0])} caption="All-time audience counts" />
        <p className="ink-2 mt-2 text-xs">Basis: {m.audiences.sources.map((s: any) => `${s.ids} ${s.audience} (${s.source})`).join(' · ')}</p>
      </Card>
      <Card title="This browser" help="Marks this browser as yours: from now on its events are stamped internal, and (because the whole browser history is re-classified) its earlier events leave the real-user numbers too. Stored only in this browser (localStorage).">
        <p className="text-sm">{internal ? 'This browser is marked as internal (me).' : 'This browser is not marked as internal.'}</p>
        <button type="button" onClick={() => onInternal(!internal)} className="tap-box mt-2 rounded-full bg-brand-900 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700">{internal ? 'Unmark this browser' : 'Mark this browser as me'}</button>
        <p className="ink-2 mt-2 text-xs">Other devices: open the site once with <code>/?internal=1</code> (undo with <code>?internal=0</code>).</p>
      </Card>
      <Card title="Heaviest browsers" help="Busiest anonymous ids, for cleaning up history. Ids are shown as short hashes. Changing a row only adds an override in analytics_audience_overrides; no event is changed or deleted.">
        {state.overrides_ok === false && <Notice tone="warn">The overrides table is not installed yet: changes are kept in server memory only. Run supabase/analytics_v2.sql (see docs/NEEDS_USER.md).</Notice>}
        {err && <p role="alert" className="mb-2 text-sm text-rose-700">{err}</p>}
        {!rows ? <p className="ink-2 text-sm">Loading…</p> : (
          <SimpleTable head={['Id', 'Audience', 'Events', 'Questions', 'Days', 'First seen', 'Last seen', 'Device', 'Mark as']} caption="Heaviest browsers" rows={rows.map((r) => [
            <code key="i" className="text-xs">{r.id}</code>,
            <span key="a"><Pill tone={r.audience === 'user' ? 'info' : 'neutral'}>{r.audience}</Pill> <span className="ink-2 text-[11px]">{r.source}</span></span>,
            r.events, r.chats, r.days, pac(r.first, { month: 'short', day: 'numeric' }), pac(r.last, { month: 'short', day: 'numeric', hour: 'numeric' }), <span key="d" title={r.ua}>{r.device}</span>,
            <span key="m" className="flex flex-wrap gap-1">{(['user', 'internal', 'test', 'bot'] as const).map((k) => (
              <button key={k} type="button" disabled={busy === r.id} aria-pressed={r.override === k} aria-label={`Mark ${r.id} as ${k === 'user' ? 'real user' : k}`} onClick={() => mark(r.id, k)}
                className={`tap-box rounded-full border px-2.5 py-1 text-xs font-semibold ${r.override === k ? 'border-brand-900 bg-brand-900 text-white' : 'border-[var(--line)] hover:bg-[var(--surface-2)]'}`}>{k === 'user' ? 'real' : k === 'internal' ? 'me' : k}</button>))}
              {r.override && <button type="button" disabled={busy === r.id} onClick={() => mark(r.id, null)} className="tap-box rounded-full px-2.5 py-1 text-xs underline">clear</button>}</span>])} />
        )}
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------ Data notes
export function Notes({ m }: Ctx) {
  const h = m.health;
  return (
    <div className="space-y-4">
      <Card title="Data notes: measured vs inferred" help="When each newer metric started appearing in the data (taken from the data itself). Anything older is either absent or inferred, and labelled as such wherever it is shown.">
        <SimpleTable head={['Metric', 'Kind', 'Available since (PT)']} rows={m.notes.map((n: any) => [<span key="m" className="wrap-any block max-w-[28rem] whitespace-normal">{n.metric}{n.detail && <span className="ink-2 block text-xs">{n.detail}</span>}</span>, <Pill key="k" tone={n.kind === 'measured' ? 'good' : 'warn'}>{n.kind}</Pill>, n.since ? pac(n.since) : n.kind === 'inferred' ? 'rules, any date' : 'not collected yet'])} />
      </Card>
      <Card title="Pipeline health">
        <ul className="space-y-1 text-sm">
          <li>Table: {h.table_ok === false ? 'MISSING (events held in memory)' : 'ok'} · queued {h.queued} · written since boot {h.written} · dropped {h.dropped} · duplicates ignored {h.duplicates} · rejected {h.rejected}</li>
          <li>Flushes ok {h.flush_ok} / failed {h.flush_err}{h.last_error ? ` · last error: ${h.last_error}` : ''}</li>
          <li>Rows loaded for this view: {fmtInt(m.meta.rows_loaded)} (cap {fmtInt(h.max_rows)}){m.meta.truncated ? ' · TRUNCATED: older rows were left out' : ''} · {m.meta.duplicates_removed} duplicate events removed while aggregating · profile source: {m.meta.profile_source}</li>
          <li>Computed in {m.compute_ms ?? '—'} ms (cached up to 60 s).</li>
        </ul>
      </Card>
    </div>
  );
}

export { ago };
