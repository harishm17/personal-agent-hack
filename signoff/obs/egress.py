"""The outbound ledger: one row for everything that leaves this process (stores, model providers, other services).

`record(recipient, purpose, payload, fact_classes=None)` never raises and never blocks. A row keeps who, why, how many
bytes, the payload's SHA-256 and the fact classes it carries; never the payload itself. The guard is code, not a model:
it looks in the serialised payload for the sheet's sealed values (an issuer limit value with its unit, a shopper
measurement with its unit, a person's name). For a payload to a store any such hit is listed in `sealed_hits`, and the
store client refuses to send it. Rows are kept in memory and appended to data/egress/ledger.jsonl.

Import note: `signoff.obs.egress` is the function (`obs.egress(...)`); this module is reached as
`from signoff.obs.egress import record, rows, summary`.
"""
import datetime
import hashlib
import json
import os
import pathlib
import re
import threading

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
LEDGER = ROOT / "data" / "egress" / "ledger.jsonl"
CLASSES = {"limit", "home_measurement", "person", "order", "store_text", "product", "price", "none"}
MODELS = {"anthropic", "sie", "arcee", "openai", "claude"}
OLD_KINDS = {"sponsor service": "service"}  # the name this kind had in rows saved before December 2026
UNITS = {"lb": r"(?:lbs?\.?|pounds?)", "in": r"(?:in\b\.?|inch(?:es)?\b|\"|”|″)",
         "gpf": r"(?:gpf\b|gallons? per flush)", "gpm": r"(?:gpm\b|gallons? per minute)"}
_lock = threading.Lock()
_rows: list = []
_loaded = False


def _active_sheet() -> tuple[str, dict | None]:
    """(id, sheet) of the sheet on the table: the engine's own copy (its limits may have moved), else the file on disk."""
    try:
        from signoff.store import sheetctx
        sid = sheetctx.active_id()
        return sid, sheetctx.sheet(sid)
    except Exception:  # noqa: BLE001
        return os.environ.get("SIGNOFF_SHEET") or "unknown", None


def _sheet_values() -> dict:
    """Sealed values of the active sheet: issuer limit values with units, the shopper's measurements with units, the names."""
    limits, facts, people, stores = set(), set(), set(), set()
    units = {}
    _, sh = _active_sheet()
    if sh:
        units = sh.get("units") or {}  # the sheet's own spellings of each unit ("count": ct, pack, crayons...)
        stores.update(sh.get("stores", []))
        for who in ("issuer", "shopper"):
            if sh.get(who, {}).get("name"):
                people.add(sh[who]["name"])
        for f in sh.get("shopper_facts", []):
            facts.add((float(f["value"]), f.get("unit", "")))
        for line in sh.get("lines", []):
            for lim in line.get("limits", []):
                b = lim.get("bound", {})
                if b.get("source") == "issuer":
                    limits.add((float(b["value"]), lim.get("unit", "")))
    return {"limits": limits, "facts": facts, "people": people, "stores": stores, "units": units}


def _num_pattern(v: float) -> str:
    whole = int(v) if float(v).is_integer() else None
    return (rf"{whole}(?:\.0+)?" if whole is not None else re.escape(repr(v))).join(["(?<![\\d.])", "(?!\\d)"])


def detect(text: str, sealed: dict | None = None) -> list[dict]:
    """Sealed values found in `text`: [{"class": limit|home_measurement|person, "match": "300 lb"}]."""
    sealed = sealed or _sheet_values()
    hits = []

    def scan(pairs, cls):
        for v, unit in pairs:
            aliases = [re.escape(a) for a in (sealed.get("units") or {}).get(unit, [])]
            alt = "|".join(aliases)
            forward = [UNITS[unit]] if UNITS.get(unit) else []
            if alt:
                forward.append(r"(?:" + alt + r")\b")
            if not forward:
                continue
            n = _num_pattern(v)
            found = any(re.search(n + r"\s*-?\s*" + u, text, re.I) for u in forward)
            if not found and alt:  # "crayons 24": the unit's own word before the number
                found = bool(re.search(r"\b(?:" + alt + r")\b[\s:=-]{0,3}" + n, text, re.I))
            if found:
                hits.append({"class": cls, "match": ("%g %s" % (v, unit))})  # one canonical hit per value, however it is spelled

    scan(sealed["limits"], "limit")
    scan(sealed["facts"], "home_measurement")
    for name in sealed["people"]:
        for m in re.finditer(rf"\b{re.escape(name)}\b", text):
            hits.append({"class": "person", "match": m.group(0)})
    seen, out = set(), []
    for h in hits:
        k = (h["class"], h["match"].lower())
        if k not in seen:
            seen.add(k)
            out.append(h)
    return out


