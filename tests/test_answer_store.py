"""WHITE-BOX unit tests for answer_store.py (the persistent L2 answer cache): the tests are written against the module's internal branches
(circuit breaker, read timeout, freshness cut-off, background writer queue) using an in-memory fake of the Supabase query builder.
Offline, no network.  Run: python tests/test_answer_store.py"""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
import threading
import time
from datetime import datetime, timedelta, timezone

import answer_store as A
from testkit import Checker

T = Checker("answer_store")


class FakeTable:
    """Just enough of supabase-py's builder: select/eq/gt/limit/execute for reads, upsert/execute for writes."""
    def __init__(self, db):
        self.db, self._f, self._write = db, {}, None

    def select(self, *_a): return self
    def eq(self, col, v): self._f["eq"] = (col, v); return self
    def gt(self, col, v): self._f["gt"] = (col, v); return self
    def limit(self, *_a): return self
    def upsert(self, row, on_conflict=None): self._write = row; return self

    def execute(self):
        if self.db.fail:
            raise ConnectionError("db down")
        if self.db.delay:
            time.sleep(self.db.delay)
        if self._write is not None:
            self.db.rows[self._write["key"]] = self._write
            return type("R", (), {"data": [self._write]})
        key = self._f["eq"][1]
        row = self.db.rows.get(key)
        ok = row and row["expires_at"] > self._f["gt"][1]
        return type("R", (), {"data": [row] if ok else []})


class FakeDB:
    def __init__(self): self.rows, self.fail, self.delay = {}, False, 0.0
    def table(self, _name): return FakeTable(self)


def store(db=None, **kw):
    db = db or FakeDB()
    return A.AnswerStore(lambda: db, **kw), db


PAYLOAD = {"answer": "Lunch is at 11:30.", "model_used": "openai/gpt-oss-120b", "sources": [{"chunk_id": "c1"}], "suggestions": [{"label": "x"}]}

# ---- pure helpers (black-box style: input -> output)
T.check("norm_key lower-cases, drops punctuation, collapses spaces", A.norm_key("  What's   FOR lunch?! ") == "whats for lunch")
T.check("norm_key is capped at 160 characters", len(A.norm_key("a" * 500)) == 160)
T.check("storable: a normal question", A.storable("When is winter break?"))
T.check("storable: too short or too long is refused", not A.storable("hi") and not A.storable("x" * 201))
T.check("storable: an email address, a long digit run or a phone number is never stored (privacy)",
        not A.storable("email me at kid@example.com please") and not A.storable("my id is 12345678") and not A.storable("call 650-555-0100 now"))

# ---- round trip
s, db = store()
s.put("When is lunch?", PAYLOAD, ttl=60)
s.flush()
got = s.get("when is lunch")
T.check("a stored answer comes back for the same normalised question", got and got["answer"] == PAYLOAD["answer"] and got["model_used"] == PAYLOAD["model_used"])
T.check("hit counters move", s.stats["l2_writes"] == 1 and s.stats["l2_hits"] == 1)
T.check("a different question is a miss", s.get("who teaches physics") is None and s.stats["l2_misses"] == 1)

# ---- what is not stored
s2, db2 = store()
s2.put("When is lunch?", {"answer": "", "sources": [{"chunk_id": "c"}]}, 60)
s2.put("When is lunch?", {"answer": "x", "sources": []}, 60)
s2.put("kid@example.com when is lunch", PAYLOAD, 60)
s2.flush()
T.check("empty answers, source-less answers and personal questions are never written", db2.rows == {}, str(db2.rows))

# ---- expiry and freshness cut-off
s3, db3 = store()
s3.put("When is lunch?", PAYLOAD, ttl=-5)           # already expired
s3.flush()
T.check("an expired row is ignored (TTL is enforced on read)", s3.get("when is lunch") is None)
s4, db4 = store()
s4.put("When is lunch?", PAYLOAD, 3600)
s4.flush()
s4.fresh_after = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()      # new email arrived after the answer was written
T.check("an answer written before the newest ingested knowledge is not served", s4.get("when is lunch") is None)
s4.fresh_after = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
T.check("an answer written after it is served", s4.get("when is lunch") is not None)

# ---- circuit breaker
s5, db5 = store()
db5.fail = True
T.check("a read error returns None, not an exception", s5.get("when is lunch") is None)
T.check("... and trips the breaker", not s5._usable() and s5.stats["l2_errors"] == 1 and "ConnectionError" in s5.last_error)
db5.fail = False
s5.put("When is lunch?", PAYLOAD, 60)
s5.flush()
T.check("while the breaker is open nothing is read or written", db5.rows == {} and s5.get("when is lunch") is None)
s5.down_until = 0
T.check("after the breaker period the store is used again", s5._usable())

# ---- slow read -> timeout -> breaker
s6, db6 = store()
s6.put("When is lunch?", PAYLOAD, 60); s6.flush()
old = A.READ_TIMEOUT_S
A.READ_TIMEOUT_S = 0.2
db6.delay = 0.8
t0 = time.time()
r = s6.get("when is lunch")
A.READ_TIMEOUT_S = old
T.check("a slow database gives up at the read timeout (a visitor is never kept waiting)", r is None and time.time() - t0 < 0.7 and not s6._usable())

# ---- write failure trips the breaker; disabled store does nothing; full queue is silent
s7, db7 = store()
db7.fail = True
s7.put("When is lunch?", PAYLOAD, 60); s7.flush()
T.check("a failed background write trips the breaker", not s7._usable() and s7.stats["l2_writes"] == 0)
s8, db8 = store(enabled=False)
s8.put("When is lunch?", PAYLOAD, 60); s8.flush()
T.check("a disabled store neither reads nor writes", s8.get("when is lunch") is None and db8.rows == {})
s9, _ = store()
s9._started = True                                   # no writer thread: the queue fills up
for i in range(250):
    s9.put(f"question number {i}", PAYLOAD, 60)
T.check("a full write queue drops silently instead of blocking", s9._q.qsize() == 200)
n_threads = threading.active_count()
s10, _ = store(); s10.put("When is lunch?", PAYLOAD, 60); s10.put("Who teaches CAD?", PAYLOAD, 60)
T.check("the writer thread is started once", threading.active_count() <= n_threads + 1)

T.done()
