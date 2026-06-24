"""Lint pass.

Mechanically validates a composed body against the rubric's failure modes and the
challenge's penalties, then emits concrete feedback for a single targeted re-prompt.

Blocking issues (trigger a re-prompt): fabricated numbers, internal-jargon leak,
taboo vocab, missing name, empty body, obvious multi-CTA.
Soft issues (logged, not blocking): long preamble, length.
"""
from __future__ import annotations

import re

PREAMBLE_PATTERNS = [
    r"i hope (you|this)",
    r"hope you('|’)re doing well",
    r"i am reaching out",
    r"i'?m reaching out today",
    r"trust this message finds you",
]

# Words that would mean we leaked internal plumbing to the merchant.
INTERNAL_LEAK = [
    "suppression_key", "customer_aggregate", "merchantcontext", "categorycontext",
    "triggercontext", "ctr_below_peer_median", "high_risk_adult_cohort",
    "perf_dip", "send_as", "vera-mcp", "payload", "trigger_id", "rationale",
]

_NUM_RE = re.compile(r"(?<![\w])(\d[\d,]*\.?\d*)%?")


def _numbers_in(text: str) -> list[str]:
    return [m.replace(",", "") for m in _NUM_RE.findall(text)]


def _language_ok(body: str, languages, customer_pref: str | None) -> bool:
    """Lenient: only flag when a Hindi/regional preference is explicit but the body is
    100% plain English with zero code-mix. We don't try to detect every case."""
    wants_mix = False
    if customer_pref and any(t in customer_pref.lower() for t in ["hi", "mix", "te", "ta", "kn", "mr"]):
        wants_mix = True
    if languages and "hi" in languages and len(languages) > 1:
        wants_mix = wants_mix  # merchant supports hi but pref may still be en; don't force
    if not wants_mix:
        return True
    # crude code-mix check: any common romanized-hindi token present?
    hint_tokens = ["aap", "hai", "hain", "ke", "ki", "ka", "kar", "liye", "ho",
                   "namaste", "ji", "apke", "apki", "chahein", "kya", "abhi",
                   "milega", "raha", "rahi", "wala", "wali", "yahan"]
    low = body.lower()
    return any(f" {t} " in f" {low} " for t in hint_tokens)


def lint(body: str, *, facts: dict, category: dict, brief: dict) -> tuple[bool, list[str], str]:
    issues: list[str] = []
    soft: list[str] = []
    body = (body or "").strip()

    if not body:
        return False, ["EMPTY: body is empty."], "Your message body was empty. Write the full WhatsApp message."

    low = body.lower()

    # 1. internal jargon leak
    for tok in INTERNAL_LEAK:
        if tok in low:
            issues.append(f"INTERNAL_LEAK: remove internal token '{tok}' — never expose plumbing to the merchant.")

    # 2. raw snake_case signal tokens leaking
    for raw in re.findall(r"\b[a-z]+_[a-z_]+\b", low):
        if raw not in ("e.g", "hi_en"):
            issues.append(f"INTERNAL_LEAK: '{raw}' looks like a raw internal token; phrase it in plain language.")
            break

    # 3. taboo vocab for the category
    taboos = (category.get("voice", {}) or {}).get("vocab_taboo", []) if category else []
    for t in taboos:
        base = t.split(" (")[0].strip().lower()
        if base and base in low:
            issues.append(f"TABOO: '{base}' is a banned phrase for {facts.get('category_slug')}; rephrase without it.")

    # 4. fabrication: flag substantial numbers not traceable to context.
    allowed = facts.get("allowed_numbers", set())
    for n in _numbers_in(body):
        clean = n.rstrip("%")
        if clean in allowed or n in allowed:
            continue
        # ignore small integers (slot counts, "2 slots", "5 min", times like 6, 7)
        try:
            val = float(clean)
        except ValueError:
            continue
        if val < 100 and "." not in clean:
            continue  # small counts/times are fine
        issues.append(f"FABRICATION: number '{n}' is not in the provided context; remove it or use a real figure.")

    # 5. name present
    if facts.get("customer"):
        cname = facts["customer"].get("name", "").split(" (")[0].strip()
        if cname and cname.lower() not in low:
            issues.append(f"NAME: address the customer by name ('{cname}').")
    else:
        owner = facts.get("owner_first_name", "")
        mname = facts.get("merchant_name", "")
        if owner and owner.lower() not in low and mname.lower() not in low:
            issues.append(f"NAME: greet the merchant by name ('{owner}').")

    # 6. multi-CTA: more than one "reply X" style ask (multi_slot bookings exempt)
    if brief.get("cta_style") != "multi_slot":
        reply_asks = len(re.findall(r"reply\s+\w+", low))
        if reply_asks >= 2:
            issues.append("MULTI_CTA: collapse to a single primary call-to-action.")

    # 7. language
    cust_pref = facts["customer"].get("language_pref") if facts.get("customer") else None
    if not _language_ok(body, facts.get("languages", []), cust_pref):
        issues.append("LANGUAGE: a Hindi/regional code-mix is preferred here; weave in natural Hinglish.")

    # soft
    for p in PREAMBLE_PATTERNS:
        if re.search(p, low):
            soft.append("PREAMBLE: drop the warm-up line; open with the specific hook.")
            break
    if len(body) > 700:
        soft.append("LENGTH: tighten — over 700 chars reads long on WhatsApp.")

    ok = len(issues) == 0
    feedback = ""
    if not ok:
        feedback = ("Revise the message to fix ALL of these, keeping everything else "
                    "intact:\n" + "\n".join(f"- {i}" for i in issues))
        if soft:
            feedback += "\nAlso consider:\n" + "\n".join(f"- {s}" for s in soft)
    return ok, issues + soft, feedback
