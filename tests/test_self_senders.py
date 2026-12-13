"""Cash means a stranger paid. A transfer from K's wallet is not a stranger's money."""
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import af_selfserve as ss  # noqa: E402

INVOICE = {"tier": "4k", "token": "USDC", "amount_usdc": 49.0}
INV_MAP = {49.0: INVOICE}


def classify(sender):
    return ss.classify({"txHash": "0xabc", "from": sender, "amount_usdc": 49.0, "block": 1},
                       INV_MAP, set(), set(), latest_block=100)


def test_a_payment_from_k_is_self_not_cash():
    got = classify(ss.K_WALLET)
    assert got["kind"] == "self", got


def test_a_payment_from_af_is_self_not_cash():
    assert classify(ss.AF)["kind"] == "self"


def test_a_stranger_with_the_exact_amount_is_a_payment():
    got = classify("0x1111111111111111111111111111111111111111")
    assert got["kind"] == "payment", got


def test_a_declared_extra_self_sender_is_honoured(monkeypatch):
    monkeypatch.setenv("AF_SELF_SENDERS", "0x2222222222222222222222222222222222222222")
    mod = importlib.reload(ss)
    try:
        assert "0x2222222222222222222222222222222222222222" in mod.SELF_SENDERS
    finally:
        monkeypatch.delenv("AF_SELF_SENDERS")
        importlib.reload(ss)
