"""llm_providers.py and its place in query_server._create. The real HTTP and stream-parsing code runs against httpx.MockTransport: no network, no keys.

Covers: presets switch on by key only; the request goes to <base>/chat/completions (the old backup used the Groq SDK, which appended /openai/v1 and
so could never reach another provider); answers and streams come back Groq-shaped with <think> removed; limits are respected before calling
(per minute, per day, 'remaining 0' headers, Retry-After rests, daily-quota 429s); the chain falls through in order; query_server uses the providers only after
Groq, skips Groq when every model is resting, keeps held visitors out, and keeps the visitor-facing notice off by default."""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
import json
import os

os.environ.setdefault("GROQ_API_KEY", "offline-dummy")
os.environ.setdefault("SUPABASE_URL", "")
import httpx
from fastapi import HTTPException
from groq import APIConnectionError
from testkit import Checker
import llm_providers as L

T = Checker("llm providers")
check = T.check


def mock(handler):
    return httpx.MockTransport(handler)


def ok_json(text="Answer from provider.", usage=(100, 20), headers=None):
    return lambda req: httpx.Response(200, json={"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]}}, headers=headers or {})


clock = [10_000.0]
now = lambda: clock[0]


def prov(name="custom1", handler=None, **kw):
    base = dict(name=name, title=name, url="https://p.example/v1", key="k-" + name, model="m-" + name, transport=mock(handler or ok_json()), clock=now)
    base.update(kw)
    return L.Provider(**base)


# ---- presets and configuration
env = {"GEMINI_API_KEY": "g", "OPENROUTER_API_KEY": "o", "OPENROUTER_DAILY_CALLS": "1000", "CLOUDFLARE_API_TOKEN": "c", "GROQ_PAID_API_KEY": "gp"}
ch = L.ProviderChain.from_env(env)
check("Gemini is first by default, with a daily cap of 1,000", ch.providers[0].name == "gemini" and ch.providers[0].daily == 1000)
check("only providers with a key are on; Cloudflare also needs its account id", ch.labels() == ["gemini:gemini-flash-lite-latest", "openrouter:openai/gpt-oss-120b:free", "groq_paid:openai/gpt-oss-120b"], ch.labels())
check("a daily cap can be raised per provider (OpenRouter after a $10 credit)", ch.providers[0].daily == 1000)
ch2 = L.ProviderChain.from_env({**env, "CLOUDFLARE_ACCOUNT_ID": "acc123", "LLM_PROVIDER_ORDER": "gemini,cloudflare", "GEMINI_MODEL": "gemini-x"})
check("LLM_PROVIDER_ORDER and <NAME>_MODEL are honoured; the account id goes into the Cloudflare URL",
      ch2.labels() == ["gemini:gemini-x", "cloudflare:@cf/meta/llama-3.3-70b-instruct-fp8-fast"] and "/accounts/acc123/ai/v1" in ch2.providers[1].url, ch2.labels())
check("custom providers keep the BACKUP_LLM_* names", L.ProviderChain.from_env({"BACKUP_LLM_2_BASE_URL": "https://x/v1", "BACKUP_LLM_2_API_KEY": "k", "BACKUP_LLM_2_MODEL": "mm", "BACKUP_LLM_2_DAILY_CALLS": "9"}).providers[0].daily == 9)
check("nothing set: the chain is off", not L.ProviderChain.from_env({}).configured and not L.ProviderChain.from_env({}).allow())
check("every preset says whether its free plan may train on prompts", all(p["trains"] in ("yes", "no", "depends") for p in L.PRESETS.values()))

# ---- the request itself
seen = []


def capture(req):
    seen.append(req)
    return ok_json("<think>internal reasoning</think>The real answer.")(req)


p = prov(handler=capture, extra={"reasoning_effort": "low"})
r = p.create([{"role": "user", "content": "hi"}], False, 10, 600)
body = json.loads(seen[0].content)
check("the call goes to <base>/chat/completions, not /openai/v1/... (the old backup's bug)", str(seen[0].url) == "https://p.example/v1/chat/completions", str(seen[0].url))
check("the key is sent as a bearer token and the model, messages and extras are in the body",
      seen[0].headers["authorization"] == "Bearer k-custom1" and body["model"] == "m-custom1" and body["messages"][0]["content"] == "hi" and body["reasoning_effort"] == "low" and body["max_tokens"] == 600)
check("the answer is Groq-shaped and the <think> block is removed", r.choices[0].message.content == "The real answer." and r.usage.prompt_tokens == 100)

# ---- streaming


def sse(req):
    lines = ['data: {"choices":[{"delta":{"content":"<thi"}}]}', 'data: {"choices":[{"delta":{"content":"nk>plan</think>Hello"}}]}',
             'data: {"choices":[{"delta":{"content":" there."}}]}', 'data: {"choices":[],"usage":{"prompt_tokens":50,"completion_tokens":5}}', "data: [DONE]"]
    return httpx.Response(200, content=("\n\n".join(lines) + "\n\n").encode(), headers={"content-type": "text/event-stream"})


ps = prov(handler=sse)
chunks = list(ps.create([{"role": "user", "content": "hi"}], True, 10, 600))
text = "".join(c.choices[0].delta.content for c in chunks if c.choices)
check("a stream is Groq-shaped, a <think> tag split across chunks is removed, usage arrives on the last chunk",
      text == "Hello there." and chunks[-1].usage.prompt_tokens == 50 and ps.ok == 1, (text, chunks[-1]))

# ---- limits respected before calling
pl = prov(rpm=2, daily=3)
for _ in range(2):
    pl.create([], False, 5, 10)
check("over its per-minute count: skipped without a call", not pl.allow())
clock[0] += 61
pl.create([], False, 5, 10)
check("over its daily count: skipped", not pl.allow() and pl.used() == 3)
clock[0] += 86_401
check("the daily count rolls over after 24 hours", pl.allow())

p429 = prov(handler=lambda req: httpx.Response(429, text="slow down", headers={"retry-after": "30"}))
try:
    p429.create([], False, 5, 10)
except L.ProviderError as e:
    check("a 429 raises ProviderError with the status and Retry-After", e.status_code == 429 and e.retry_after == 30)
check("and the provider rests for that long", not p429.allow() and 29 <= p429.resting() <= 30)
clock[0] += 31
check("after the rest it is tried again", p429.allow())

pday = prov(handler=lambda req: httpx.Response(429, text='{"error":{"message":"Quota exceeded for metric: generate_content_free_tier_requests, limit: 20 per day"}}'))
try:
    pday.create([], False, 5, 10)
except L.ProviderError:
    pass
check("a daily-quota 429 rests the provider for an hour, not a minute (no 429 every minute until midnight)", pday.resting() >= 3599)

pzero = prov(handler=ok_json(headers={"x-ratelimit-remaining-requests": "0", "x-ratelimit-reset-requests": "2m0s"}))
out = pzero.create([], False, 5, 10)
check("'remaining 0' in the headers: this answer goes through, the next calls skip the provider until the reset", out.choices[0].message.content and 119 <= pzero.resting() <= 120)
check("OpenRouter's epoch-millisecond reset header is understood", 9 <= (L.rest_from_headers({"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int((1.8e9 + 10) * 1000))}, 1.8e9) or 0) <= 10)

pdown = prov(handler=lambda req: (_ for _ in ()).throw(httpx.ConnectError("refused")))
try:
    pdown.create([], False, 5, 10)
except L.ProviderError as e:
    check("an unreachable provider raises ProviderError (never a raw exception) and rests", e.status_code is None and pdown.resting() > 0)

# ---- the chain
calls = []
a = prov("custom1", handler=lambda req: (calls.append("a"), httpx.Response(429, text="limit"))[1])
b = prov("custom2", handler=lambda req: (calls.append("b"), ok_json("from B")(req))[1], daily=1)
c = prov("custom3", handler=lambda req: (calls.append("c"), ok_json("from C")(req))[1])
chain = L.ProviderChain([a, b, c, L.Provider(name="custom4", title="x", url="", key="", model="")])
tries = []
out, label = chain.create([], False, 5, 10, lambda *x: tries.append((x[0], x[1], x[4])))
check("a limited first provider hands over to the second", label == "custom2:m-custom2" and out.choices[0].message.content == "from B" and tries == [("custom1:m-custom1", False, "rate_limit"), ("custom2:m-custom2", True, "ok")], tries)
out, label = chain.create([], False, 5, 10)
check("the first rests and the second is over its cap, so the third answers without calling them", label == "custom3:m-custom3" and calls == ["a", "b", "c"], calls)
check("unconfigured providers are dropped and the status lists the rest", [s["label"] for s in chain.status()] == ["custom1:m-custom1", "custom2:m-custom2", "custom3:m-custom3"])
check("status shows the resting provider and why", chain.status()[0]["resting_why"] == "rate limit" and chain.status()[0]["ready"] is False)
dead = L.ProviderChain([prov("custom1", handler=lambda r: httpx.Response(500, text="boom")), prov("custom2", handler=lambda r: httpx.Response(401, text="bad key"))])
try:
    dead.create([], False, 5, 10); res = "answered"
except L.ProviderError as e:
    res = e.status_code
check("when every provider fails the last error is raised", res == 401)
chk = L.ProviderChain([prov("custom1", handler=ok_json("OK")), prov("custom2", handler=lambda r: httpx.Response(404, text="model not found"))]).check()
check("the setup check reports each provider: OK, or the status and the provider's own words", chk[0]["ok"] and chk[0]["reply"] == "OK" and not chk[1]["ok"] and chk[1]["status"] == 404 and "model not found" in chk[1]["error"], chk)

# ---- inside query_server._create
import query_server as qs
down = lambda *a, **k: (_ for _ in ()).throw(APIConnectionError(request=httpx.Request("POST", "http://x")))
qs._groq_create = down
qs.time.sleep = lambda s: None
msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "q"}]

qs.backup = L.ProviderChain([])
try:
    qs._create(msgs, "openai/gpt-oss-120b", False); res = "answered"
except HTTPException as e:
    res = e.status_code
check("no providers: every Groq model down is still the friendly 503", res == 503, res)

qs.backup = L.ProviderChain([prov("custom1", handler=ok_json("from the provider"))])
tr = qs.Trace()
out, used = qs._create(msgs, "openai/gpt-oss-120b", False, trace=tr)
check("after every Groq model failed the provider answers and is named as the model used", out.choices[0].message.content == "from the provider" and used == "custom1:m-custom1", used)
check("the provider's attempt is on the trace for Insights", any(x.get("m") == "custom1:m-custom1" and x.get("o") == "ok" for x in tr.attempts))

qs.backup = L.ProviderChain([prov("custom1", handler=lambda r: httpx.Response(503, text="down"))])
try:
    qs._create(msgs, "openai/gpt-oss-120b", False); res = "answered"
except HTTPException as e:
    res = e.status_code
check("providers failing too: still the friendly error, never a stack trace", res == 503, res)

hit = []
qs.backup = L.ProviderChain([prov("custom1", handler=lambda r: (hit.append(1), ok_json()(r))[1])])
held = qs.Trace(); held.hold = "browser_cap"
try:
    qs._create(msgs, "openai/gpt-oss-120b", False, trace=held); res = "answered"
except HTTPException as e:
    res = e.status_code
check("a held visitor never reaches a provider (their limit stands)", res == 429 and not hit, res)

groq_calls = []
qs._groq_create = lambda m, *a, **k: (groq_calls.append(m), (_ for _ in ()).throw(APIConnectionError(request=httpx.Request("POST", "http://x"))))[1]
for m in ["openai/gpt-oss-120b"] + qs.FALLBACK_MODELS:
    qs._cooldown[m] = (qs.time.time() + 200, "TPD")
tr = qs.Trace()
out, used = qs._create(msgs, "openai/gpt-oss-120b", False, trace=tr)
check("every Groq model resting: straight to the providers, no Groq round trips", used == "custom1:m-custom1" and not groq_calls and sum(1 for x in tr.attempts if x.get("o") == "skipped") == 1 + len(qs.FALLBACK_MODELS), (used, groq_calls))
qs._cooldown.clear()

qs._groq_create = lambda *a, **k: type("C", (), {"choices": [type("X", (), {"message": type("M", (), {"content": "groq answer"})()})()]})()
hit.clear()
out, used = qs._create(msgs, "openai/gpt-oss-120b", False)
check("when Groq works the providers are not touched", used == "openai/gpt-oss-120b" and not hit, used)
qs._groq_create = down
hit.clear()
qs._no_providers.on = True
try:
    qs._create(msgs, "openai/gpt-oss-120b", False); res = "answered"
except HTTPException as e:
    res = e.status_code
qs._no_providers.on = False
groq_calls.clear(); hit.clear()
qs._groq_create = lambda m, *a, **k: (groq_calls.append(m), down())[1]
saved, qs.backup = qs.backup, L.ProviderChain([prov("custom1")])
qs.LOCAL_PROVIDERS_FIRST = True
out, used = qs._create(msgs, "openai/gpt-oss-120b", False)
qs.LOCAL_PROVIDERS_FIRST, qs.backup = False, saved
check("a local run with a provider key goes to the providers first and leaves the production Groq budget alone", used == "custom1:m-custom1" and not groq_calls, (used, groq_calls))
qs._groq_create = down
check("the boot warm-up never spends the extra providers (questions nobody asked yet)", res == 503 and not hit, res)
check("the visitor-facing 'switched model' notice is off by default", qs.switch_notice(tr, "custom1:m-custom1") == "")
T.done()
