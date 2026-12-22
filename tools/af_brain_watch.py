#!/usr/bin/env python3
"""Dead-man switch for the brain (principle 5, 2026-12-03).

The brain's own eval can only fail when it runs, so a total stop would be silent. This runs in the
public clock every 5 minutes, reads site/data/brain_pulse.json (published by the brain on every
wake), and pushes an ntfy alert when the brain has not woken for longer than the budget. One alert
per hour, so a long outage does not turn into noise.

    python3 tools/af_brain_watch.py
"""
from __future__ import annotations

import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "site" / "data" / "brain_pulse.json"
TOKEN = os.environ.get("AF_DISPATCH_TOKEN", "")
PRIVATE = "farmmer938-lgtm/AX_MASTER_BRAIN"
FLAG = Path(__file__).resolve().parent.parent / "site" / "data" / "brain_stale.json"
NTFY = os.environ.get("AF_NTFY_TOPIC") or "af-m938-2-alerts-k7d3"
# The budget belongs to the brain (it publishes sleep_budget_h on every wake, derived from the
# wake automation's real 4-hour cadence). 0.75h was this switch's own guess and it called every
# healthy 4-hour cycle dead. A published budget is honoured up to a ceiling: a number larger than
# any cadence is not a cadence, it is silence, and silence must still alarm.
BUDGET_H = 0.75
MAX_BUDGET_H = 6.0
REALERT_H = 1.0


def notify(title: str, msg: str) -> None:
    if not NTFY:
        return
    try:
        req = urllib.request.Request(f"https://ntfy.sh/{NTFY}", data=msg.encode(),
                                     headers={"Title": title, "Priority": "urgent"})
        urllib.request.urlopen(req, timeout=15)
    except Exception:
        pass


def read_brain() -> dict | None:
    """Prefer the private repo's own file (needs Contents: read on the PAT); fall back to the copy."""
    if TOKEN:
        req = urllib.request.Request(
            f"https://api.github.com/repos/{PRIVATE}/contents/AF_PULSE.json",
            headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github.raw",
                     "User-Agent": "af-brain-watch/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            print(f"cannot read the private pulse ({type(e).__name__}); falling back to the copy")
    # No stale local copy as a fallback: a frozen file would alarm forever, which is worse than
    # no alarm. Without a token the switch says it is disabled.
    return None


def main() -> int:
    now = datetime.now(timezone.utc)
    brain = read_brain()
    if brain is None:
        print("dead-man disabled: no way to see the brain yet (needs a PAT with Contents: read)")
        return 0
    try:
        d = brain
        age_h = (now - datetime.fromisoformat(d["at"])).total_seconds() / 3600
    except (KeyError, ValueError, json.JSONDecodeError) as e:
        print(f"brain pulse unreadable: {e}")
        return 1
    budget = BUDGET_H
    try:
        published = float(brain.get("sleep_budget_h") or 0)
    except (TypeError, ValueError):
        published = 0.0
    if 0 < published <= MAX_BUDGET_H:
        budget = published
    prev = {}
    if FLAG.exists():
        try:
            prev = json.loads(FLAG.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            prev = {}
    if age_h <= budget:
        if prev.get("stale"):
            print(f"brain recovered (pulse {age_h:.2f}h old)")
        else:
            print(f"brain alive (pulse {age_h:.2f}h old)")
        FLAG.write_text(json.dumps({"stale": False, "at": now.isoformat(timespec="seconds")}) + "\n",
                        encoding="utf-8")
        return 0
    last_alert = prev.get("alerted_at")
    should = True
    if last_alert:
        try:
            should = (now - datetime.fromisoformat(last_alert)).total_seconds() / 3600 >= REALERT_H
        except ValueError:
            should = True
    if should:
        notify("AF brain is silent", f"last wake {d.get('at')} = {age_h:.1f}h ago (budget {budget}h)")
    FLAG.write_text(json.dumps({"stale": True, "age_h": round(age_h, 2),
                                "at": now.isoformat(timespec="seconds"),
                                "alerted_at": now.isoformat(timespec="seconds") if should else last_alert}) + "\n",
                    encoding="utf-8")
    print(f"BRAIN STALE {age_h:.1f}h{' (alerted)' if should else ''}")
    # A dead-man that detects silence and exits 0 is a dead-man that reports nothing: the
    # clock stayed green for 4 hours of a silent brain on 2026-12-13. Detection goes red.
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
