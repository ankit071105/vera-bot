"""Versioned in-memory context store.

Idempotent on (scope, context_id, version). A higher version replaces a lower one
atomically. This is the bot's whole memory of the world the judge has pushed.
"""
from __future__ import annotations

import threading
from typing import Any, Optional

SCOPES = ("category", "merchant", "customer", "trigger")


class ContextStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        # (scope, context_id) -> {"version": int, "payload": dict}
        self._data: dict[tuple[str, str], dict] = {}

    def put(self, scope: str, context_id: str, version: int, payload: dict) -> dict:
        """Return a dict describing the outcome (mirrors the /v1/context contract)."""
        if scope not in SCOPES:
            return {"accepted": False, "reason": "invalid_scope", "details": scope}
        key = (scope, context_id)
        with self._lock:
            cur = self._data.get(key)
            if cur and cur["version"] >= version:
                return {
                    "accepted": False,
                    "reason": "stale_version",
                    "current_version": cur["version"],
                }
            self._data[key] = {"version": int(version), "payload": payload}
            return {"accepted": True}

    def get(self, scope: str, context_id: str) -> Optional[dict]:
        with self._lock:
            rec = self._data.get((scope, context_id))
            return rec["payload"] if rec else None

    def version(self, scope: str, context_id: str) -> Optional[int]:
        with self._lock:
            rec = self._data.get((scope, context_id))
            return rec["version"] if rec else None

    def counts(self) -> dict[str, int]:
        counts = {s: 0 for s in SCOPES}
        with self._lock:
            for (scope, _) in self._data.keys():
                counts[scope] = counts.get(scope, 0) + 1
        return counts

    def category_for_merchant(self, merchant: dict) -> Optional[dict]:
        slug = merchant.get("category_slug") or merchant.get("category")
        if not slug:
            return None
        return self.get("category", slug)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
