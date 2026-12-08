# Model providers: who writes the answers, and how to make sure someone always can

## How an answer is written

```
question
  ├─ no model needed: canned replies, lunch, the home-screen questions, cached answers, teacher/day lookups  → answered instantly, costs nothing
  └─ needs a model: retrieval builds the prompt (about 3,000-3,600 tokens), then the first model that answers writes it:
       1. Groq free plan     openai/gpt-oss-120b → openai/gpt-oss-20b → qwen/qwen3.8-27b       (LLM_MODEL, LLM_FALLBACKS)
       2. extra providers    in LLM_PROVIDER_ORDER, each only if its key is set                   (llm_providers.py)
       3. a short wait       if Groq's refusals were per-minute limits of a few seconds, wait and try 1-2 again
       4. fallback           the retrieved facts and links, with an honest note                    (degraded_answer)
```

Every model gets the same prompt: the same retrieved records, persona and rules, so the database is used the same way whoever writes the answer. Their
output goes through the same checks (grounded contacts, leak guard, format rules). `<think>` reasoning text is removed. The visitor is not told which model
wrote the answer (set `SHOW_MODEL_NOTICE=1` to show the old "switched to a backup model" line); Insights shows it.

## What the free plans give (checked December 2026; they change often, so check each provider's page)

| Provider | Free amount | Train on prompts? | Fit for Nueva AI |
|---|---|---|---|
| Groq (current) | about 200k tokens a day per model, 3 models: roughly 55-60 answers each | no | the primary |
| Cloudflare Workers AI | 10,000 Neurons a day (a few hundred short answers on Llama 3.3 70B) | no | good second backup |
| GitHub Models | about 150 requests a day for gpt-4.1-mini (depends on your Copilot plan) | no | good second backup, if still offered on your account |
| OpenRouter `:free` models | 50 requests a day, 1,000 a day after a one-time $10 credit purchase | depends on the upstream; can be restricted in its privacy settings | good with the $10 credit |
| Google Gemini (AI Studio) | Flash-Lite: published readings say about 500 a day (we cap at 1,000 and let Google's own 429 decide); Flash about 20 a day | yes on the free plan (owner accepted the terms, December 2026) | **first backup**: fast and cheap |
| Cerebras | trial credit only, then paid | no | optional |
| SambaNova | about 20 requests a day | | too small |
| Mistral, Hugging Face | free API calls refused since November 2026 | | not usable |

**The honest arithmetic.** On the busiest day so far (December 2) about 90 questions needed a model. Groq's three free models cover roughly 170 answers a day; Cloudflare,
GitHub and OpenRouter-with-credit add several hundred more. That covers today's traffic with room to spare, but free plans have per-minute limits, outages and
policy changes, so "free only" can never promise zero fallbacks. The one thing that does: a **pay-as-you-go Groq key as the last step** (`GROQ_PAID_API_KEY`).
It runs the same models at about $0.0006 per answer (1,000 answers ≈ $0.60) and its daily cap (`GROQ_PAID_DAILY_CALLS`, default 2,000) bounds the bill. Most days it
is never reached.

**Data terms.** The owner reviewed Gemini's terms and chose it as the first backup (December 2026). The free plan may use prompts to improve Google's products;
a billed key (billing enabled on the Google Cloud project) is not used for training and raises the daily limit, if that is ever wanted.

## Recommended setup

Order (the default `LLM_PROVIDER_ORDER`): `gemini, cloudflare, github, cerebras, custom1-4, openrouter, groq_paid`. Only providers with keys are used, so this works
as it is; you only add keys.

1. **Cloudflare Workers AI** (free, no training). dash.cloudflare.com → sign up → Workers AI. My Profile → API Tokens → Create Token → the "Workers AI" template; copy
   the token and your Account ID (on the Workers AI page). Set `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`.
2. **GitHub Models** (free, no training). github.com → Settings → Developer settings → Personal access tokens (fine-grained) → a token with the "Models: read" permission.
   Set `GITHUB_MODELS_TOKEN`.
3. **OpenRouter** (optional; much better with $10 credit). openrouter.ai → Keys → create a key; Settings → Privacy: turn off providers that may train on inputs. Set
   `OPENROUTER_API_KEY`, and after buying $10 credit `OPENROUTER_DAILY_CALLS=1000`.
4. **Paid Groq safety net** (recommended; cents a month). console.groq.com → Billing: switch the organization to pay-as-you-go and set a spending limit; create a second key.
   Set `GROQ_PAID_API_KEY` (and `GROQ_PAID_DAILY_CALLS` if 2,000 is not right). Groq's plan applies to a whole organization: if you upgrade the organization the
   current key belongs to, that key becomes billed too (higher limits, no more free answers). To keep the free plan as step 1, create the paid key in a second organization.
5. **Gemini** (first backup; do this one first). aistudio.google.com/apikey → sign in with the Google account that should own it → Create API key. Set `GEMINI_API_KEY`.

All variables go in **Render → the backend service → Environment**, never in the repository. After saving, Render restarts the service. Then open **Insights → Overview
→ AI availability → Test providers**: each provider should say OK. Before trusting a new provider with real visitors, run locally (with the same keys in `.env`):

    python scripts/check_providers.py

It sends six real questions through the production prompt to Groq and to each provider and prints the answers side by side. Drop any provider whose answers ignore
the context or invent details.

## All variables

| Variable | Meaning |
|---|---|
| `LLM_PROVIDER_ORDER` | order of the extra providers (comma list of names), default above |
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | Cloudflare Workers AI |
| `GITHUB_MODELS_TOKEN` | GitHub Models |
| `GEMINI_API_KEY` | Google Gemini (OpenAI-compatible endpoint) |
| `OPENROUTER_API_KEY` | OpenRouter |
| `CEREBRAS_API_KEY` | Cerebras |
| `GROQ_PAID_API_KEY` | a billed Groq key, the last step |
| `BACKUP_LLM_BASE_URL`, `_API_KEY`, `_MODEL`, `_DAILY_CALLS` (and `BACKUP_LLM_2_…` to `_4_`) | any other OpenAI-compatible endpoint (custom1-custom4) |
| `<NAME>_MODEL` | change a provider's model, e.g. `GEMINI_MODEL`, `CLOUDFLARE_MODEL`, `OPENROUTER_MODEL` |
| `<NAME>_DAILY_CALLS` | cap per rolling 24 hours (defaults: Cloudflare 300, GitHub 150, Gemini 1,000, OpenRouter 50, Cerebras 1,000, paid Groq 2,000) |
| `<NAME>_RPM` | calls per minute before the provider is skipped |
| `SHOW_MODEL_NOTICE` | `1` shows visitors a line when a backup wrote the answer (off by default) |

## Keeping tests and local runs off the students' budget

- The start-up warm-up runs only on Render, asks at most `WARM_TOP` questions (default 8; most load from the saved cache) and never uses the extra providers.
- A local server (not on Render) with a provider key set sends its questions to the providers first (`LOCAL_PROVIDERS_FIRST`, on by default), so dev work and
  evals spend Gemini's allowance, not Groq's. Better still, set `GROQ_DEV_API_KEY` in your local `.env` to a key from a second, free Groq organization: local runs
  then use that key and never touch production. Without either, the server prints a warning at start.
- Evals are small by default: `eval_golden.py` runs 25 questions (`--limit 0` for all), `eval_quality.py --mode llm` a 15-question sample (`--full`),
  `eval_redteam.py` 5 model questions. The nightly golden run is manual only (Actions → Nightly quality) and asks 20. CI and the nightly tests use a fake key.

## How the free plans are protected

- A provider is skipped **before** calling it when it is over its per-minute or daily count, when its last response said its remaining requests are 0, or while it rests.
- A refusal puts it to rest: for its `Retry-After`, a minute for a per-minute limit, an hour for a daily quota, 30 seconds for an outage or a bad key.
- When Groq refused all three models moments ago, the request goes straight to the providers instead of spending a round trip on each Groq model.
- Visitors held by the per-browser limits or reserve mode never reach any provider, so one person cannot spend the backups.
- Counts live in memory: a restart forgets them, and the provider's own 429 then puts it to rest again.

## Seeing it

**Insights → Overview → AI health** is the first thing on the page: the share of questions that needed a model and got a real answer, Groq's rolling 24-hour use per
model, each provider's calls against its cap, and fallbacks per hour. **Insights → Models** has the detail:

- **Capacity**: per model, tokens and requests against the rolling limits, when it falls back under 80% / 50%, whether it is resting and why, Groq's own header numbers.
- **Fallbacks**: where answers moved (from which model, to which, how often, why) and how good the answers were at each step.
- **Compare models**: answers, OK rate, errors, response time, tokens and quality per model, provider and the fallback.
- **History**: 14 days and 24 hours of who wrote the answers and tokens per Groq model.
- **Tokens & background**: tokens by who asked (visitors, tests, warm-ups), measured; the gap between Groq's own count at a cut-off and what this site logged;
  labelled estimates for evals and other runs that are not logged.
- **Groq live**: what Groq's last responses said, and the recent cut-offs. **Test providers** sends one question to each provider.

Warm-up answers at server start are logged (audience "system"), and a wake of the same deploy within `WARM_EVERY_H` hours (default 12) skips the warm-up.
