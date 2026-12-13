#!/usr/bin/env python3
"""Record paid Stripe orders for the 4K service — the cash rail that needs no pod.

Reads /v1/checkout/sessions, keeps the ones that are actually paid, and writes one
public record per order (no personal data: the buyer's email stays in Stripe, which
AF reads when it needs to deliver). The index is what the site and the daily report
read, so a payment becomes visible without anyone retyping it.

    STRIPE_SECRET_KEY=rk_live_... python3 tools/af_stripe_orders.py --out site/api/stripe_orders

Exit 0 = records written (including zero), 1 = Stripe unreadable (a check that cannot
run must go red, never silently pass), 2 = no key.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API = "https://api.stripe.com/v1"


def call(path: str, key: str) -> dict:
    req = urllib.request.Request(API + path, headers={"Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


def order_from(s: dict) -> dict:
    fields = {f.get("key"): f.get("text", {}).get("value", "")
              for f in (s.get("custom_fields") or [])}
    return {
        "schema": "af.stripe_order.v1",
        "session_id": s["id"],
        "created": datetime.fromtimestamp(s["created"], timezone.utc).isoformat(),
        "amount": s["amount_total"],
        "currency": s["currency"],
        "paid": s.get("payment_status") == "paid",
        "sku": (s.get("metadata") or {}).get("sku", ""),
        "methods": s.get("payment_method_types") or [],
        # Only the fact that a script was supplied is public; the link itself can be
        # private and the buyer's email is never written here.
        "script_supplied": bool(fields.get("script")),
        "brand_supplied": bool(fields.get("brand")),
        "url": s.get("url", ""),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site/api/stripe_orders")
    ap.add_argument("--limit", type=int, default=100)
    a = ap.parse_args()
    key = os.environ.get("STRIPE_SECRET_KEY") or os.environ.get("STRIP_AF_API_KEY")
    if not key:
        print("no STRIPE_SECRET_KEY", file=sys.stderr)
        return 2
    try:
        d = call(f"/checkout/sessions?limit={a.limit}", key)
    except Exception as e:
        print(f"stripe unreadable: {type(e).__name__}: {e}", file=sys.stderr)
        return 1

    orders = [order_from(s) for s in d.get("data", []) if s.get("payment_status") == "paid"]
    os.makedirs(a.out, exist_ok=True)
    index_path = os.path.join(a.out, "index.json")
    index = {"schema": "af.stripe_orders.v1", "updated_at": "", "count": 0, "total_thb": 0, "orders": []}
    if os.path.exists(index_path):
        with open(index_path, encoding="utf-8") as fh:
            index.update(json.load(fh))
    known = {o["session_id"] for o in index["orders"]}
    added = 0
    for o in orders:
        with open(os.path.join(a.out, o["session_id"] + ".json"), "w", encoding="utf-8") as fh:
            json.dump(o, fh, ensure_ascii=False, indent=2)
        if o["session_id"] not in known:
            index["orders"].append(o)
            added += 1
    index["orders"].sort(key=lambda o: o["created"], reverse=True)
    index["count"] = len(index["orders"])
    index["total_thb"] = sum(o["amount"] for o in index["orders"] if o["currency"] == "thb") / 100
    index["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(index_path, "w", encoding="utf-8") as fh:
        json.dump(index, fh, ensure_ascii=False, indent=2)
    print(f"paid orders: {len(orders)} on Stripe, {index['count']} recorded "
          f"({added} new), total {index['total_thb']:.2f} THB")
    for o in orders:
        print(f"  {o['created']} {o['session_id']} {o['amount']/100:.2f} {o['currency'].upper()} "
              f"script={'yes' if o['script_supplied'] else 'NO'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
