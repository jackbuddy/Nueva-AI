"""Extra model providers behind Groq: an ordered chain of OpenAI-compatible APIs, each with its own key, limits and health.

Flow (query_server._create): the Groq models are tried first. When every one of them is refused (rate limit, outage) or is known to be resting, the
providers configured here are tried in order and the first that answers writes the answer. Only when all of them fail does the visitor see the facts-and-links
fallback. Nothing here is on by default: a provider is used only when its key is set in the backend's environment (Render).

Each provider is a preset (base URL, default model, free-plan limits, data-use note) switched on by one key variable:

    CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID   Cloudflare Workers AI
    GITHUB_MODELS_TOKEN                            GitHub Models
    GEMINI_API_KEY                                 Google Gemini (OpenAI-compatible endpoint)
    OPENROUTER_API_KEY                             OpenRouter
    CEREBRAS_API_KEY                               Cerebras
    GROQ_PAID_API_KEY                              a second, pay-as-you-go Groq key (the cheapest guarantee; capped per day)
    BACKUP_LLM_BASE_URL / _API_KEY / _MODEL        any other OpenAI-compatible endpoint (also BACKUP_LLM_2_..., _3_, _4_)

Per provider, optional: <NAME>_MODEL, <NAME>_DAILY_CALLS (cap per rolling 24 h), <NAME>_RPM (calls per minute). Order: LLM_PROVIDER_ORDER (comma list of names),
default DEFAULT_ORDER. NAME is the upper-case preset name (CLOUDFLARE, GITHUB, GEMINI, OPENROUTER, CEREBRAS, GROQ_PAID, CUSTOM1..CUSTOM4).

Protecting the free plans: a provider is skipped BEFORE it is called when it is over its per-minute or daily count, when it said its remaining requests are 0, or
when it refused us moments ago (it rests for its Retry-After, else a minute). Counts are kept in memory, so a restart forgets them; the provider's own 429 then
puts it to rest again. Reasoning text in <think> tags is removed, so every provider's answer reads like Groq's.

The HTTP client is our own (httpx): the Groq SDK cannot be pointed at other providers, because it always appends /openai/v1 to the base URL.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from types import SimpleNamespace as NS

import httpx

DAY = 86400.0
COOLDOWN_DEFAULT_S = 60.0
COOLDOWN_ERROR_S = 30.0
COOLDOWN_MAX_S = 3600.0

# name -> preset. limits are the free plan's published numbers when we last checked (December 2026); override with <NAME>_DAILY_CALLS / <NAME>_RPM.
# trains: whether the provider's free plan may use prompts to improve its products ("yes", "no", "depends"), shown on Insights so the choice stays visible.
PRESETS: dict[str, dict] = {
    "cloudflare": dict(title="Cloudflare Workers AI", url="https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1", key_env="CLOUDFLARE_API_TOKEN",
                       needs={"account": "CLOUDFLARE_ACCOUNT_ID"}, model="@cf/meta/llama-3.3-70b-instruct-fp8-fast", rpm=60, daily=300, trains="no",
                       note="10,000 free Neurons a day; the daily call cap keeps us inside it"),
    "github": dict(title="GitHub Models", url="https://models.github.ai/inference", key_env="GITHUB_MODELS_TOKEN", model="openai/gpt-4.1-mini", rpm=15, daily=150, trains="no",
                   note="free with a GitHub account; limits depend on the account's Copilot plan"),
    "gemini": dict(title="Google Gemini", url="https://generativelanguage.googleapis.com/v1beta/openai", key_env="GEMINI_API_KEY", model="gemini-flash-lite-latest",
                   rpm=15, daily=1000, trains="yes", max_tokens=1200,
                   note="the cap is ours; Google's own daily limit is enforced by its 429 (the provider then rests an hour). Free plan: prompts may be used to improve Google's products"),
    "openrouter": dict(title="OpenRouter", url="https://openrouter.ai/api/v1", key_env="OPENROUTER_API_KEY", model="openai/gpt-oss-120b:free", rpm=20, daily=50, trains="depends",
                       extra={"reasoning": {"effort": "low"}},
                       note="free models: 50 calls a day, 1,000 after a one-time $10 credit purchase (set OPENROUTER_DAILY_CALLS=1000); turn off providers that train on prompts in its privacy settings"),
    "cerebras": dict(title="Cerebras", url="https://api.cerebras.ai/v1", key_env="CEREBRAS_API_KEY", model="gpt-oss-120b", rpm=5, daily=1000, trains="no",
                     extra={"reasoning_effort": "low"}, note="trial credit, then paid"),
    "groq_paid": dict(title="Groq (pay as you go)", url="https://api.groq.com/openai/v1", key_env="GROQ_PAID_API_KEY", model="openai/gpt-oss-120b", rpm=200, daily=2000, trains="no",
                      extra={"reasoning_effort": "low"}, note="the same models as the free plan on a billed key: about $0.0006 an answer; the daily cap bounds the bill"),
}
for _i, _sfx in enumerate(("", "_2", "_3", "_4"), start=1):
    PRESETS[f"custom{_i}"] = dict(title=f"Custom provider {_i}", url_env=f"BACKUP_LLM{_sfx}_BASE_URL", key_env=f"BACKUP_LLM{_sfx}_API_KEY", model_env=f"BACKUP_LLM{_sfx}_MODEL",
                                  daily_env=f"BACKUP_LLM{_sfx}_DAILY_CALLS", model="", rpm=60, daily=300, trains="depends", note="set by BACKUP_LLM variables")

# Gemini first (fast, cheap, the largest free daily allowance we use), then the other free plans, the billed safety net last
DEFAULT_ORDER = ["gemini", "cloudflare", "github", "cerebras", "custom1", "custom2", "custom3", "custom4", "openrouter", "groq_paid"]

THINK = re.compile(r"<think>.*?</think>\s*", re.S | re.I)


class ProviderError(Exception):
    def __init__(self, status_code: int | None, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.status_code, self.retry_after = status_code, retry_after


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _duration(v) -> float | None:
    """'1m26.4s', '12.2s', '850ms' or plain seconds -> seconds."""
    if v is None:
        return None
    s = str(v).strip()
    if (n := _num(s)) is not None:
        return n
    tot, ok = 0.0, False
    for val, unit in re.findall(r"([\d.]+)\s*(ms|h|m|s)", s):
        ok = True
        tot += float(val) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[unit]
    return tot if ok else None


def rest_from_headers(headers, now: float) -> float | None:
    """When a provider says its requests are used up (remaining 0), how long to rest (seconds), else None."""
    h = {k.lower(): v for k, v in (headers or {}).items()}
    rem = _num(h.get("x-ratelimit-remaining-requests", h.get("x-ratelimit-remaining")))
    if rem is None or rem > 0:
        return None
    if (d := _duration(h.get("x-ratelimit-reset-requests"))) is not None:
        return min(max(d, 1.0), COOLDOWN_MAX_S)
    reset = _num(h.get("x-ratelimit-reset"))
    if reset is not None:                                   # OpenRouter: epoch milliseconds; others: epoch seconds
        reset = reset / 1000 if reset > 1e11 else reset
        return min(max(reset - now, 1.0), COOLDOWN_MAX_S) if reset > now else COOLDOWN_DEFAULT_S
    return COOLDOWN_DEFAULT_S


def _retry_after(headers) -> float | None:
    h = {k.lower(): v for k, v in (headers or {}).items()}
    return _duration(h.get("retry-after"))


class _ThinkFilter:
    """Drops <think>...</think> from a stream whose tags may be split across chunks."""
    def __init__(self):
        self.buf, self.inside = "", False

    def feed(self, text: str) -> str:
        self.buf += text
        out = []
        while self.buf:
            if self.inside:
                j = self.buf.lower().find("</think>")
                if j < 0:
                    self.buf = self.buf[-7:]           # keep a possible partial close tag
                    return "".join(out)
                self.buf, self.inside = self.buf[j + 8:].lstrip(), False
            else:
                j = self.buf.lower().find("<think>")
                if j < 0:
                    k = self.buf.rfind("<")
                    if k >= 0 and "<think>".startswith(self.buf[k:].lower()):
                        out.append(self.buf[:k]); self.buf = self.buf[k:]
                        return "".join(out)
                    out.append(self.buf); self.buf = ""
                    return "".join(out)
                out.append(self.buf[:j]); self.buf, self.inside = self.buf[j + 7:], True
        return "".join(out)

    def flush(self) -> str:
        rest = "" if self.inside else self.buf
        self.buf = ""
        return rest


class _Stream:
    """Iterates an OpenAI-style SSE response as Groq-shaped chunks: chunk.choices[0].delta.content, and chunk.usage on the last one when sent."""
    def __init__(self, resp: httpx.Response, on_done=None):
        self.response, self._on_done, self._f = resp, on_done, _ThinkFilter()

    def __iter__(self):
        usage = None
        try:
            for line in self.response.iter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    j = json.loads(data)
                except ValueError:
                    continue
                if j.get("usage"):
                    usage = _usage(j["usage"])
                text = ""
                for c in j.get("choices") or []:
                    text += ((c.get("delta") or {}).get("content") or "")
                text = self._f.feed(text) if text else ""
                if text:
                    yield NS(choices=[NS(delta=NS(content=text))], usage=None, x_groq=None)
            tail = self._f.flush()
            if tail:
                yield NS(choices=[NS(delta=NS(content=tail))], usage=None, x_groq=None)
            if usage is not None:
                yield NS(choices=[], usage=usage, x_groq=None)
        finally:
            self.close()

    def close(self):
        try:
            self.response.close()
        finally:
            if self._on_done:
                self._on_done(); self._on_done = None


def _usage(u: dict):
    det = u.get("completion_tokens_details") or {}
    return NS(prompt_tokens=int(u.get("prompt_tokens") or 0), completion_tokens=int(u.get("completion_tokens") or 0),
              completion_tokens_details=NS(reasoning_tokens=int(det.get("reasoning_tokens") or 0)))


@dataclass
class Provider:
    name: str
    title: str
    url: str
    key: str
    model: str
    rpm: int = 60
    daily: int = 300
    trains: str = "depends"
    note: str = ""
    extra: dict = field(default_factory=dict)
    max_tokens: int | None = None
    transport: object = None                      # tests: httpx.MockTransport
    clock: object = time.time

    def __post_init__(self):
        self._calls: deque[float] = deque()
        self._rest_until = 0.0
        self._rest_why: str | None = None
        self._lock = threading.Lock()
        self._client: httpx.Client | None = None
        self.ok = self.failed = 0
        self.last_error: str | None = None
        self.last_ok: float | None = None

    @property
    def label(self) -> str:
        return f"{self.name}:{self.model}"

    @property
    def configured(self) -> bool:
        return bool(self.url and self.key and self.model and "{" not in self.url)

    def _trim(self, now: float):
        while self._calls and now - self._calls[0] >= DAY:
            self._calls.popleft()

    def used(self, window: float = DAY) -> int:
        now = self.clock()
        with self._lock:
            self._trim(now)
            return sum(1 for t in self._calls if now - t < window)

    def resting(self) -> float:
        return max(0.0, self._rest_until - self.clock())

    def allow(self) -> bool:
        if not self.configured or self.resting() > 0:
            return False
        return self.used() < self.daily and self.used(60) < self.rpm

    def rest(self, secs: float, why: str):
        self._rest_until = max(self._rest_until, self.clock() + min(max(secs, 1.0), COOLDOWN_MAX_S))
        self._rest_why = why

    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(transport=self.transport, timeout=httpx.Timeout(20.0, connect=5.0)) if self.transport else httpx.Client(timeout=httpx.Timeout(20.0, connect=5.0))
        return self._client

    def create(self, msgs, stream: bool, timeout: float, max_tokens: int):
        """One call. Counted whether or not it succeeds, so a failing provider is not hammered. Raises ProviderError."""
        with self._lock:
            self._calls.append(self.clock())
        body = {"model": self.model, "messages": msgs, "temperature": 0.2, "max_tokens": max(max_tokens, self.max_tokens or 0), "stream": stream, **self.extra}
        if stream:
            body["stream_options"] = {"include_usage": True}
        hdrs = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}
        if self.name == "openrouter":
            hdrs.update({"HTTP-Referer": "https://nuevaai.org", "X-Title": "Nueva AI"})
        req = self._http().build_request("POST", self.url.rstrip("/") + "/chat/completions", json=body, headers=hdrs,
                                         timeout=httpx.Timeout(max(3.0, timeout), connect=5.0))
        try:
            resp = self._http().send(req, stream=stream)
        except httpx.HTTPError as e:
            self._fail(None, f"{type(e).__name__}", COOLDOWN_ERROR_S)
            raise ProviderError(None, f"{self.name} unreachable: {type(e).__name__}") from e
        if resp.status_code >= 400:
            text = (resp.read() if stream else resp.content)[:300].decode("utf-8", "replace")
            resp.close()
            ra = _retry_after(resp.headers)
            daily_cap = resp.status_code == 429 and bool(re.search(r"per ?day|daily|RPD|TPD|quota", text, re.I))
            self._fail(resp.status_code, text, max(ra or 0, 3600.0) if daily_cap else (ra or COOLDOWN_DEFAULT_S) if resp.status_code == 429 else COOLDOWN_ERROR_S if resp.status_code >= 500 or resp.status_code in (401, 403, 404) else 5.0)
            raise ProviderError(resp.status_code, f"{self.name} HTTP {resp.status_code}: {text[:160]}", ra)
        if (r := rest_from_headers(resp.headers, self.clock())) is not None:
            self.rest(r, "used up")                  # this answer goes through; the next calls skip the provider until it resets
        if stream:
            return _Stream(resp, on_done=self._good)
        try:
            j = resp.json()
            msg = (j.get("choices") or [{}])[0].get("message") or {}
            content = msg.get("content") or ""
            if isinstance(content, list):
                content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
            content = THINK.sub("", content).strip()
        except (ValueError, AttributeError, IndexError) as e:
            self._fail(resp.status_code, "unreadable response", COOLDOWN_ERROR_S)
            raise ProviderError(resp.status_code, f"{self.name}: unreadable response") from e
        self._good()
        return NS(choices=[NS(message=NS(content=content))], usage=_usage(j.get("usage") or {}), x_groq=None)

    def _good(self):
        self.ok += 1
        self.last_ok = self.clock()
        self.last_error = None

    def _fail(self, status, text, rest_s):
        self.failed += 1
        self.last_error = f"{status or 'network'}: {str(text)[:120]}"
        self.rest(rest_s, "rate limit" if status == 429 else "error")

    def status(self) -> dict:
        return {"name": self.name, "title": self.title, "model": self.model, "label": self.label, "configured": self.configured, "ready": self.allow(),
                "used_24h": self.used(), "daily_cap": self.daily, "rpm": self.rpm, "resting_s": round(self.resting()), "resting_why": self._rest_why if self.resting() else None,
                "ok_since_boot": self.ok, "failed_since_boot": self.failed, "last_error": self.last_error, "trains": self.trains, "note": self.note}


def _env_int(env, name: str, default: int) -> int:
    try:
        return int(env.get(name, "") or default) if name else default
    except ValueError:
        return default


def build(name: str, env=os.environ, transport=None, clock=time.time) -> Provider | None:
    p = PRESETS.get(name)
    if p is None:
        return None
    up = name.upper()
    url = env.get(p["url_env"], "") if "url_env" in p else p["url"]
    for k, var in (p.get("needs") or {}).items():
        val = env.get(var, "").strip()
        url = url.replace("{" + k + "}", val) if val else url
    model = (env.get(p["model_env"], "") if "model_env" in p else "") or env.get(f"{up}_MODEL", "") or p["model"]
    daily = _env_int(env, p.get("daily_env", ""), 0) or _env_int(env, f"{up}_DAILY_CALLS", p["daily"])
    return Provider(name=name, title=p["title"], url=url.strip(), key=env.get(p["key_env"], "").strip(), model=model.strip(), rpm=_env_int(env, f"{up}_RPM", p["rpm"]),
                    daily=daily, trains=p["trains"], note=p["note"], extra=dict(p.get("extra") or {}), max_tokens=p.get("max_tokens"), transport=transport, clock=clock)


class ProviderChain:
    def __init__(self, providers: list[Provider] | None = None):
        self.providers = [p for p in (providers or []) if p.configured]

    @classmethod
    def from_env(cls, env=os.environ, transport=None, clock=time.time) -> "ProviderChain":
        order = [x.strip().lower() for x in (env.get("LLM_PROVIDER_ORDER") or ",".join(DEFAULT_ORDER)).split(",") if x.strip()]
        seen, provs = set(), []
        for n in order:
            if n in seen:
                continue
            seen.add(n)
            if (p := build(n, env, transport, clock)) is not None:
                provs.append(p)
        return cls(provs)

    @property
    def configured(self) -> bool:
        return bool(self.providers)

    def allow(self) -> bool:
        return any(p.allow() for p in self.providers)

    def labels(self) -> list[str]:
        return [p.label for p in self.providers]

    def status(self) -> list[dict]:
        return [p.status() for p in self.providers]

    def create(self, msgs, stream: bool, timeout: float, max_tokens: int, on_attempt=None):
        """-> (response, label) from the first provider that answers; on_attempt(label, ok, status, ms, kind) for every try. Raises the last error."""
        last: Exception | None = None
        for p in self.providers:
            if not p.allow():
                if on_attempt and p.resting() > 0:
                    on_attempt(p.label, False, None, 0.0, "skipped")
                continue
            t0 = time.time()
            try:
                out = p.create(msgs, stream, timeout, max_tokens)
            except ProviderError as e:
                last = e
                if on_attempt:
                    on_attempt(p.label, False, e.status_code, (time.time() - t0) * 1000, "rate_limit" if e.status_code == 429 else "error")
                continue
            if on_attempt:
                on_attempt(p.label, True, None, (time.time() - t0) * 1000, "ok")
            return out, p.label
        raise last or ProviderError(None, "no provider available")

    def check(self, timeout: float = 15.0) -> list[dict]:
        """One tiny request per configured provider (for the setup check on Insights): reachable, key accepted, model name right."""
        out = []
        for p in self.providers:
            t0 = time.time()
            try:
                r = p.create([{"role": "user", "content": "Reply with the single word OK."}], False, timeout, 20)
                out.append({"label": p.label, "ok": True, "ms": round((time.time() - t0) * 1000), "reply": (r.choices[0].message.content or "")[:40]})
            except ProviderError as e:
                out.append({"label": p.label, "ok": False, "ms": round((time.time() - t0) * 1000), "status": e.status_code, "error": str(e)[:200]})
        return out
