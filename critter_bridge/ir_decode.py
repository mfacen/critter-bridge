"""Decode IR RAW timing strings into slot-ready protocol codes.

Uses IRremoteESP8266's mode2_decode tool when available (full protocol support),
falls back to lightweight Python decoders for NEC/ELECTRA_AC.

Input:  RAW:38000[,repeat],us,us,...
Output: {"ok", "code", "protocol", "hz"}
  code is slot-ready for Firefly IrTxPanel: NEC:..., ELECTRA:..., or RAW:...
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess


_TOOL_NAMES = ("mode2_decode", "mode2_decode.exe")


def _find_tool():
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, "..", "tools", "mode2_decode"),
        os.path.join(here, "tools", "mode2_decode"),
        shutil.which("mode2_decode") or "",
    ]
    for p in candidates:
        if p and os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


def _parse_raw(raw: str):
    if not raw:
        return 38000, []
    s = raw.strip()
    m = re.match(r'^RAW:(\d+),(.*)$', s, re.I | re.S)
    if not m:
        return 38000, []
    hz = int(m.group(1) or 38000)
    vals = []
    for part in m.group(2).split(','):
        part = part.strip()
        if not part:
            continue
        try:
            vals.append(int(float(part)))
        except ValueError:
            pass
    if len(vals) >= 2 and 1 <= vals[0] <= 20 and vals[1] > 50:
        vals = vals[1:]
    return hz, vals


def _match(val, expected, tol=None):
    if tol is None:
        tol = max(150, expected // 4)
    return abs(val - expected) <= tol


def _decode_nec(us):
    if len(us) < 67:
        return None
    if not (_match(us[0], 9000, 2000) and _match(us[1], 4500, 1000)):
        return None
    wire = 0
    for i in range(32):
        mi = 2 + i * 2
        si = mi + 1
        if si >= len(us):
            return None
        if not _match(us[mi], 560, 200):
            return None
        if _match(us[si], 1690, 350):
            bit = 1
        elif _match(us[si], 560, 200):
            bit = 0
        else:
            return None
        wire = (wire << 1) | bit
    lsb_val = 0
    for i in range(32):
        bit = (wire >> (31 - i)) & 1
        lsb_val |= bit << i
    return "NEC:%08X:32" % (lsb_val & 0xFFFFFFFF)


def _decode_electra_ac(us):
    if len(us) < 211:
        return None
    if not (_match(us[0], 9000, 2000) and _match(us[1], 4500, 1000)):
        return None
    bits = []
    for i in range(104):
        mi = 2 + i * 2
        si = mi + 1
        if si >= len(us):
            return None
        if not _match(us[mi], 600, 250):
            return None
        if _match(us[si], 1700, 400):
            bits.append(1)
        elif _match(us[si], 600, 250):
            bits.append(0)
        else:
            return None
    out = bytearray(13)
    for i, b in enumerate(bits):
        if b:
            out[i // 8] |= (1 << (7 - (i % 8)))
    return "ELECTRA:" + out.hex().upper()


def _raw_to_mode2(us):
    # IRremoteESP8266 mark/space pairs starting with mark
    lines = []
    for i, v in enumerate(us):
        t = "pulse" if i % 2 == 0 else "space"
        lines.append("%s %d" % (t, int(v)))
    if lines:
        # ensure a trailing long gap so mode2_decode finalizes
        lines.append("space 30000")
    return "\n".join(lines) + "\n"


def _slot_from_mode2_output(text: str, raw: str):
    # Parse mode2_decode output: "Code type ... (NAME)", "Code bits N",
    # "State value 0x..." or "Code value 0x..."
    proto = ""
    bits = 0
    state_hex = ""
    value_hex = ""
    for line in text.splitlines():
        line = line.strip()
        m = re.search(r'Code type\s+\d+\s+\(([^)]+)\)', line)
        if m:
            proto = m.group(1).strip().upper()
        m = re.match(r'Code bits\s+(\d+)', line)
        if m:
            bits = int(m.group(1))
        m = re.match(r'State value\s+0x([0-9A-Fa-f]+)', line)
        if m:
            state_hex = m.group(1).upper()
        m = re.match(r'Code value\s+0x([0-9A-Fa-f]+)', line)
        if m:
            value_hex = m.group(1).upper()

    if not proto or proto == "UNKNOWN":
        return None, proto

    # Map to Firefly IrTxPanel slot formats
    if proto in ("ELECTRA_AC", "ELECTRA") and state_hex:
        return "ELECTRA:" + state_hex, proto
    if proto in ("NEC", "NEC_LIKE", "NEC2") and value_hex:
        if bits <= 0:
            bits = 32
        return "NEC:%s:%d" % (value_hex.zfill(8)[-8:], bits), proto

    # Other protocols: decoded but not directly sendable by IrTxPanel named format.
    # Return RAW so it's slot-ready; include protocol in response.
    return None, proto


def _decode_with_tool(raw: str, us):
    tool = _find_tool()
    if not tool:
        return None
    inp = _raw_to_mode2(us)
    try:
        p = subprocess.run(
            [tool, "-raw"],
            input=inp,
            text=True,
            capture_output=True,
            timeout=5,
        )
        out = (p.stdout or "") + "\n" + (p.stderr or "")
    except Exception:
        return None
    code, proto = _slot_from_mode2_output(out, raw)
    return {"code": code, "protocol": proto, "tool": True}


def decode_slot_code(raw: str) -> dict:
    hz, us = _parse_raw(raw)
    if len(us) < 20:
        return {"ok": False, "error": "no capture", "code": raw or "", "protocol": ""}

    # Prefer full open-source decoder (IRremoteESP8266 mode2_decode)
    tool_result = _decode_with_tool(raw, us)
    if tool_result:
        proto = tool_result.get("protocol") or ""
        code = tool_result.get("code")
        if code:
            return {"ok": True, "code": code, "protocol": proto, "hz": hz}
        if proto and proto != "UNKNOWN":
            # Decoded, but no slot-ready named format in Firefly yet -> RAW fallback
            return {"ok": True, "code": raw.strip(), "protocol": proto, "hz": hz, "slot_ready": "RAW"}

    # Fallback lightweight Python decoders
    code = _decode_electra_ac(us)
    if code:
        return {"ok": True, "code": code, "protocol": "ELECTRA_AC", "hz": hz}
    code = _decode_nec(us)
    if code:
        return {"ok": True, "code": code, "protocol": "NEC", "hz": hz}

    return {"ok": True, "code": raw.strip(), "protocol": "RAW", "hz": hz}
