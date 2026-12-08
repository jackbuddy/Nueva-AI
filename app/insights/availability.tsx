'use client';

import { useState } from 'react';
import { Card, fmtInt, fmtPct, Meter, Pill } from './ui';
import type { Ctx } from './sections';

/* eslint-disable @typescript-eslint/no-explicit-any */
// "AI availability": did everyone who needed the model get a real answer, who wrote it (Groq or an extra provider, llm_providers.py), and is each provider healthy.
// Numbers come from availability.py (answers) and the live server status (m.server.providers: configured providers, their counts, rests and last errors).

const WHO: Record<string, string> = { groq: 'Groq (free)', cloudflare: 'Cloudflare', github: 'GitHub Models', gemini: 'Gemini', openrouter: 'OpenRouter', cerebras: 'Cerebras', groq_paid: 'Groq (paid)' };
export const who = (k: string) => WHO[k] ?? (k.startsWith('custom') ? `Custom ${k.slice(6)}` : k);

export function attentionItems(m: any): { tone: 'bad' | 'warn' | 'info'; title: string; detail?: string }[] {
  const a = m.availability;
  const provs: any[] = m.server?.providers ?? [];
  const out: { tone: 'bad' | 'warn' | 'info'; title: string; detail?: string }[] = [];
  if (a?.degraded_30m) out.push({ tone: 'bad', title: `${a.degraded_30m} question${a.degraded_30m === 1 ? '' : 's'} got the fallback answer in the last 30 minutes`, detail: provs.length ? 'Groq and every extra provider were limited or failing.' : 'Groq was limited and no extra provider is set up.' });
  const broken = provs.filter((p) => p.last_error && /^(401|403|404)/.test(p.last_error));
  for (const p of broken) out.push({ tone: 'warn', title: `${p.title} is rejecting requests`, detail: `${p.last_error}. Check its key and model name in Render.` });
  if (m.server && !provs.length && (a?.last_7d?.degraded ?? 0) > 0) out.push({ tone: 'info', title: 'No backup providers are set up', detail: 'When Groq hits its limits visitors get facts-and-links answers. See docs/LLM_PROVIDERS.md.' });
  return out;
}

