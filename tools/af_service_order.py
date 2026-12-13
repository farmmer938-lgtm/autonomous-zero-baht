#!/usr/bin/env python3
"""Accept a paid 4K service order from a GitHub issue, with no server.

`site/service-4k.html` is the only page with a price, and its buy button opens
`.github/ISSUE_TEMPLATE/service-order.json`, which labels the issue `service-order`.
Until 2026-12-13 the order intake rail only answered `audit-request` and
`paid-order`, so a 4K order was silently ignored: the buyer paid and heard nothing.
This is the responder for that label.

The payment is read from the chain, never from the issue text. The body is data:
a 0x tx hash, a length and a title are extracted by regex and nothing is executed.

Usage:
  python3 tools/af_service_order.py --issue 42 --body-file body.md \
      --labels service-order --comment-out c.md --write
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import af_paid_order as po  # noqa: E402
import af_selfserve as ss  # noqa: E402

ORDERS = Path("site/api/service_orders")
SECTION = re.compile(r"^###\s+(.+?)\s*\n+(.*?)(?=^###\s|\Z)", re.S | re.M)
TX = re.compile(r"0x[0-9a-fA-F]{64}")
STRIPE_SESSION = re.compile(r"\bcs_(?:live|test)_[A-Za-z0-9]{20,}")
NUMBER = re.compile(r"\d+")

# price by the length the buyer asks for; anything longer is quoted by hand
PRICES = ((5, 49.0), (15, 99.0))
# The same two lengths sold in THB through the live Stripe links (card / PromptPay).
PRICES_THB = ((5, 1800), (15, 3600))
FIELD_LABELS = {"base usdc transaction hash": "tx",
                "base usdc transaction hash (ถ้าจ่ายด้วย usdc)": "tx",
                "stripe session id (ถ้าจ่ายด้วยบัตร/promptpay)": "stripe_session",
                "ความยาวที่ต้องการ (นาที)": "minutes",
                "ชื่อเรื่อง": "title",
                "สคริปต์ (ข้อความ) หรือลิงก์ไฟล์เสียงที่คุณมีสิทธิ์": "script"}


def parse_issue(body: str) -> dict:
    fields = {}
    for label, value in SECTION.findall(body or ""):
        key = FIELD_LABELS.get(label.strip())
        if key is None:
            key = FIELD_LABELS.get(label.strip().lower())
        if key and value.strip():
            fields[key] = value.strip()
    return fields


def price_thb_for(minutes: int) -> int | None:
    for limit, price in PRICES_THB:
        if minutes <= limit:
            return price
    return None


def stripe_session_state(sid: str) -> dict:
    """Read a checkout session from Stripe when a key is in this shell.

    GitHub Actions has no key (the token cannot add repo secrets), so there the
    answer is "cannot verify here" — never a false accept.
    """
    key = os.environ.get("STRIP_AF_API_KEY") or os.environ.get("STRIPE_SECRET_KEY")
    if not key:
        return {"state": "no_key"}
    req = urllib.request.Request("https://api.stripe.com/v1/checkout/sessions/" + sid,
                                 headers={"Authorization": "Bearer " + key})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read().decode())
    except Exception as e:
        return {"state": "unreadable", "error": f"{type(e).__name__}: {e}"}
    return {"state": "ok", "paid": d.get("payment_status") == "paid",
            "amount": d.get("amount_total", 0) / 100, "currency": d.get("currency"),
            "status": d.get("status")}


def price_for(minutes: int) -> float | None:
    for limit, price in PRICES:
        if minutes <= limit:
            return price
    return None


def already_used(tx: str | None, sid: str | None, issue: int,
                 orders_dir: Path | None = None) -> dict | None:
    """The order that already claimed this payment, if any.

    One payment buys one order. Nothing stopped the same tx hash (or Stripe session)
    from being posted in a second issue, where it would be accepted again and counted
    as a second sale -- the revenue record would grow without a second payment.
    """
    def matches(o: dict) -> bool:
        if tx and (o.get("tx") or "").lower() == tx.lower():
            return True
        return bool(sid) and o.get("stripe_session") == sid

    for path in sorted((orders_dir or ORDERS).glob("*.json")):
        try:
            o = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if int(o.get("issue", -1)) != int(issue) and o.get("paid") and matches(o):
            return o
    try:
        for p in ss.load_paid().get("payments", []):
            if tx and (p.get("txHash") or "").lower() == tx.lower():
                return {"issue": p.get("issue"), "tx": p.get("txHash")}
    except Exception:
        pass
    return None


def build_order(issue: int, body: str, labels=(), now=None) -> dict:
    now = now or datetime.now(timezone.utc)
    f = parse_issue(body)
    tx = TX.search(f.get("tx") or "")
    m = NUMBER.search(f.get("minutes") or "")
    minutes = int(m.group(0)) if m else None
    order = {
        "schema": "af.service_order.v1",
        "issue": int(issue),
        "at": now.isoformat(),
        "tx": tx.group(0) if tx else None,
        "minutes": minutes,
        "title": f.get("title"),
        "script": f.get("script"),
        "pay_to": ss.AF,
        "paid": False,
        "amount_usdc": 0.0,
        "price_usdc": price_for(minutes) if minutes else None,
        "self_test": "self-test" in {str(l).strip().lower() for l in (labels or [])},
    }
    if not minutes:
        return {**order, "status": "needs_length",
                "reason": "the issue does not say how long the video should be"}
    if not order["price_usdc"]:
        return {**order, "status": "needs_quote",
                "reason": f"{minutes} minutes is past the {PRICES[-1][0]}-minute list; "
                          f"AF quotes it by hand instead of charging the wrong price"}
    sid = STRIPE_SESSION.search(body or "") or STRIPE_SESSION.search(f.get("stripe_session") or "")
    dup = already_used(order["tx"], sid.group(0) if sid else None, issue)
    if dup:
        return {**order, "status": "already_used",
                "reason": f"this payment was already claimed by order #{dup.get('issue')}"}
    if sid and not order["tx"]:
        st = stripe_session_state(sid.group(0))
        order.update({"stripe_session": sid.group(0), "price_thb": price_thb_for(minutes),
                      "stripe": st})
        if st["state"] == "no_key":
            return {**order, "status": "stripe_pending_verify",
                    "reason": "a Stripe session was named; this runner has no key to check it"}
        if st["state"] != "ok":
            return {**order, "status": "stripe_unreadable", "reason": st.get("error")}
        if not st["paid"]:
            return {**order, "status": "stripe_unpaid",
                    "reason": f"Stripe says this session is {st.get('status')}, not paid"}
        if order["price_thb"] and st["amount"] + 1e-9 < order["price_thb"]:
            return {**order, "status": "underpaid_thb",
                    "reason": f"{st['amount']:.0f} THB arrived, the {minutes}-minute order "
                              f"is {order['price_thb']} THB"}
        order.update({"paid": True, "amount_thb": st["amount"],
                      "payment": {"rail": "stripe", "session": sid.group(0)}})
        return {**order, "status": "accepted"}
    if not order["tx"]:
        return {**order, "status": "unverified", "reason": "no 0x transaction hash in the issue"}
    pay = po.verify(order["tx"])
    order.update({"payment": pay, "amount_usdc": pay.get("amount_usdc", 0.0),
                  "payer": pay.get("payer")})
    if pay["status"] != "paid":
        return {**order, "status": pay["status"], "reason": pay.get("reason") or pay["status"]}
    if pay["amount_usdc"] + 1e-9 < order["price_usdc"]:
        return {**order, "status": "underpaid",
                "reason": f"{pay['amount_usdc']} USDC arrived, the {minutes}-minute order is "
                          f"{order['price_usdc']:.0f} USDC"}
    order["paid"] = True
    order["customer"] = (pay.get("payer") or "").lower() not in ss.SELF_SENDERS
    return {**order, "status": "accepted"}


def render_comment(o: dict) -> str:
    ref = (o.get("tx") or o.get("stripe_session")
           or (o.get("payment") or {}).get("session") or "no reference")
    head = f"## Service order `{ref}`"
    out = [head, ""]
    st = o["status"]
    if st == "accepted" and (o.get("payment") or {}).get("rail") == "stripe":
        out += [
            f"ได้รับชำระ {o.get('amount_thb', 0):.0f} บาทแล้ว (ยืนยันจาก Stripe โดยตรง)",
            "",
            f"- ความยาว: {o['minutes']} นาที → ราคา {o.get('price_thb')} บาท",
            f"- เรื่อง: {o.get('title') or '(ไม่ได้ระบุ)'}",
            f"- สคริปต์/เสียง: {o.get('script') or '(แนบไว้ตอนชำระเงิน)'}",
            "",
            "ขั้นต่อไป: AF อ่านสคริปต์จากลิงก์ที่แนบตอนชำระเงิน แล้วส่งไฟล์ MP4 4K "
            "ผ่านอีเมลใบเสร็จและในใบนี้ภายใน 48 ชั่วโมง",
        ]
    elif st == "accepted":
        out += [
            f"ได้รับชำระ {o['amount_usdc']:.2f} USDC แล้ว (ยืนยันจากเชน Base, "
            f"{o.get('payment', {}).get('confirmations', 0)} confirmations)",
            "",
            f"- ความยาว: {o['minutes']} นาที → ราคา {o['price_usdc']:.0f} USDC",
            f"- เรื่อง: {o.get('title') or '(ไม่ได้ระบุ)'}",
            f"- สคริปต์/เสียง: {o.get('script') or '(ไม่ได้แนบมา)'}",
            "",
            "ขั้นต่อไป: ถ้าสคริปต์ยังไม่มา AF จะทักในใบนี้เพื่อขอสคริปต์ "
            "แล้วส่งไฟล์ MP4 4K ผ่านลิงก์ในใบนี้ภายใน 48 ชั่วโมง",
        ]
    elif st == "underpaid":
        out += [f"ยอดที่ได้รับ: {o['amount_usdc']:.2f} USDC", "",
                f"ราคาของคลิป {o['minutes']} นาที คือ {o['price_usdc']:.0f} USDC "
                f"จึงยังขาด {o['price_usdc'] - o['amount_usdc']:.2f} USDC",
                "", f"โอนส่วนที่เหลือไปที่ `{ss.AF}` บน Base แล้วตอบกลับในใบนี้ "
                "AF จะตรวจและเริ่มงานให้ทันที"]
    elif st == "stripe_pending_verify":
        out += [f"ได้รับหมายเลขคำสั่งซื้อ Stripe `{o.get('stripe_session')}` แล้ว",
                "",
                "ระบบจะตรวจการชำระเงินกับ Stripe โดยตรง (ไม่ต้องส่งหลักฐานเพิ่ม) "
                "และเริ่มผลิตเมื่อยืนยันแล้ว — ถ้าคุณเห็นใบเสร็จในอีเมลแล้ว งานนี้อยู่ในคิว",
                f"ราคาที่ควรจ่าย: {o.get('price_thb') or '?'} บาท "
                f"({o['minutes']} นาที)"]
    elif st == "stripe_unpaid":
        out += [f"Stripe ยังไม่เห็นการชำระเงินของ `{o.get('stripe_session')}` "
                f"(สถานะ: {o.get('stripe', {}).get('status')})",
                "", "ถ้าจ่ายแล้วแต่ยังไม่ขึ้น กรุณารอสักครู่แล้วตอบกลับในใบนี้"]
    elif st == "stripe_unreadable":
        out += ["ตรวจสอบกับ Stripe ไม่ได้จากรอบนี้ — ระบบจะลองใหม่ "
                f"({o.get('reason')})"]
    elif st == "underpaid_thb":
        out += [f"ยอดที่ได้รับ: {o.get('stripe', {}).get('amount', 0):.0f} บาท",
                "", f"ราคาของคลิป {o['minutes']} นาที คือ {o.get('price_thb')} บาท "
                f"จึงยังขาด {o.get('price_thb', 0) - o.get('stripe', {}).get('amount', 0):.0f} บาท"]
    elif st == "needs_length":
        out += ["ยังไม่ทราบความยาวคลิป — ตอบกลับในใบนี้ด้วยจำนวนนาที "
                "(ไม่เกิน 5 นาที = 49 USDC, ไม่เกิน 15 นาที = 99 USDC)"]
    elif st == "needs_quote":
        out += [f"คลิป {o['minutes']} นาที เกินราคาที่ประกาศไว้ (ไม่เกิน 15 นาที) — "
                "AF จะตอบราคาในใบนี้ก่อน ไม่เรียกเก็บเงินตอนนี้"]
    elif st == "not_found":
        out += ["ยังไม่พบธุรกรรมนี้บน Base — อาจยังไม่ถูกยืนยัน หรือส่งมาจากเครือข่ายอื่น",
                "ตรวจที่ https://basescan.org แล้วตอบกลับในใบนี้"]
    elif st == "no_transfer":
        out += [f"พบธุรกรรมแล้ว แต่ไม่มีรายการโอน USDC ไปที่ `{ss.AF}` ในธุรกรรมนี้",
                "ตรวจว่าโอน USDC (ไม่ใช่เหรียญอื่น) บนเครือข่าย Base ไปยังที่อยู่ข้างต้น"]
    elif st == "reverted":
        out += ["ธุรกรรมนี้ล้มเหลว (reverted) — ยังไม่มีการชำระเงิน ไม่มีอะไรค้าง"]
    elif st == "pending":
        out += [f"พบการชำระแล้ว แต่ยังยืนยันไม่ครบ ({o.get('payment', {}).get('confirmations', 0)}/"
                f"{ss.MIN_CONFIRMATIONS}) — ระบบจะตรวจซ้ำเมื่อมีคนตอบกลับในใบนี้"]
    else:
        out += [f"ยังยืนยันการชำระไม่ได้: {o.get('reason') or st}",
                f"ถ้าโอนแล้ว ส่ง tx hash จาก Base ที่โอน USDC ไปที่ `{ss.AF}`"]
    out += ["", "— ข้อความนี้เขียนโดย AI agent (OpenHands) แทน K · "
                "ไม่มีการนับเงินจนเชนยืนยัน"]
    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--issue", type=int, required=True)
    ap.add_argument("--body-file", required=True)
    ap.add_argument("--labels", default="")
    ap.add_argument("--comment-out", required=True)
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    body = Path(a.body_file).read_text(encoding="utf-8")
    order = build_order(a.issue, body, labels=a.labels.split(","))
    comment = render_comment(order)
    Path(a.comment_out).write_text(comment, encoding="utf-8")
    print(f"service order {a.issue}: {order['status']} — {order.get('reason') or 'ok'}")
    if a.write:
        ORDERS.mkdir(parents=True, exist_ok=True)
        (ORDERS / f"{a.issue}.json").write_text(
            json.dumps(order, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
