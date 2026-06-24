"""Retrieval + fact assembly.

Pulls the *real* facts out of the 4 contexts so the composer never has to invent
anything: the right digest item, real offer titles, peer-stat comparisons, and
human-readable translations of raw signal tokens. Also returns an `allowed_numbers`
set that the lint pass uses to catch fabrication.
"""
from __future__ import annotations

import re
from typing import Optional

# Raw signal token -> human phrase (so we never leak internal jargon to merchants,
# and so the composer has a natural-language hook).
SIGNAL_PHRASES = {
    "stale_posts": "your Google posts have gone stale",
    "ctr_below_peer_median": "your click-through is running below the local peer median",
    "high_risk_adult_cohort": "your high-risk adult patients",
    "engaged_in_last_48h": "you replied recently",
    "engaged_in_last_24h": "you replied recently",
    "renewal_due_soon": "your subscription renewal is close",
    "perf_dip_severe": "a sharp performance dip",
    "unverified_gbp": "your Google profile is still unverified",
    "dormant_with_vera": "we haven't spoken in a while",
    "no_active_offers": "you have no active offers running",
    "high_engagement": "your profile is performing strongly",
    "above_peer_median_calls": "your call volume is above the local peer median",
    "growing_views_7d": "your views are trending up this week",
    "winback_eligible": "your profile maintenance is paused since expiry",
    "perf_dip_post_expiry": "performance has slipped since your plan expired",
    "new_merchant": "you're new on the platform",
    "trial_ending_soon": "your trial is ending soon",
    "ipl_eligible_locality": "your area sees IPL match-night demand",
    "high_volume": "you run high order volume",
    "stable_growth": "your growth is steady",
    "seasonal_dip_apr_may": "the usual April-May seasonal lull",
    "above_peer_ctr": "your click-through is above the local peer median",
    "no_recent_post": "you haven't posted recently",
    "high_retention": "your retention is strong",
    "active_planning": "we're mid-planning on something",
    "boutique_segment": "your boutique positioning",
    "above_peer_calls": "your call volume beats the local peer median",
    "compliance_aware": "you stay on top of compliance",
    "high_repeat_rate": "your repeat-customer rate is high",
    "delivery_not_set_up": "home delivery isn't set up yet",
    "no_recent_conversation": "we haven't spoken recently",
}


def _strip_token(tok: str) -> str:
    return tok.split(":")[0]


def humanize_signals(signals: list[str]) -> list[str]:
    out = []
    for s in signals or []:
        base = _strip_token(s)
        phrase = SIGNAL_PHRASES.get(base)
        if phrase:
            # keep any numeric suffix, e.g. stale_posts:22d -> "(22d)"
            suffix = s[len(base):].lstrip(":")
            out.append(phrase + (f" ({suffix})" if suffix else ""))
    return out


def pick_digest_item(category: dict, trigger: dict) -> Optional[dict]:
    digest = category.get("digest", []) if category else []
    payload = trigger.get("payload", {}) or {}
    wanted = payload.get("top_item_id") or payload.get("digest_item_id") or payload.get("alert_id")
    if wanted:
        for item in digest:
            if item.get("id") == wanted:
                return item
    # fall back: match digest kind to trigger kind family
    kind = trigger.get("kind", "")
    kind_to_digest = {
        "research_digest": "research",
        "regulation_change": "compliance",
        "cde_opportunity": "cde",
        "category_seasonal": "seasonal",
        "supply_alert": "alert",
        "competitor_opened": "compete",
    }
    target = kind_to_digest.get(kind)
    if target:
        for item in digest:
            if item.get("kind") == target:
                return item
    return None


def pick_content_item(category: dict, customer: dict | None) -> Optional[dict]:
    lib = category.get("patient_content_library", []) if category else []
    return lib[0] if lib else None


def real_offer_titles(merchant: dict, category: dict, audience: str = "new_user") -> list[str]:
    active = [o.get("title") for o in merchant.get("offers", [])
              if o.get("status") == "active" and o.get("title")]
    if active:
        return active
    cat_offers = category.get("offer_catalog", []) if category else []
    titles = [o.get("title") for o in cat_offers
              if o.get("title") and o.get("audience") in (audience, "all")]
    return titles[:3]


