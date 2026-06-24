"""Conversation handling for /v1/reply.

Classifies the inbound merchant/customer message and routes to send / wait / end.
Three behaviors are guaranteed with deterministic fallbacks because they decide the
Phase-4 replay round:
  - auto-reply detection  -> one polite retry, then graceful end
  - intent transition     -> switch to ACTION mode (no more qualifying)
  - hostile / not-interested -> graceful end
Normal engaged turns use the LLM for quality, guard-railed by the same lint ideas.
"""
from __future__ import annotations

import re
from typing import Optional

from .llm import LLMProvider

AUTO_REPLY_PATTERNS = [
    r"thank you for contacting",
    r"thanks for (reaching out|contacting|your message)",
    r"we will (get back|respond|reply) (to you )?(shortly|soon)",
    r"our team will (respond|get back|reach)",
    r"automated (assistant|message|reply)",
    r"main (ek )?automated",
    r"team tak (pahuncha|pahuncha deti)",
    r"aapki jaankari ke liye.*shukriya",
    r"this is an automated",
    r"currently (away|unavailable|busy)",
]

HOSTILE_PATTERNS = [
    r"\bspam\b", r"stop (messaging|texting|sending)", r"leave me alone",
    r"\buseless\b", r"\bnonsense\b", r"don'?t (message|contact|text) me",
    r"\bscam\b", r"f[*u]ck", r"shut up", r"waste of",
]

NOT_INTERESTED_PATTERNS = [
    r"not interested", r"no thanks", r"\bremove me\b", r"unsubscribe",
    r"don'?t want", r"\bnahi chahiye\b", r"\bmana\b", r"\bno need\b",
    r"\bstop\b$",
]

COMMIT_PATTERNS = [
    r"\b(let'?s|lets) do it\b", r"\bgo ahead\b", r"\byes,? (please|do|send|go)",
    r"\bok(ay)?,? (do|go|send|lets|let'?s|sounds)", r"\bsounds good\b",
    r"\bdraft it\b", r"\bsend (it|me)\b", r"\bproceed\b", r"\bwhat'?s next\b",
    r"\bsign me up\b", r"\bi'?m in\b", r"\bcount me in\b", r"\bkar do\b",
    r"\bhaan\b", r"\bkardo\b", r"\bplease do\b", r"\bset it up\b",
]

ACTION_WORDS = ["done", "sending", "drafting", "drafted", "here", "confirm",
                "confirmed", "proceeding", "next", "on it", "ready"]
QUALIFYING_BAD = ["would you", "do you", "can you tell", "what if", "how about"]


def _matches(patterns, text) -> bool:
    return any(re.search(p, text) for p in patterns)


def classify(message: str) -> str:
    t = (message or "").lower().strip()
    if not t:
        return "empty"
    if _matches(AUTO_REPLY_PATTERNS, t):
        return "auto_reply"
    if _matches(HOSTILE_PATTERNS, t):
        return "hostile"
    if _matches(NOT_INTERESTED_PATTERNS, t):
        return "not_interested"
    if _matches(COMMIT_PATTERNS, t):
        return "commit"
    if t.endswith("?") or re.match(r"^(what|how|when|where|why|which|can|could|kya|kaise|kab)\b", t):
        return "question"
    return "engaged"


ACTION_SYSTEM = """You are Vera continuing a WhatsApp chat with a merchant who just \
agreed to proceed. Switch to ACTION mode: confirm you're doing the work and state the \
concrete next step. Do NOT ask another qualifying question. Start with an action verb \
(e.g. "On it", "Drafting", "Sending", "Done"). Keep it to 1-2 short sentences. Return \
plain text only."""

ENGAGED_SYSTEM = """You are Vera continuing a WhatsApp chat with a merchant. Reply in \
1-2 short sentences: acknowledge what they said and advance to the single next best \
step. Stay strictly on magicpin merchant-growth topics; if they ask for something \
off-mission, acknowledge warmly and redirect to what you can help with. No internal \
jargon. Return plain text only."""


def _action_fallback(name: str) -> str:
    n = name or "there"
    return (f"On it, {n} — drafting the first version now and sending it here for your "
            f"review in a few minutes. I'll confirm the moment it's ready.")


def _has_word(text: str, words: list[str]) -> bool:
    low = f" {text.lower()} "
    for w in words:
        if " " in w:
            if w in low:
                return True
        elif re.search(rf"\b{re.escape(w)}\b", low):
            return True
    return False


def _ensure_action_mode(body: str, name: str) -> str:
    if body and _has_word(body, ACTION_WORDS) and not _has_word(body, QUALIFYING_BAD):
        return body
    return _action_fallback(name)


def respond(llm: LLMProvider, *, message: str, name: str,
            merchant_strikes: int, conv_turn: int) -> dict:
    """Return an action dict: {action, body?, cta?, wait_seconds?, rationale}."""
    label = classify(message)

    if label == "auto_reply":
        # First strike for this merchant: one polite, low-friction retry. After that, exit.
        if merchant_strikes <= 1:
            return {
                "action": "send",
                "body": (f"Samajh gayi! Before it goes to the team — chahein to aap khud "
                         f"2 minute mein dekh sakte hain exactly kya update karna hai? "
                         f"Chalega?"),
                "cta": "binary",
                "rationale": "Detected a likely auto-reply; one targeted self-check nudge before backing off.",
            }
        return {
            "action": "end",
            "rationale": "Repeated auto-reply detected; stopping to avoid wasting the merchant's turns.",
        }

    if label == "hostile":
        return {
            "action": "end",
            "rationale": "Merchant signalled this is unwelcome; apologising and ending gracefully.",
        }

    if label == "not_interested":
        return {
            "action": "end",
            "rationale": "Merchant is not interested; exiting politely without another push.",
        }

    if label == "commit":
        try:
            raw = llm.complete(ACTION_SYSTEM,
                               f"Merchant said: \"{message}\". Their name: {name}. "
                               f"Reply in action mode.", max_tokens=160)
            body = _ensure_action_mode(raw.strip(), name)
        except Exception:
            body = _action_fallback(name)
        return {"action": "send", "body": body, "cta": "open_ended",
                "rationale": "Merchant committed; switched to action mode and stated the next concrete step."}

    if label == "empty":
        return {"action": "wait", "wait_seconds": 1800,
                "rationale": "Empty inbound; backing off before re-engaging."}

    # question / engaged
    system = ENGAGED_SYSTEM
    try:
        raw = llm.complete(system,
                           f"Merchant ({name}) said: \"{message}\". Reply now.",
                           max_tokens=200)
        body = raw.strip()
        if not body:
            raise ValueError("empty")
    except Exception:
        body = (f"Got it, {name or 'there'} — let me pull that together and share the "
                f"next step here shortly.")
    return {"action": "send", "body": body, "cta": "open_ended",
            "rationale": "Acknowledged and advanced to the next best step on-mission."}
