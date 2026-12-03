#!/usr/bin/env python3
"""Wake the private brain when it has slept too long (2026-12-03).

The private repo's own cron is best-effort (3.0 runs/day measured). This runs inside the 5-minute
public clock and dispatches the watchdog workflow when the last dispatch is older than the interval,
so the brain wakes on a schedule AF controls. It needs one fine-grained PAT (Actions: write on
AX_MASTER_BRAIN) in the secret AF_DISPATCH_TOKEN; without it the step skips and says so.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "site" / "data" / "wake.json"
TOKEN = os.environ.get("AF_DISPATCH_TOKEN", "")
REPO = "farmmer938-lgtm/AX_MASTER_BRAIN"
WORKFLOW = "trade-watch.yml"
INTERVAL_MIN = 45


def main() -> int:
    now = datetime.now(timezone.utc)
    state = {}
    if STATE.exists():
        try:
            state = json.loads(STATE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            state = {}
    last = state.get("last_dispatch_at")
    if last:
        age_min = (now - datetime.fromisoformat(last)).total_seconds() / 60
        if age_min < INTERVAL_MIN:
            print(f"brain woken {age_min:.0f} min ago; next at {INTERVAL_MIN} min")
            return 0
    if not TOKEN:
        print("AF_DISPATCH_TOKEN is not set; the clock cannot wake the brain yet (skipping)")
        return 0
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/actions/workflows/{WORKFLOW}/dispatches",
        data=json.dumps({"ref": "main"}).encode(), method="POST",
        headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json",
                 "User-Agent": "af-wake/1.0", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            code = r.status
    except urllib.error.HTTPError as e:
        print(f"DISPATCH FAILED {e.code}: {e.read()[:200].decode(errors='ignore')}")
        return 1
    state.update({"last_dispatch_at": now.isoformat(timespec="seconds"), "http": code})
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1) + "\n", encoding="utf-8")
    print(f"dispatched {WORKFLOW} -> HTTP {code}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
