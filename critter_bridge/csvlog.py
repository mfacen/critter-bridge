import csv
import io
import re


def safe_ident(name, fallback="t"):
    name = (name or "").strip()
    out = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if not out:
        out = fallback
    if out[0].isdigit():
        out = "_" + out
    return out


def parse_logger_csv(csv_text):
    """Parse logger CSV into (columns, rows).
    columns: [(name, is_time), ...] with unique names.
    rows: [ [value_or_None, ...], ... ] (first value is Time int).
    """
    if not csv_text or not csv_text.strip():
        return [], []

    reader = csv.reader(io.StringIO(csv_text))
    try:
        header = next(reader)
    except StopIteration:
        return [], []
    if not header:
        return [], []

    cols = []
    for i, h in enumerate(header):
        h = (h or "").strip()
        if i == 0:
            cols.append(("Time", True))
        else:
            cols.append((safe_ident(h, "c%d" % i), False))

    seen = {}
    uniq = []
    for name, is_time in cols:
        n = seen.get(name, 0)
        if n and not is_time:
            uniq.append(("%s_%d" % (name, n + 1), is_time))
        else:
            uniq.append((name, is_time))
        seen[name] = n + 1
    cols = uniq

    rows = []
    for row in reader:
        if not row or all((str(x).strip() == "") for x in row):
            continue
        vals = []
        for i, (name, is_time) in enumerate(cols):
            raw = row[i].strip() if i < len(row) and row[i] is not None else ""
            if is_time:
                try:
                    vals.append(int(float(raw))) if raw != "" else vals.append(None)
                except Exception:
                    vals.append(None)
            else:
                try:
                    vals.append(float(raw)) if raw != "" else vals.append(None)
                except Exception:
                    vals.append(None)
        if not vals or vals[0] is None:
            continue
        rows.append(vals)
    return cols, rows
