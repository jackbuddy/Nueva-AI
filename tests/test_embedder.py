"""WHITE-BOX unit tests for embedder.py: retry, back-off, batch splitting on HTTP 546, text shortening and the auth failure, using a fake HTTP client
(no network, no sleeping).  Run: python tests/test_embedder.py"""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
import httpx

import embedder as E
from testkit import Checker

T = Checker("embedder")
E.time.sleep = lambda s: None              # never wait in a test


class Resp:
    def __init__(self, code, n=0):
        self.status_code, self._n = code, n
    def json(self): return {"embeddings": [[0.1] * 3 for _ in range(self._n)]}


class Fake:
    """Returns the scripted responses in order; records every request body."""
    def __init__(self, script): self.script, self.calls = list(script), []
    def post(self, url, json=None, headers=None, **kw):
        self.calls.append({"n": len(json["inputs"]), "len": max(len(t) for t in json["inputs"]), "headers": headers, "kw": kw})
        step = self.script.pop(0) if self.script else Resp(200, len(json["inputs"]))
        if isinstance(step, Exception):
            raise step
        if callable(step):
            return step(len(json["inputs"]))
        return step


def run(script, *a, **kw):
    f = Fake(script)
    E._client = f
    try:
        return f, E.embed(*a, **kw), None
    except Exception as e:
        return f, None, e


f, out, err = run([lambda n: Resp(200, n)], ["a", "b"])
T.check("success returns one vector per text and sends the key header", len(out) == 2 and f.calls[0]["headers"] == {"x-embed-key": E._key()})

f, out, err = run([Resp(401)], ["a"])
T.check("401 is reported as a key problem and is not retried", isinstance(err, RuntimeError) and "secret key" in str(err) and len(f.calls) == 1)

f, out, err = run([Resp(546), lambda n: Resp(200, n), lambda n: Resp(200, n)], ["a", "b", "c", "d"])
T.check("HTTP 546 splits the batch in half and joins the results in order", out is not None and len(out) == 4 and [c["n"] for c in f.calls] == [4, 2, 2])

f, out, err = run([Resp(546), lambda n: Resp(200, n)], ["x" * 2400])
T.check("a single oversized text is shortened (halved) and retried", out is not None and [c["len"] for c in f.calls] == [2400, 1200])

f, out, err = run([httpx.ConnectError("boom"), httpx.ReadTimeout("slow"), lambda n: Resp(200, n)], ["a"])
T.check("transient network errors are retried and then succeed", out is not None and len(f.calls) == 3)

f, out, err = run([httpx.ConnectError("boom")] * 3, ["a"])
T.check("persistent failure raises after the attempts, naming the last error", isinstance(err, RuntimeError) and "ConnectError" in str(err) and len(f.calls) == 3)

f, out, err = run([Resp(429), Resp(429)], ["a"], attempts=2)
T.check("an unexpected status (429) is retried then reported", isinstance(err, RuntimeError) and "HTTP 429" in str(err))

f, out, err = run([lambda n: Resp(200, n)], ["a"], timeout=3.0)
T.check("a caller timeout is passed through to the HTTP client", f.calls[0]["kw"] == {"timeout": 3.0})

f = Fake([lambda n: Resp(200, n)])
E._client = f
v = E.embed_query("when is lunch")
T.check("embed_query uses the short query timeout and returns one vector", len(v) == 3 and f.calls[0]["kw"] == {"timeout": E.QUERY_TIMEOUT})
f = Fake([httpx.ConnectError("x"), httpx.ConnectError("x"), httpx.ConnectError("x")])
E._client = f
try:
    E.embed_query("q"); ok = False
except RuntimeError:
    ok = True
T.check("embed_query gives up after two attempts (a visitor is waiting)", ok and len(f.calls) == 2)
E._client = Fake([lambda n: Resp(200, n)])
T.check("embed_one returns a single vector", len(E.embed_one("x")) == 3)

T.done()
