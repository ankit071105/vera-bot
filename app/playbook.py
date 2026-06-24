"""The playbook: per-trigger-kind framing.

Each trigger kind maps to a compact 'brief' that tells the composer HOW to frame the
message: the goal, which compulsion levers to use, the judgment move (the contrarian /
data-informed call that earns decision-quality points), and the CTA shape.

This is also the graceful-degradation layer. Many triggers arrive with thin payloads
(just a kind). The playbook knows the *semantics* of each kind, so the composer can
still frame a sharp "why now" without inventing payload facts.
"""
from __future__ import annotations

# Compulsion levers (from the brief). Production Vera under-uses social_proof and
# ask_merchant — we deliberately reach for them where they fit.
LEVER_TEXT = {
    "specificity": "anchor on a concrete number / date / citation from the context",
    "loss_aversion": "frame what they're missing or a closing window",
    "social_proof": "cite what peer merchants in the locality/vertical are doing",
    "effort_externalization": "offer to do the work — 'I've drafted X, just say go'",
    "curiosity": "open a small loop — 'want to see who?' / 'want the list?'",
    "reciprocity": "lead with something useful you noticed for them",
    "ask_merchant": "ask the merchant a low-stakes question about their business",
    "binary_commit": "end on a single yes/no (or one clear next step)",
}

DEFAULT = {
    "send_as": "vera",
    "goal": "Give the merchant one specific, useful reason to engage right now.",
    "levers": ["specificity", "reciprocity", "binary_commit"],
    "judgment": "",
    "cta_style": "binary",
}

