# Model providers: how answers are generated, and what to do when the free plan is not enough

## Today
Answers come from Groq, in this order: `openai/gpt-oss-120b`, then `openai/gpt-oss-20b`, then `qwen/qwen3.8-27b` (`LLM_MODEL`, `LLM_FALLBACKS`). Each model has its own
token budget on the free plan, so a rate limit on one moves the question to the next. If every model is limited, the visitor gets the retrieved facts as a plain answer
(`degraded_answer`) and a short note. The Insights page shows how often that happens.

## Optional second provider (new, off by default)
`backup_llm.py` adds one more step: after every Groq model has failed, one call to a second OpenAI-compatible provider, which is faster than waiting for a limit to clear.
Set these in the backend's environment (Render) to turn it on; leave any unset and nothing changes:

| Variable | Meaning |
|---|---|
| `BACKUP_LLM_BASE_URL` | the provider's OpenAI-compatible endpoint, for example `https://.../v1` |
| `BACKUP_LLM_API_KEY` | its key (environment only, never in the repository) |
| `BACKUP_LLM_MODEL` | the model name to request |
| `BACKUP_LLM_DAILY_CALLS` | optional cap per rolling 24 hours (default 300), so a surge cannot run up a bill |

Behaviour worth knowing:
- The backup answers are labelled `backup:<model>` in analytics and trigger the same "answered by a backup model" notice as a Groq fallback.
- A visitor who is held by the per-browser or reserved-capacity limits never reaches the backup, so abuse cannot spend it.
- A failing backup still ends in the normal friendly error. Every attempt is counted against the cap, even a failed one.
- Student questions go to whichever provider answers, so before using one for the school, check its data terms (no training on inputs, retention) as well as its price.

## Estimating cost (do the arithmetic with the provider's current price list)
Per answer the prompt is about 2,500 to 3,500 tokens (the trimmed prompt plus about five retrieved records) and the reply 150 to 400. So
`cost per answer = (prompt tokens x input price + reply tokens x output price)`, and `monthly cost = cost per answer x answers per month`. Cached answers cost nothing,
and a third or more of questions repeat, so measure real answers per month from Insights before quoting a number to anyone.

## Next steps if usage grows
1. Move the primary model to a paid plan on the same provider (higher limits, no code change).
2. Turn on the backup provider above.
3. Pre-compute answers for the most repeated factual questions (the answer cache already holds them for hours; a nightly warm-up would make the first asker free too).
