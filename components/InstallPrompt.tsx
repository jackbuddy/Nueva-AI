'use client';

import { useEffect, useRef, useState } from 'react';
import { Share, X } from 'lucide-react';
import { Logo } from './Logo';
import { track } from '@/lib/analytics';
import { installPlatform, isStandalone, onInstallReady, promptInstall } from '@/lib/install';
import { readVisit, ux, updateUx } from '@/lib/visit';
import { canShowInstall, type InstallPlatform } from '@/lib/ux-logic';

/**
 * Gentle add-to-home-screen / install card. Offered after real value (second visit or three answers), never mid-task, with long
 * cooldowns (rules: lib/ux-logic.ts). It can appear in two places: on the idle home screen, and right under a finished answer.
 * The second matters most: someone who has just had three answers is in a conversation, so the home screen is not on show and
 * a home-only card almost never reached them (7 showings in 157 new browsers, none accepted, December 2026).
 * Once shown, it stays offered on this page (under each new answer, or at home) until it is used or dismissed, and is counted once.
 */
type Where = 'home' | 'answer';
let offered: InstallPlatform = null;   // shown on this page and not yet closed
let closed = false;                      // used or dismissed on this page
const subs = new Set<() => void>();
const notify = () => subs.forEach((f) => f());

export function InstallPrompt({ idle, where = 'home', onShow }: { idle: boolean; where?: Where; onShow?: () => void }) {
  const [, setTick] = useState(0);
  const [ready, setReady] = useState(0);   // the browser's install offer can arrive after load: check again when it does

  useEffect(() => {
    const f = () => setTick((t) => t + 1);
    subs.add(f);
    const off = onInstallReady(() => setReady((r) => r + 1));
    return () => { subs.delete(f); off(); };
  }, []);

  useEffect(() => {
    if (offered || closed || !idle) return;
    const t = setTimeout(() => {
      try {
        if (offered || closed) return;
        const u = ux();
        const p = installPlatform();
        const ok = canShowInstall({ platform: p, standalone: isStandalone(), visit: readVisit().visit, answers: u.answers, dismissed: u.install.dismissed, lastShown: u.install.lastShown, installed: u.install.installed, idle: true, now: Date.now() });
        if (!ok || !p) return;
        offered = p;
        updateUx((x) => { x.install.lastShown = Date.now(); });
        track('install_prompt_shown', { platform: p, where });
        notify();
      } catch {}
    }, where === 'answer' ? 1200 : 3500);
    return () => clearTimeout(t);
  }, [idle, where, ready]);

  const platform = offered;
  const visible = !!platform && !closed && idle;
  const showRef = useRef(onShow);
  showRef.current = onShow;
  useEffect(() => { if (visible) showRef.current?.(); }, [visible]);   // each time it comes into view (e.g. under a new answer), let the page bring it on screen
  if (!visible) return null;

  const close = () => { closed = true; offered = null; notify(); };
  const dismiss = () => { updateUx((u) => { u.install.dismissed = [...u.install.dismissed, Date.now()]; }); track('install_dismiss', { platform, where }); close(); };
  const accept = async () => {
    const r = await promptInstall();
    if (r === 'accepted') { updateUx((u) => { u.install.installed = true; }); track('install_accept', { platform, where }); }
    else { updateUx((u) => { u.install.dismissed = [...u.install.dismissed, Date.now()]; }); track('install_dismiss', { platform, where, via: 'native' }); }
    close();
  };

  const desktop = platform === 'desktop';
  return (
    <aside aria-label={desktop ? 'Install Nueva AI' : 'Add to home screen'}
           className={`surface shadow-lift animate-rise flex items-start gap-3 rounded-2xl bg-white p-3.5 ${where === 'answer' ? 'ml-[38px] mt-3 max-w-md' : 'mt-8'}`}>
      <Logo size={32} />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold text-brand-900">{desktop ? 'Keep Nueva AI one click away' : 'Keep Nueva AI on your home screen'}</p>
        {platform === 'ios' ? (
          <p className="ink-2 mt-0.5 text-[13px] leading-snug">Tap <Share className="mx-0.5 inline h-3.5 w-3.5 -translate-y-px" aria-label="Share" /> in Safari, then <b className="font-semibold text-brand-800">Add to Home Screen</b>.</p>
        ) : (
          <>
            <p className="ink-2 mt-0.5 text-[13px] leading-snug">{desktop ? 'Install it as its own window for today’s lunch, games and answers.' : 'One tap to today’s lunch, games and answers.'}</p>
            <button type="button" onClick={accept} className="tap-box mt-2 rounded-full bg-brand-900 px-4 py-1.5 text-[13px] font-semibold text-white hover:bg-brand-700">{desktop ? 'Install' : 'Add to home screen'}</button>
          </>
        )}
      </div>
      <button type="button" onClick={dismiss} aria-label="Dismiss" className="tap-box -mr-1.5 -mt-1.5 h-11 w-11 shrink-0 rounded-full hover:bg-[var(--surface-2)]"><X className="h-4 w-4" aria-hidden /></button>
    </aside>
  );
}
