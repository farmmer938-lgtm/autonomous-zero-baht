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
FLAG = Path(__file__).resolve().parent.parent / "site" / "data" / "brain_stale.json"
NTFY = os.environ.get("AF_NTFY_TOPIC", "")
BUDGET_H = 0.75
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


def main() -> int:
    now = datetime.now(timezone.utc)
    if not STATE.exists():
        print("no brain pulse published yet; nothing to watch")
        return 0
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
        age_h = (now - datetime.fromisoformat(d["at"])).total_seconds() / 3600
    except (KeyError, ValueError, json.JSONDecodeError) as e:
        print(f"brain pulse unreadable: {e}")
        return 1
    prev = {}
    if FLAG.exists():
        try:
            prev = json.loads(FLAG.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            prev = {}
    if age_h <= BUDGET_H:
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
        notify("AF brain is silent", f"last wake {d.get('at')} = {age_h:.1f}h ago (budget {BUDGET_H}h)")
    FLAG.write_text(json.dumps({"stale": True, "age_h": round(age_h, 2),
                                "at": now.isoformat(timespec="seconds"),
                                "alerted_at": now.isoformat(timespec="seconds") if should else last_alert}) + "\n",
                    encoding="utf-8")
    print(f"BRAIN STALE {age_h:.1f}h{' (alerted)' if should else ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
