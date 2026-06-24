# Vera Challenge Bot

A stateful WhatsApp merchant-engagement bot for the magicpin AI Challenge. It composes
one message from the four contexts (category, merchant, trigger, optional customer),
holds multi-turn conversations, and adapts to context the judge injects mid-test.

## Approach

The composer is **not** one fat prompt — it's a small pipeline built to maximise the
five rubric dimensions while making fabrication and jargon-leaks structurally hard:

1. **Per-trigger-kind playbook** (`app/playbook.py`). Each trigger kind maps to a
   framing brief: the goal, the compulsion levers to use, and a *judgment move* — the
   data-informed call that earns decision-quality points (e.g. on a Saturday IPL match,
   advise *against* the standard promo because covers drop; on a seasonal dip, counsel
   against over-spending on ads). It deliberately over-uses the two levers production
   Vera misses most: **social proof** and **asking the merchant**.
2. **Retrieval, not recall** (`app/retrieval.py`). The right digest item is looked up by
   `payload.top_item_id` from the category pack; real offer titles come from the
   merchant's offers (falling back to the category `offer_catalog`); peer-stat
   comparisons are computed from the data. Raw signal tokens are translated to plain
   language so internal jargon never reaches the merchant.
3. **Lint → one re-prompt** (`app/lint.py`). After generation the body is checked for:
   fabricated numbers (every figure must trace to the contexts), internal-jargon leaks,
   category taboo vocab, a missing name, and multi-CTA. Any blocking issue triggers a
   single targeted re-prompt. This is what lifts a smaller model's output to 10/10
   *shape* reliably.
4. **Graceful conversation control** (`app/conversation.py`). Auto-reply detection
   (content + cross-turn repeat) → one polite retry then exit; intent commitment →
   switch to action mode (no more qualifying); hostile / not-interested → graceful end.
   These three are guaranteed with deterministic fallbacks because they decide the
   Phase-4 replay round.

**Graceful degradation** is a first-class concern: many triggers arrive with thin
payloads and many merchants have empty signals/offers. The playbook knows each kind's
semantics, so the bot still frames a sharp "why now" without inventing payload facts.

## Stateful server

All five endpoints are implemented in `app/bot.py` (re-exported by `bot.py`):
context push is idempotent and version-aware (higher version replaces, equal/lower →
409); `/v1/tick` dedupes on `suppression_key`, sends at most one action per merchant per
tick, and respects a wall-clock budget so it always answers within 30s; `/v1/reply`
tracks per-merchant auto-reply strikes and guards against verbatim repeats.

## Run

```bash
pip install -r requirements.txt
export GROQ_API_KEY=gsk_...          # target model: llama-3.3-70b-versatile
export LLM_PROVIDER=groq             # or: anthropic / openai / mock(offline)
uvicorn bot:app --host 0.0.0.0 --port 8080
```

Generate the 30-line file submission (uses the same composer as the live bot):

```bash
python make_submission.py --dataset ./dataset --out submission.jsonl
```

Self-test against the official simulator: point its `BOT_URL` at your running server.

The provider is one env var, so you can develop on Groq and switch to a frontier model
for the final run with zero code changes. `LLM_PROVIDER=mock` runs fully offline
(template output — for structural testing only, not tuned to score).

## Tradeoffs

- **Smaller model + heavy scaffolding** over a frontier model + thin prompt: cheaper and
  fast enough for the tick budget, with the lint loop closing most of the quality gap.
  If budget allows, flipping `LLM_PROVIDER` to a frontier model is a strict upgrade.
- **Spread actions across ticks** rather than composing 20 in one tick — keeps every
  response well inside 30s; persistent triggers + suppression mean nothing is lost.
- **Lint is intentionally lenient on small numbers** (slot counts, times) to avoid
  fighting good output, strict on large figures, prices, and citations where
  fabrication actually costs points.

## What extra context would have helped most

- **Real available slots / live inventory** per merchant for booking and refill flows —
  the strongest customer-facing messages need concrete, bookable times.
- **Per-merchant locality peer set** (the actual nearby merchants) to make social-proof
  claims verifiable instead of category-level.
- **Conversation outcome labels** (which past nudges converted) to learn which framings
  earn replies per category, instead of relying on the static playbook.
