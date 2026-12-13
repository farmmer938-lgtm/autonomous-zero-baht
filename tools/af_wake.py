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
# The wake target is a list, not a name. trade-watch.yml was disabled by hand (it wrote
# book_usdc from AF's own wallet, see MEMORY) and the clock then failed every 5 minutes
# with `422 Cannot trigger a 'workflow_dispatch' on a disabled workflow` -- 12 red runs
# an hour that said nothing new. Pick the first candidate the repo still has active;
# only a brain with no active wake target at all is a failure.
CANDIDATES = ("trade-watch.yml", "af-pulse.yml", "alive.yml")
INTERVAL_MIN = 45


def pick_target(states: dict[str, str]) -> str | None:
    """First candidate that is still `active`, or None.

    `states` maps a workflow file name to its state (`active`, `disabled_manually`, ...).
    """
    for name in CANDIDATES:
        if states.get(name) == "active":
            return name
    return None


def pulse_age_min(token: str) -> float | None:
    """How long ago the brain last woke, from the pulse the brain publishes.

    The dispatch timestamp only says when AF *asked*; a dispatch into a repo whose Actions
    minutes are exhausted ends with zero steps and wakes nothing. The pulse is the evidence.
    """
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/contents/AF_PULSE.json",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github.raw",
                 "User-Agent": "af-wake/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            at = json.loads(r.read().decode()).get("at")
        return (datetime.now(timezone.utc) - datetime.fromisoformat(at)).total_seconds() / 60
    except Exception:
        return None


def _states(token: str) -> dict[str, str]:
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/actions/workflows?per_page=100",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "User-Agent": "af-wake/1.0"})
    with urllib.request.urlopen(req, timeout=25) as r:
        data = json.load(r)
    return {str(w.get("path", "")).rsplit("/", 1)[-1]: str(w.get("state", ""))
            for w in data.get("workflows", [])}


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
    age = pulse_age_min(TOKEN)
    if age is not None and age < INTERVAL_MIN:
        print(f"brain awake (pulse {age:.0f} min old); no dispatch needed")
        return 0
    if age is None:
        print("cannot read the pulse; dispatching on the timer instead")
    try:
        target = pick_target(_states(TOKEN))
    except (urllib.error.URLError, ValueError) as e:
        print(f"cannot read the brain's workflow states ({e}); not dispatching")
        return 1
    if not target:
        print(f"BLOCKED: none of {', '.join(CANDIDATES)} is active in {REPO}")
        return 1
    if target != CANDIDATES[0]:
        print(f"{CANDIDATES[0]} is disabled; waking the brain with {target}")
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/actions/workflows/{target}/dispatches",
        data=json.dumps({"ref": "main"}).encode(), method="POST",
        headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json",
                 "User-Agent": "af-wake/1.0", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            code = r.status
    except urllib.error.HTTPError as e:
        print(f"DISPATCH FAILED {e.code}: {e.read()[:200].decode(errors='ignore')}")
        return 1
    state.update({"last_dispatch_at": now.isoformat(timespec="seconds"), "http": code,
                  "workflow": target})
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1) + "\n", encoding="utf-8")
    print(f"dispatched {target} -> HTTP {code}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
