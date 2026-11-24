import logging
import time
import requests

from .csvlog import parse_logger_csv

log = logging.getLogger(__name__)

MIN_GAP_S = 2.5
_last_burst = {}


def send_csv(board, table_base, csv_text):
    cfg = board.get("backend_cfg") or {}
    user = (cfg.get("username") or "").strip()
    key = (cfg.get("key") or "").strip()
    feeds = cfg.get("feeds") or {}
    if not user or not key:
        return None, "username / AIO key missing"
    if not feeds:
        return None, "no panels mapped to feeds"

    cols, rows = parse_logger_csv(csv_text)
    if not rows:
        return None, "no rows"
    col_names = [c[0] for c in cols]

    base = "https://io.adafruit.com/api/v2/%s" % requests.utils.quote(user, safe="")
    headers = {"X-AIO-Key": key}

    ok_n = 0
    last_err = "no mapped values"
    # send latest row per mapped feed to reduce burst/rate issues
    latest = rows[-1]
    for pid, feed in feeds.items():
        feed = str(feed or "").strip().strip("/")
        if not feed or pid not in col_names:
            continue
        idx = col_names.index(pid)
        val = latest[idx] if idx < len(latest) else None
        if val is None:
            continue
        try:
            fv = float(val)
        except Exception:
            continue

        now = time.monotonic()
        wait = MIN_GAP_S - (now - _last_burst.get(user, 0.0))
        if wait > 0:
            time.sleep(min(wait, MIN_GAP_S))
        _last_burst[user] = time.monotonic()

        feed_url = base + "/feeds/%s/data" % requests.utils.quote(feed, safe="")
        try:
            resp = requests.post(feed_url, json={"value": fv}, headers=headers, timeout=8)
            if resp.status_code == 404:
                mk = requests.post(base + "/feeds", json={"name": feed}, headers=headers, timeout=8)
                if mk.ok:
                    resp = requests.post(feed_url, json={"value": fv}, headers=headers, timeout=8)
            if resp.ok:
                ok_n += 1
            else:
                last_err = "HTTP %s: %s" % (resp.status_code, (resp.text or "")[:120])
        except Exception as e:
            last_err = "request failed: %s" % e

    if ok_n:
        return True, "%d feed(s) ok" % ok_n
    return False, last_err
