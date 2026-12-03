#!/usr/bin/env python3
"""AF clock — the always-on pulse, on the one repo that is public (2026-12-03).

Why here: GitHub schedules workflows on a best-effort basis. Measured over 366 hours, the private
brain's 30-minute cron produced 3.0 runs/day instead of 48 (median gap 8.1h, worst 21.7h). A public
repository gets unlimited Actions minutes, so this repo can afford a 5-minute clock that the private
repo cannot. It holds no secrets: the wallet address is public on-chain.

    python3 tools/af_clock.py            # one tick, writes site/data/clock.json
"""
from __future__ import annotations

import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "site" / "data" / "clock.json"
WALLET = os.environ.get("AF_CLOCK_WALLET", "0xF007a2404B590cB8632aBd1F52F8a42BD1c42303")
RPCS = [os.environ.get("AF_CLOCK_RPC", ""), "https://base-rpc.publicnode.com",
        "https://base.drpc.org", "https://1rpc.io/base", "https://mainnet.base.org"]
RPCS = [u for u in RPCS if u]
USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"  # USDC on Base, 6 decimals
UA = {"User-Agent": "af-clock/1.0 (+github.com/farmmer938-lgtm)"}
NTFY = os.environ.get("AF_NTFY_TOPIC") or "af-m938-2-alerts-k7d3"


def rpc(method: str, params: list) -> dict:
    """Public RPCs block a bare urllib User-Agent, so identify and fail over."""
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    last: Exception | None = None
    for url in RPCS:
        try:
            req = urllib.request.Request(url, data=body,
                                         headers={"Content-Type": "application/json", **UA})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except Exception as e:
            last = e
    raise last if last else RuntimeError("no RPC configured")


def notify(title: str, msg: str) -> None:
    if not NTFY:
        return
    try:
        req = urllib.request.Request(f"https://ntfy.sh/{NTFY}", data=msg.encode(),
                                     headers={"Title": title, "Priority": "high"})
        urllib.request.urlopen(req, timeout=15)
    except Exception:
        pass


def main() -> int:
    prev = None
    if OUT.exists():
        try:
            prev = json.loads(OUT.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            prev = None
    now = datetime.now(timezone.utc)
    at = now.isoformat(timespec="seconds")
    if prev and prev.get("at"):
        try:
            if (now - datetime.fromisoformat(prev["at"])).total_seconds() < 600:
                print(f"tick {at}: nothing to persist yet (last written {prev['at']})")
                return 0
        except ValueError:
            pass
    doc = {"at": at, "wallet": WALLET, "chain": "base", "rpc_ok": False}
    try:
        wei = int(rpc("eth_getBalance", [WALLET, "latest"])["result"], 16)
        doc["eth"] = round(wei / 1e18, 9)
        data = "0x70a08231" + WALLET[2:].lower().rjust(64, "0")
        res = rpc("eth_call", [{"to": USDC, "data": data}, "latest"])["result"]
        doc["usdc"] = round(int(res, 16) / 1e6, 6)
        doc["rpc_ok"] = True
        moved = []
        for key in ("eth", "usdc"):
            old = (prev or {}).get(key)
            if old is not None and abs(doc[key] - old) > 1e-9:
                moved.append(f"{key} {old} -> {doc[key]}")
        if moved:
            notify("AF clock: balance moved", f"{WALLET}: " + "; ".join(moved) + f" at {at}")
            doc["alert"] = "balance_changed"
    except Exception as e:  # a failed RPC is recorded, never hidden
        doc["error"] = f"{type(e).__name__}: {e}"
        notify("AF clock: RPC failed", f"{doc['error']} at {at}")
    if prev and prev.get("at"):
        try:
            doc["gap_h"] = round((datetime.fromisoformat(at) - datetime.fromisoformat(prev["at"]))
                                 .total_seconds() / 3600, 3)
        except ValueError:
            pass
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(doc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
