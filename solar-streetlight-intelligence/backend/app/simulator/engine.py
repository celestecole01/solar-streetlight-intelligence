"""Physics-based Digital Twin (spec 5.5-5.11). Pure Python, deterministic given a seed.

Simplifications (documented, not hidden):
- Clear-sky Haurwitz GHI with an AR(1) cloud factor; crude plane-of-array scaling.
- Linear open-circuit-voltage vs SoC per chemistry plus an ohmic internal-resistance term.
- No Peukert effect, no temperature effect on capacity, fixed charge efficiency.
The twin knows its true SoC internally (truth()); that is NEVER copied into readings.
All readings are labelled data_source="virtual_twin".
"""
import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.services.clearsky import clear_sky_ghi, plane_of_array_estimate, solar_position

FAULT_TYPES = ("panel_soiling", "partial_shading", "battery_sulfation_aging", "led_open_circuit",
               "parasitic_drain", "sensor_freeze", "comms_blackout_burst")
CHEMISTRY = {"lead_acid": (11.8, 12.8, 0.05), "lifepo4": (12.0, 13.3, 0.03)}  # ocv_empty, ocv_full, r_int ohm
CHARGE_EFF = 0.9
SYSTEM_LOSS = 0.9


@dataclass
class Fault:
    fault_type: str
    severity: float = 0.5          # 0..1
    start_s: float = 0.0
    end_s: float | None = None

    def active(self, t: float) -> bool:
        return t >= self.start_s and (self.end_s is None or t < self.end_s)


@dataclass
class Profile:
    uid: str
    zone: str
    lat: float = 9.97
    lon: float = 76.28
    panel_rated_w: float = 20.0
    tilt_deg: float = 10.0
    panel_azimuth_deg: float = 180.0
    battery_chemistry: str = "lead_acid"
    battery_v: float = 12.0
    battery_ah: float = 7.0
    led_rated_w: float = 5.0
    base_soiling: float = 0.98


class PoleTwin:
    def __init__(self, profile: Profile, seed: int, index: int = 0, start_soc: float = 0.8):
        self.p = profile
        self.rng = random.Random(seed * 1000 + index)
        self.soc = start_soc
        self.cloud = 0.85
        self.led_on = False
        self.seq = 0
        self.boot_id = f"twin-{seed}-{index}"
        self.faults: list[Fault] = []
        self.buffer: list[dict] = []
        self._frozen: dict | None = None
        self.schedule: list[dict] | None = None   # [{"start_h":18,"end_h":22,"pwm":100}], local hours

    def _fault(self, name: str, t: float) -> Fault | None:
        for f in self.faults:
            if f.fault_type == name and f.active(t):
                return f
        return None

    def _scheduled_pwm(self, local_hour: float) -> float:
        if not self.schedule:
            return 100.0
        for s in self.schedule:
            a, b = s["start_h"], s["end_h"]
            if (a <= local_hour < b) if a < b else (local_hour >= a or local_hour < b):
                return float(s["pwm"])
        return 0.0

    def truth(self) -> dict:
        return {"soc": self.soc, "cloud": self.cloud}

    def step(self, t: float, dt: float) -> list[dict]:
        """Advance physics by dt seconds ending at epoch time t; return readings delivered now (maybe 0 or many)."""
        when = datetime.fromtimestamp(t, tz=timezone.utc)
        el, az = solar_position(self.p.lat, self.p.lon, when)
        self.cloud = max(0.25, min(1.0, self.cloud + 0.05 * (0.85 - self.cloud) * (dt / 60)
                                    + self.rng.gauss(0, 0.02) * math.sqrt(dt / 60)))
        ghi = clear_sky_ghi(el) * self.cloud
        poa = plane_of_array_estimate(ghi, el, az, self.p.tilt_deg, self.p.panel_azimuth_deg)
        local_hour = ((t / 3600) + 5.5) % 24
        ambient = 27 + 5 * math.sin(math.pi * (local_hour - 8) / 12) if 8 <= local_hour <= 20 else 25.0
        cell = ambient + 25 * poa / 1000
        temp_factor = 1 - 0.004 * (cell - 25)

        derate = self.p.base_soiling
        f = self._fault("panel_soiling", t)
        if f:
            derate *= 1 - 0.5 * f.severity
        f = self._fault("partial_shading", t)
        if f:
            derate *= 1 - 0.8 * f.severity
        solar_w = min(self.p.panel_rated_w * 1.1,
                      self.p.panel_rated_w * poa / 1000 * temp_factor * derate * SYSTEM_LOSS)
        solar_v = 18.0 * (0.6 + 0.4 * min(1.0, poa / 200)) if solar_w > 0.05 else 0.0
        solar_i = solar_w / solar_v if solar_v else 0.0

        if el < -3:
            self.led_on = True
        elif el > 0:
            self.led_on = False
        pwm = self._scheduled_pwm(local_hour) if self.led_on else 0.0
        led_w_true = self.p.led_rated_w * pwm / 100
        led_open = self._fault("led_open_circuit", t)
        led_w_meas = 0.0 if (led_open and led_open.severity > 0) else led_w_true
        parasitic = 0.0
        f = self._fault("parasitic_drain", t)
        if f:
            parasitic = 0.5 + 2.0 * f.severity   # unmetered standby load (W)

        e0, e1, r0 = CHEMISTRY.get(self.p.battery_chemistry, CHEMISTRY["lead_acid"])
        r_int, cap_factor = r0, 1.0
        f = self._fault("battery_sulfation_aging", t)
        if f:
            r_int *= 1 + 4 * f.severity
            cap_factor = 1 - 0.4 * f.severity
        cap_wh = self.p.battery_v * self.p.battery_ah * cap_factor
        net_wh = (solar_w * CHARGE_EFF - led_w_meas - parasitic) * dt / 3600
        self.soc = max(0.0, min(1.0, self.soc + net_wh / cap_wh))
        ocv = e0 + (e1 - e0) * self.soc
        i_chg = solar_w / self.p.battery_v
        i_load = (led_w_meas + parasitic) / self.p.battery_v
        batt_v = ocv + r_int * (i_chg - i_load) + self.rng.gauss(0, 0.01)

        reading = {
            "uid": self.p.uid, "boot_id": self.boot_id, "sequence_no": self.seq, "t": t,
            "recorded_at": when.isoformat(), "solar_v": round(solar_v, 3), "solar_i": round(solar_i, 4),
            "solar_w": round(solar_w, 3), "battery_v": round(batt_v, 3),
            "led_i": round(led_w_meas / self.p.battery_v, 4), "led_w": round(led_w_meas, 3),
            "led_pwm_pct": pwm, "led_state": self.led_on, "temp_c": round(ambient + self.rng.gauss(0, 0.1), 2),
            "ambient_lux": round(ghi * 120, 1), "data_source": "virtual_twin",
            "verification_status": "unavailable", "quality_flag": "valid",
        }
        self.seq += 1
        freeze = self._fault("sensor_freeze", t)
        if freeze:
            if self._frozen is None:
                self._frozen = {k: reading[k] for k in ("solar_v", "solar_i", "solar_w", "battery_v", "led_i", "led_w")}
            reading.update(self._frozen)
        else:
            self._frozen = None
        self.buffer.append(reading)
        if self._fault("comms_blackout_burst", t):
            return []                              # device keeps buffering locally
        out, self.buffer = self.buffer, []
        return out                                 # includes replay of buffered readings after reconnect