export function AvailabilityCard({ m, api, reload }: Ctx) {
  const a = m.availability;
  const provs: any[] = m.server?.providers ?? [];
  const [busy, setBusy] = useState(false);
  const [check, setCheck] = useState<any[] | null>(null);
  const [msg, setMsg] = useState('');
  const test = async () => {
    setBusy(true); setMsg('');
    try { const r = await api('/api/metrics/providers-check', { method: 'POST', body: JSON.stringify({}) }); setCheck(r.results ?? []); if (r.note) setMsg(r.note); reload(); }
    catch (e: any) { setMsg(e.message || 'Could not run the check.'); }
    finally { setBusy(false); }
  };
  if (!a) return null;
  const cur = a.last_24h, wk = a.last_7d;
  const stats = new Map<string, any>((a.providers ?? []).map((p: any) => [p.label, p]));
  const answered = new Map<string, number>((cur.by_writer ?? []).map((w: any) => [w.who, w.answers]));
  const maxH = Math.max(1, ...a.hours.map((h: any) => h.needed));

  return (
    <Card title="AI availability, last 24 hours" help="Questions that needed a model: a model wrote the answer, or none could and the facts-and-links fallback was shown. Lunch, calendar, canned and cached answers need no model and are not counted.">
      <div className="flex flex-wrap items-end gap-x-8 gap-y-3">
        <div>
          <p className="text-3xl font-bold tabular-nums">{cur.availability == null ? '—' : fmtPct(cur.availability)}</p>
          <p className="ink-2 text-xs">got a real answer ({fmtInt(cur.needed - cur.degraded)} of {fmtInt(cur.needed)})</p>
        </div>
        <div>
          <p className="text-lg font-semibold tabular-nums">{wk.availability == null ? '—' : fmtPct(wk.availability)}</p>
          <p className="ink-2 text-xs">last 7 days · {fmtInt(wk.degraded)} fallback answers</p>
        </div>
        <Pill tone={a.level === 'ok' ? 'good' : a.level === 'bad' ? 'bad' : 'warn'}>{a.level === 'ok' ? 'Everyone got an answer' : a.level === 'bad' ? 'Fallbacks right now' : 'Some fallbacks today'}</Pill>
      </div>

      <div className="mt-4 flex h-10 items-end gap-0.5" role="img" aria-label="Questions per hour over the last 24 hours; red marks fallback answers">
        {a.hours.map((h: any, i: number) => (
          <div key={i} className="flex flex-1 flex-col justify-end" title={`${h.needed} questions, ${h.degraded} fallbacks`}>
            {h.degraded > 0 && <div className="rounded-t-sm bg-rose-500" style={{ height: `${(h.degraded / maxH) * 40}px` }} />}
            <div className={`${h.degraded ? '' : 'rounded-t-sm'} bg-brand-300`} style={{ height: `${((h.needed - h.degraded) / maxH) * 40}px` }} />
          </div>
        ))}
      </div>

      <h3 className="mb-2 mt-4 text-xs font-semibold uppercase tracking-wide">Who wrote the answers</h3>
      <ul className="space-y-1 text-sm">
        <li className="flex justify-between"><span>{who('groq')}</span><span className="tabular-nums">{fmtInt(answered.get('groq') ?? 0)}</span></li>
        {provs.map((p) => {
          const s = stats.get(p.label);
          const tone = p.last_error && /^(401|403|404)/.test(p.last_error) ? 'bad' : p.resting_s ? 'warn' : 'good';
          return (
            <li key={p.label} className="surface-2 rounded-xl px-3 py-2">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="font-semibold">{p.title} <span className="ink-2 text-xs font-normal">{p.model}</span></span>
                <span className="tabular-nums">{fmtInt(answered.get(p.name) ?? 0)} answers</span>
              </div>
              <div className="mt-1"><Meter value={p.used_24h} max={p.daily_cap} label={`${p.title} calls used of its daily cap`} /></div>
              <p className="ink-2 mt-1 text-xs">
                <Pill tone={tone}>{tone === 'bad' ? 'rejecting' : p.resting_s ? `resting ${Math.ceil(p.resting_s / 60)} min` : 'ready'}</Pill>{' '}
                {fmtInt(p.used_24h)} / {fmtInt(p.daily_cap)} calls in 24h
                {s ? ` · ${s.rate_limit} limited, ${s.error} errors${s.avg_ms ? `, ${(s.avg_ms / 1000).toFixed(1)}s avg` : ''}` : ''}
                {p.trains === 'yes' ? ' · free plan may train on prompts' : p.trains === 'depends' ? ' · data use depends on the model' : ''}
              </p>
              {p.last_error && <p className="mt-1 text-xs text-rose-700">Last error: {p.last_error}</p>}
            </li>
          );
        })}
        {!provs.length && <li className="ink-2 text-xs">No extra providers set up. When Groq is limited, visitors get the fallback answer.</li>}
        <li className="flex justify-between"><span>Fallback (no model available)</span><span className="tabular-nums">{fmtInt(cur.degraded)}</span></li>
      </ul>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button type="button" disabled={busy} onClick={test} className="tap-box rounded-full bg-brand-900 px-4 py-1.5 text-xs font-semibold text-white hover:bg-brand-700 disabled:opacity-50">{busy ? 'Testing…' : 'Test providers'}</button>
        <span className="ink-2 text-xs">Sends one tiny request to each provider: confirms the key, the model name and that it answers.</span>
      </div>
      {msg && <p className="ink-2 mt-2 text-xs">{msg}</p>}
      {check && check.length > 0 && (
        <ul className="mt-2 space-y-1 text-xs">
          {check.map((c) => <li key={c.label}><Pill tone={c.ok ? 'good' : 'bad'}>{c.ok ? 'OK' : `failed${c.status ? ` (${c.status})` : ''}`}</Pill> <strong>{c.label}</strong> <span className="ink-2">{c.ok ? `${c.ms} ms` : c.error}</span></li>)}
        </ul>
      )}

      {a.examples?.length > 0 && (
        <details className="mt-4">
          <summary className="cursor-pointer text-xs font-semibold">Recent fallback answers ({a.examples.length})</summary>
          <ul className="mt-2 space-y-1 text-xs">
            {a.examples.map((x: any, i: number) => <li key={i}><span className="ink-2">{new Date(x.t).toLocaleString()}</span> · {x.query} <span className="ink-2">(tried {x.tried.join(', ') || 'nothing'})</span></li>)}
          </ul>
        </details>
      )}
    </Card>
  );
}
