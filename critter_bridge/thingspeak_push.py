import logging
import time
import requests

from .csvlog import parse_logger_csv

log = logging.getLogger(__name__)

UPDATE_URL = "https://api.thingspeak.com/update"
TIMEOUT = 8
MIN_GAP_S = 16.0
_last_write = {}  # write_key -> monotonic


def send_csv(board, table_base, csv_text):
    cfg = board.get("backend_cfg") or {}
    key = (cfg.get("write_key") or "").strip()
    mapping = cfg.get("fields") or {}
    if not key:
        return None, "no write key configured"
    if not mapping:
        return None, "no panels mapped to fields"

    cols, rows = parse_logger_csv(csv_text)
    if not rows:
        return None, "no rows"
    col_names = [c[0] for c in cols]

    ok_n = 0
    last_detail = "no mapped values"
    for row in rows:
        params = {"api_key": key}
        for pid, field in mapping.items():
            try:
                fnum = int(field)
            except Exception:
                continue
            if not (1 <= fnum <= 8):
                continue
            # find column matching pid exactly, or pid as subvalue key
            val = None
            if pid in col_names:
                idx = col_names.index(pid)
                val = row[idx] if idx < len(row) else None
            else:
                # try match by suffix? not expected; skip
                val = None
            if val is None:
                continue
            try:
                params["field%d" % fnum] = float(val)
            except Exception:
                continue
        if len(params) <= 1:
            last_detail = "no mapped values in row"
            continue

        # rate limit per channel
        now = time.monotonic()
        last = _last_write.get(key, 0.0)
        wait = MIN_GAP_S - (now - last)
        if wait > 0:
            time.sleep(min(wait, MIN_GAP_S))

        try:
            resp = requests.get(UPDATE_URL, params=params, timeout=TIMEOUT)
            body = (resp.text or "").strip()
            if resp.ok and body not in ("", "0"):
                _last_write[key] = time.monotonic()
                ok_n += 1
                last_detail = "entry %s" % body
            else:
                last_detail = "rejected (%s %s)" % (resp.status_code, body or resp.reason)
        except Exception as e:
            last_detail = "request failed: %s" % e

    if ok_n:
        return True, "%d update(s) ok (%s)" % (ok_n, last_detail)
    return False, last_detail
