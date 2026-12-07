"""An optional second model provider, used only when EVERY Groq model has just failed (rate limit, overload, timeout).

Why: the free Groq plan has per-minute and per-day token limits, so on busy days some visitors get the retrieved facts instead of a written answer.
A second OpenAI-compatible provider turns that dead end into a normal answer. It is off unless all three variables are set, so nothing changes by default:

    BACKUP_LLM_BASE_URL   the provider's OpenAI-compatible endpoint (for example https://.../v1)
    BACKUP_LLM_API_KEY    its key (an environment variable only; never in the repository)
    BACKUP_LLM_MODEL      the model name to ask for
    BACKUP_LLM_DAILY_CALLS  optional cap on calls per rolling 24 hours (default 300), so a surge cannot run up a bill

The Groq SDK speaks the OpenAI chat protocol, so it is reused with a different base_url: the completion and the stream have the same shape as a Groq
one and the rest of query_server does not change. Pure logic here; query_server._create calls it. See docs/LLM_PROVIDERS.md.
"""
import os
import threading
import time
from collections import deque

DAY = 86400.0


class BackupLLM:
    def __init__(self, url: str = "", key: str = "", model: str = "", daily_calls: int = 300, client_factory=None, clock=time.time):
        self.url, self.key, self.model = (url or "").strip(), (key or "").strip(), (model or "").strip()
        self.daily_calls = max(0, int(daily_calls))
        self._clock = clock
        self._factory = client_factory
        self._client = None
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()
        self.label = f"backup:{self.model}"

    @classmethod
    def from_env(cls, client_factory=None) -> "BackupLLM":
        return cls(os.getenv("BACKUP_LLM_BASE_URL", ""), os.getenv("BACKUP_LLM_API_KEY", ""), os.getenv("BACKUP_LLM_MODEL", ""),
                   int(os.getenv("BACKUP_LLM_DAILY_CALLS", "300") or 300), client_factory)

    @property
    def configured(self) -> bool:
        return bool(self.url and self.key and self.model)

    def _trim(self, now: float) -> None:
        while self._calls and now - self._calls[0] >= DAY:
            self._calls.popleft()

    def allow(self) -> bool:
        """True when configured and under the rolling 24-hour call cap."""
        if not self.configured:
            return False
        with self._lock:
            self._trim(self._clock())
            return len(self._calls) < self.daily_calls

    def used_today(self) -> int:
        with self._lock:
            self._trim(self._clock())
            return len(self._calls)

    def _get_client(self):
        if self._client is None:
            factory = self._factory
            if factory is None:
                from groq import Groq as factory       # OpenAI-compatible client; only the base_url differs
            self._client = factory(api_key=self.key, base_url=self.url, max_retries=0, timeout=40)
        return self._client

    def create(self, msgs, stream: bool, timeout: float, max_tokens: int):
        """One call. The attempt is counted whether or not it succeeds (a failing provider must not be hammered). Raises whatever the client raises."""
        if not self.allow():
            raise RuntimeError("backup provider not configured or over its daily cap")
        with self._lock:
            self._calls.append(self._clock())
        client = self._get_client().with_options(timeout=timeout)
        return client.chat.completions.create(model=self.model, messages=msgs, stream=stream, temperature=0.2, max_tokens=max_tokens)