def peer_comparison(merchant: dict, category: dict) -> list[str]:
    out = []
    perf = merchant.get("performance", {}) or {}
    peers = category.get("peer_stats", {}) if category else {}
    ctr = perf.get("ctr")
    peer_ctr = peers.get("avg_ctr")
    if ctr is not None and peer_ctr is not None:
        rel = "above" if ctr >= peer_ctr else "below"
        out.append(f"CTR {ctr:.1%} vs local peer median {peer_ctr:.1%} ({rel})")
    calls = perf.get("calls")
    peer_calls = peers.get("avg_calls_30d")
    if calls is not None and peer_calls is not None:
        rel = "above" if calls >= peer_calls else "below"
        out.append(f"{calls} calls/30d vs peer avg {peer_calls} ({rel})")
    return out


_NUM_RE = re.compile(r"\d[\d,]*\.?\d*%?")


def collect_allowed_numbers(category, merchant, trigger, customer, facts) -> set[str]:
    """Every numeric string that legitimately appears in the contexts. The lint pass
    flags body numbers not traceable here as possible fabrication."""
    blobs = []

    def add(obj):
        blobs.append(str(obj))

    add(merchant.get("performance", {}))
    add(merchant.get("customer_aggregate", {}))
    add(merchant.get("subscription", {}))
    add([o.get("title") for o in merchant.get("offers", [])])
    add(trigger.get("payload", {}))
    add(trigger.get("urgency"))
    if customer:
        add(customer.get("relationship", {}))
        add(customer.get("preferences", {}))
    if category:
        add(category.get("peer_stats", {}))
        for it in category.get("digest", []):
            add(it)
        for o in category.get("offer_catalog", []):
            add(o.get("title"))
            add(o.get("value"))
    add(facts.get("peer_comparison", []))
    add(facts.get("offers", []))
    if facts.get("digest_item"):
        add(facts["digest_item"])

    nums = set()
    for b in blobs:
        for m in _NUM_RE.findall(b):
            cleaned = m.replace(",", "")
            nums.add(cleaned)
            # also store a few normalized forms
            if cleaned.endswith("%"):
                nums.add(cleaned[:-1])
            if "." in cleaned:
                try:
                    f = float(cleaned.rstrip("%"))
                    nums.add(str(int(round(f * 100))))  # 0.021 -> "2" (for 2.1%)
                    nums.add(str(f))
                except Exception:
                    pass
    return nums


def assemble_facts(category, merchant, trigger, customer) -> dict:
    facts = {}
    ident = merchant.get("identity", {})
    facts["merchant_name"] = ident.get("name", "")
    facts["owner_first_name"] = ident.get("owner_first_name", "")
    facts["locality"] = ident.get("locality", "")
    facts["city"] = ident.get("city", "")
    facts["languages"] = ident.get("languages", ["en"])
    facts["category_slug"] = (category or {}).get("slug", merchant.get("category_slug", ""))

    facts["signals_human"] = humanize_signals(merchant.get("signals", []))
    facts["peer_comparison"] = peer_comparison(merchant, category)
    facts["offers"] = real_offer_titles(merchant, category)
    facts["digest_item"] = pick_digest_item(category, trigger)
    facts["content_item"] = pick_content_item(category, customer)

    perf = merchant.get("performance", {}) or {}
    facts["performance"] = {
        "views": perf.get("views"), "calls": perf.get("calls"),
        "ctr": perf.get("ctr"), "directions": perf.get("directions"),
        "leads": perf.get("leads"), "delta_7d": perf.get("delta_7d", {}),
    }
    facts["customer_aggregate"] = merchant.get("customer_aggregate", {})
    facts["subscription"] = merchant.get("subscription", {})

    if customer:
        cid = customer.get("identity", {})
        rel = customer.get("relationship", {})
        facts["customer"] = {
            "name": cid.get("name", ""),
            "language_pref": cid.get("language_pref", "en"),
            "age_band": cid.get("age_band", ""),
            "state": customer.get("state", ""),
            "last_visit": rel.get("last_visit", ""),
            "first_visit": rel.get("first_visit", ""),
            "visits_total": rel.get("visits_total"),
            "services_received": rel.get("services_received", []),
            "preferences": customer.get("preferences", {}),
            "consent_scope": customer.get("consent", {}).get("scope", []),
        }
    else:
        facts["customer"] = None

    facts["allowed_numbers"] = collect_allowed_numbers(
        category, merchant, trigger, customer, facts
    )
    return facts
