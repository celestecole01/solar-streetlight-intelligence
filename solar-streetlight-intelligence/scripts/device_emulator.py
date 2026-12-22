"""Software stand-in for an ESP32 node: posts signed batches to a running backend as live_esp32.
It exercises the server path (auth, HMAC, idempotency, outage replay) WITHOUT hardware.
Anything it sends is labelled live_esp32 by the server, so use a throw-away database or a dedicated test device;
data from this script is NOT a hardware measurement."""
import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.security import hash_api_key, sign_body  # noqa: E402


def batch(boot_id: str, start_seq: int, n: int, t0: datetime) -> dict:
    return {"readings": [{
        "boot_id": boot_id, "sequence_no": start_seq + i, "recorded_at": (t0 + timedelta(seconds=60 * i)).isoformat(),
        "solar_v": 17.5, "solar_i": 0.4, "solar_w": 7.0, "battery_v": 12.6, "led_i": 0.0, "led_w": 0.0,
        "led_pwm_pct": 0.0, "led_state": False, "rssi_dbm": -60} for i in range(n)]}


def post(client, base, uid, key, payload, sign=True):
    raw = json.dumps(payload, separators=(",", ":")).encode()
    h = {"X-Device-UID": uid, "X-API-Key": key, "Content-Type": "application/json"}
    if sign:
        ts = int(time.time())
        h["X-SSI-Timestamp"] = str(ts)
        h["X-SSI-Signature"] = sign_body(hash_api_key(key), ts, raw)
    r = client.post(f"{base}/api/v1/ingest/readings", content=raw, headers=h)
    return r.status_code, r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--uid", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--scenario", choices=["steady", "outage-replay", "duplicate"], default="steady")
    a = ap.parse_args()
    boot = f"emu{int(time.time())}"
    now = datetime.now(timezone.utc).replace(microsecond=0)
    with httpx.Client(timeout=10) as c:
        if a.scenario == "steady":
            print(post(c, a.base, a.uid, a.key, batch(boot, 0, 5, now - timedelta(minutes=5))))
        elif a.scenario == "duplicate":
            p = batch(boot, 0, 5, now - timedelta(minutes=5))
            print("first ", post(c, a.base, a.uid, a.key, p)[1]["accepted"])
            print("second", post(c, a.base, a.uid, a.key, p)[1]["duplicates"], "duplicates expected: 5")
        else:
            print("live ", post(c, a.base, a.uid, a.key, batch(boot, 0, 3, now - timedelta(minutes=30))))
            print("replay", post(c, a.base, a.uid, a.key, batch(boot, 3, 20, now - timedelta(minutes=27))))


if __name__ == "__main__":
    main()
