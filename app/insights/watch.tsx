'use client';

import { useCallback, useEffect, useState } from 'react';
import { Card, Empty, fmtInt, fmtPct, HBars, Kpi, Notice, Pill, SimpleTable } from './ui';
import type { Ctx } from './sections';
import { Detail, WallPill, when } from './moderate';

/* eslint-disable @typescript-eslint/no-explicit-any */
// The per-question token split (shown on Models → Tokens) and the watch list of browsers that look like abuse (watch.py).


export function TokenBreakdown({ tb }: { tb: any }) {
  if (!tb || !tb.answers) return <Card title="Where the tokens go, per question"><Empty>No answers with provider token counts in this range yet. New answers record the split; older ones cannot be broken down.</Empty></Card>;
  const parts: any[] = (tb.parts || []).filter((x: any) => x.avg != null);
  const comp = tb.completion;
  const rows = [
    ...parts.map((x) => ({ label: x.label, value: x.avg, right: `${fmtInt(x.avg)} tokens`, sub: undefined as string | undefined })),
    ...(comp ? [comp.reasoning_avg != null
      ? { label: 'Model thinking (reasoning, hidden)', value: comp.reasoning_avg, right: `${fmtInt(comp.reasoning_avg)} tokens`, sub: undefined }
      : { label: 'Answer written (includes any hidden thinking)', value: comp.avg, right: `${fmtInt(comp.avg)} tokens`, sub: undefined }] : []),
    ...(comp && comp.visible_avg != null ? [{ label: 'Answer text the visitor sees', value: comp.visible_avg, right: `${fmtInt(comp.visible_avg)} tokens`, sub: undefined }] : []),
    ...(tb.wasted && tb.wasted.tokens ? [{ label: 'Wasted on empty replies that were retried (averaged over all answers)', value: Math.round(tb.wasted.tokens / tb.answers), right: `${fmtInt(Math.round(tb.wasted.tokens / tb.answers))} tokens`, sub: undefined }] : []),
  ];
  return (
    <Card title="Where the tokens go, per question" help="Averages over every answer in the selected range that called the model (cached answers, lunch, calendar and canned replies cost no Groq tokens). The prompt is what we send; the completion is what Groq writes back. Both count against the limit.">
      <div className="mb-3 grid gap-3 sm:grid-cols-4">
        <Kpi label="Average per answered question" value={fmtInt(tb.avg_total)} sub={`${fmtInt(tb.answers)} answers measured`} />
        <Kpi label="Sent to the model (prompt)" value={fmtInt(tb.avg_prompt)} sub={tb.context_share != null ? `${fmtPct(tb.context_share)} is retrieved school info` : undefined} />
        <Kpi label="Written back (completion)" value={fmtInt(comp?.avg)} sub={comp?.reasoning_avg != null ? `${fmtInt(comp.reasoning_avg)} is hidden thinking` : 'thinking not reported'} />
        <Kpi label="Wasted on retries" value={tb.wasted ? fmtInt(tb.wasted.tokens) : '0'} sub={tb.wasted && tb.wasted.answers ? `${tb.wasted.answers} answers, ${fmtPct(tb.wasted.share, 1)} of all tokens` : 'none in this range'} />
      </div>
      <HBars rows={rows} empty="The prompt split is only recorded for answers made after this feature shipped." />
      <p className="ink-2 mt-2 text-xs">{tb.embedding?.note}</p>
      {tb.by_route?.length > 0 && (
        <div className="mt-4"><SimpleTable caption="By route and model" head={['Group', 'Answers', 'Avg prompt', 'Avg written']}
          rows={[...tb.by_model.map((x: any) => [x.model, fmtInt(x.answers), fmtInt(x.avg_prompt), fmtInt(x.avg_completion)]), ...tb.by_route.map((x: any) => [`route: ${x.route}`, fmtInt(x.answers), fmtInt(x.avg_prompt), fmtInt(x.avg_completion)])]} /></div>
      )}
      <div className="mt-4">
        <SimpleTable caption="Most expensive questions in this range" empty="None." head={['When', 'Question', 'Total', 'Prompt', 'Context', 'Written', 'Thinking', 'Wasted']}
          rows={(tb.top || []).map((x: any) => [when(x.t), <span key="q" className="wrap-any">{x.q || '—'}</span>, fmtInt(x.prompt + x.completion + (x.wasted || 0)), fmtInt(x.prompt), x.tb ? `${fmtInt(x.tb.ctx)}${x.chunks ? ` (${x.chunks} docs)` : ''}` : '—', fmtInt(x.completion), x.reasoning ? fmtInt(x.reasoning) : '—', x.wasted ? fmtInt(x.wasted) : '—'])} />
      </div>
      <p className="ink-2 mt-2 text-xs">{tb.note}</p>
    </Card>
  );
}

