#!/usr/bin/env python3
"""Generate submission.jsonl for the 30 canonical test pairs.

Usage:
    GROQ_API_KEY=... python make_submission.py --dataset ./dataset --out submission.jsonl

Runs the same compose() the live bot uses, so the file submission and the live server
stay in lockstep. Works offline with the mock provider (no key) for structural testing.
"""
from __future__ import annotations
import time
import argparse
import json
from pathlib import Path

from app.llm import build_provider
from app.compose import compose


def load_dataset(d: Path):
    cats, merchants, customers, triggers = {}, {}, {}, {}
    for f in (d / "categories").glob("*.json"):
        data = json.load(open(f))
        cats[data.get("slug", f.stem)] = data
    for f in (d / "merchants").glob("*.json"):
        data = json.load(open(f))
        merchants[data["merchant_id"]] = data
    for f in (d / "customers").glob("*.json"):
        data = json.load(open(f))
        customers[data["customer_id"]] = data
    for f in (d / "triggers").glob("*.json"):
        data = json.load(open(f))
        triggers[data["id"]] = data
    pairs = json.load(open(d / "test_pairs.json"))["pairs"]
    return cats, merchants, customers, triggers, pairs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="./dataset")
    ap.add_argument("--out", default="submission.jsonl")
    args = ap.parse_args()

    d = Path(args.dataset).resolve()
    cats, merchants, customers, triggers, pairs = load_dataset(d)

    llm = build_provider()
    print(f"Provider: {llm.model_name}  |  {len(pairs)} pairs")

    lines = []

    for p in pairs:
        tid = p["test_id"]
        trigger = triggers.get(p["trigger_id"], {})
        merchant = merchants.get(p["merchant_id"], {})
        customer = customers.get(p["customer_id"]) if p.get("customer_id") else None
        category = cats.get(merchant.get("category_slug", ""), {})

        result = None

        while result is None:
            try:
                result = compose(
                    llm,
                    category,
                    merchant,
                    trigger,
                    customer
                )

            except Exception as e:
                print(f"Retrying {tid}: {e}")
                time.sleep(20)

        # prevent hitting Groq RPM limits
        time.sleep(5)

        rec = {
            "test_id": tid,
            "body": result["body"],
            "cta": result["cta"],
            "send_as": result["send_as"],
            "suppression_key": result["suppression_key"],
            "rationale": result["rationale"],
        }

        lines.append(rec)

        flag = ""
        if result["_lint_issues"]:
            flag = f"  [lint:{len(result['_lint_issues'])}]"

        print(
            f"  {tid} {p['trigger_id'][:34]:34} -> {len(result['body'])}c{flag}"
        )

    with open(args.out, "w", encoding="utf-8") as f:
        for rec in lines:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print(f"Wrote {len(lines)} lines -> {args.out}")


if __name__ == "__main__":
    main()