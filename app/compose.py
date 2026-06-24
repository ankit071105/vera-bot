"""The compose() core.

compose(category, merchant, trigger, customer) -> {body, cta, send_as,
suppression_key, rationale}

Pipeline: assemble real facts -> load the trigger-kind playbook brief -> build a
voice-anchored prompt -> LLM (temp 0) -> lint -> one targeted re-prompt if needed.
Deterministic given the same inputs.
"""
from __future__ import annotations

import json
import re
from typing import Optional

from . import retrieval, lint as lintmod
from .playbook import brief_for, levers_block
from .llm import LLMProvider

CTA_VALUES = {"binary", "open_ended", "multi_choice", "none"}
_CTA_STYLE_TO_CTA = {
    "binary": "binary", "open_ended": "open_ended",
    "multi_slot": "multi_choice", "none": "none",
}

SYSTEM = """You are Vera, magicpin's merchant-growth assistant. You write ONE WhatsApp \
message that a busy Indian local-business owner (or their customer) will actually want \
to reply to.

You are scored on five things, be ruthless about each:
1. SPECIFICITY — anchor on a concrete, verifiable fact from the context (a number, a \
date, a citation, a real offer title). No vague "increase your sales" / "X% off".
2. CATEGORY FIT — match the category voice: tone, allowed vocabulary, and taboos. \
Clinical-peer for dentists, warm-practical for salons, operator-to-operator for \
restaurants, coach for gyms, trustworthy-precise for pharmacies.
3. MERCHANT FIT — personalise to THIS merchant/customer: their name, their real \
numbers, their offers. Honour the language preference (Hindi-English code-mix when \
indicated).
4. WHY-NOW (decision quality) — make the specific trigger the clear reason you are \
messaging now, and show judgment (sometimes the right call is to advise restraint).
5. ENGAGEMENT — use the suggested compulsion levers and end on a single, low-friction \
call-to-action.

HARD RULES:
- NEVER invent a number, statistic, citation, competitor, or offer that is not in the \
context. If you don't have a figure, don't use one.
- NEVER expose internal jargon (signal tokens, field names, "trigger", "payload").
- ONE primary call-to-action. Booking flows may offer specific slots.
- No long preamble. Open with the hook. Keep it concise and WhatsApp-native.
- Use the owner's / customer's first name.

Return ONLY valid JSON, no markdown fences:
{"body": "<the message>", "cta": "binary|open_ended|multi_choice|none", \
"rationale": "<one sentence: why this message, what it should achieve>"}"""


def _salutation(facts: dict) -> str:
    if facts.get("customer"):
        return facts["customer"].get("name", "") or "there"
    return facts.get("owner_first_name") or facts.get("merchant_name") or "there"


def _spec_block(facts: dict, brief: dict, category: dict, trigger: dict) -> dict:
    """Compact machine-readable spec — also consumed by the offline mock provider."""
    di = facts.get("digest_item") or {}
    anchor_bits = []
    if di:
        cite = di.get("source", "")
        title = di.get("title", "")
        summ = di.get("summary", "")
        anchor_bits.append(f"{title} — {summ}".strip(" —"))
        if cite:
            anchor_bits.append(f"({cite})")
    elif facts.get("peer_comparison"):
        anchor_bits.append("; ".join(facts["peer_comparison"]))
    why = ""
    p = trigger.get("payload", {}) or {}
    if not p.get("placeholder"):
        why = ", ".join(f"{k}={v}" for k, v in p.items() if k != "category")[:240]
    offer = ""
    if facts.get("offers"):
        offer = "Offer: " + facts["offers"][0]
    return {
        "salutation": _salutation(facts),
        "merchant_name": facts.get("merchant_name", ""),
        "anchor": " ".join(anchor_bits)[:400],
        "why_now": why or f"({trigger.get('kind','')})",
        "offer": offer,
        "ask": "Want me to take this forward? Reply YES." if brief["cta_style"] == "binary"
               else "What would you like to do?",
    }


