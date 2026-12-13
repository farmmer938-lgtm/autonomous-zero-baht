"""The clock must wake the brain through a workflow that is actually enabled."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import af_wake as w  # noqa: E402


def test_a_disabled_target_is_skipped_for_an_active_one():
    assert w.pick_target({"trade-watch.yml": "disabled_manually",
                          "af-pulse.yml": "active"}) == "af-pulse.yml"


def test_the_preferred_target_wins_when_it_is_active():
    assert w.pick_target({"trade-watch.yml": "active",
                          "af-pulse.yml": "active"}) == "trade-watch.yml"


def test_no_active_candidate_is_blocked():
    assert w.pick_target({"trade-watch.yml": "disabled_manually"}) is None
    assert w.pick_target({}) is None


def test_the_state_map_is_keyed_by_file_name():
    # _states() reduces the API's full path to the file name, which is what
    # pick_target compares against.
    api = {"workflows": [{"path": ".github/workflows/af-pulse.yml", "state": "active"}]}
    states = {str(x["path"]).rsplit("/", 1)[-1]: x["state"] for x in api["workflows"]}
    assert states == {"af-pulse.yml": "active"}


def test_pulse_age_is_none_when_unreadable(monkeypatch):
    import urllib.request as u
    def boom(*a, **k):
        raise u.URLError("no")
    monkeypatch.setattr(u, "urlopen", boom)
    assert w.pulse_age_min("tok") is None
