"""One payment buys one order: the same tx or Stripe session must not be claimed twice."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import af_service_order as so  # noqa: E402

TX = "0x" + "ab" * 32


def write(dirpath, issue, **kw):
    dirpath.mkdir(parents=True, exist_ok=True)
    doc = {"issue": issue, **kw}
    (dirpath / f"{issue}.json").write_text(json.dumps(doc))


def test_a_paid_tx_cannot_pay_for_a_second_order(tmp_path, monkeypatch):
    monkeypatch.setattr(so, "ORDERS", tmp_path)
    monkeypatch.setattr(so.ss, "load_paid", lambda: {"payments": []})
    write(tmp_path, 103, paid=True, tx=TX)
    assert so.already_used(TX, None, 104, tmp_path)["issue"] == 103


def test_the_same_issue_may_be_re_checked(tmp_path, monkeypatch):
    monkeypatch.setattr(so, "ORDERS", tmp_path)
    monkeypatch.setattr(so.ss, "load_paid", lambda: {"payments": []})
    write(tmp_path, 103, paid=True, tx=TX)
    assert so.already_used(TX, None, 103, tmp_path) is None


def test_an_unpaid_order_does_not_block_the_tx(tmp_path, monkeypatch):
    monkeypatch.setattr(so, "ORDERS", tmp_path)
    monkeypatch.setattr(so.ss, "load_paid", lambda: {"payments": []})
    write(tmp_path, 103, paid=False, tx=TX)
    assert so.already_used(TX, None, 104, tmp_path) is None


def test_a_stripe_session_cannot_pay_for_a_second_order(tmp_path, monkeypatch):
    monkeypatch.setattr(so, "ORDERS", tmp_path)
    monkeypatch.setattr(so.ss, "load_paid", lambda: {"payments": []})
    write(tmp_path, 103, paid=True, stripe_session="cs_live_" + "a" * 30)
    assert so.already_used(None, "cs_live_" + "a" * 30, 104, tmp_path)["issue"] == 103


def test_a_tx_in_the_chain_ledger_counts_as_used(tmp_path, monkeypatch):
    monkeypatch.setattr(so, "ORDERS", tmp_path)
    monkeypatch.setattr(so.ss, "load_paid",
                        lambda: {"payments": [{"txHash": TX, "issue": 91}]})
    assert so.already_used(TX, None, 104, tmp_path)["issue"] == 91


def test_nothing_recorded_means_nothing_is_used(tmp_path, monkeypatch):
    monkeypatch.setattr(so, "ORDERS", tmp_path)
    monkeypatch.setattr(so.ss, "load_paid", lambda: {"payments": []})
    assert so.already_used(TX, None, 104, tmp_path) is None
