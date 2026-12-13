"""about_me.py: questions about the assistant itself take a fixed reply (no retrieval, no model), and the rate-limit fallback never quotes documents for a question
with no topic. Regression: a parent asked "what can you help me with" after "how can you help me with applying" and, with the model limited, got a dance syllabus,
the tuition page and a counseling fee line. Offline."""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
import os
os.environ.setdefault("GROQ_API_KEY", "offline-dummy")
os.environ.setdefault("SUPABASE_URL", "")
import testkit
import about_me as A
import query_server as qs

T = testkit.Checker("about me")

GENERAL = ["what can you help me with", "What can you help me with?", "no tell me what you can help me with", "what else can you help me with", "How can you help me?",
           "can you tell me what you can do", "tell me what you can help me with as a student", "what can you do for me", "what do you know", "what questions can I ask",
           "can you help me", "who are you", "help", "what you can do?", "ok so what can you help me with exactly", "what are you good at"]
ADMISSIONS = ["How can you help me with applying", "What can you help me with as a parent looking to apply with my child", "no what you can help me with for applying",
              "what can you help me with for financial aid", "how can you help me apply"]
ORDINARY = ["how can you help me with the dress code", "what can you tell me about the dress code", "what do you know about lunch", "can you help me with my schedule",
            "what can you do about the late policy", "what do you do at lunch", "what are the help options for IT", "how do I apply", "who are the admissions contacts",
            "What can I bring to lunch", "can you help me find the handbook", "who is the teacher of Physics", "Hu"]

T.check("every phrasing of 'what can you do / help me with' gets the general reply", all(A.kind(q) == "general" for q in GENERAL), [q for q in GENERAL if A.kind(q) != "general"])
T.check("applying phrasings get the admissions reply", all(A.kind(q) == "admissions" for q in ADMISSIONS), [q for q in ADMISSIONS if A.kind(q) != "admissions"])
T.check("a help question about another topic is an ordinary question", all(A.kind(q) is None for q in ORDINARY), [q for q in ORDINARY if A.kind(q) is not None])
T.check("admissions reply links the real admissions pages", all(u in A.reply(ADMISSIONS[0]) for u in ["nuevaschool.org/admissions/visit-and-apply", "ravenna-hub.com/schools/20642", "nuevaschool.org/admissions/affording-nueva"]))
T.check("the general reply lists what the assistant does", "Nueva AI" in A.reply(GENERAL[0]) and "lunch" in A.reply(GENERAL[0]).lower())
T.check("an over-long message is never treated as a capability question", A.kind("what can you help me with " + "and also " * 40) is None)

# the server uses it before retrieval and the model
T.check("quick_reply answers the real failing message with no retrieval", (qs.quick_reply("no tell me what you can help me with") or ("",))[0] == A.GENERAL)
T.check("quick_reply answers the applying question with the admissions reply", (qs.quick_reply("How can you help me with applying") or ("",))[0] == A.ADMISSIONS_REPLY)
T.check("quick_reply leaves ordinary questions alone", qs.quick_reply("how can you help me with the dress code") is None and qs.quick_reply("What is the dress code?") is None)

# the fallback: words that name no topic are not evidence
T.check("no topic words in a message that is all filler", all(qs._fallback_terms(q) == "" for q in ["no tell me what you can help me with", "what can you help me with", "Hu", "ok thanks"]), [qs._fallback_terms("Hu")])
T.check("topic words survive", "dress" in qs._fallback_terms("what can you tell me about the dress code") and "phone" in qs._fallback_terms("whats the phone policy"))
junk = {"docs": [{"content": "Title\n\nTeachers are here to help you, never be afraid to seek help. Read, read and read.", "metadata": {"title": "US Dance", "source": "google_doc", "source_url": "https://x/doc"}}],
        "pinned": [], "events": [], "entities": None, "rare": [], "resolved": "no tell me what you can help me with"}
ans = qs.degraded_answer([], junk, "limit", 30)
T.check("limit fallback for a topic-less question quotes no document and says what still works", "US Dance" not in ans and "Open the document" not in ans and "instantly" in ans, ans[:300])
real = dict(junk, resolved="what is the dress code", docs=[{"content": "Title\n\nThe dress code: students must wear neat, clean clothing appropriate for school.", "metadata": {"title": "Handbook", "source": "google_doc", "source_url": "https://x/h"}}])
T.check("limit fallback for a real topic still quotes the matching passage", "dress code" in qs.degraded_answer([], real, "limit", 30).lower() and "Open the document" in qs.degraded_answer([], real, "limit", 30))

# "all breaks" in the fallback lists breaks, not an admissions event that also cancels classes for one division
from types import SimpleNamespace as NS
ev = lambda d, sm: {"content": sm, "metadata": {"summary": sm, "event_date": d, "end_date": d, "category": "no_school", "kind": "event", "source": "school_calendar"}}
res = {"events": [ev("2026-12-11", "No Classes for LS/MS Students ONLY: LS & MS Admissions Event"), ev("2026-12-21", "No Classes: Winter Break"), ev("2027-03-29", "No Classes: Spring Break")],
       "intent": NS(sport=None, kind=None, category="no_school", dayinfo=False, date_given=False, holidays=[], keywords=[], label="no school"), "resolved": "all breaks", "docs": [], "pinned": [], "entities": None, "rare": []}
ans2 = qs.degraded_answer([], res, "limit", 30)
T.check("a breaks question quotes the breaks and not the admissions event", "Winter Break" in ans2 and "Spring Break" in ans2 and "Admissions Event" not in ans2, ans2[:300])

# a per-minute limit that clears after two short waits: wait for it instead of dropping to the fallback (the real failure: qwen refused twice with 4 s and 8 s waits)
import httpx
from groq import APIStatusError
sleeps = []
qs.time.sleep = lambda x: sleeps.append(x)
qs._cooldown.clear()
n = {"calls": 0}


class OkCompletion:
    pass


class FakeGroq:
    chat = completions = None

    def __init__(self):
        self.chat = self.completions = self

    def with_options(self, **kw):
        return self

    def create(self, messages, stream, **kw):
        n["calls"] += 1
        if n["calls"] <= 3 * 2:                       # two full passes over the three models are refused (limits of 4 s then 8 s)
            req = httpx.Request("POST", "https://api.groq.com/x")
            raise APIStatusError("Rate limit reached ... Please try again in %ds" % (4 if n["calls"] <= 3 else 8), response=httpx.Response(429, request=req), body=None)
        return "OK"


orig = qs.groq_client
qs.groq_client = FakeGroq()
try:
    out, used = qs._create([{"role": "user", "content": "hi"}], "openai/gpt-oss-120b", stream=False)
    T.check("two short per-minute limits are waited out and the third pass answers", out == "OK" and len(sleeps) == 2, (out, sleeps, n))
finally:
    qs.groq_client = orig
T.done()
