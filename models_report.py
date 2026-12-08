"""Insights → Models: every model and provider that writes answers, how much of each one's limit is used, where requests fall back and why,
how the writers compare (speed, errors, answer quality), and how many tokens go to things other than visitors' questions.

Pure: events in, dict out (see test_models_report.py). Every audience counts here, like groq_usage: a test question spends the same free plan.
Events are objects with .t (aware datetime), .name, .p (props), .anon, .aud ("user" | "internal" | "test" | "bot" | "system").

Measured vs estimated is explicit in the payload: every number that is not read from an event or from Groq itself carries `est: True` or sits
under a key named `estimates`, with the assumption written next to it.
"""
from collections import Counter, defaultdict
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo

import groq_usage

UTC = timezone.utc
PACIFIC = ZoneInfo("America/Los_Angeles")

# How many model questions each evaluation asks by default (scripts/eval_*.py). Used only for clearly labelled estimates of what a run costs.
EVAL_RUNS = [
    ("eval_golden.py", 25, "golden answers check (--limit 0 asks all)"),
    ("eval_quality.py --mode llm", 15, "answer quality sample (--full asks all)"),
    ("eval_redteam.py", 5, "red-team model questions"),
    ("Nightly quality (manual)", 20, "GitHub Actions, uses a fake key unless changed"),
    ("check_providers.py", 6, "per provider and Groq"),
]
REASON = {"rate_limit": "rate limit", "overloaded": "overloaded", "timeout": "timeout", "connection": "connection failed", "server_error": "server error",
          "other": "other error", "skipped": "skipped while resting"}
LIMIT_NAME = {"TPD": "daily tokens", "TPM": "tokens per minute", "RPD": "daily requests", "RPM": "requests per minute", "?": "limit not stated"}


def _pct(values, p):
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    k = (len(v) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(v) - 1)
    return round(v[lo] + (v[hi] - v[lo]) * (k - lo))


def _ratio(a, b, nd=3):
    return round(a / b, nd) if b else None


def _norm(q) -> str:
    import re
    return re.sub(r"[^a-z0-9 ]+", "", str(q or "").lower()).strip()[:100]


def writer_of(p: dict) -> str | None:
    """Who wrote an answer: a Groq model name, an extra provider name ('gemini'), 'fallback' (no model could), or None (no model needed)."""
    if p.get("degraded") or p.get("route") == "degraded":
        return "fallback"
    m = p.get("model")
    if not m or (p.get("route") not in (None, "llm")):
        return None
    m = str(m)
    return m.split(":", 1)[0] if ":" in m else m


def _tokens(p: dict) -> int:
    return int(p.get("pt") or 0) + int(p.get("ct") or 0)


def _well(p: dict) -> bool:
    return not (p.get("degraded") or p.get("no_context") or p.get("fallback"))


def _relief(times_tokens: list[tuple], cap: int, now, share: float) -> str | None:
    """Rolling 24 h window: the time at which this model's counted usage falls to `share` of the cap if nothing new is spent (old tokens age out).
    None when it is already below."""
    used = sum(t for _, t in times_tokens)
    if used <= cap * share:
        return None
    for ts, tk in sorted(times_tokens):
        used -= tk
        if used <= cap * share:
            return (ts + timedelta(hours=24)).isoformat()
    return (now + timedelta(hours=24)).isoformat()


