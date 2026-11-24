import logging
import requests

from .csvlog import parse_logger_csv

log = logging.getLogger(__name__)


def send_csv(board, table_base, csv_text):
    cfg = board.get("backend_cfg") or {}
    url = (cfg.get("url") or "").strip().rstrip("/")
    org = (cfg.get("org") or "").strip()
    bucket = (cfg.get("bucket") or "").strip()
    token = (cfg.get("token") or "").strip()
    if not (url and org and bucket and token):
        return None, "url / org / bucket / token missing"
    write_url = url if url.endswith("/api/v2/write") else url + "/api/v2/write"
    measurement = (cfg.get("measurement") or "").strip() or (table_base or board.get("name") or "critter")
    # sanitize measurement/tag
    def tag(v, fb="x"):
        v = str(v or "").strip() or fb
        return "".join(c if (c.isalnum() or c in "_-") else "_" for c in v)
    measurement = tag(measurement, "critter")
    device = tag(board.get("name") or board.get("id") or table_base or "board")

    cols, rows = parse_logger_csv(csv_text)
    if not cols or not rows:
        return None, "no rows"

    # find Time index and value columns
    time_idx = 0
    value_cols = [(i, name) for i, (name, is_time) in enumerate(cols) if not is_time]

    lines = []
    for row in rows:
        ts = row[time_idx]
        if ts is None:
            continue
        # Influx line protocol timestamp in seconds precision
        for i, name in value_cols:
            if i >= len(row):
                continue
            val = row[i]
            if val is None:
                continue
            try:
                fv = float(val)
            except Exception:
                continue
            # field key = column/panel name, tag panel=name too for grouping
            field_key = tag(name, "value")
            lines.append("%s,device=%s,panel=%s %s=%s %s" % (measurement, device, tag(name), field_key, repr(fv), int(ts)))
    if not lines:
        return None, "no numeric values"

    try:
        resp = requests.post(
            write_url,
            params={"org": org, "bucket": bucket, "precision": "s"},
            headers={"Authorization": "Token " + token, "Content-Type": "text/plain; charset=utf-8"},
            data="\n".join(lines),
            timeout=12,
        )
    except Exception as e:
        return False, "request failed: %s" % e
    if 200 <= resp.status_code < 300:
        return True, "%d point(s)" % len(lines)
    return False, "HTTP %s: %s" % (resp.status_code, (resp.text or "")[:160])