def kind_of(recipient: str, sealed: dict | None = None) -> str:
    r = recipient.lower()
    if r.split(":")[0] in MODELS:
        return "model"
    if (sealed or _sheet_values())["stores"] & {recipient} or re.search(r"\.(com|co|net|org)$", r):
        return "store"
    return "service"


def _load() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    try:
        if LEDGER.exists():
            for line in LEDGER.read_text().splitlines():
                if line.strip():
                    row = json.loads(line)
                    row["kind"] = OLD_KINDS.get(row.get("kind"), row.get("kind"))
                    _rows.append(row)
    except Exception:  # noqa: BLE001
        pass


def _next_n() -> int:
    """The next row number: one more than the last row of the saved log (several processes write the same file), else of memory."""
    try:
        if LEDGER.exists():
            with LEDGER.open("rb") as f:
                f.seek(0, 2)
                size = f.tell()
                f.seek(max(0, size - 4096))
                tail = f.read().decode(errors="ignore").splitlines()
            for line in reversed(tail):
                if line.strip():
                    return int(json.loads(line)["n"]) + 1
    except Exception:  # noqa: BLE001
        pass
    return (_rows[-1]["n"] + 1) if _rows else 1


def record(recipient: str, purpose: str, payload=None, fact_classes=None, kind: str | None = None,
           block_on_hit: bool = False, mask: list | None = None) -> dict:
    """Add one row and return it (`sealed_hits` empty means clean). Never raises. With block_on_hit, a store payload with a
    sealed value is marked `blocked: true` and the caller must not send it."""
    try:
        text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, default=str, sort_keys=True)
        raw = text.encode()
        sealed = _sheet_values()
        k = kind or kind_of(recipient, sealed)
        seen_text = text
        for m in mask or []:  # the store's own words in the payload (a product title) are not ours to seal
            if m:
                seen_text = seen_text.replace(m, " ")
        found = detect(seen_text, sealed)
        declared = sorted(c for c in (fact_classes or []) if c in CLASSES)
        classes = sorted(set(declared) | {h["class"] for h in found}) or ["none"]
        row = {"sheet": _active_sheet()[0], "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "recipient": recipient,
               "kind": k, "purpose": purpose, "bytes": len(raw), "payload_sha256": hashlib.sha256(raw).hexdigest(),
               "fact_classes": classes, "declared_classes": declared or ["none"],
               "sealed_hits": found if k == "store" else [],
               "sealed_found_in_payload": [h["class"] + ": " + h["match"] for h in found]}
        if block_on_hit and row["sealed_hits"]:
            row["blocked"] = True
        with _lock:
            _load()
            row["n"] = _next_n()
            _rows.append(row)
            del _rows[:-5000]
            try:
                LEDGER.parent.mkdir(parents=True, exist_ok=True)
                with LEDGER.open("a") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
            except Exception:  # noqa: BLE001
                pass
        return row
    except Exception:  # noqa: BLE001
        return {"sealed_hits": [], "error": True}


def rows(sheet: str | None = None) -> list[dict]:
    """The saved log (the file is the source of truth, so a restart loses nothing), oldest first. `sheet`: only that sheet's
    rows (rows written before the sheet field existed belong to sheet1); None: the active sheet; "all": everything."""
    with _lock:
        out = []
        try:
            if LEDGER.exists():
                for line in LEDGER.read_text().splitlines()[-20000:]:
                    if line.strip():
                        out.append(json.loads(line))
        except Exception:  # noqa: BLE001
            out = list(_rows)
        if not out:
            out = list(_rows)
    want = sheet or _active_sheet()[0]
    return out if want == "all" else [dict(r) for r in out if r.get("sheet", "sheet1") == want]


def summary(rs: list[dict] | None = None) -> dict:
    rs = rs if rs is not None else rows()
    to_stores = [r for r in rs if r["kind"] == "store"]

    def n(cls):
        return sum(1 for r in to_stores if any(h["class"] == cls for h in r["sealed_hits"]))

    by: dict = {}
    for r in rs:
        by[r["recipient"]] = by.get(r["recipient"], 0) + 1
    return {"messages": len(rs), "by_recipient": dict(sorted(by.items(), key=lambda kv: -kv[1])),
            "by_kind": {k: sum(1 for r in rs if r["kind"] == k) for k in ("store", "model", "service")},
            "to_stores": len(to_stores), "limits_in_store_messages": n("limit"),
            "home_measurements_in_store_messages": n("home_measurement"), "people_in_store_messages": n("person"),
            "blocked": sum(1 for r in rs if r.get("blocked")),
            "checked_by": "code: sealed limit and home values with their units and the sheet's names, searched in the serialised payload"}


def reset_for_tests() -> None:
    global _loaded
    with _lock:
        _rows.clear()
        _loaded = True
