"""Top-level entrypoint.

Two ways to use this, both backed by the same composer:

1. Live server (testing-brief contract):
       uvicorn bot:app --host 0.0.0.0 --port 8080

2. File-submission contract (challenge-brief §7):
       from bot import compose
       compose(category: dict, merchant: dict, trigger: dict, customer: dict | None) -> dict
   Returns: {body, cta, send_as, suppression_key, rationale}
"""
from __future__ import annotations

from typing import Optional

from app.bot import app  # noqa: F401  (re-exported for `uvicorn bot:app`)
from app.llm import build_provider
from app.compose import compose as _compose

_LLM = build_provider()


def compose(category: dict, merchant: dict, trigger: dict,
            customer: Optional[dict] = None) -> dict:
    """Deterministic single-message composer (challenge-brief §7).

    Inputs are the dicts loaded from the dataset JSON. Output keys:
    body, cta, send_as, suppression_key, rationale.
    """
    result = _compose(_LLM, category or {}, merchant or {}, trigger or {}, customer)
    return {
        "body": result["body"],
        "cta": result["cta"],
        "send_as": result["send_as"],
        "suppression_key": result["suppression_key"],
        "rationale": result["rationale"],
    }
