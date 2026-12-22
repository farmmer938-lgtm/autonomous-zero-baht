"""A dead-man switch that finds the brain silent must fail the run, not just print."""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import af_brain_watch as w  # noqa: E402


def test_fresh_pulse_is_alive(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "FLAG", tmp_path / "flag.json")
    monkeypatch.setattr(w, "read_brain", lambda: {"at": datetime.now(timezone.utc).isoformat()})
    monkeypatch.setattr(w, "notify", lambda *a, **k: None)
    assert w.main() == 0


def test_silent_brain_goes_red(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "FLAG", tmp_path / "flag.json")
    old = (datetime.now(timezone.utc) - timedelta(hours=7)).isoformat()
    monkeypatch.setattr(w, "read_brain", lambda: {"at": old})
    sent = []
    monkeypatch.setattr(w, "notify", lambda t, m: sent.append(t))
    assert w.main() == 1
    assert sent == ["AF brain is silent"]


def _pulse(hours_ago: float, budget=None) -> dict:
    d = {"at": (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()}
    if budget is not None:
        d["sleep_budget_h"] = budget
    return d


def test_the_brain_s_own_budget_is_honoured(tmp_path, monkeypatch):
    """The wake automation is 4-hourly, so a 4h-old pulse is a healthy cycle, not a death.
    This switch's own 0.75h guess called every cycle dead (measured 2026-12-22)."""
    monkeypatch.setattr(w, "FLAG", tmp_path / "flag.json")
    monkeypatch.setattr(w, "read_brain", lambda: _pulse(4.0, budget=5.0))
    monkeypatch.setattr(w, "notify", lambda *a, **k: None)
    assert w.main() == 0


def test_honouring_the_budget_does_not_silence_a_dead_brain(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "FLAG", tmp_path / "flag.json")
    monkeypatch.setattr(w, "read_brain", lambda: _pulse(6.0, budget=5.0))
    sent = []
    monkeypatch.setattr(w, "notify", lambda t, m: sent.append(t))
    assert w.main() == 1
    assert sent == ["AF brain is silent"]


def test_an_absurd_published_budget_cannot_buy_silence(tmp_path, monkeypatch):
    """A budget larger than any cadence is not a cadence: it is capped, so a brain that
    publishes 999 to stay quiet still goes red once MAX_BUDGET_H is exceeded."""
    monkeypatch.setattr(w, "FLAG", tmp_path / "flag.json")
    monkeypatch.setattr(w, "read_brain", lambda: _pulse(w.MAX_BUDGET_H + 1, budget=999))
    monkeypatch.setattr(w, "notify", lambda *a, **k: None)
    assert w.main() == 1


def test_an_unreadable_budget_falls_back_to_the_default(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "FLAG", tmp_path / "flag.json")
    monkeypatch.setattr(w, "read_brain", lambda: _pulse(0.5, budget="soon"))
    monkeypatch.setattr(w, "notify", lambda *a, **k: None)
    assert w.main() == 0


def test_no_way_to_read_the_brain_is_not_an_alarm(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "FLAG", tmp_path / "flag.json")
    monkeypatch.setattr(w, "read_brain", lambda: None)
    assert w.main() == 0


def test_recovered_brain_clears_the_flag(tmp_path, monkeypatch):
    flag = tmp_path / "flag.json"
    flag.write_text(json.dumps({"stale": True, "at": "x"}))
    monkeypatch.setattr(w, "FLAG", flag)
    monkeypatch.setattr(w, "read_brain", lambda: {"at": datetime.now(timezone.utc).isoformat()})
    monkeypatch.setattr(w, "notify", lambda *a, **k: None)
    assert w.main() == 0
    assert json.loads(flag.read_text())["stale"] is False
