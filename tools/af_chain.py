#!/usr/bin/env python3
"""Chain the next tick — principle 4: a job creates its successor before it ends (2026-12-03).

Measured: a `*/5` schedule on this public repo produced zero runs in 45 minutes, so the scheduler
cannot be the clock. A run can be: this script sleeps out the interval, dispatches the same workflow,
and exits. The chain lives on a public repo, where Actions minutes are unlimited, so a 5-minute
cadence costs nothing.

Kill switches, because a self-chaining loop is a hazard:
  - site/data/chain_off present  -> never chain
  - more than MAX_LINKS in the last hour -> stop the chain (runaway protection)
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site" / "data"
STATE = SITE / "chain.json"
OFF = SITE / "chain_off"
WORKFLOW = "clock.yml"
REPO = os.environ.get("GITHUB_REPOSITORY", "farmmer938-lgtm/autonomous-zero-baht")
SLEEP_S = int(os.environ.get("CHAIN_SLEEP", "240"))
MAX_LINKS = 24


def main() -> int:
    if OFF.exists():
        print("chain_off present; not chaining")
        return 0
    now = datetime.now(timezone.utc)
    state = {}
    if STATE.exists():
        try:
            state = json.loads(STATE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            state = {}
    links = [t for t in state.get("links", [])
             if (now - datetime.fromisoformat(t)) < timedelta(hours=1)]
    if len(links) >= MAX_LINKS:
        print(f"{len(links)} links in the last hour; stopping the chain (remove site/data/chain_off "
              f"to restart)")
        OFF.write_text(json.dumps({"stopped_at": now.isoformat(timespec="seconds"),
                                   "links_last_hour": len(links)}) + "\n", encoding="utf-8")
        return 0
    print(f"sleeping {SLEEP_S}s before chaining the next tick")
    time.sleep(SLEEP_S)
    token = os.environ.get("GITHUB_TOKEN", "")
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/actions/workflows/{WORKFLOW}/dispatches",
        data=json.dumps({"ref": "main"}).encode(), method="POST",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "User-Agent": "af-chain/1.0", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            code = r.status
    except urllib.error.HTTPError as e:
        print(f"CHAIN FAILED {e.code}: {e.read()[:200].decode(errors='ignore')}")
        return 1
    links.append(now.isoformat(timespec="seconds"))
    STATE.write_text(json.dumps({"links": links[-MAX_LINKS:],
                                 "last_dispatch_at": now.isoformat(timespec="seconds")},
                                indent=1) + "\n", encoding="utf-8")
    print(f"chained the next tick -> HTTP {code}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
