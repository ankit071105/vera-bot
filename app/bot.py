"""Vera challenge bot — HTTP server.

Exposes the 5 endpoints the judge harness calls:
  GET  /v1/healthz
  GET  /v1/metadata
  POST /v1/context
  POST /v1/tick
  POST /v1/reply
  POST /v1/teardown   (optional; wipes state)

Run: uvicorn app.bot:app --host 0.0.0.0 --port 8080
"""
from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .store import ContextStore
from .llm import build_provider
from .compose import compose
from . import conversation as convo

app = FastAPI(title="Vera Challenge Bot")
START = time.time()

STORE = ContextStore()
LLM = build_provider()

# conversation state
CONVERSATIONS: dict[str, dict] = {}        # conv_id -> {merchant_id, customer_id, name, turns:[]}
MERCHANT_AUTO_STRIKES: dict[str, int] = {}  # merchant_id -> count of auto-replies seen
SENT_SUPPRESSION: set[str] = set()          # suppression_keys already actioned
SENT_BODIES: dict[str, set] = {}            # conv_id -> set of bodies (anti-repetition)

TEAM = {
    "team_name": os.environ.get("TEAM_NAME", "Ankit"),
    "team_members": [os.environ.get("TEAM_MEMBER", "Ankit Kumar")],
    "model": LLM.model_name,
    "approach": "Per-trigger-kind playbook + retrieval over the category pack + a "
                "lint/re-prompt loop that blocks fabrication and jargon leaks; "
                "deterministic graceful exits for auto-reply/hostile/intent turns.",
    "contact_email": os.environ.get("CONTACT_EMAIL", "ankit@example.com"),
    "version": "1.0.0",
    "submitted_at": datetime.now(timezone.utc).isoformat(),
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _not_expired(trigger: dict, now_iso: str) -> bool:
    exp = trigger.get("expires_at")
    if not exp:
        return True
    try:
        e = datetime.fromisoformat(exp.replace("Z", "+00:00"))
        n = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
        return e >= n
    except Exception:
        return True


def _merchant_name(merchant: dict) -> str:
    ident = merchant.get("identity", {}) if merchant else {}
    return ident.get("owner_first_name") or ident.get("name") or "there"


# --------------------------------------------------------------------------- #
#  Health / metadata
# --------------------------------------------------------------------------- #
@app.get("/v1/healthz")
async def healthz():
    return {"status": "ok", "uptime_seconds": int(time.time() - START),
            "contexts_loaded": STORE.counts()}


@app.get("/v1/metadata")
async def metadata():
    return TEAM


# --------------------------------------------------------------------------- #
#  Context push
# --------------------------------------------------------------------------- #
class CtxBody(BaseModel):
    scope: str
    context_id: str
    version: int
    payload: dict[str, Any]
    delivered_at: str | None = None


@app.post("/v1/context")
async def push_context(body: CtxBody):
    res = STORE.put(body.scope, body.context_id, body.version, body.payload)
    if res.get("accepted"):
        return {"accepted": True, "ack_id": f"ack_{body.context_id}_v{body.version}",
                "stored_at": _now_iso()}
    if res.get("reason") == "stale_version":
        return JSONResponse(status_code=409, content=res)
    return JSONResponse(status_code=400, content=res)


# --------------------------------------------------------------------------- #
#  Tick — proactive composition
# --------------------------------------------------------------------------- #
class TickBody(BaseModel):
    now: str
    available_triggers: list[str] = []


MAX_ACTIONS_PER_TICK = 20
# Stop composing once we've spent this many seconds; remaining triggers persist and
# fire on the next tick (suppression prevents dupes). Keeps us under the 30s budget.
TICK_TIME_BUDGET_S = float(os.environ.get("TICK_TIME_BUDGET_S", "22"))
SOFT_ACTION_CAP = int(os.environ.get("SOFT_ACTION_CAP", "10"))


@app.post("/v1/tick")
async def tick(body: TickBody):
    actions: list[dict] = []
    used_merchants: set[str] = set()
    start = time.time()

    for trg_id in body.available_triggers:
        if len(actions) >= min(MAX_ACTIONS_PER_TICK, SOFT_ACTION_CAP):
            break
        if time.time() - start > TICK_TIME_BUDGET_S:
            break
        trigger = STORE.get("trigger", trg_id)
        if not trigger:
            continue
        if not _not_expired(trigger, body.now):
            continue

        supp = trigger.get("suppression_key", f"{trigger.get('kind','')}:{trigger.get('merchant_id','')}")
        if supp in SENT_SUPPRESSION:
            continue

        merchant_id = trigger.get("merchant_id")
        if not merchant_id or merchant_id in used_merchants:
            continue
        merchant = STORE.get("merchant", merchant_id)
        if not merchant:
            continue
        category = STORE.category_for_merchant(merchant)
        if not category:
            continue

        customer = None
        cust_id = trigger.get("customer_id")
        if cust_id:
            customer = STORE.get("customer", cust_id)

        try:
            result = compose(LLM, category, merchant, trigger, customer)
        except Exception as e:
            # never blow up a tick; just skip this trigger
            continue
        if not result.get("body"):
            continue

        conv_id = f"conv_{merchant_id}_{trg_id}"
        name = (customer.get("identity", {}).get("name") if customer
                else _merchant_name(merchant))
        CONVERSATIONS[conv_id] = {
            "merchant_id": merchant_id, "customer_id": cust_id,
            "name": name, "turns": [{"from": "bot", "body": result["body"]}],
        }
        SENT_BODIES.setdefault(conv_id, set()).add(result["body"])
        SENT_SUPPRESSION.add(supp)
        used_merchants.add(merchant_id)

        actions.append({
            "conversation_id": conv_id,
            "merchant_id": merchant_id,
            "customer_id": cust_id,
            "send_as": result["send_as"],
            "trigger_id": trg_id,
            "template_name": f"vera_{trigger.get('kind','generic')}_v1",
            "template_params": [name, result["body"][:60]],
            "body": result["body"],
            "cta": result["cta"],
            "suppression_key": result["suppression_key"],
            "rationale": result["rationale"],
        })

    return {"actions": actions}


# --------------------------------------------------------------------------- #
#  Reply — multi-turn
# --------------------------------------------------------------------------- #
class ReplyBody(BaseModel):
    conversation_id: str
    merchant_id: str | None = None
    customer_id: str | None = None
    from_role: str = "merchant"
    message: str
    received_at: str | None = None
    turn_number: int = 0


@app.post("/v1/reply")
async def reply(body: ReplyBody):
    conv = CONVERSATIONS.get(body.conversation_id)
    merchant_id = body.merchant_id or (conv or {}).get("merchant_id")
    name = (conv or {}).get("name")
    if not name and merchant_id:
        name = _merchant_name(STORE.get("merchant", merchant_id) or {})
    name = name or "there"

    # track auto-reply strikes per merchant (works across the distinct conv_ids the
    # judge uses in the auto-reply replay)
    label = convo.classify(body.message)
    if label == "auto_reply" and merchant_id:
        MERCHANT_AUTO_STRIKES[merchant_id] = MERCHANT_AUTO_STRIKES.get(merchant_id, 0) + 1
    strikes = MERCHANT_AUTO_STRIKES.get(merchant_id, 0)

    if conv is not None:
        conv["turns"].append({"from": body.from_role, "body": body.message})

    result = convo.respond(LLM, message=body.message, name=name,
                           merchant_strikes=strikes, conv_turn=body.turn_number)

    # anti-repetition guard
    if result.get("action") == "send":
        sent = SENT_BODIES.setdefault(body.conversation_id, set())
        if result.get("body") in sent:
            result = {"action": "wait", "wait_seconds": 1800,
                      "rationale": "Avoiding a verbatim repeat; backing off instead."}
        else:
            sent.add(result["body"])
            if conv is not None:
                conv["turns"].append({"from": "bot", "body": result["body"]})

    return result


# --------------------------------------------------------------------------- #
#  Teardown (optional)
# --------------------------------------------------------------------------- #
@app.post("/v1/teardown")
async def teardown():
    STORE.clear()
    CONVERSATIONS.clear()
    MERCHANT_AUTO_STRIKES.clear()
    SENT_SUPPRESSION.clear()
    SENT_BODIES.clear()
    return {"status": "wiped"}