export const OPEN_KEY = 'insights.openBrowser';
function HistoryButton({ id, onOpen }: { id: string; onOpen: (id: string) => void }) {
  return (
    <button type="button" onClick={() => onOpen(id)} aria-label={`Open all history for browser ${id}`}
      className="tap-box flex min-h-11 items-center gap-2 rounded-xl bg-brand-900 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700">
      <span>View history</span><code className="rounded bg-white/15 px-1.5 py-0.5 text-[11px]">{id}</code><span aria-hidden>→</span>
    </button>
  );
}

const LEVEL: Record<string, { label: string; tone: 'bad' | 'warn' | 'info' | 'neutral' }> = { high: { label: 'High', tone: 'bad' }, watch: { label: 'Watch', tone: 'warn' }, flagged: { label: 'Flagged', tone: 'info' }, normal: { label: 'Named', tone: 'neutral' } };
const levelOf = (l: string) => LEVEL[l] ?? LEVEL.normal;     // an unknown level must never crash the table

export function WatchList({ api, days }: Ctx) {
  const [w, setW] = useState<any>(null);
  const [err, setErr] = useState('');
  const [open, setOpen] = useState<string | null>(() => { try { const v = sessionStorage.getItem(OPEN_KEY); if (v) sessionStorage.removeItem(OPEN_KEY); return v; } catch { return null; } });
  const load = useCallback(async () => { try { setW(await api(`/api/metrics/watch?days=${days || 90}`)); setErr(''); } catch (e: any) { setErr(e.message || 'Could not load.'); } }, [api, days]);
  useEffect(() => { load(); }, [load]);
  if (err) return <Notice tone="warn">{err}</Notice>;
  if (!w) return <Empty>Loading…</Empty>;
  if (open) return <Detail id={open} days={days || 90} api={api} onBack={() => { setOpen(null); load(); }} />;
  return (
    <div className="space-y-4">
      {w.quota && (
        <Card title="Reserved for real users" help="When the free daily capacity is this full, only browsers with no strikes, not flagged, and light use get model answers. Everyone keeps lunch, calendar, links and saved answers. A single browser is also held after the per-browser ceiling.">
          <div className="grid gap-3 sm:grid-cols-3">
            <Kpi label="Daily capacity used" value={fmtPct(w.quota.pool_pct)} sub={`reserve starts at ${fmtPct(w.quota.reserve_at)}`} />
            <Kpi label="Per-browser ceiling" value={fmtInt(w.quota.browser_cap)} sub="tokens in a rolling 24 hours" />
            <Kpi label="Counts as heavy" value={fmtInt(w.quota.heavy)} sub={`${w.quota.flagged} flagged browsers held first`} />
          </div>
          {w.quota.pool_pct >= w.quota.reserve_at && <p className="mt-3"><Pill tone="warn">Reserve mode is on</Pill></p>}
        </Card>
      )}
      <Card title="Browsers worth a look" help={w.note}>
        <p className="ink-2 mb-3 text-xs">{w.considered} browsers asked something in this range; {w.browsers.length} are listed. High is a score of {w.thresholds.high}+, watch is {w.thresholds.watch}+. Nothing here blocks anyone.</p>
        <SimpleTable empty="No browser stands out." head={['History', 'Level', 'Wall', 'Score', 'Questions', 'Tokens', 'Share', 'Signals', 'Examples']}
          rows={w.browsers.map((b: any) => {
            const sig = [...Object.entries(b.signals.guard).map(([k, n]) => `${w.labels[k] ?? k} ×${n}`), b.signals.refused_other ? `refused ×${b.signals.refused_other}` : '', b.signals.burst ? 'burst' : '', b.signals.repeated_questions ? 'repeats' : '', b.signals.rate_limited ? `rate-limited ×${b.signals.rate_limited}` : ''].filter(Boolean);
            return [<span key="i"><HistoryButton id={b.id} onOpen={setOpen} />{b.name && <span className="mt-1 block text-xs font-semibold">{b.name}</span>}</span>, <Pill key="l" tone={levelOf(b.level).tone}>{levelOf(b.level).label}</Pill>, <WallPill key="w" w={b.wall} />, b.score, fmtInt(b.questions), fmtInt(b.tokens), fmtPct(b.signals.token_share),
              <span key="s" className="block max-w-xs whitespace-normal text-xs">{sig.join(' · ') || '—'}{b.note ? <em> — {b.note}</em> : null}</span>,
              <span key="x" className="ink-2 block max-w-xs whitespace-normal text-xs">{b.samples.map((s: string) => `“${s}”`).join(' ')}</span>];
          })} />
      </Card>
      {w.wall_only?.length > 0 && (
        <Card title="Struck or blocked, not on the list above" help="Browsers the wall has acted on that the score would not list in this range.">
          <SimpleTable head={['History', 'Wall', 'Last attack']} rows={w.wall_only.map((x: any) => [<HistoryButton key="i" id={x.id} onOpen={setOpen} />, <WallPill key="w" w={x} />, x.last_cat ?? '—'])} />
        </Card>
      )}
    </div>
  );
}
