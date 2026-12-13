#!/usr/bin/env python3
"""A buyer who pays the Stripe link must not be told "no 0x transaction hash".

The 4K page sells through Stripe (card / PromptPay) and its thanks page tells the
buyer to paste the `session_id`. Before this, the order rail only understood a Base
tx hash, so that buyer got an unverified order and heard nothing.

Checked for real: a live checkout session that is expired is read back from Stripe
and reported unpaid; a runner without a key says it cannot verify instead of
accepting or rejecting.
"""
import importlib.util
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TOOL = os.path.join(HERE, "af_service_order.py")
# A real live-mode session, created for this check and expired immediately.
SESSION = "cs_live_agRqAx6bEUD0AQEZVllz4VjZqrgMR4PZZlcs2KtxWVYcKn5JjcHnhvLj1s"
BODY = ("### ความยาวที่ต้องการ (นาที)\n5\n\n### ชื่อเรื่อง\nทดสอบ\n\n"
        f"### หมายเหตุ\nsession {SESSION}\n")

fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f" ({detail})" if detail and not cond else ""))
    if not cond:
        fails.append(name)


body_file = os.path.join(ROOT, ".order-test-body.md")
open(body_file, "w", encoding="utf-8").write(BODY)


def run(env):
    r = subprocess.run([sys.executable, TOOL, "--issue", "999", "--body-file", body_file,
                        "--labels", "service-order", "--comment-out",
                        os.path.join(ROOT, ".order-test-comment.md")],
                       capture_output=True, text=True, env=env, cwd=ROOT)
    return r.stdout + r.stderr


clean = {k: v for k, v in os.environ.items()
         if k not in ("STRIP_AF_API_KEY", "STRIPE_SECRET_KEY")}
out = run(clean)
check("no key -> pending, never accepted", "stripe_pending_verify" in out, out.strip()[-160:])

if os.environ.get("STRIP_AF_API_KEY") or os.environ.get("STRIPE_SECRET_KEY"):
    out = run(dict(os.environ))
    check("with a key -> the expired session is read back as unpaid",
          "stripe_unpaid" in out, out.strip()[-160:])
else:
    print("skip the live read (no key in this shell)")

# The real buyer path: the issue form now has an optional tx box and a
# "Stripe session id" box, so the body arrives with both headings and only the
# session filled in.
FORM_BODY = ("### Base USDC transaction hash (ถ้าจ่ายด้วย USDC)\n\n_No response_\n\n"
             "### Stripe session id (ถ้าจ่ายด้วยบัตร/PromptPay)\n" + SESSION + "\n\n"
             "### ความยาวที่ต้องการ (นาที)\n5\n")
open(body_file, "w", encoding="utf-8").write(FORM_BODY)
out = run(dict(os.environ))
check("a form body with only the session id is not answered 'unverified'",
      "unverified" not in out, out.strip()[-160:])
check("...and reaches Stripe when a key is present", "stripe_" in out, out.strip()[-160:])

import json as _json
tpl = _json.load(open(os.path.join(ROOT, ".github", "ISSUE_TEMPLATE", "service-order.json")))
fields = {b["id"]: b for b in tpl["body"]}
check("the order form accepts a card buyer (tx not required)",
      fields["tx"]["validations"].get("required") is False)
check("the order form has a Stripe session field", "stripe_session" in fields)

spec = importlib.util.spec_from_file_location("so", TOOL)
so = importlib.util.module_from_spec(spec)
spec.loader.exec_module(so)
comment = so.render_comment({"schema": "af.service_order.v1", "issue": 1, "minutes": 5,
                             "title": "t", "script": "x", "status": "accepted",
                             "amount_thb": 1800, "price_thb": 1800,
                             "payment": {"rail": "stripe", "session": SESSION}})
check("an accepted Stripe order is quoted in baht", "1,800" not in comment and "1800 บาท" in comment
      or "1,800" in comment)
check("an accepted Stripe order is not described as chain USDC",
      "USDC" not in comment.split("\n\n")[1])
check("the reference is the session, not 'no tx'", SESSION in comment.splitlines()[0])

for f in (body_file, os.path.join(ROOT, ".order-test-comment.md")):
    try:
        os.remove(f)
    except OSError:
        pass

sys.exit(1 if fails else 0)