class SimFleet:
    ZONES = ["Campus-North", "Campus-North", "Campus-East", "Campus-East", "Campus-South", "Campus-South"]

    def __init__(self, seed: int = 42, n: int = 6, start_epoch: float | None = None,
                 profiles: list[Profile] | None = None):
        self.seed = seed
        self.t = start_epoch if start_epoch is not None else datetime(2026, 6, 21, 0, 0, tzinfo=timezone.utc).timestamp()
        profiles = profiles or [Profile(uid=f"TWIN-{i+1:02d}", zone=self.ZONES[i % len(self.ZONES)],
                                        lat=9.97 + 0.0005 * i, lon=76.28 + 0.0005 * i) for i in range(n)]
        self.poles = [PoleTwin(p, seed, i) for i, p in enumerate(profiles)]
        self.t0 = self.t

    def _pole(self, uid: str) -> PoleTwin:
        for p in self.poles:
            if p.p.uid == uid:
                return p
        raise KeyError(uid)

    def inject_fault(self, uid: str, fault_type: str, severity: float = 0.5,
                     start_in_s: float = 0.0, duration_s: float | None = None) -> Fault:
        if fault_type not in FAULT_TYPES:
            raise ValueError(f"unknown fault type {fault_type!r}")
        if not 0 <= severity <= 1:
            raise ValueError("severity must be within [0, 1]")
        start = self.t + start_in_s
        f = Fault(fault_type, severity, start, None if duration_s is None else start + duration_s)
        self._pole(uid).faults.append(f)
        return f

    def clear_faults(self, uid: str | None = None, fault_type: str | None = None) -> int:
        n = 0
        for p in self.poles:
            if uid and p.p.uid != uid:
                continue
            keep = [f for f in p.faults if fault_type and f.fault_type != fault_type]
            n += len(p.faults) - len(keep)
            p.faults = keep
        return n

    def tick(self, dt: float = 60.0) -> list[dict]:
        self.t += dt
        out: list[dict] = []
        for p in self.poles:
            out.extend(p.step(self.t, dt))
        return out

    @staticmethod
    def sim_seconds_per_wall_second(speed: int) -> int:
        if speed not in (1, 60, 360):
            raise ValueError("speed must be 1, 60 or 360")
        return speed
