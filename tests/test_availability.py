"""availability.py: the Insights "AI availability" numbers (who wrote each answer that needed a model, how many got the fallback). Offline."""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
import testkit
import availability as A

T = testkit.Checker("availability")
NOW = datetime(2026, 12, 7, 22, 0, tzinfo=timezone.utc)
ev = lambda mins_ago, **p: NS(t=NOW - timedelta(minutes=mins_ago), name="chat_answered", p=p)
events = [
    ev(5, route="llm", model="openai/gpt-oss-120b"),
    ev(10, route="llm", model="gemini:gemini-flash-lite-latest", attempts=[{"m": "openai/gpt-oss-120b", "o": "error", "k": "rate_limit"}, {"m": "cloudflare:@cf/x", "o": "error", "k": "rate_limit", "s": 429}, {"m": "gemini:gemini-flash-lite-latest", "o": "ok", "ms": 1200}]),
    ev(20, route="degraded", degraded=True, query="no tell me what you can help me with", attempts=[{"m": "qwen/qwen3.8-27b", "o": "error", "k": "rate_limit"}, {"m": "gemini:g", "o": "skipped"}]),
    ev(60 * 30, route="llm", model="qwen/qwen3.8-27b"),          # 30 hours ago: in the week, not the day
    ev(15, route="direct"), ev(16, route="cached"),              # needed no model: not counted
    NS(t=NOW, name="chat_sent", p={}),
]
s = A.section(events, NOW)
T.check("only questions that needed a model are counted", s["last_24h"]["needed"] == 3 and s["last_7d"]["needed"] == 4, s["last_24h"])
T.check("availability = real answers / needed", s["last_24h"]["availability"] == round(2 / 3, 4))
T.check("writers are grouped: Groq models together, providers by name", {w["who"]: w["answers"] for w in s["last_24h"]["by_writer"]} == {"groq": 1, "gemini": 1})
T.check("a fallback in the last 30 minutes is 'bad' and is listed with what was tried", s["level"] == "bad" and s["degraded_30m"] == 1 and s["examples"][0]["tried"] == ["qwen/qwen3.8-27b"])
pv = {p["label"]: p for p in s["providers"]}
T.check("provider attempts are counted (ok with latency, limited, skipped); Groq attempts are not providers", pv["gemini:gemini-flash-lite-latest"]["ok"] == 1 and pv["gemini:gemini-flash-lite-latest"]["avg_ms"] == 1200 and pv["cloudflare:@cf/x"]["rate_limit"] == 1 and pv["gemini:g"]["skipped"] == 1 and "openai/gpt-oss-120b" not in pv)
T.check("24 hourly slots", len(s["hours"]) == 24 and sum(h["needed"] for h in s["hours"]) == 3 and sum(h["degraded"] for h in s["hours"]) == 1)
T.check("no events: empty but well-formed", A.section([], NOW)["last_24h"]["availability"] is None and A.section([], NOW)["level"] == "ok")
T.done()
