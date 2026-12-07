"""Insights: did every visitor who needed the model get a real answer, and who wrote it? (the "AI availability" card on the Overview)

From `chat_answered` events: a question "needed a model" when its route is llm (a model wrote it) or degraded (no model could, the facts-and-links fallback
was shown). Answers from Groq's free models are grouped as Groq; answers from the extra providers (llm_providers labels, "name:model") are counted per provider.
Every audience counts, like the Groq section: a test question that hits a limit is a limit a visitor would have hit too. Pure: events in, dict out.
"""
from collections import defaultdict
from datetime import timedelta, timezone

UTC = timezone.utc


def _who(model: str | None) -> str:
    if not model:
        return "unknown"
    return str(model).split(":", 1)[0] if ":" in str(model) else "groq"


def section(events, now) -> dict:
    """events: objects with .t (aware datetime), .name, .p (props). -> the availability picture for the last 24 hours and 7 days."""
    now = now.astimezone(UTC)
    d1, d7, m30 = now - timedelta(hours=24), now - timedelta(days=7), now - timedelta(minutes=30)
    win = {"24h": defaultdict(int), "7d": defaultdict(int)}
    by_writer = {"24h": defaultdict(int), "7d": defaultdict(int)}
    prov = defaultdict(lambda: {"ok": 0, "rate_limit": 0, "error": 0, "skipped": 0, "ms": 0})
    hours = [{"needed": 0, "degraded": 0} for _ in range(24)]
    examples, degraded_30m = [], 0
    for e in events:
        if e.name != "chat_answered":
            continue
        t = e.t.astimezone(UTC)
        if t < d7:
            continue
        p = e.p or {}
        route = p.get("route")
        degraded = bool(p.get("degraded")) or route == "degraded"
        if not (degraded or route == "llm"):
            continue
        keys = ["7d"] + (["24h"] if t >= d1 else [])
        for k in keys:
            win[k]["needed"] += 1
            if degraded:
                win[k]["degraded"] += 1
            else:
                by_writer[k][_who(p.get("model"))] += 1
        if t >= d1:
            h = hours[min(23, int((t - d1).total_seconds() // 3600))]
            h["needed"] += 1
            h["degraded"] += degraded
            for a in p.get("attempts") or []:
                m = str(a.get("m") or "")
                if ":" not in m:
                    continue
                d = prov[m]
                o, kind = a.get("o"), a.get("k")
                if o == "ok":
                    d["ok"] += 1
                    d["ms"] += int(a.get("ms") or 0)
                elif o == "skipped":
                    d["skipped"] += 1
                elif kind == "rate_limit" or a.get("s") == 429:
                    d["rate_limit"] += 1
                else:
                    d["error"] += 1
            if degraded:
                degraded_30m += t >= m30
                examples.append({"t": t.isoformat(), "query": str(p.get("query") or "")[:120],
                                 "tried": [a.get("m") for a in (p.get("attempts") or []) if a.get("o") != "skipped"][:8]})

    def pack(k):
        w = win[k]
        n, dg = w["needed"], w["degraded"]
        return {"needed": n, "degraded": dg, "availability": round(1 - dg / n, 4) if n else None,
                "by_writer": sorted(({"who": who, "answers": c} for who, c in by_writer[k].items()), key=lambda x: -x["answers"])}

    cur = pack("24h")
    level = "bad" if degraded_30m else "warn" if cur["degraded"] else "ok"
    return {"level": level, "degraded_30m": degraded_30m, "last_24h": cur, "last_7d": pack("7d"), "hours": hours,
            "providers": [{"label": m, **v, "avg_ms": round(v["ms"] / v["ok"]) if v["ok"] else None} for m, v in sorted(prov.items())],
            "examples": sorted(examples, key=lambda x: x["t"], reverse=True)[:6]}
