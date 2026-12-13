"""models_report.py: Insights → Models (capacity per model, fallback paths, comparison, background tokens, the live overlay). Offline."""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
import testkit
import models_report as R

T = testkit.Checker("models_report")
NOW = datetime(2026, 12, 7, 22, 0, tzinfo=timezone.utc)
CHAIN = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"]
A120, A20, QW = CHAIN


def ev(mins_ago, name="chat_answered", anon="browser-aaaa1111", aud="user", **p):
    return NS(t=NOW - timedelta(minutes=mins_ago), name=name, p=p, anon=anon, aud=aud)


rl = lambda m, lim="TPD", **kw: {"m": m, "o": "error", "k": "rate_limit", "s": 429, "lim": lim, **kw}
events = [
    ev(5, route="llm", model=A120, pt=3000, ct=500, tok_src="api", llm_ms=900, ttft_ms=300, total_ms=2000, query="When is lunch?"),
    ev(10, route="llm", model=A20, pt=2800, ct=400, tok_src="api", llm_ms=700, total_ms=1500, query="What clubs are there?", anon="browser-bbbb2222",
       attempts=[rl(A120, used=199_000, cap=200_000), {"m": A20, "o": "ok", "ms": 700}], fb=True, fb_why="rate_limit"),
    ev(12, route="llm", model="gemini:gemini-flash-lite-latest", llm_ms=1500, total_ms=2600, query="Who teaches chemistry?", anon="browser-cccc3333",
       attempts=[{"m": A120, "o": "skipped", "k": "rate_limit", "lim": "TPD"}, {"m": A20, "o": "skipped"}, {"m": QW, "o": "skipped"}, {"m": "gemini:gemini-flash-lite-latest", "o": "ok", "ms": 1500}]),
    ev(20, route="degraded", degraded=True, query="all breaks", attempts=[rl(A120), rl(A20), rl(QW)]),
    ev(30, route="llm", model=QW, pt=3500, ct=600, tok_src="api", bg="warmup", anon="system-server", aud="system", query="What sports are playing?"),
    ev(40, route="llm", model=A120, pt=1000, ct=100, tok_src="api", aud="test", anon="golden-aaaa1111", query="golden q"),
    ev(60 * 30, route="llm", model=A120, pt=2000, ct=200, tok_src="api", query="older"),          # 30 h ago: history and comparison, not the rolling 24 h
    ev(15, route="cached", query="cached one"),                                                   # needed no model
    ev(4, name="feedback", value="up", query="When is lunch?"),
    ev(9, name="feedback", value="down", query="What clubs are there?", anon="browser-bbbb2222"),
    ev(60 * 5, name="server_boot", anon="system-server", aud="system"),
]
s = R.section(events, NOW, CHAIN)
cap = {c["model"]: c for c in s["capacity"]}
T.check("every model in the chain has a capacity row, in chain order", [c["model"] for c in s["capacity"]][:3] == CHAIN and cap[QW]["position"] == 3)
T.check("rolling 24 h tokens per model (older answers age out)", cap[A120]["tokens_24h"] == 3500 + 1100 and cap[A20]["tokens_24h"] == 3200, {m: c["tokens_24h"] for m, c in cap.items()})
T.check("requests counted against the daily request limit", cap[A120]["requests_24h"] == 2 and cap[A120]["rpd_cap"] > 0)
T.check("limits hit are named", cap[A120]["limits_hit"].get("daily tokens") == 2, cap[A120]["limits_hit"])
gap = cap[A120]["gap"]
T.check("the gap between Groq's own count and ours is measured at the cut-off", gap and gap["groq_used"] == 199_000 and gap["ours"] == 1100 and gap["gap"] == 199_000 - 1100, gap)
T.check("an extra provider is a writer, not a Groq capacity row", "gemini" not in cap and "gemini:gemini-flash-lite-latest" not in cap)

