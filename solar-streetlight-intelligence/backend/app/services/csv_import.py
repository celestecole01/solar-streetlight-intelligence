"""CSV telemetry parser (pure). A CSV can never claim live_esp32 or virtual_twin provenance."""
import csv
import hashlib
import io
from dataclasses import dataclass, field

from app.services.readings import NUMERIC, normalize_reading

MAX_ERRORS = 50


@dataclass
class ParsedCsv:
    rows: dict = field(default_factory=dict)      # uid -> list[normalized reading dicts]
    errors: list = field(default_factory=list)    # (line_number, message)
    total_lines: int = 0
    source: str = "csv_import"

    @property
    def row_count(self) -> int:
        return sum(len(v) for v in self.rows.values())


def _bool(v: str):
    s = (v or "").strip().lower()
    return True if s in ("1", "true", "yes") else False if s in ("0", "false", "no") else None


def parse_csv(text: str, default_uid: str | None = None, max_rows: int = 250_000) -> ParsedCsv:
    out = ParsedCsv()
    reader = csv.DictReader(io.StringIO(text))
    cols = set(reader.fieldnames or [])
    uid_col = "streetlight_uid" if "streetlight_uid" in cols else ("uid" if "uid" in cols else None)
    if "recorded_at" not in cols:
        out.errors.append((1, "missing required column: recorded_at"))
        return out
    if uid_col is None and not default_uid:
        out.errors.append((1, "missing streetlight_uid column and no default device supplied"))
        return out
    file_hash = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:8]
    sources = set()
    for i, rec in enumerate(reader, start=2):
        out.total_lines += 1
        if out.total_lines > max_rows:
            out.errors.append((i, f"row limit {max_rows} exceeded; remaining rows ignored"))
            break
        try:
            raw = {"recorded_at": rec.get("recorded_at"), "boot_id": rec.get("boot_id") or f"csv-{file_hash}",
                   "sequence_no": int(rec["sequence_no"]) if rec.get("sequence_no") not in (None, "") else i - 2,
                   "led_state": _bool(rec.get("led_state")),
                   "rssi_dbm": int(rec["rssi_dbm"]) if rec.get("rssi_dbm") not in (None, "") else None}
            for k in NUMERIC:
                v = rec.get(k)
                raw[k] = float(v) if v not in (None, "") else None
            r = normalize_reading(raw)
            uid = (rec.get(uid_col) if uid_col else None) or default_uid
            if not uid:
                raise ValueError("no device uid")
            sources.add((rec.get("data_source") or "").strip())
            out.rows.setdefault(uid.strip(), []).append(r)
        except (ValueError, TypeError, KeyError) as e:
            if len(out.errors) < MAX_ERRORS:
                out.errors.append((i, str(e)))
    # Provenance rule: only an explicit sample_fixture label is preserved; everything else is csv_import.
    out.source = "sample_fixture" if sources == {"sample_fixture"} else "csv_import"
    return out
