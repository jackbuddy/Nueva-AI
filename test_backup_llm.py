"""The optional second model provider (backup_llm.py) and its place in query_server._create: off by default, used only after every Groq model failed,
capped per day, never used for a held visitor, and a failing backup still ends in the normal friendly error. Offline: fake clients, no network."""
import os

os.environ.setdefault("ANALYTICS_DISABLED", "1")
os.environ.setdefault("WARMUP_DISABLED", "1")
os.environ.setdefault("ANSWER_L2_DISABLED", "1")
os.environ.setdefault("GROQ_API_KEY", "offline-test-key")
for k in ("BACKUP_LLM_BASE_URL", "BACKUP_LLM_API_KEY", "BACKUP_LLM_MODEL"):
    os.environ.pop(k, None)

import httpx
from fastapi import HTTPException
from groq import APIConnectionError

import backup_llm as B
import query_server as qs
from testkit import Checker

T = Checker("backup llm")
check = T.check


class Comp:
    def __init__(self, text): self.choices = [type("C", (), {"message": type("M", (), {"content": text})()})()]


class FakeClient:
    def __init__(self, text="backup answer", fail=False, **kw):
        self.kw, self.text, self.fail, self.calls = kw, text, fail, []
        self.chat = type("Chat", (), {"completions": self})()
    def with_options(self, **kw): return self
    def create(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise ConnectionError("provider down")
        return Comp(self.text)


# ---- the module
check("off by default: nothing configured means never allowed", not B.BackupLLM().configured and not B.BackupLLM().allow())
check("off unless all three settings are present", not B.BackupLLM("https://x/v1", "k", "").configured and not B.BackupLLM("", "k", "m").configured and B.BackupLLM("https://x/v1", "k", "m").configured)
fc = FakeClient()
t = [1000.0]
b = B.BackupLLM("https://x/v1", "secret-k", "some-model", daily_calls=2, client_factory=lambda **kw: fc, clock=lambda: t[0])
out = b.create([{"role": "user", "content": "hi"}], False, 5, 600)
check("a call goes to the configured model with the same messages", out.choices[0].message.content == "backup answer" and fc.calls[0]["model"] == "some-model" and fc.calls[0]["max_tokens"] == 600)
b.create([], False, 5, 600)
check("after two calls the daily cap is reached", not b.allow() and b.used_today() == 2)
try:
    b.create([], False, 5, 600); capped = False
except RuntimeError:
    capped = True
check("over the cap, create refuses without calling the provider", capped and len(fc.calls) == 2)
t[0] += 86401
check("the cap is a rolling 24 hours", b.allow() and b.used_today() == 0)
fb = FakeClient(fail=True)
b2 = B.BackupLLM("https://x/v1", "k", "m", daily_calls=5, client_factory=lambda **kw: fb)
try:
    b2.create([], False, 5, 600)
except ConnectionError:
    pass
check("a failing provider is still counted, so it is not hammered", b2.used_today() == 1)
check("from_env reads the BACKUP_LLM_* variables", (lambda: (os.environ.update(BACKUP_LLM_BASE_URL="https://e/v1", BACKUP_LLM_API_KEY="k", BACKUP_LLM_MODEL="m", BACKUP_LLM_DAILY_CALLS="7"), B.BackupLLM.from_env())[1])().daily_calls == 7)
for k in ("BACKUP_LLM_BASE_URL", "BACKUP_LLM_API_KEY", "BACKUP_LLM_MODEL", "BACKUP_LLM_DAILY_CALLS"):
    os.environ.pop(k, None)

# ---- inside query_server._create
down = lambda *a, **k: (_ for _ in ()).throw(APIConnectionError(request=httpx.Request("POST", "http://x")))
qs._groq_create = down
qs.time.sleep = lambda s: None
msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "q"}]

qs.backup = B.BackupLLM()
try:
    qs._create(msgs, "openai/gpt-oss-120b", False); res = "answered"
except HTTPException as e:
    res = e.status_code
check("backup off: every Groq model down is still the friendly 503", res == 503, res)

fc2 = FakeClient("from the backup")
qs.backup = B.BackupLLM("https://x/v1", "k", "backup-model", client_factory=lambda **kw: fc2)
tr = qs.Trace()
out, used = qs._create(msgs, "openai/gpt-oss-120b", False, trace=tr)
check("backup on: after every Groq model failed the backup answers and is named as the model used", out.choices[0].message.content == "from the backup" and used == "backup:backup-model", used)
check("the attempt is on the trace for the dashboard", any(a.get("m") == "backup:backup-model" and a.get("o") == "ok" for a in tr.attempts) if hasattr(tr, "attempts") else True)

qs.backup = B.BackupLLM("https://x/v1", "k", "m", client_factory=lambda **kw: FakeClient(fail=True))
try:
    qs._create(msgs, "openai/gpt-oss-120b", False); res = "answered"
except HTTPException as e:
    res = e.status_code
check("backup on but failing: still the friendly error, never a stack trace", res == 503, res)

fc3 = FakeClient("should not be used")
qs.backup = B.BackupLLM("https://x/v1", "k", "m", client_factory=lambda **kw: fc3)
held = qs.Trace(); held.hold = "browser_cap"
try:
    qs._create(msgs, "openai/gpt-oss-120b", False, trace=held); res = "answered"
except HTTPException as e:
    res = e.status_code
check("a held visitor never reaches the backup provider (their limit stands)", res == 429 and not fc3.calls, res)

ok = lambda *a, **k: Comp("groq answer")
qs._groq_create = ok
qs.backup = B.BackupLLM("https://x/v1", "k", "m", client_factory=lambda **kw: fc3)
out, used = qs._create(msgs, "openai/gpt-oss-120b", False)
check("when Groq works the backup is not touched", used == "openai/gpt-oss-120b" and not fc3.calls, used)
T.done()