flows = {(f["from"], f["to"]): f for f in s["flows"]}
T.check("fallback flows: first choice -> who wrote it, with the reason", flows[(A120, A20)]["reason"] == "rate limit (daily tokens)" and flows[(A120, "gemini")]["reason"].startswith("skipped while resting")
        and flows[(A120, "fallback answer")]["n"] == 1, list(flows))
T.check("share of model answers moved off the first choice", s["summary"]["moved_7d"] == 3 and s["summary"]["model_answers_7d"] == 7, s["summary"])

cmp = {r["writer"]: r for r in s["compare"]}
T.check("comparison has Groq models, providers and the fallback", cmp["gemini"]["kind"] == "provider" and cmp["fallback"]["kind"] == "fallback" and cmp[A120]["kind"] == "groq")
T.check("attempts and OK rate include refused calls; skipped ones are not attempts", cmp[A120]["attempts"] == 5 and cmp[A120]["ok_rate"] == round(3 / 5, 3), cmp[A120])
T.check("thumbs are joined to the writer of the answer they rate", cmp[A120]["up"] == 1 and cmp[A20]["down"] == 1 and s["thumbs_joined"] == 2)
pos = {p["position"]: p for p in s["positions"]}
T.check("quality by position: first choice, Groq backup, provider, fallback", set(pos) == {"first choice", "Groq backup model", "extra provider", "fallback answer"} and pos["fallback answer"]["well_rate"] == 0.0)

b = s["background"]
aud24 = {x["aud"]: x["tokens"] for x in b["by_audience"]["24h"]}
T.check("tokens by who asked: visitors, tests, warm-ups (system)", aud24 == {"user": 3500 + 3200, "system": 4100, "test": 1100}, aud24)
T.check("logged warm-ups are measured", b["warmup"]["logged"] and b["warmup"]["tokens_24h"] == 4100 and b["warmup"]["boots_24h"] == 1)
T.check("background estimates are labelled as estimates", b["estimates"] and all(x["est"] for x in b["estimates"]) and not any("warm-ups" in x["what"] for x in b["estimates"]))
T.check("14 days and 24 hours of history", len(s["history"]["days"]) == 14 and len(s["history"]["hours"]) == 24 and s["history"]["days"][-1]["answers"].get(A120) == 2)

o = R.overlay(s, NOW, [{"name": "gemini", "title": "Gemini", "model": "gemini-flash-lite-latest", "label": "gemini:gemini-flash-lite-latest", "used_24h": 900, "daily_cap": 1000, "resting_s": 0, "last_error": None},
                       {"name": "cloudflare", "title": "Cloudflare", "model": "x", "label": "cloudflare:x", "used_24h": 0, "daily_cap": 300, "resting_s": 0, "last_error": "401 bad key"}],
              {"models": {A120: {"rpd_limit": 1000, "rpd_remaining": 900, "tpm_limit": 8000, "tpm_remaining": 7000, "age_s": 30}}, "last_429": {A20: {"retry_s": 600, "age_s": 60}}},
              {A120: {"resting_s": 120, "limit": "TPD"}})
oc = {c["model"]: c for c in o["capacity"]}
op = {p["name"]: p for p in o["providers"]}
T.check("overlay: a resting model says so, with the limit", oc[A120]["status"] == "resting" and oc[A120]["resting_limit"] == "daily tokens")
T.check("overlay: Groq's header numbers and when Groq said to retry", oc[A120]["groq_rpd_used"] == 100 and oc[A20]["available_again"] == (NOW + timedelta(seconds=540)).isoformat())
T.check("overlay: providers near their cap / rejecting, with answers from events", op["gemini"]["status"] == "near" and op["gemini"]["answers_7d"] == 1 and op["cloudflare"]["status"] == "rejecting")
T.check("overlay never mutates the cached section", "status" not in s["capacity"][0] and "providers" not in s)
e = R.section([], NOW, CHAIN)
T.check("no events: well-formed, every chain model at zero", len(e["capacity"]) == 3 and e["summary"]["groq_pct"] == 0 and e["flows"] == [] and e["compare"] == [])
T.done()
