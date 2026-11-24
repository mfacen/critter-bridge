import logging
import requests

from .csvlog import parse_logger_csv, safe_ident

log = logging.getLogger(__name__)


def _sql_str(value):
    return "'" + str(value).replace("'", "''") + "'"


def send_csv(board, table_base, csv_text):
    cfg = board.get("backend_cfg") or {}
    api_url = (cfg.get("api_url") or "").strip()
    api_key = (cfg.get("api_key") or "").strip()
    # prefer configured table? but "like local database works now" means per-logfile table
    table = safe_ident(table_base or (cfg.get("table") or "").strip() or "panel_values")
    if not api_url or not api_key:
        return None, "api_url / api_key missing"

    cols, rows = parse_logger_csv(csv_text)
    if not cols or not rows:
        return None, "no rows"

    col_names = [c[0] for c in cols]
    headers = {"Authorization": "Bearer " + api_key, "Content-Type": "application/json"}

    # create table with Time primary key (SQLite-compatible)
    create_sql = "CREATE TABLE IF NOT EXISTS %s (Time INTEGER PRIMARY KEY)" % table
    try:
        resp = requests.post(api_url, json={"query": create_sql}, headers=headers, timeout=12)
        if not resp.ok:
            body = resp.text or ""
            if not (resp.status_code == 400 and "already exists" in body.lower()):
                return False, "HTTP %s: %s" % (resp.status_code, body[:160])
    except Exception as e:
        return False, "request failed: %s" % e

    # add columns (best-effort; ignore errors like duplicate column)
    for name, is_time in cols:
        if is_time or name == "Time":
            continue
        try:
            requests.post(api_url, json={"query": "ALTER TABLE %s ADD COLUMN %s REAL" % (table, name)}, headers=headers, timeout=12)
        except Exception:
            pass

    # insert rows
    def sql_val(v, is_time):
        if v is None:
            return "NULL"
        if is_time:
            try:
                return str(int(v))
            except Exception:
                return "NULL"
        try:
            return repr(float(v))
        except Exception:
            return "NULL"

    values_sql = []
    for row in rows:
        parts = []
        for i, (_, is_time) in enumerate(cols):
            parts.append(sql_val(row[i] if i < len(row) else None, is_time))
        values_sql.append("(" + ",".join(parts) + ")")

    colsql = ",".join(col_names)
    insert_sql = "INSERT OR IGNORE INTO %s (%s) VALUES %s" % (table, colsql, ",".join(values_sql))
    try:
        resp = requests.post(api_url, json={"query": insert_sql}, headers=headers, timeout=12)
        if not resp.ok:
            # fallback: try without OR IGNORE for engines that don't support it
            body = resp.text or ""
            insert_sql2 = "INSERT INTO %s (%s) VALUES %s" % (table, colsql, ",".join(values_sql))
            resp2 = requests.post(api_url, json={"query": insert_sql2}, headers=headers, timeout=12)
            if not resp2.ok:
                return False, "HTTP %s: %s" % (resp.status_code, body[:160])
            resp = resp2
        data = {}
        try:
            data = resp.json() or {}
        except Exception:
            data = {}
        count = data.get("rowCount")
        return True, "%s row(s)" % (count if count is not None else len(rows))
    except Exception as e:
        return False, "request failed: %s" % e