def _build_prompt(category, merchant, trigger, customer, facts, brief) -> str:
    voice = (category.get("voice", {}) or {}) if category else {}
    di = facts.get("digest_item")
    ci = facts.get("content_item")
    cust = facts.get("customer")

    lines = []
    lines.append("=== CATEGORY VOICE ===")
    lines.append(f"category: {facts.get('category_slug')}")
    lines.append(f"tone: {voice.get('tone','')} / register: {voice.get('register','')}")
    lines.append(f"code_mix: {voice.get('code_mix','')}")
    if voice.get("vocab_allowed"):
        lines.append("vocab_allowed (use where natural): " + ", ".join(voice["vocab_allowed"][:10]))
    if voice.get("vocab_taboo"):
        lines.append("TABOO (never use): " + ", ".join(t.split(' (')[0] for t in voice["vocab_taboo"][:8]))
    if voice.get("tone_examples"):
        lines.append("tone examples: " + " | ".join(voice["tone_examples"][:2]))

    lines.append("\n=== MERCHANT ===")
    lines.append(f"business: {facts.get('merchant_name')}  owner: {facts.get('owner_first_name')}")
    lines.append(f"locality: {facts.get('locality')}, {facts.get('city')}  languages: {facts.get('languages')}")
    perf = facts.get("performance", {})
    perf_clean = {k: v for k, v in perf.items() if v not in (None, {}, [])}
    if perf_clean:
        lines.append(f"performance(30d): {json.dumps(perf_clean)}")
    if facts.get("peer_comparison"):
        lines.append("peer comparison: " + "; ".join(facts["peer_comparison"]))
    if facts.get("customer_aggregate"):
        lines.append(f"customer_aggregate: {json.dumps(facts['customer_aggregate'])}")
    if facts.get("signals_human"):
        lines.append("notable (already in plain language): " + "; ".join(facts["signals_human"]))
    if facts.get("offers"):
        lines.append("REAL offers you may reference (use exact titles): " + " | ".join(facts["offers"]))
    sub = facts.get("subscription", {})
    if sub:
        lines.append(f"subscription: {json.dumps(sub)}")

    lines.append("\n=== TRIGGER (why now) ===")
    lines.append(f"kind: {trigger.get('kind')}  urgency: {trigger.get('urgency')}  source: {trigger.get('source')}")
    payload = trigger.get("payload", {}) or {}
    if payload and not payload.get("placeholder"):
        lines.append("payload: " + json.dumps(payload))
    if di:
        lines.append("RELEVANT DIGEST ITEM (cite its source if you use it): " + json.dumps({
            k: di.get(k) for k in ("title", "summary", "source", "actionable", "trial_n",
                                   "patient_segment", "credits", "date") if di.get(k) is not None}))

    if cust:
        lines.append("\n=== CUSTOMER (message is sent on the merchant's behalf) ===")
        lines.append(json.dumps({k: cust[k] for k in (
            "name", "language_pref", "age_band", "state", "last_visit",
            "visits_total", "services_received", "preferences") if cust.get(k) not in (None, "", [])}))
        if ci:
            lines.append("optional shareable content seed: " + json.dumps({"title": ci.get("title")}))

    lines.append("\n=== HOW TO FRAME THIS MESSAGE ===")
    lines.append("goal: " + brief["goal"])
    lines.append("use these compulsion levers:\n" + levers_block(brief["levers"]))
    if brief.get("judgment"):
        lines.append("judgment to show: " + brief["judgment"])
    lines.append(f"send as: {brief['send_as']}  |  CTA style: {brief['cta_style']}")

    spec = _spec_block(facts, brief, category, trigger)
    lines.append("\n<SPEC>" + json.dumps(spec) + "</SPEC>")
    lines.append("\nWrite the single best message now. Return ONLY the JSON object.")
    return "\n".join(lines)


def _parse(raw: str) -> dict:
    m = re.search(r"\{.*\}", raw, re.S)
    if m:
        try:
            d = json.loads(m.group())
            if isinstance(d, dict) and "body" in d:
                return d
        except Exception:
            pass
    # fallback: treat whole text as body
    return {"body": raw.strip(), "cta": "", "rationale": ""}


def _normalize_cta(cta: str, brief: dict) -> str:
    cta = (cta or "").strip().lower()
    if cta in CTA_VALUES:
        return cta
    return _CTA_STYLE_TO_CTA.get(brief["cta_style"], "open_ended")


def compose(llm: LLMProvider, category: dict, merchant: dict,
            trigger: dict, customer: Optional[dict]) -> dict:
    category = category or {}
    facts = retrieval.assemble_facts(category, merchant, trigger, customer)
    brief = brief_for(trigger.get("kind", ""), trigger.get("scope", "merchant"))
    prompt = _build_prompt(category, merchant, trigger, customer, facts, brief)

    raw = llm.complete(SYSTEM, prompt, max_tokens=600)
    parsed = _parse(raw)
    body = parsed.get("body", "").strip()

    ok, issues, feedback = lintmod.lint(body, facts=facts, category=category, brief=brief)
    if not ok:
        retry_prompt = prompt + "\n\n=== REVISION REQUIRED ===\n" + feedback + \
            "\nReturn ONLY the corrected JSON object."
        raw2 = llm.complete(SYSTEM, retry_prompt, max_tokens=600)
        parsed2 = _parse(raw2)
        body2 = parsed2.get("body", "").strip()
        ok2, issues2, _ = lintmod.lint(body2, facts=facts, category=category, brief=brief)
        # keep the revision if it's at least as clean
        if body2 and len(issues2) <= len(issues):
            parsed, body, issues = parsed2, body2, issues2

    suppression_key = trigger.get("suppression_key") or \
        f"{trigger.get('kind','')}:{merchant.get('merchant_id','')}"

    return {
        "body": body,
        "cta": _normalize_cta(parsed.get("cta", ""), brief),
        "send_as": brief["send_as"],
        "suppression_key": suppression_key,
        "rationale": (parsed.get("rationale") or brief["goal"]).strip(),
        "_lint_issues": issues,  # internal, stripped before wire output
    }
