'use client';

import { useState } from 'react';
import { Card, Dot, Empty, fmtInt, fmtMs, fmtPct, fmtTok, Group, HBars, Kpi, Lines, Meter, Notice, pac, Pill, SimpleTable, Stacked, SubNav, catColor, useApi, type Tone } from './ui';
import type { Ctx } from './sections';
import { TokenBreakdown } from './watch';
import { when } from './moderate';
import { who } from './availability';

/* eslint-disable @typescript-eslint/no-explicit-any */
// Insights → Models: which models and providers write the answers, how much of each limit is used, where requests fall back and why, how the writers
// compare, and where tokens go besides visitors' questions. Data: /api/metrics/models (models_report.py), plus the main payload for the per-question split.

const SUBS = [
  { id: 'capacity', label: 'Capacity' }, { id: 'fallbacks', label: 'Fallbacks' }, { id: 'compare', label: 'Compare models' },
  { id: 'history', label: 'History' }, { id: 'tokens', label: 'Tokens & background' }, { id: 'live', label: 'Groq live' },
] as const;
type Sub = (typeof SUBS)[number]['id'];

export const STATUS: Record<string, { tone: Tone; label: string }> = {
  ok: { tone: 'good', label: 'ready' }, near: { tone: 'warn', label: 'over 80% used' }, full: { tone: 'bad', label: 'limit reached' },
  limited: { tone: 'warn', label: 'refused in last 30 min' }, resting: { tone: 'warn', label: 'resting' }, rejecting: { tone: 'bad', label: 'rejecting requests' },
};
const st = (s: string) => STATUS[s] ?? STATUS.ok;
const name = (w: string) => (w === 'fallback' ? 'Fallback answer (no model)' : w.includes('/') ? w : who(w));
const short = (w: string) => (w === 'fallback answer' || w === 'fallback' ? 'fallback answer' : w.includes('/') ? w.split('/').pop()! : who(w));
const mins = (s?: number | null) => (s == null ? '—' : s < 90 ? `${Math.round(s)}s` : s < 5400 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`);
/** One colour per writer on every chart and table: the chain order, then providers, then the fallback. */
const writerOrder = (d: any): string[] => [...d.chain, ...Object.keys(d.provider_answers || {}), ...d.compare.map((r: any) => r.writer).filter((w: string) => w !== 'fallback'), 'fallback']
  .filter((w, i, a) => a.indexOf(w) === i);
const Measured = () => <Pill tone="good">measured</Pill>;
const Estimate = () => <Pill tone="warn">estimate</Pill>;

export function Models(ctx: Ctx & { sub?: string; setSub?: (s: string) => void }) {
  const { api, m } = ctx;
  const md = useApi<any>(api, '/api/metrics/models');
  const [own, setOwn] = useState<Sub>('capacity');
  const sub = (SUBS.some((s) => s.id === ctx.sub) ? ctx.sub : own) as Sub;
  const pick = (s: Sub) => { setOwn(s); ctx.setSub?.(s); };
  const d = md.data;
  return (
    <div>
      <SubNav label="Models sections" items={SUBS} value={sub} onChange={pick} />
      {md.err && <Notice tone="warn">{md.err} <button className="font-semibold underline" onClick={() => md.reload(true)}>Retry</button></Notice>}
      {!d && !md.err && <div className="space-y-3" aria-busy="true"><div className="shimmer h-28 rounded-2xl" /><div className="shimmer h-56 rounded-2xl" /></div>}
      {d && (
        <div className="space-y-4">
          <div className="ink-2 flex flex-wrap items-center gap-2 text-xs">
            <span>Every audience counts here (tests and warm-ups spend the same free plans). Limits are rolling 24 hours.</span>
            <span className="ml-auto">{d.stale_s ? `computed ${mins(d.stale_s)} ago, refreshing` : `computed ${pac(d.generated, { hour: 'numeric', minute: '2-digit' })} PT`}</span>
            <button type="button" onClick={() => md.reload(true)} disabled={md.loading} className="tap-box rounded-full border border-[var(--line)] px-3 py-1 font-semibold hover:bg-[var(--surface-2)] disabled:opacity-50">{md.loading ? 'Refreshing…' : 'Refresh'}</button>
          </div>
          {sub === 'capacity' && <Capacity d={d} m={m} ctx={ctx} />}
          {sub === 'fallbacks' && <Fallbacks d={d} />}
          {sub === 'compare' && <Compare d={d} />}
          {sub === 'history' && <History d={d} />}
          {sub === 'tokens' && <Tokens d={d} m={m} />}
          {sub === 'live' && <GroqLive d={d} ctx={ctx} />}
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ the answer chain, one glance
export function ChainStrip({ capacity, providers }: { capacity: any[]; providers: any[] }) {
  const steps = [...capacity.filter((c) => c.in_chain).map((c) => ({ k: c.model, label: short(c.model), s: st(c.status), pct: c.pct })),
    ...providers.map((p) => ({ k: p.label, label: p.title, s: st(p.status), pct: p.pct }))];
  return (
    <ol className="flex flex-wrap items-center gap-1.5 text-xs" aria-label="Who answers, in order">
      {steps.map((x, i) => (
        <li key={x.k} className="flex items-center gap-1.5">
          <span className="surface-2 flex items-center gap-1.5 rounded-full px-2.5 py-1" title={`${x.label}: ${x.s.label}${x.pct != null ? `, ${fmtPct(x.pct)} of its daily limit used` : ''}`}>
            <Dot tone={x.s.tone} /><span className="font-semibold">{x.label}</span>{x.pct != null && <span className="ink-2 tabular-nums">{fmtPct(x.pct)}</span>}
          </span>
          <span aria-hidden className="ink-2">→</span>
        </li>
      ))}
      <li className="surface-2 ink-2 rounded-full px-2.5 py-1">facts-and-links fallback</li>
    </ol>
  );
}

// ------------------------------------------------------------------ capacity
function Capacity({ d, m, ctx }: { d: any; m: any; ctx: Ctx }) {
  const s = d.summary;
  const av = m.availability?.last_24h;
  return (
    <>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Got a real answer, 24h" value={av?.availability == null ? '—' : fmtPct(av.availability)} sub={av ? `${fmtInt(av.needed - av.degraded)} of ${fmtInt(av.needed)} that needed a model` : undefined} help="Questions that needed a model and got one (any model or provider) rather than the facts-and-links fallback." />
        <Kpi label="Groq free plan used, 24h" value={fmtPct(s.groq_pct)} sub={`${fmtTok(s.groq_tokens_24h)} of ${fmtTok(s.groq_cap_24h)} tokens across ${d.chain.length} models`} help="Tokens this site logged against the three free models' combined daily limits. Groq's own count can be higher: see Tokens & background." />
        <Kpi label="Answers moved to a backup, 7d" value={fmtPct(s.fallback_share_7d)} sub={`${fmtInt(s.moved_7d)} of ${fmtInt(s.model_answers_7d)} model answers`} help="The first-choice model did not write the answer: it was limited, resting or failing, so the next model (or a provider, or the fallback) did." />
        <Kpi label="Groq cut-offs, 24h" value={fmtInt(s.cutoffs_24h)} sub="times Groq refused a request (429)" />
      </div>
      <Card title="Answer chain right now" help="Each answer goes to the first model that is ready. Dots: green ready, amber resting or over 80% used, red limit reached or rejecting.">
        <ChainStrip capacity={d.capacity} providers={d.providers} />
      </Card>
      <Group title="Groq free models" sub="Rolling 24 hours per model: tokens age out hour by hour, they do not reset at midnight.">
        <div className="grid gap-3 lg:grid-cols-3">
          {d.capacity.map((c: any) => <ModelCard key={c.model} c={c} />)}
        </div>
      </Group>
      <Group title="Extra providers" sub="Tried in order after every Groq model, only when their key is set.">
        {!d.providers.length ? <Card title="No extra providers"><Empty>None configured. When every Groq model is limited, visitors get the facts-and-links fallback. See docs/LLM_PROVIDERS.md.</Empty></Card> : (
          <div className="grid gap-3 lg:grid-cols-3">{d.providers.map((p: any) => <ProviderCard key={p.label} p={p} />)}</div>
        )}
        <ProviderTest ctx={ctx} />
      </Group>
    </>
  );
}

function ModelCard({ c }: { c: any }) {
  const s = st(c.status);
  return (
    <div className="surface shadow-soft rounded-2xl p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="ink-2 text-[11px] font-semibold uppercase tracking-wide">{c.position ? `${c.position === 1 ? '1st' : c.position === 2 ? '2nd' : c.position === 3 ? '3rd' : `${c.position}th`} choice` : 'not in the chain now'}</p>
          <p className="wrap-any text-sm font-bold">{c.model}</p>
        </div>
        <span className="flex shrink-0 items-center gap-1.5 text-xs"><Dot tone={s.tone} />{c.status === 'resting' ? `resting ${mins(c.resting_s)}` : s.label}</span>
      </div>
      <div className="mt-3 space-y-2.5">
        <div>
          <div className="mb-1 flex justify-between text-xs"><span>Tokens</span><span className="tabular-nums"><b>{fmtPct(c.pct)}</b> <span className="ink-2">{fmtTok(c.tokens_24h)} / {fmtTok(c.cap)}</span></span></div>
          <Meter value={c.tokens_24h} max={c.cap} label={`${c.model} tokens used of daily limit`} />
        </div>
        <div>
          <div className="mb-1 flex justify-between text-xs"><span>Requests</span><span className="tabular-nums"><b>{fmtPct(c.rpd_pct)}</b> <span className="ink-2">{fmtInt(c.requests_24h)} / {fmtInt(c.rpd_cap)}</span></span></div>
          <Meter value={c.requests_24h} max={c.rpd_cap} label={`${c.model} requests used of daily limit`} />
        </div>
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
        <dt className="ink-2">Answers, 24h</dt><dd className="text-right tabular-nums">{fmtInt(c.answers_24h)}</dd>
        <dt className="ink-2">Avg tokens / answer</dt><dd className="text-right tabular-nums">{fmtInt(c.avg_tokens_per_answer)}</dd>
        <dt className="ink-2">Answers left</dt><dd className="text-right tabular-nums">{c.answers_left == null ? '—' : `about ${fmtInt(c.answers_left)}`}</dd>
        <dt className="ink-2">Burn, last hour</dt><dd className="text-right tabular-nums">{fmtInt(c.burn_per_min)}/min</dd>
        <dt className="ink-2">Peak minute</dt><dd className="text-right tabular-nums">{fmtTok(c.peak_minute_last_hour)} / {fmtTok(c.tpm_cap)}</dd>
        <dt className="ink-2">Frees in 1h / 6h</dt><dd className="text-right tabular-nums">{fmtTok(c.frees_in_1h)} / {fmtTok(c.frees_in_6h)}</dd>
        <dt className="ink-2">Cut-offs, 24h</dt><dd className="text-right tabular-nums">{fmtInt(c.cutoffs_24h)}</dd>
        {c.wasted_24h > 0 && <><dt className="ink-2">Wasted on retries</dt><dd className="text-right tabular-nums">{fmtTok(c.wasted_24h)}</dd></>}
      </dl>
      <ul className="mt-2 space-y-0.5 text-xs">
        {c.exhaust_eta && <li className="text-amber-800">Runs out about {when(c.exhaust_eta)} at the last hour's pace</li>}
        {c.relief_80 && <li>Back under 80% about {when(c.relief_80)} if nothing new is spent</li>}
        {c.available_again && <li>Groq said to retry after {when(c.available_again)}</li>}
        {c.status === 'resting' && <li>Skipped for {mins(c.resting_s)} more{c.resting_limit ? ` (${c.resting_limit})` : ''}; siblings answer meanwhile</li>}
        {Object.keys(c.limits_hit || {}).length > 0 && <li className="ink-2">Limits hit, 24h: {Object.entries(c.limits_hit).map(([k, v]) => `${k} ×${v}`).join(', ')}</li>}
        {c.groq_rpd_used != null && <li className="ink-2">Groq's headers: {fmtInt(c.groq_rpd_used)} of {fmtInt(c.groq_rpd_limit)} requests today, {fmtInt(c.groq_tpm_remaining)} tokens left this minute ({mins(c.groq_seen_s)} ago) <Measured /></li>}
        {c.gap && c.gap.gap > 0 && <li className="text-amber-800">At its last cut-off ({when(c.gap.t)}) Groq counted {fmtTok(c.gap.groq_used)} tokens; this site logged {fmtTok(c.gap.ours)}. {fmtPct(c.gap.gap_share)} came from elsewhere.</li>}
      </ul>
    </div>
  );
}

function ProviderCard({ p }: { p: any }) {
  const s = st(p.status);
  return (
    <div className="surface shadow-soft rounded-2xl p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0"><p className="text-sm font-bold">{p.title}</p><p className="ink-2 wrap-any text-xs">{p.model}</p></div>
        <span className="flex shrink-0 items-center gap-1.5 text-xs"><Dot tone={s.tone} />{p.status === 'resting' ? `resting ${mins(p.resting_s)}` : s.label}</span>
      </div>
      <div className="mt-3">
        <div className="mb-1 flex justify-between text-xs"><span>Calls, 24h</span><span className="tabular-nums"><b>{fmtPct(p.pct)}</b> <span className="ink-2">{fmtInt(p.used_24h)} / {fmtInt(p.daily_cap)}</span></span></div>
        <Meter value={p.used_24h} max={p.daily_cap || 1} label={`${p.title} calls used of its daily cap`} />
      </div>
      <p className="ink-2 mt-2 text-xs">{fmtInt(p.answers_7d)} answers in 7 days · {p.rpm}/min cap · since restart {fmtInt(p.ok_since_boot)} ok, {fmtInt(p.failed_since_boot)} failed{p.trains === 'yes' ? ' · free plan may train on prompts' : ''}</p>
      <p className="ink-2 mt-1 text-[11px]">Call counts live in server memory: a restart resets them, and the provider's own limit then decides.</p>
      {p.last_error && <p className="mt-1 text-xs text-rose-700">Last error: {p.last_error}</p>}
    </div>
  );
}

function ProviderTest({ ctx }: { ctx: Ctx }) {
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<any[] | null>(null);
  const [msg, setMsg] = useState('');
  const test = async () => {
    setBusy(true); setMsg('');
    try { const r = await ctx.api('/api/metrics/providers-check', { method: 'POST', body: JSON.stringify({}) }); setRes(r.results ?? []); if (r.note) setMsg(r.note); }
    catch (e: any) { setMsg(e.message || 'Could not run the check.'); }
    finally { setBusy(false); }
  };
  return (
    <div className="flex flex-wrap items-center gap-3">
      <button type="button" disabled={busy} onClick={test} className="tap-box rounded-full bg-brand-900 px-4 py-1.5 text-xs font-semibold text-white hover:bg-brand-700 disabled:opacity-50">{busy ? 'Testing…' : 'Test providers'}</button>
      <span className="ink-2 text-xs">One tiny request to each provider: confirms the key, the model name and that it answers.</span>
      {msg && <p className="ink-2 w-full text-xs">{msg}</p>}
      {res && res.length > 0 && <ul className="w-full space-y-1 text-xs">{res.map((c) => <li key={c.label}><Pill tone={c.ok ? 'good' : 'bad'}>{c.ok ? 'OK' : `failed${c.status ? ` (${c.status})` : ''}`}</Pill> <strong>{c.label}</strong> <span className="ink-2">{c.ok ? `${c.ms} ms` : c.error}</span></li>)}</ul>}
    </div>
  );
}

// ------------------------------------------------------------------ fallbacks
function Fallbacks({ d }: { d: any }) {
  const s = d.summary;
  const pos: any[] = d.positions;
  const first = pos.find((p) => p.position === 'first choice');
  const backups = pos.filter((p) => p.position === 'Groq backup model' || p.position === 'extra provider');
  const bAns = backups.reduce((a, p) => a + p.answers, 0);
  const bWell = bAns ? backups.reduce((a, p) => a + (p.well_rate ?? 0) * p.answers, 0) / bAns : null;
  const diff = first?.well_rate != null && bWell != null ? bWell - first.well_rate : null;
  return (
    <>
      <Notice tone={s.fallback_share_7d > 0.3 ? 'warn' : 'info'}>
        <b>{fmtPct(s.fallback_share_7d)}</b> of model answers in the last 7 days were not written by the first choice ({fmtInt(s.moved_7d)} of {fmtInt(s.model_answers_7d)}).
        {diff != null && <> Backup-written answers were “answered well” {fmtPct(bWell)} of the time against {fmtPct(first!.well_rate)} for the first choice ({diff >= 0 ? '+' : ''}{(diff * 100).toFixed(0)} pts).</>}
      </Notice>
      <Card title="Where requests fall back, last 7 days" help="From the model asked first to the one that actually wrote the answer, and the first reason it moved. 'Resting (skipped)' means Groq had refused that model moments earlier, so it was not called at all.">
        <HBars rows={d.flows.map((f: any) => ({ label: `${short(f.from)} → ${short(f.to)}`, value: f.n, right: `${fmtInt(f.n)}×`, sub: `${f.reason}${f.example ? ` · e.g. “${f.example}”` : ''}` }))} color="#c08a2b" empty="No fallbacks in the last 7 days." />
      </Card>
      <Card title="Does falling back hurt answers?" help={`Answers by who wrote them, last ${d.compare_days} days. 'Answered well' = not the fallback, had sources and did not say 'not found' (an automatic proxy). Thumbs are matched to the answer they rate by browser and question (${d.thumbs_joined} matched).`}>
        <SimpleTable head={['Written by', 'Answers', 'Share', 'Answered well', 'Said “not found”', 'No sources', 'Thumbs', 'Median time']}
          rows={pos.map((p) => [p.position, fmtInt(p.answers), fmtPct(p.share), fmtPct(p.well_rate), fmtPct(p.not_found_rate), fmtPct(p.no_sources_rate), p.up + p.down ? `${p.up} up · ${p.down} down` : '—', fmtMs(p.total_p50)])} />
        <p className="ink-2 mt-2 text-xs">Different models get different questions (backups write more at busy times), so read gaps as a signal to look closer, not proof. Small counts move a lot.</p>
      </Card>
    </>
  );
}

// ------------------------------------------------------------------ compare
function Compare({ d }: { d: any }) {
  const rows: any[] = d.compare;
  const order = writerOrder(d);
  const maxMs = Math.max(1, ...rows.map((r) => r.total_p50 ?? 0));
  return (
    <>
      <Card title={`Models side by side, last ${d.compare_days} days`} help="Attempts include refused and failed calls; OK rate = attempts that returned an answer. Model time is the model call alone; First token and Total are measured from the moment the question arrived (retrieval included). Quality columns are automatic proxies.">
        <SimpleTable head={['Writer', 'Answers', 'Share', 'Answered well', '“Not found”', 'Thumbs up / down', 'OK rate', 'Total p50 / p95', 'Model p50 / p95', 'First token', 'Attempts', 'Errors', 'Avg prompt / written']}
          rows={rows.map((r) => [<span key="w" className="flex items-center gap-1.5 font-semibold"><span aria-hidden className="h-2.5 w-2.5 rounded-sm" style={{ background: catColor(name(r.writer), order.indexOf(r.writer)) }} />{name(r.writer)}{r.kind === 'provider' && <Pill tone="info">provider</Pill>}</span>,
            fmtInt(r.answers), fmtPct(r.share), fmtPct(r.well_rate), fmtPct(r.not_found_rate), r.up + r.down ? `${r.up} / ${r.down}` : '—', fmtPct(r.ok_rate),
            `${fmtMs(r.total_p50)} / ${fmtMs(r.total_p95)}`, `${fmtMs(r.p50_ms)} / ${fmtMs(r.p95_ms)}`, fmtMs(r.ttft_p50), fmtInt(r.attempts),
            Object.entries(r.errors).map(([k, v]) => `${k.replace('_', ' ')} ${v}`).join(', ') || '—', r.avg_prompt == null ? '—' : `${fmtInt(r.avg_prompt)} / ${fmtInt(r.avg_written)}`])} empty="No model answers in this period." />
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Median answer time by writer"><HBars rows={rows.filter((r) => r.total_p50 != null).map((r) => ({ label: name(r.writer), value: r.total_p50, right: `${fmtMs(r.total_p50)} (model ${fmtMs(r.p50_ms)})` }))} max={maxMs} color="#4673b3" /></Card>
        <Card title="Reliability: attempts that answered"><HBars rows={rows.filter((r) => r.attempts).map((r) => ({ label: name(r.writer), value: (r.ok_rate ?? 0) * 100, right: `${fmtPct(r.ok_rate)} of ${fmtInt(r.attempts)}` }))} max={100} color="#3d8f86" /></Card>
      </div>
    </>
  );
}

// ------------------------------------------------------------------ history
function History({ d }: { d: any }) {
  const days: any[] = d.history.days, hours: any[] = d.history.hours;
  const order = writerOrder(d);
  const present = new Set([...days, ...hours].flatMap((r) => Object.keys(r.answers)));
  const writers = order.filter((w) => present.has(w) || d.chain.includes(w));     // same position = same colour in every chart
  const relabel = (o: Record<string, number>) => Object.fromEntries(Object.entries(o).map(([k, v]) => [name(k), v]));
  const hourLabel = (t: string) => pac(t, { hour: 'numeric' }).replace(' ', '').toLowerCase();
  const cutoffs = d.groq_hourly as any[];
  return (
    <>
      <Card title="Who wrote the answers, per day (14 days)" help="Answers that needed a model, by the model or provider that wrote them. 'Fallback answer' = none could.">
        <Stacked title="Answers per day by writer" data={days.map((x) => ({ label: x.label, parts: relabel(x.answers) }))} order={writers.map(name)} />
      </Card>
      <Card title="Groq tokens per day, by model (14 days)" help="Tokens this site logged per Pacific day. Groq's limit is a rolling 24 hours, so a day here is a guide, not the limit itself.">
        <Stacked title="Groq tokens per day by model" data={days.map((x) => ({ label: x.label, parts: x.tokens }))} order={writers.filter((w) => w.includes("/")).map(name)} />
        <p className="ink-2 mt-1 text-xs">The daily limit is {fmtTok(d.limits.tpd)} tokens per model.</p>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Last 24 hours: answers per hour"><Stacked title="Answers per hour by writer" data={hours.map((h) => ({ label: hourLabel(h.t), parts: relabel(h.answers) }))} order={writers.map(name)} height={110} /></Card>
        <Card title="Last 24 hours: Groq tokens and cut-offs per hour">
          <Lines title="Groq tokens and cut-offs per hour" labels={cutoffs.map((h) => hourLabel(h.t))} series={[{ name: 'tokens (thousands)', values: cutoffs.map((h) => Math.round(h.tokens / 100) / 10), color: '#1b4177' }, { name: 'cut-offs', values: cutoffs.map((h) => h.n429), color: '#b5607a' }, { name: 'fallback answers', values: cutoffs.map((h) => h.degraded), color: '#c08a2b', dashed: true }]} fmt={(v) => (v == null ? '—' : String(v))} height={110} />
        </Card>
      </div>
    </>
  );
}

// ------------------------------------------------------------------ tokens & background
function Tokens({ d, m }: { d: any; m: any }) {
  const b = d.background;
  const AUD: Record<string, string> = { user: 'Real visitors', internal: 'You (internal browsers)', test: 'Tests and evaluations via the live site', bot: 'Bots', system: 'Server warm-ups' };
  const t24 = (b.by_audience['24h'] as any[]).reduce((a, x) => a + x.tokens, 0);
  return (
    <>
      <Card title="Who spent Groq tokens" help={b.note}>
        <div className="grid gap-4 md:grid-cols-2">
          {(['24h', '7d'] as const).map((k) => (
            <div key={k}>
              <p className="ink-2 mb-1.5 text-[11px] font-bold uppercase tracking-wider">{k === '24h' ? 'Last 24 hours' : 'Last 7 days'} <Measured /></p>
              <HBars rows={(b.by_audience[k] as any[]).map((x) => ({ label: AUD[x.aud] ?? x.aud, value: x.tokens, right: `${fmtTok(x.tokens)} · ${fmtInt(x.answers)} answers` }))} empty="No tokens logged." />
            </div>
          ))}
        </div>
        <p className="ink-2 mt-3 text-xs">Warm-ups: {b.warmup.logged ? <>{fmtTok(b.warmup.tokens_24h)} tokens in 24h, {fmtTok(b.warmup.tokens_7d)} in 7 days <Measured /></> : <>not logged before this version, so not in the bars above <Estimate /> (see below)</>} · Render restarts: {fmtInt(b.warmup.boots_24h)} in 24h, {fmtInt(b.warmup.boots_7d)} in 7 days (the free plan sleeps when idle and wakes on the next visit; from this version a wake of the same deploy within 12 hours skips the warm-up).</p>
      </Card>
      <Card title="Spent outside the live site" help="Groq states its own organisation-wide daily count only in a cut-off message. The gap between that count and what this site logged in the 24 hours before is usage the dashboard cannot see: local servers or evaluations using the production key, and warm-ups before they were logged.">
        {!b.gaps.length ? <Empty>No daily-limit cut-off with Groq's count in the loaded history, so the gap cannot be measured yet.</Empty> : (
          <SimpleTable head={['Model', 'Cut-off at', 'Groq counted', 'This site logged', 'Elsewhere', 'Share']} rows={b.gaps.map((g: any) => [g.model, when(g.t), fmtInt(g.groq_used), fmtInt(g.ours), <b key="g">{fmtInt(g.gap)}</b>, fmtPct(g.gap_share)])} />
        )}
        <p className="ink-2 mt-2 text-xs"><Measured /> both numbers are measured; the difference is exact for that moment. Total logged in the last 24 hours: {fmtTok(t24)}.</p>
      </Card>
      <Card title="What background runs would cost" help="Not measured: these runs happen outside the live site. Each is costed at the measured average answer, and only spends the free plan if it uses the production key.">
        <SimpleTable head={['Run', 'Tokens', 'Basis', '']} rows={b.estimates.map((x: any) => [x.what, x.tokens == null ? '—' : `~${fmtTok(x.tokens)}`, <span key="b" className="ink-2 block max-w-md whitespace-normal text-xs">{x.basis}</span>, <Estimate key="e" />])} />
        <p className="ink-2 mt-2 text-xs">Average answer: {fmtInt(b.avg_tokens_per_answer)} tokens (measured, last 7 days). Daily limit per model: {fmtTok(d.limits.tpd)}.</p>
      </Card>
      <TokenBreakdown tb={m.token_breakdown} />
    </>
  );
}

// ------------------------------------------------------------------ Groq live
function GroqLive({ d, ctx }: { d: any; ctx: Ctx }) {
  const live = ctx.m.server?.groq_live;
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const check = async () => {
    setBusy(true); setMsg('');
    try { await ctx.api('/api/metrics/groq-check', { method: 'POST', body: JSON.stringify({}) }); ctx.reload(); setMsg('Asked Groq. Numbers below are updated.'); }
    catch (e: any) { setMsg(e.message || 'Could not reach Groq.'); }
    finally { setBusy(false); }
  };
  return (
    <>
      <Card title="What Groq says" right={<button type="button" disabled={busy} onClick={check} className="tap-box rounded-full bg-brand-900 px-4 py-1.5 text-xs font-semibold text-white hover:bg-brand-700 disabled:opacity-50">{busy ? 'Checking…' : 'Check now'}</button>}
        help="Read from Groq's response headers: requests per day and tokens per minute remaining, organisation wide. Groq does not send the daily token count in headers. Cleared when the server restarts.">
        {msg && <p className="ink-2 mb-2 text-xs" role="status">{msg}</p>}
        {!live || !Object.keys(live.models || {}).length ? <Empty>Nothing since the last restart. Press Check now.</Empty> : (
          <SimpleTable head={['Model', 'Requests left today', 'Tokens left this minute', 'Seen']} rows={Object.entries(live.models).map(([k, v]: any) => [k, `${fmtInt(v.rpd_remaining)} of ${fmtInt(v.rpd_limit)}`, `${fmtInt(v.tpm_remaining)} of ${fmtInt(v.tpm_limit)}`, `${mins(v.age_s)} ago`])} />
        )}
      </Card>
      <Card title="Recent cut-offs" help="Used and Limit are Groq's own numbers from its error message. Retry is how long Groq said to wait.">
        <SimpleTable empty="No cut-offs in the last 24 hours." head={['When', 'Model', 'Used', 'Limit', 'Retry in', 'What the visitor got']}
          rows={d.recent_cutoffs.map((c: any) => [when(c.t), c.model ?? '—', c.used == null ? '—' : fmtInt(c.used), c.cap == null ? '—' : fmtInt(c.cap), mins(c.retry_s), <Pill key="o" tone={c.outcome === 'degraded' ? 'bad' : 'warn'}>{c.outcome === 'degraded' ? 'fallback answer' : c.outcome === 'fallback' ? 'backup model' : 'retried'}</Pill>])} />
      </Card>
      <p className="ink-2 text-xs">{d.note}</p>
    </>
  );
}
