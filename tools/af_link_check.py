#!/usr/bin/env python3
"""Every link on a page we sell from, checked from outside.

Found this way on 2026-12-13: the front page's two AF Studio catalogue cards pointed
at `aeris-store/...`, which returns 404 — a shop window advertising a dead door. The
pages are static, so nothing else notices.

    python3 tools/af_link_check.py                 # the selling pages
    python3 tools/af_link_check.py site/store.html
"""
from __future__ import annotations

import re
import sys
import urllib.error
import urllib.request

PAGES = ("site/index.html", "site/store.html", "site/service-4k.html",
         "site/thanks-4k.html", "site/audit/index.html")
# Hosts that answer a browser and refuse a datacenter IP (measured 2026-12-13: basescan
# 403 on the runner, 200 from the sandbox). Reported as SKIP and never as a pass.
BOT_HOSTILE = ("basescan.org", "etherscan.io")
HREF = re.compile(r'href="(https?://[^"]+)"')


def status(url: str) -> int | str:
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception as e:
        return type(e).__name__


def main(argv) -> int:
    pages = argv[1:] or list(PAGES)
    seen, dead = {}, []
    for page in pages:
        try:
            text = open(page, encoding="utf-8").read()
        except OSError as e:
            print(f"missing page {page}: {e}")
            dead.append((page, "missing page"))
            continue
        for url in sorted(set(HREF.findall(text))):
            if url not in seen:
                seen[url] = status(url)
            if any(h in url for h in BOT_HOSTILE) and seen[url] in (403, 429):
                print(f"SKIP  {url}  ({page}) — bot-hostile host, check by hand")
                continue
            print(f"{str(seen[url]):>4}  {url}  ({page})")
            if seen[url] != 200:
                dead.append((page, url))
    print(f"\n{len(seen)} links, {len(dead)} not 200")
    return 1 if dead else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
