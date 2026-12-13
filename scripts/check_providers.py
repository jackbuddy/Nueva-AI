#!/usr/bin/env python
"""Try the extra model providers on real questions before relying on them (llm_providers.py).

    python scripts/check_providers.py                  # every provider configured in .env / the environment, 6 standard questions
    python scripts/check_providers.py --only gemini    # one provider
    python scripts/check_providers.py --q "When is winter break?" --q "What's the phone policy?"

For each question the real prompt is built (retrieval from the live index, the same persona and rules as production), sent to Groq's main model and to each
provider, and the answers are printed side by side with latency, token counts and the format checks the site applies. Read them: a provider that ignores
the context, invents details or formats badly should not be in LLM_PROVIDER_ORDER. Each call counts against that provider's free plan (a run is ~7 calls each).
Needs SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY (read-only retrieval) and the provider keys, all from .env.
"""
import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))     # the server modules

QUESTIONS = ["When is winter break?", "What's the phone policy?", "How do I start a club?", "Who teaches Physics?",
             "What does an A' day mean?", "How does financial assistance work?"]


def load_env():
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", action="append", help="provider name(s), e.g. gemini")
    ap.add_argument("--q", action="append", help="question(s) instead of the standard six")
    ap.add_argument("--no-groq", action="store_true", help="skip the Groq comparison answer")
    a = ap.parse_args()
    load_env()
    os.environ.setdefault("ANALYTICS_DISABLED", "1")
    import query_server as qs
    import format_lint
    chain = qs.backup
    provs = [p for p in chain.providers if not a.only or p.name in a.only]
    if not provs:
        print("No extra providers configured. Set a provider key (e.g. GEMINI_API_KEY) in .env; see docs/LLM_PROVIDERS.md.")
        return 1
    print("Providers: " + ", ".join(p.label for p in provs) + "\n")
    bad = 0
    for q in a.q or QUESTIONS:
        msgs, sources, result, _now = qs._prepare(qs.QueryRequest(query=q))
        print("=" * 100 + f"\nQ: {q}   ({len(sources)} sources)\n")
        writers = ([] if a.no_groq else [("groq:" + qs.LLM_MODEL, lambda: qs._groq_create(qs.LLM_MODEL, msgs, False, 20, False))]) + \
                  [(p.label, (lambda p=p: p.create(msgs, False, 25, 700))) for p in provs]
        for label, call in writers:
            t0 = time.time()
            try:
                r = call()
                text = (r.choices[0].message.content or "").strip()
                u = getattr(r, "usage", None)
                issues = format_lint.format_lint(q, text)
                print(f"--- {label}  {time.time() - t0:.1f}s  tokens {getattr(u, 'prompt_tokens', '?')}+{getattr(u, 'completion_tokens', '?')}" + (f"  FORMAT: {issues}" if issues else ""))
                print(text[:900] + ("\n..." if len(text) > 900 else "") + "\n")
                bad += not text
            except Exception as e:
                bad += 1
                print(f"--- {label}  FAILED: {str(e)[:200]}\n")
    print("Done." + (f" {bad} empty or failed answers." if bad else ""))
    return 0 if not bad else 2


if __name__ == "__main__":
    sys.exit(main())
