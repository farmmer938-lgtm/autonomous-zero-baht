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
    old = (datetime.now(timezone.utc) - timedelta(hours=4)).isoformat()
    monkeypatch.setattr(w, "read_brain", lambda: {"at": old})
    sent = []
    monkeypatch.setattr(w, "notify", lambda t, m: sent.append(t))
    assert w.main() == 1
    assert sent == ["AF brain is silent"]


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