def section(events, now, chain: list[str], limits: dict | None = None, hist_days: int = 14, compare_days: int = 7) -> dict:
    """The part computed from events (cacheable). overlay() adds the live server status on every request."""
    now = now.astimezone(UTC)
    L = {**groq_usage.LIMITS, **(limits or {})}
    d1, d7, m30 = now - timedelta(hours=24), now - timedelta(days=7), now - timedelta(minutes=30)
    dc = now - timedelta(days=compare_days)
    today_p = now.astimezone(PACIFIC).date()
    days = [today_p - timedelta(days=hist_days - 1 - i) for i in range(hist_days)]
    day_keys = {d.isoformat(): i for i, d in enumerate(days)}
    hour0 = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)

    answers = sorted((e for e in events if e.name == "chat_answered"), key=lambda e: e.t)
    hist_day = [{"day": d.isoformat(), "label": d.strftime("%b %-d"), "answers": Counter(), "tokens": Counter()} for d in days]
    hist_hour = [{"t": (hour0 + timedelta(hours=i)).isoformat(), "answers": Counter(), "tokens": Counter()} for i in range(24)]
    tok_times = defaultdict(list)                     # Groq model -> [(t, tokens)] in the last 24 h (for the rolling-window relief times)
    req_24h = Counter()
    wasted_24h = Counter()
    flows = Counter()
    flow_examples = {}
    lim_hits = Counter()
    gap_at = {}                                       # model -> the latest daily-token cut-off (Groq's own count), compared with ours after the loop
    all_tok = defaultdict(list)                       # Groq model -> [(t, tokens)] over everything loaded
    provider_names = set()
    cmp = defaultdict(lambda: {"answers": 0, "attempts": 0, "ok": 0, "errors": Counter(), "llm_ms": [], "ttft": [], "total": [], "pt": 0, "ct": 0, "tok_n": 0,
                               "well": 0, "no_ctx": 0, "not_found": 0, "up": 0, "down": 0, "wasted": 0})
    pos = defaultdict(lambda: {"answers": 0, "well": 0, "no_ctx": 0, "not_found": 0, "up": 0, "down": 0, "total": []})
    by_aud = {"24h": Counter(), "7d": Counter()}
    by_aud_n = {"24h": Counter(), "7d": Counter()}
    warm = {"24h": [0, 0], "7d": [0, 0]}
    latest_by_q = {}                                  # (anon, question) -> (writer, position) of the latest answer, for joining thumbs to writers
    first_choice = chain[0] if chain else None

    for e in answers:
        p = e.p or {}
        t = e.t.astimezone(UTC)
        w = writer_of(p)
        tk = _tokens(p) if p.get("pt") is not None else 0
        raw_model = str(p.get("model") or "")
        groq_model = raw_model if raw_model and ":" not in raw_model and p.get("pt") is not None else None
        atts = p.get("attempts") or []
        if ":" in raw_model:
            provider_names.add(raw_model.split(":", 1)[0])
        if groq_model and tk:
            all_tok[groq_model].append((t, tk))

        # ---- background / audience split (every token spent, whoever asked)
        if tk:
            for k, lo in (("24h", d1), ("7d", d7)):
                if t >= lo:
                    by_aud[k][e.aud] += tk
                    by_aud_n[k][e.aud] += 1
                    if p.get("bg") == "warmup":
                        warm[k][0] += tk
                        warm[k][1] += 1
        # ---- history
        di = day_keys.get(t.astimezone(PACIFIC).date().isoformat())
        if w and di is not None:
            hist_day[di]["answers"][w] += 1
            if tk and groq_model:
                hist_day[di]["tokens"][groq_model] += tk
        if w and t >= hour0:
            h = hist_hour[min(23, int((t - hour0).total_seconds() // 3600))]
            h["answers"][w] += 1
            if tk and groq_model:
                h["tokens"][groq_model] += tk
        if t >= d1:
            if groq_model and tk:
                tok_times[groq_model].append((t, tk))
                req_24h[groq_model] += 1
            if p.get("wt") and groq_model:
                wasted_24h[groq_model] += int(p["wt"])
            for a in atts:
                m = str(a.get("m") or "")
                if ":" in m:
                    continue
                if a.get("o") == "error" and a.get("k") == "rate_limit":
                    lim_hits[(m, a.get("lim") or "?")] += 1
                    if a.get("lim") == "TPD" and a.get("used"):
                        gap_at[m] = (t, int(a["used"]), a.get("cap"))
        # ---- fallback flows: first choice -> who wrote it, and why it moved
        if w and atts:
            frm = str(atts[0].get("m") or first_choice or "?")
            frm = frm.split(":", 1)[0] if ":" in frm else frm
            if frm != w:
                bad = next((a for a in atts if a.get("o") != "ok"), {})
                why = "skipped" if bad.get("o") == "skipped" else (bad.get("k") or "other")
                if why in ("rate_limit", "skipped") and bad.get("lim"):
                    why = f"{why}:{bad['lim']}"
                key = (frm, w, why)
                if t >= d7:
                    flows[key] += 1
                    flow_examples.setdefault(key, str(p.get("query") or "")[:90])
        # ---- comparison (last `compare_days`)
        if t >= dc and w:
            c = cmp[w]
            c["answers"] += 1
            c["well"] += _well(p)
            c["no_ctx"] += bool(p.get("no_context"))
            c["not_found"] += bool(p.get("fallback"))
            if w != "fallback":
                if p.get("llm_ms") is not None:
                    c["llm_ms"].append(p["llm_ms"])
                if p.get("ttft_ms") is not None:
                    c["ttft"].append(p["ttft_ms"])
                if p.get("total_ms") is not None:
                    c["total"].append(p["total_ms"])
                if p.get("pt") is not None:
                    c["pt"] += int(p.get("pt") or 0)
                    c["ct"] += int(p.get("ct") or 0)
                    c["tok_n"] += 1
                c["wasted"] += int(p.get("wt") or 0)
            position = ("fallback answer" if w == "fallback" else "extra provider" if ":" in raw_model else
                        "first choice" if (not first_choice or w == first_choice) else "Groq backup model")
            g = pos[position]
            g["answers"] += 1
            g["well"] += _well(p)
            g["no_ctx"] += bool(p.get("no_context"))
            g["not_found"] += bool(p.get("fallback"))
            if p.get("total_ms") is not None:
                g["total"].append(p["total_ms"])
            if p.get("query"):
                latest_by_q[(e.anon, _norm(p["query"]))] = (w, position)
        if t >= dc:
            for a in atts or ([{"m": raw_model, "o": "ok"}] if raw_model else []):
                m = str(a.get("m") or "")
                wm = m.split(":", 1)[0] if ":" in m else m
                if not wm or a.get("o") == "skipped":
                    continue
                c = cmp[wm]
                c["attempts"] += 1
                if a.get("o") == "ok":
                    c["ok"] += 1
                else:
                    c["errors"][a.get("k") or "other"] += 1

    gaps = {}
    for m, (t, used, cap) in gap_at.items():          # Groq's organisation-wide count at a cut-off vs what this site logged in the 24 h before it
        ours = sum(tk for (t2, tk) in all_tok.get(m, []) if t - timedelta(hours=24) < t2 <= t)
        gaps[m] = {"t": t.isoformat(), "groq_used": used, "groq_cap": cap, "ours": ours, "gap": max(0, used - ours), "gap_share": _ratio(max(0, used - ours), used)}

    # ---- thumbs joined to the writer of the answer they rate (same browser, same question, latest answer before the vote)
    joined = 0
    for e in events:
        if e.name != "feedback" or e.t.astimezone(UTC) < dc or e.p.get("value") not in ("up", "down") or not e.p.get("query"):
            continue
        hit = latest_by_q.get((e.anon, _norm(e.p["query"])))
        if not hit:
            continue
        joined += 1
        cmp[hit[0]][e.p["value"]] += 1
        pos[hit[1]][e.p["value"]] += 1

    # ---- Groq capacity per model (rolling 24 h), chain order first
    g = groq_usage.section(events, now, L)
    by_model = {x["model"]: x for x in g["models"]}
    order = list(dict.fromkeys([*chain, *by_model.keys()]))
    capacity = []
    for i, m in enumerate(order):
        x = by_model.get(m) or {"model": m, "tokens_24h": 0, "est_tokens": 0, "answers_24h": 0, "cap": L["tpd"], "remaining": L["tpd"], "pct": 0.0, "avg_tokens_per_answer": None,
                                 "answers_left": None, "burn_per_min": 0, "exhaust_eta": None, "peak_minute_last_hour": 0, "tpm_cap": L["tpm"], "frees_in_1h": 0, "frees_in_6h": 0, "cutoffs_24h": 0}
        recent_cut = any(c["model"] == m and c["t"] >= m30.isoformat() for c in g["recent_cutoffs"])
        hits = {LIMIT_NAME.get(k, k): n for (mm, k), n in lim_hits.items() if mm == m}
        capacity.append({**x, "position": i + 1 if m in chain else None, "in_chain": m in chain, "requests_24h": req_24h.get(m, 0), "rpd_cap": L["rpd"],
                         "rpd_pct": _ratio(req_24h.get(m, 0), L["rpd"]), "wasted_24h": wasted_24h.get(m, 0), "cut_30m": recent_cut,
                         "relief_80": _relief(tok_times.get(m, []), L["tpd"], now, 0.8), "relief_50": _relief(tok_times.get(m, []), L["tpd"], now, 0.5),
                         "limits_hit": hits, "gap": gaps.get(m)})
    groq_total = sum(x["tokens_24h"] for x in capacity)
    groq_cap = sum(x["cap"] for x in capacity if x["in_chain"]) or L["tpd"]

    provider_answers = {w: c["answers"] for w, c in cmp.items() if w in provider_names}

    # ---- comparison table
    def crow(w, c):
        votes = c["up"] + c["down"]
        return {"writer": w, "kind": "fallback" if w == "fallback" else "provider" if w in provider_names else "groq", "answers": c["answers"],
                "attempts": c["attempts"], "ok_rate": _ratio(c["ok"], c["attempts"]), "errors": dict(c["errors"]),
                "p50_ms": _pct(c["llm_ms"], .5), "p95_ms": _pct(c["llm_ms"], .95), "ttft_p50": _pct(c["ttft"], .5), "total_p50": _pct(c["total"], .5), "total_p95": _pct(c["total"], .95),
                "avg_prompt": round(c["pt"] / c["tok_n"]) if c["tok_n"] else None, "avg_written": round(c["ct"] / c["tok_n"]) if c["tok_n"] else None,
                "well_rate": _ratio(c["well"], c["answers"]), "no_sources_rate": _ratio(c["no_ctx"], c["answers"]), "not_found_rate": _ratio(c["not_found"], c["answers"]),
                "up": c["up"], "down": c["down"], "helpful": _ratio(c["up"], votes), "wasted": c["wasted"]}
    ans_total = sum(c["answers"] for c in cmp.values())
    compare = sorted((crow(w, c) for w, c in cmp.items() if c["answers"] or c["attempts"]), key=lambda r: (r["writer"] == "fallback", -r["answers"]))
    for r in compare:
        r["share"] = _ratio(r["answers"], ans_total)
    positions = [{"position": k, "answers": v["answers"], "share": _ratio(v["answers"], ans_total), "well_rate": _ratio(v["well"], v["answers"]),
                  "no_sources_rate": _ratio(v["no_ctx"], v["answers"]), "not_found_rate": _ratio(v["not_found"], v["answers"]), "up": v["up"], "down": v["down"],
                  "helpful": _ratio(v["up"], v["up"] + v["down"]), "total_p50": _pct(v["total"], .5)}
                 for k, v in sorted(pos.items(), key=lambda kv: ["first choice", "Groq backup model", "extra provider", "fallback answer"].index(kv[0])
                                    if kv[0] in ("first choice", "Groq backup model", "extra provider", "fallback answer") else 9)]

    # ---- fallback flows
    flow_rows = []
    for (frm, to, why), n in flows.most_common(20):
        kind, _, lim = why.partition(":")
        label = REASON.get(kind, kind) + (f" ({LIMIT_NAME.get(lim, lim)})" if lim else "")
        flow_rows.append({"from": frm, "to": "fallback answer" if to == "fallback" else to, "n": n, "reason": label, "example": flow_examples.get((frm, to, why), "")})
    moved = sum(r["n"] for r in flow_rows)
    llm_7d = sum(1 for e in answers if e.t.astimezone(UTC) >= d7 and writer_of(e.p or {}))

    # ---- background and estimates
    avg_tok = None
    tok_n = [(int(e.p.get("pt") or 0) + int(e.p.get("ct") or 0)) for e in answers if e.p.get("pt") is not None and e.p.get("tok_src") == "api" and e.t.astimezone(UTC) >= d7]
    if tok_n:
        avg_tok = round(sum(tok_n) / len(tok_n))
    boots = [e for e in events if e.name == "server_boot" and e.t.astimezone(UTC) >= d7 and (e.p or {}).get("version") != "local"]   # Render only: local dev servers are not warm-ups
    boots_24 = sum(1 for e in boots if e.t.astimezone(UTC) >= d1)
    warm_logged = any(e.p.get("bg") == "warmup" for e in answers)
    estimates = [{"what": f"One run of {name}", "tokens": (n * avg_tok) if avg_tok else None, "basis": f"{n} questions × {avg_tok or '—'} tokens (measured average answer); {note}",
                  "est": True} for name, n, note in EVAL_RUNS]
    if not warm_logged:
        estimates.insert(0, {"what": f"Start-up warm-ups ({len(boots)} restarts in 7 days)", "tokens": len(boots) * 8 * avg_tok if avg_tok else None,
                             "basis": "upper bound: up to 8 questions per restart, most load from the saved cache. Warm-up answers are logged from this version on.", "est": True})
    background = {
        "by_audience": {k: [{"aud": a, "tokens": v, "answers": by_aud_n[k][a]} for a, v in sorted(by_aud[k].items(), key=lambda kv: -kv[1])] for k in by_aud},
        "warmup": {"logged": warm_logged, "tokens_24h": warm["24h"][0], "answers_24h": warm["24h"][1], "tokens_7d": warm["7d"][0], "answers_7d": warm["7d"][1],
                   "boots_24h": boots_24, "boots_7d": len(boots)},
        "gaps": [{"model": m, **v} for m, v in sorted(gaps.items())],
        "estimates": estimates, "avg_tokens_per_answer": avg_tok,
        "note": ("Measured: every answer the live server logged, split by who asked (tests and warm-ups spend the same free plan). Groq's own count appears only in a "
                 "cut-off message; when it is higher than ours the difference was spent outside the live site (local runs or evaluations using the production key). "
                 "Estimates assume the measured average answer size and are only spent if the run uses the production key."),
    }

    return {
        "generated": now.isoformat(), "chain": chain, "limits": L,
        "summary": {"groq_tokens_24h": groq_total, "groq_cap_24h": groq_cap, "groq_pct": _ratio(groq_total, groq_cap), "answers_24h": sum(x["answers_24h"] for x in capacity),
                    "cutoffs_24h": g["cutoffs_24h"], "fallback_share_7d": _ratio(moved, llm_7d), "moved_7d": moved, "model_answers_7d": llm_7d, "level": g["level"], "headline": g["headline"],
                    "tightest": max(capacity, key=lambda x: x["pct"] or 0)["model"] if capacity else None},
        "capacity": capacity, "provider_answers": provider_answers,
        "history": {"days": [{"day": d["day"], "label": d["label"], "answers": dict(d["answers"]), "tokens": dict(d["tokens"])} for d in hist_day],
                    "hours": [{"t": h["t"], "answers": dict(h["answers"]), "tokens": dict(h["tokens"])} for h in hist_hour]},
        "flows": flow_rows, "compare": compare, "positions": positions, "compare_days": compare_days, "thumbs_joined": joined,
        "background": background, "recent_cutoffs": g["recent_cutoffs"], "groq_hourly": g["hourly"],
        "note": "Rolling 24 hours for limits (Groq's daily limits age out hour by hour, they do not reset at midnight). History and comparisons use Pacific days.",
    }


def overlay(payload: dict, now, providers: list[dict] | None = None, live: dict | None = None, resting: dict | None = None) -> dict:
    """The cached section plus what the server knows right now: which Groq models are resting and until when, Groq's own header numbers, and
    each extra provider's counters. Never mutates `payload`."""
    now = now.astimezone(UTC)
    live, resting = live or {}, resting or {}
    lmodels, l429 = live.get("models") or {}, live.get("last_429") or {}
    cap = []
    for x in payload.get("capacity", []):
        m = x["model"]
        lh, last, rest = lmodels.get(m) or {}, l429.get(m) or {}, resting.get(m) or {}
        again = None
        if last.get("retry_s") and last.get("age_s") is not None and last["retry_s"] > last["age_s"]:
            again = (now + timedelta(seconds=last["retry_s"] - last["age_s"])).isoformat()
        status = ("resting" if rest.get("resting_s") else "limited" if x.get("cut_30m") else "full" if (x["pct"] or 0) >= 1 else
                  "near" if (x["pct"] or 0) >= 0.8 else "ok")
        cap.append({**x, "status": status, "resting_s": rest.get("resting_s") or 0, "resting_limit": LIMIT_NAME.get(rest.get("limit") or "", rest.get("limit")),
                    "available_again": again,
                    "groq_rpd_used": (lh["rpd_limit"] - lh["rpd_remaining"]) if lh.get("rpd_limit") is not None and lh.get("rpd_remaining") is not None else None,
                    "groq_rpd_limit": lh.get("rpd_limit"), "groq_tpm_remaining": lh.get("tpm_remaining"), "groq_tpm_limit": lh.get("tpm_limit"), "groq_seen_s": lh.get("age_s")})
    prov = []
    for pv in providers or []:
        used, dcap = pv.get("used_24h", 0) or 0, pv.get("daily_cap")
        status = ("rejecting" if str(pv.get("last_error") or "")[:3] in ("401", "403", "404") else "resting" if pv.get("resting_s") else
                  "full" if dcap and used >= dcap else "near" if dcap and used >= 0.8 * dcap else "ok")
        prov.append({**pv, "answers_7d": (payload.get("provider_answers") or {}).get(pv.get("name"), 0), "status": status, "pct": _ratio(used, dcap)})
    return {**payload, "capacity": cap, "providers": prov}
