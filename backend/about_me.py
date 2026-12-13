"""Questions about the assistant itself ("what can you help me with", "no tell me what you can help me with", "how can you help me with applying").

They carry no school facts, so retrieval has nothing to find and the model has nothing to add: the old path searched the knowledge base for the words
"help" and "tell me" and, when the model was rate limited, showed whatever documents contained them (a dance syllabus, the tuition page). They are answered
from a fixed reply, with no retrieval and no model call, so they also never spend the free plan's tokens.

Phrasing is matched loosely (leading "no", "ok", "can you tell me", trailing "as a parent ...") but only when the question really is about the assistant. A
help question that names a different topic ("how can you help me with the dress code") is NOT matched and takes the normal path. Pure logic, no I/O.
"""
import re

FILLER = r"(?:no|nope|ok|okay|so|well|hey|hi|hello|please|um|uh|yes|yeah|sorry|but|and|then|actually|just|now|alright|wait|hmm|wow|cool|thanks|thank you|lol)"
LEAD = re.compile(rf"^(?:{FILLER}\s+)+|^(?:(?:can|could|would) you (?:please |just )*(?:tell|show|explain)(?: me)?|(?:tell|show|explain|remind) me|let me know|i (?:want|wanna|need|would like|'d like) (?:you )?to know|i (?:want|wanna) to see)\s+")
HELP = re.compile(r"^(?:what|how|which)(?: else| all| exactly| things| kinds? of things| kind of stuff)? (?:can|could|do|would|will) you (?:actually |really |even )?(?P<v>help|assist|support)\b(?P<rest>.*)$")
DO = re.compile(r"^(?:what|how|which)(?: else| all| exactly)? (?:can|could|do|would|will) you (?:actually |really |even )?(?:do|offer)(?: for me| for us| here| exactly| again| please| to help| for students| for parents)*$")
KNOW = re.compile(r"^(?:what|which)(?: else| all| exactly)? (?:can|could|do|would|will) you (?:actually |really )?(?:know|tell|answer)(?: me| us)?(?: about(?: nueva| the school| this| yourself| it| here))?(?: here| exactly| again| please)*$")
KINDS = re.compile(r"^(?:what|which) (?:kinds? of |types? of |sorts? of )?(?:things|questions|stuff|topics|info|information)(?: (?:can|could|do|may|should))? (?:i|you|we)(?: can| could| may| should)?(?: ask| answer| help| cover| know| do)(?: you| me| about| with| for)*(?: here| exactly| again| please)*$")
WHO = re.compile(r"^(?:who|what) (?:are|r) (?:you|u)(?: (?:good|able|capable) (?:at|for|of)(?: helping)?(?: with)?| exactly| actually| again| here| for)*$|^(?:what is this|what is this (?:site|app|thing|bot)|how does this work|how do i use (?:this|you|it|nueva ai|nuevai)|how to use (?:this|you|it)|what can i ask(?: you| here| nueva ai)?|what do you know|help|help me|i need help|can you help me|can you help|what can you help me with)$")
ADMISSIONS = re.compile(r"\b(apply|applying|applied|application|applications|admission|admissions|admit|enroll|enrolling|enrollment|prospective|incoming|new famil\w+|tour|visit|visiting|financial (?:aid|assistance)|tuition|shadow)\b")
ROLE = re.compile(r"\bas (?:a|an|the) [a-z ]{1,25}?(?= looking| trying| wanting| who| and|$)|\b(?:parents?|students?|teachers?|staff|faculty|families|family|kids?|child|children|son|daughter|new|looking|trying|want|wanting|to)\b")
IGNORABLE = {"with", "me", "my", "us", "our", "today", "here", "now", "nueva", "school", "the", "this", "site", "app", "ai", "nuevai", "at", "in", "for", "on", "about", "a", "an", "as", "i", "am", "im", "please", "exactly", "again", "right", "first", "everything", "anything", "stuff", "things", "all", "i'm"}


def _norm(q: str) -> str:
    s = re.sub(r"[^a-z0-9' ]+", " ", q.lower().replace("’", "'"))
    return re.sub(r"\s+", " ", s).strip()


def _strip(q: str) -> str:
    s = _norm(q)
    for _ in range(3):
        t = LEAD.sub("", s).strip()
        if t == s:
            break
        s = t
    return re.sub(r"^(what|how|which)( else| all| exactly)? you (can|could|do|would|will)\b", r"\1\2 \3 you", s)    # "tell me what you can help me with"


def kind(q: str) -> str | None:
    """'admissions' | 'general' when `q` is a question about what the assistant can do, else None."""
    s = _strip(q)
    if not s or len(s) > 140:
        return None
    if DO.match(s) or KNOW.match(s) or KINDS.match(s) or WHO.match(s):
        return "general"
    m = HELP.match(s)
    if not m:
        return None
    rest = m.group("rest").strip()
    if ADMISSIONS.search(rest):
        return "admissions"
    left = [w for w in ROLE.sub(" ", rest).split() if w not in IGNORABLE]
    return "general" if not left else None        # a different topic ("with the dress code") is an ordinary question


GENERAL = ("I'm Nueva AI, an assistant for the Nueva community. I can help with:\n\n"
           "- Today: what's for lunch, which day type it is, games and events\n"
           "- Sports and clubs: schedules, teams, when and where clubs meet\n"
           "- Classes and teachers: who teaches what, blocks, rooms, course details\n"
           "- The calendar and handbook: breaks, no-school days, policies\n"
           "- Links: tours, applying, forms and key documents\n\n"
           "Try \"What's for lunch today?\" or \"When is the next home game?\"")

ADMISSIONS_REPLY = ("Yes, I can help with applying to Nueva. I can point you to:\n\n"
                    "- [Visit & apply](https://www.nuevaschool.org/admissions/visit-and-apply): the admissions steps and dates for every division\n"
                    "- [Book a campus tour or admissions event](https://www.ravenna-hub.com/schools/20642)\n"
                    "- [Affording Nueva](https://www.nuevaschool.org/admissions/affording-nueva): how financial assistance works\n\n"
                    "Ask me something specific, like \"How does financial assistance work?\" or \"Can my child shadow for a day before applying?\". "
                    "For anything official, check with the admissions office.")


def reply(q: str) -> str | None:
    k = kind(q)
    return None if k is None else ADMISSIONS_REPLY if k == "admissions" else GENERAL
