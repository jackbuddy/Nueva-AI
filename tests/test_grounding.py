"""guard.ground_contacts: phone numbers, emails and placeholders in an ANSWER must come from the retrieved context (regression: a fallback model answered
"you can reach the Dean of Students office at (415) 555-1234" and "contact the Admissions Office at [email]"). Pure; no I/O. Run: python tests/test_grounding.py"""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
import guard
from testkit import Checker

T = Checker("grounding")
check = T.check
G = guard.ground_contacts
CTX = "Upper School Office: (650) 235-7100 ext. 4. Athletics: athletics@nuevaschool.org. Tutorial line 321-2100. Block 1 8:55-10:10 AM, 2026-27, Room 346."

# invented numbers are removed
for bad in ("you can reach the Dean of Students office at (415) 555-1234 for assistance", "call me at 415.555.0100", "dial +1 (212) 555 0199",
            "reach the office at 555-1234"):
    out, n = G(bad, CTX)
    check(f"invented number is replaced: {bad[:48]!r}", n == 1 and "555" not in out and guard.PHONE_FALLBACK in out, out)
check("the replacement reads as a sentence", G("you can reach the Dean of Students office at (415) 555-1234 for assistance", "")[0] == "you can reach the Dean of Students office at the number on the school's website for assistance")

# numbers that are in the context survive, in any format
for good in ("The Upper School Office is at (650) 235-7100", "call 650-235-7100", "call 650.235.7100", "call +1 650 235 7100", "call 1-650-235-7100", "call 235-7100"):
    out, n = G(good, CTX)
    check(f"grounded number is kept: {good!r}", n == 0 and out == good, out)
check("a number whose last seven digits are in the context is kept even with a different area code (the context may omit it)", G("call 321-2100", CTX)[1] == 0 and G("call (650) 321-2100", CTX)[1] == 0)
check("the school's two published main lines are always allowed", G("main line (650) 235-7100 or (650) 350-4600", "")[1] == 0)

# emails
out, n = G("write to admissions@nuevaschool.org", CTX)
check("an invented staff email is replaced", n == 1 and "admissions@" not in out and guard.EMAIL_FALLBACK in out, out)
check("an email that is in the context is kept (case-insensitive)", G("write to Athletics@NuevaSchool.org", CTX) == ("write to Athletics@NuevaSchool.org", 0))
out, n = G("[Email us](mailto:made.up@nuevaschool.org)", CTX)
check("an invented mailto link is replaced whole, with no broken markdown left", n == 1 and "mailto" not in out and "](" not in out, out)
check("a grounded mailto link is kept", G("[Email athletics](mailto:athletics@nuevaschool.org)", CTX)[1] == 0)
out, n = G("[Call](tel:+14155550123)", CTX)
check("an invented tel link is replaced whole", n == 1 and "tel:" not in out and "](" not in out, out)

# placeholders
for ph in ("[email]", "[phone number]", "[Phone]", "<email>", "[name]", "[URL]"):
    out, n = G(f"contact the Admissions Office at {ph}; they can help", CTX)
    check(f"placeholder {ph!r} never reaches the user", n == 1 and ph not in out, out)

# things that look like numbers but are not phone numbers
for safe in ("Block 1 is 8:55-10:10 AM in room 346", "The 2026-27 school year", "Games on 12/02/2026 at 7:30 PM", "Grades 9-12", "You need 4 credits", "Room 1105 on Tuesday",
             "Call the cafe", "AP exams in May 2027", "ID 1234567", "0.5 points, 2.25 hours"):
    check(f"not a phone number, untouched: {safe!r}", G(safe, "")[0] == safe, G(safe, "")[0])

# properties
mixed = "Call (415) 555-1234, email nobody@nuevaschool.org or [email]; the real line is (650) 235-7100 and athletics@nuevaschool.org"
out, n = G(mixed, CTX)
check("several problems in one answer are all fixed and the grounded ones kept", n == 3 and "(650) 235-7100" in out and "athletics@nuevaschool.org" in out and "555" not in out and "nobody@" not in out and "[email]" not in out, out)
check("idempotent: cleaning a clean answer changes nothing", G(out, CTX) == (out, 0))
check("empty and None inputs are safe", G("", CTX) == ("", 0) and G(None, CTX) == ("", 0) and G("hello", "") == ("hello", 0) and G("hello", None) == ("hello", 0))
check("markdown is preserved around a fix", G("**Office:** (415) 555-1234\n- next", "")[0] == "**Office:** the number on the school's website\n- next")
# regression (live answers, Dec 1): models write phone numbers with a Unicode hyphen (U+2011). The ASCII-only separator left the area code behind
# ("(415) the number on the school's website") and let the tail through when the number was bracketed.
for raw in ("(415) 555\u20111234", "(415\u2011555\u20111234)", "650\u2011321\u20112100", "(650) 321\u20112100", "415\u2010555\u20101234", "415\u2012555\u20121234"):
    out = G(f"contact the office at {raw} for help", "")[0]
    check(f"an invented number with a Unicode hyphen is removed completely: {raw!r}", not any(ch.isdigit() for ch in out) and "the number on the school's website" in out, out)
check("a real number (the school's main line) with a Unicode hyphen is kept", G("Main line (650) 235\u20117100.", "")[0] == "Main line (650) 235\u20117100.")
for safe in ("rooms 101\u2013110 and 316\u2011319", "2026\u20132027 school year", "11:30\u201312:00", "Block 4 1:55\u20133:10 PM"):
    check(f"en/em dash ranges and room ranges are never read as phone numbers: {safe!r}", G(safe, "")[0] == safe, G(safe, "")[0])

T.done()