# send_as is overridden to merchant_on_behalf for any customer-scoped trigger.
PLAYBOOK: dict[str, dict] = {
    # ---- merchant-facing, knowledge/external ----
    "research_digest": {
        "send_as": "vera",
        "goal": "Surface the single most relevant new research item and tie it to this "
                "merchant's specific patient/customer mix. Offer to pull it + draft "
                "shareable patient content.",
        "levers": ["specificity", "reciprocity", "curiosity", "binary_commit"],
        "judgment": "Only flag the item if it plausibly affects their case-mix; say so.",
        "cta_style": "open_ended",
    },
    "regulation_change": {
        "send_as": "vera",
        "goal": "Flag the compliance change, the deadline, and the concrete action to "
                "take. Calm, precise, not alarmist.",
        "levers": ["specificity", "loss_aversion", "effort_externalization", "binary_commit"],
        "judgment": "State who it does/doesn't apply to so they can self-filter.",
        "cta_style": "open_ended",
    },
    "cde_opportunity": {
        "send_as": "vera",
        "goal": "Share the CDE/training opportunity with date, credits and fee; let them "
                "decide if it's worth their time.",
        "levers": ["specificity", "curiosity", "binary_commit"],
        "judgment": "Low urgency — present, don't push.",
        "cta_style": "open_ended",
    },
    "competitor_opened": {
        "send_as": "vera",
        "goal": "Inform them a competitor opened nearby with their offer; propose a "
                "specific defensive move using the merchant's own strengths.",
        "levers": ["specificity", "loss_aversion", "effort_externalization", "binary_commit"],
        "judgment": "Don't fearmonger — pair the threat with one concrete counter.",
        "cta_style": "binary",
    },
    "festival_upcoming": {
        "send_as": "vera",
        "goal": "Tie the upcoming festival to a category-appropriate booking surge and a "
                "ready-to-run offer or post.",
        "levers": ["specificity", "social_proof", "effort_externalization", "binary_commit"],
        "judgment": "If the festival is far away, frame as 'plan now', not 'act now'.",
        "cta_style": "binary",
    },
    "category_seasonal": {
        "send_as": "vera",
        "goal": "Translate the seasonal demand shift into a concrete shelf/menu/schedule "
                "action for this merchant.",
        "levers": ["specificity", "loss_aversion", "effort_externalization", "binary_commit"],
        "judgment": "Lead with the biggest mover; ignore minor ones.",
        "cta_style": "binary",
    },
    "supply_alert": {
        "send_as": "vera",
        "goal": "Urgent, precise recall/supply alert. If the merchant's customer aggregate "
                "lets you estimate affected customers, surface that count. Offer the full "
                "workflow (customer note + replacement path).",
        "levers": ["specificity", "loss_aversion", "effort_externalization", "binary_commit"],
        "judgment": "Bound the risk honestly (e.g. 'sub-potency, no safety risk').",
        "cta_style": "open_ended",
    },
    # ---- merchant-facing, internal performance ----
    "perf_dip": {
        "send_as": "vera",
        "goal": "Name the specific metric drop and propose one corrective action. Be "
                "concrete about the number.",
        "levers": ["specificity", "loss_aversion", "effort_externalization", "binary_commit"],
        "judgment": "If the dip is small or noisy, say so rather than overreacting.",
        "cta_style": "binary",
    },
    "seasonal_perf_dip": {
        "send_as": "vera",
        "goal": "Pre-empt panic: the dip is expected seasonal. Reframe to a retention play "
                "and tell them where to redirect spend.",
        "levers": ["specificity", "reciprocity", "effort_externalization", "binary_commit"],
        "judgment": "The judgment IS the message: counsel against over-spending on ads now.",
        "cta_style": "binary",
    },
    "perf_spike": {
        "send_as": "vera",
        "goal": "Celebrate the spike with the real number, attribute the likely driver, and "
                "propose how to ride it.",
        "levers": ["specificity", "social_proof", "binary_commit"],
        "judgment": "Help them double down on what's working, not start something new.",
        "cta_style": "binary",
    },
    "milestone_reached": {
        "send_as": "vera",
        "goal": "Mark the milestone (or its imminence) and convert it into momentum — e.g. "
                "ask for the review push that crosses the line.",
        "levers": ["specificity", "social_proof", "ask_merchant", "binary_commit"],
        "judgment": "Keep it light; this is a relationship-builder, not a hard ask.",
        "cta_style": "binary",
    },
    "review_theme_emerged": {
        "send_as": "vera",
        "goal": "Surface the emerging review theme with the count/trend and a concrete fix. "
                "Frame negatives as fixable operational signals.",
        "levers": ["specificity", "reciprocity", "effort_externalization", "binary_commit"],
        "judgment": "For a negative theme, be tactful — it's a heads-up, not a scolding.",
        "cta_style": "binary",
    },
    "active_planning_intent": {
        "send_as": "vera",
        "goal": "The merchant is mid-decision and already engaged. Move it forward: give a "
                "concrete spec/structure for what they asked about and offer to ship the "
                "assets. Do NOT re-qualify.",
        "levers": ["specificity", "effort_externalization", "binary_commit"],
        "judgment": "They already said yes to the idea — go straight to execution detail.",
        "cta_style": "binary",
    },
    "renewal_due": {
        "send_as": "vera",
        "goal": "Remind of renewal with days remaining and tie continued value to their own "
                "recent performance numbers. Not a dunning notice — a value reminder.",
        "levers": ["specificity", "loss_aversion", "binary_commit"],
        "judgment": "Anchor on what they'd lose (their own traction), not just the bill.",
        "cta_style": "binary",
    },
    "winback_eligible": {
        "send_as": "vera",
        "goal": "Subscription lapsed; profile maintenance paused. Show what's drifted since "
                "expiry and the win-back path.",
        "levers": ["specificity", "loss_aversion", "effort_externalization", "binary_commit"],
        "judgment": "Quantify the drift if data allows; otherwise keep it honest and short.",
        "cta_style": "binary",
    },
    "dormant_with_vera": {
        "send_as": "vera",
        "goal": "Merchant has gone quiet. Re-open with a fresh, specific, low-friction hook "
                "tied to their data — not a 'you've been inactive' guilt nudge.",
        "levers": ["curiosity", "reciprocity", "ask_merchant", "binary_commit"],
        "judgment": "If they've ignored several nudges, this is the last, lightest touch.",
        "cta_style": "open_ended",
    },
    "gbp_unverified": {
        "send_as": "vera",
        "goal": "Their Google profile is unverified, capping reach. Give the uplift estimate "
                "and the simple verification path.",
        "levers": ["specificity", "loss_aversion", "effort_externalization", "binary_commit"],
        "judgment": "Frame as the single highest-ROI fix available to them right now.",
        "cta_style": "binary",
    },
    "curious_ask_due": {
        "send_as": "vera",
        "goal": "Weekly relationship cadence. Ask the merchant a genuine low-stakes question "
                "about their business and offer to turn the answer into a post + reply "
                "snippet.",
        "levers": ["ask_merchant", "reciprocity", "effort_externalization"],
        "judgment": "No hard CTA — the question IS the engagement. Optionally guess to "
                    "make it concrete.",
        "cta_style": "open_ended",
    },
    "ipl_match_today": {
        "send_as": "vera",
        "goal": "Match day. Give the match + timing, then the data-informed call on whether "
                "a match-night promo is actually worth it tonight.",
        "levers": ["specificity", "loss_aversion", "effort_externalization", "binary_commit"],
        "judgment": "Weeknight match = push; Saturday/Sunday match = covers usually DROP, so "
                    "advise against the standard promo and pivot to delivery.",
        "cta_style": "binary",
    },
    # ---- customer-facing (sent on behalf of merchant) ----
    "recall_due": {
        "send_as": "merchant_on_behalf",
        "goal": "Gentle recall reminder to a lapsed customer. Name the due service, the time "
                "since last visit, the real price, and offer concrete slots.",
        "levers": ["specificity", "reciprocity", "binary_commit"],
        "judgment": "Warm, no guilt. Honor their preferred time + language.",
        "cta_style": "multi_slot",
    },
    "customer_lapsed_soft": {
        "send_as": "merchant_on_behalf",
        "goal": "A customer's recall window just opened. Light, friendly re-engagement with "
                "a concrete next visit.",
        "levers": ["reciprocity", "specificity", "binary_commit"],
        "judgment": "Soft lapse — keep it breezy, low pressure.",
        "cta_style": "binary",
    },
    "customer_lapsed_hard": {
        "send_as": "merchant_on_behalf",
        "goal": "Win back a long-lapsed customer. No shame, no guilt. Reference their past "
                "goal, offer a no-commitment way back tied to it.",
        "levers": ["reciprocity", "specificity", "binary_commit"],
        "judgment": "Explicitly remove barriers: 'no judgment', 'no commitment'.",
        "cta_style": "binary",
    },
    "appointment_tomorrow": {
        "send_as": "merchant_on_behalf",
        "goal": "Confirm tomorrow's appointment. Time, service, and a simple confirm/"
                "reschedule path.",
        "levers": ["specificity", "binary_commit"],
        "judgment": "Pure utility — short and clear, no upsell.",
        "cta_style": "binary",
    },
    "chronic_refill_due": {
        "send_as": "merchant_on_behalf",
        "goal": "Refill reminder for chronic meds. Name molecules, run-out date, total with "
                "any applicable discount, delivery path. Respect senior/son-channel norms.",
        "levers": ["specificity", "reciprocity", "binary_commit"],
        "judgment": "Precise and respectful; offer a call-back option for dosage changes.",
        "cta_style": "binary",
    },
    "trial_followup": {
        "send_as": "merchant_on_behalf",
        "goal": "Follow up after a trial session. Reference the trial, offer the natural next "
                "session with a concrete slot.",
        "levers": ["reciprocity", "specificity", "binary_commit"],
        "judgment": "Encouraging, not pushy.",
        "cta_style": "binary",
    },
    "wedding_package_followup": {
        "send_as": "merchant_on_behalf",
        "goal": "Bride-to-be follow-up. Days-to-wedding count, the program that fits the "
                "current window, price, and a slot offer honoring their preference.",
        "levers": ["specificity", "loss_aversion", "binary_commit"],
        "judgment": "Tie urgency to the wedding timeline, not generic scarcity.",
        "cta_style": "binary",
    },
}


def brief_for(kind: str, scope: str) -> dict:
    b = dict(PLAYBOOK.get(kind, DEFAULT))
    if scope == "customer":
        b["send_as"] = "merchant_on_behalf"
    return b


def levers_block(lever_keys: list[str]) -> str:
    lines = []
    for k in lever_keys:
        if k in LEVER_TEXT:
            lines.append(f"- {k}: {LEVER_TEXT[k]}")
    return "\n".join(lines)
