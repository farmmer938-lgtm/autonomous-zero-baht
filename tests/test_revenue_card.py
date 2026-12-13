"""A card sale is revenue too, and it must not double-count a USDC order."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import af_revenue_report as rr  # noqa: E402


def write(d, issue, **kw):
    Path(d, f"{issue}.json").write_text(json.dumps({"issue": issue, **kw}))


def test_only_verified_paid_thb_orders_count(tmp_path):
    write(tmp_path, 1, paid=True, amount_thb=750)
    write(tmp_path, 2, paid=True)                    # a USDC order: no THB
    write(tmp_path, 3, paid=False, amount_thb=750)   # unpaid
    out = rr.card_orders([str(tmp_path)])
    assert out["count"] == 1 and out["thb"] == 750.0
    assert out["rows"][0]["issue"] == 1


def test_a_corrupt_file_does_not_break_the_report(tmp_path):
    (tmp_path / "bad.json").write_text("{not json")
    write(tmp_path, 4, paid=True, amount_thb=300)
    assert rr.card_orders([str(tmp_path)])["count"] == 1


def test_no_directory_means_zero_not_an_error(tmp_path):
    assert rr.card_orders([str(tmp_path / "missing")]) == {"count": 0, "thb": 0.0, "rows": []}


def test_the_report_carries_the_card_line(tmp_path, monkeypatch):
    monkeypatch.setattr(rr, "CARD_DIRS", (str(tmp_path),))
    write(tmp_path, 5, paid=True, amount_thb=1800)
    monkeypatch.setattr(rr, "load", lambda *a, **k: {})
    r = rr.build_report()
    assert r["headline"]["card_paid_orders"] == 1
    assert r["headline"]["card_paid_thb"] == 1800.0
    assert "card orders paid | 1 (1800 THB)" in rr.render_md(r)
