"""Deterministic sample-fixture generator (stdlib only). All rows are labelled sample_fixture.
Simplified model: clear-sky-ish solar from solar elevation, linear-ish battery voltage vs SoC.
These are NOT physical measurements and NOT validated battery models."""
import argparse, csv, math, random, struct
from datetime import datetime, timedelta, timezone
from pathlib import Path

LAT, LON, TZ_OFFSET_H = 9.97, 76.28, 5.5   # Kochi area, IST
PANEL_W, LED_W, BATT_V, BATT_AH = 20.0, 5.0, 12.8, 7.0
FIELDS = ["streetlight_uid", "boot_id", "sequence_no", "recorded_at", "solar_v", "solar_i", "solar_w",
          "battery_v", "led_i", "led_w", "led_pwm_pct", "led_state", "temp_c", "ambient_lux",
          "data_source", "verification_status"]


def solar_elevation_deg(t: datetime) -> float:
    n = t.timetuple().tm_yday
    decl = math.radians(23.44) * math.sin(2 * math.pi * (284 + n) / 365)
    local = (t.hour + t.minute / 60 + TZ_OFFSET_H) % 24 + (LON - 15 * TZ_OFFSET_H) / 15
    ha = math.radians(15 * (local - 12))
    lat = math.radians(LAT)
    s = math.sin(lat) * math.sin(decl) + math.cos(lat) * math.cos(decl) * math.cos(ha)
    return math.degrees(math.asin(max(-1, min(1, s))))


def generate_fleet_rows(seed=42, hours=24, poles=6, step_s=60, start=None, soiling_pole=None,
                        soiling_factor=0.6, battery_pole=None, blackout=None):
    rng = random.Random(seed)
    start = start or datetime(2026, 1, 15, 0, 0, tzinfo=timezone.utc)
    rows = []
    for p in range(1, poles + 1):
        soc = 0.8
        derate = soiling_factor if p == soiling_pole else 1.0
        r_int = 0.25 if p == battery_pole else 0.05
        for k in range(int(hours * 3600 / step_s)):
            t = start + timedelta(seconds=k * step_s)
            if blackout and p == blackout[0] and blackout[1] <= k < blackout[2]:
                continue  # communication gap: rows simply missing
            el = solar_elevation_deg(t)
            irr = max(0.0, math.sin(math.radians(el))) ** 1.2 if el > 0 else 0.0
            cloud = 1 - 0.3 * rng.random()
            solar_w = min(PANEL_W * 1.05, PANEL_W * 0.8 * irr * cloud * derate)
            night = el < -3
            pwm = 100.0 if night else 0.0
            led_w = LED_W * pwm / 100
            net_wh = (solar_w * 0.9 - led_w) * step_s / 3600
            soc = max(0.05, min(1.0, soc + net_wh / (BATT_V * BATT_AH)))
            ocv = 11.8 + 1.6 * soc
            batt_v = ocv - (led_w / BATT_V) * r_int + rng.gauss(0, 0.01) + (0.3 if solar_w > 1 else 0)
            solar_v = 18.0 if solar_w > 0.5 else 0.0
            rows.append(dict(
                streetlight_uid=f"SAMPLE-P{p}", boot_id="sample-boot-1", sequence_no=k,
                recorded_at=t.isoformat(), solar_v=round(solar_v, 3),
                solar_i=round(solar_w / solar_v, 4) if solar_v else 0.0, solar_w=round(solar_w, 3),
                battery_v=round(batt_v, 3), led_i=round(led_w / BATT_V, 4), led_w=round(led_w, 3),
                led_pwm_pct=pwm, led_state=night, temp_c=round(27 + 6 * irr + rng.gauss(0, 0.2), 2),
                ambient_lux=round(irr * 80000 * cloud, 1), data_source="sample_fixture",
                verification_status="unavailable"))
    return rows


def write_csv(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS); w.writeheader(); w.writerows(rows)


def minimal_elf() -> bytes:
    """Tiny valid ELF32 LE header, machine=Xtensa (94), no sections. Not executable firmware."""
    ehdr = b"\x7fELF" + bytes([1, 1, 1, 0]) + bytes(8)
    ehdr += struct.pack("<HHIIIIIHHHHHH", 2, 94, 1, 0x40080000, 52, 0, 0, 52, 32, 0, 40, 0, 0)
    return ehdr + b"SSI sample image - not real firmware\x00ESP-IDF v5.1 (sample marker)\x00"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "sample_data"))
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args(); out = Path(a.out)
    write_csv(out / "normal_fleet.csv", generate_fleet_rows(a.seed))
    write_csv(out / "soiling_incident.csv", generate_fleet_rows(a.seed, soiling_pole=3, soiling_factor=0.55))
    write_csv(out / "battery_incident.csv", generate_fleet_rows(a.seed, battery_pole=2))
    write_csv(out / "communication_failure.csv", generate_fleet_rows(a.seed, blackout=(4, 400, 700)))
    (out / "sample_esp32.elf").write_bytes(minimal_elf())
    print(f"sample fixtures written to {out}")


if __name__ == "__main__":
    main()
