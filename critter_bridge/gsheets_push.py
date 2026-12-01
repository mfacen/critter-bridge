import json
import logging
import re

from .csvlog import parse_logger_csv

log = logging.getLogger(__name__)

_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
]


def _extract_spreadsheet_id(value):
    value = (value or "").strip()
    if not value:
        return ""
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", value)
    if m:
        return m.group(1)
    return value


def _client(credentials_json):
    try:
        import gspread
        from google.oauth2.service_account import Credentials
    except ImportError as e:
        raise RuntimeError("gspread/google-auth not installed: %s" % e)
    info = json.loads(credentials_json)
    creds = Credentials.from_service_account_info(info, scopes=_SCOPES)
    return gspread.authorize(creds)


def send_csv(board, table_base, csv_text):
    cfg = board.get("backend_cfg") or {}
    sheet_id = _extract_spreadsheet_id(cfg.get("spreadsheet_id") or "")
    sheet_name = (cfg.get("sheet") or "").strip() or (table_base or "Sheet1")
    creds_json = (cfg.get("credentials_json") or "").strip()
    if not sheet_id or not creds_json:
        return None, "spreadsheet_id / credentials_json missing"

    cols, rows = parse_logger_csv(csv_text)
    if not cols or not rows:
        return None, "no rows"

    try:
        gc = _client(creds_json)
    except Exception as e:
        return False, str(e)

    try:
        sh = gc.open_by_key(sheet_id)
    except Exception as e:
        return False, "open spreadsheet failed: %s" % e

    try:
        ws = sh.worksheet(sheet_name)
    except Exception:
        try:
            ws = sh.add_worksheet(title=sheet_name, rows=max(100, len(rows) + 10), cols=max(10, len(cols) + 1))
        except Exception as e:
            return False, "open/create worksheet failed: %s" % e

    header = [c[0] for c in cols]
    values = []
    for row in rows:
        out = []
        for i, _ in enumerate(cols):
            v = row[i] if i < len(row) else None
            out.append("" if v is None else v)
        values.append(out)

    try:
        existing = ws.row_values(1) if ws.row_count > 0 else []
        if not existing:
            ws.append_row(header, value_input_option="RAW")
        # If header exists but different, just append data rows; don't overwrite.
        ws.append_rows(values, value_input_option="RAW")
    except Exception as e:
        return False, "append failed: %s" % e

    return True, "%d row(s) appended to %s" % (len(values), sheet_name)
