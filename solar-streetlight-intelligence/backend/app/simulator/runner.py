"""Runs the Digital Twin in the background and ingests as data_source='virtual_twin'."""
import asyncio
import logging
import math
import time
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models import Streetlight
from app.services.ingestion import ingest_readings
from app.simulator.engine import PoleTwin, Profile, SimFleet

TICK_SIM_SEC = 60.0
log = logging.getLogger(__name__)


def reading_event(uid: str, r: dict, flag: str) -> dict:
    keys = ("sequence_no", "solar_w", "battery_v", "led_w", "led_pwm_pct", "led_state", "temp_c")
    return {"uid": uid, "data_source": "virtual_twin", "recorded_at": r["recorded_at"].isoformat(),
            "quality_flag": flag, **{k: r.get(k) for k in keys}}


class SimRunner:
    def __init__(self, session_factory, hub, seed: int = 42, n: int = 6):
        self.session_factory, self.hub, self.seed, self.n = session_factory, hub, seed, n
        self.fleet: SimFleet | None = None
        self.speed = 60
        self.running = False
        self.ticks = 0
        self._budget = 0.0
        self._task: asyncio.Task | None = None
        self.last_error: str | None = None
        self.error_count = 0

    def _ensure_fleet(self) -> SimFleet:
        if self.fleet is None:
            start = math.floor(time.time() / 60) * 60
            self.fleet = SimFleet(self.seed, self.n, start_epoch=start)
        return self.fleet

    def ensure_devices(self, db: Session) -> None:
        for pole in self._ensure_fleet().poles:
            p: Profile = pole.p
            if db.execute(select(Streetlight).where(Streetlight.uid == p.uid)).scalar_one_or_none() is None:
                db.add(Streetlight(uid=p.uid, display_name=f"Virtual {p.uid}", zone_name=p.zone, latitude=p.lat,
                                   longitude=p.lon, panel_rated_w=p.panel_rated_w,
                                   battery_chemistry=p.battery_chemistry, battery_nominal_v=p.battery_v,
                                   battery_nominal_ah=p.battery_ah, led_rated_w=p.led_rated_w))
        db.flush()

    def _advance(self, n_ticks: int) -> dict[str, list[dict]]:
        fleet = self._ensure_fleet()
        by_uid: dict[str, list[dict]] = {}
        for _ in range(n_ticks):
            for r in fleet.tick(TICK_SIM_SEC):
                by_uid.setdefault(r["uid"], []).append(r)
            self.ticks += 1
        return by_uid

    def _persist(self, db: Session, by_uid: dict[str, list[dict]]) -> dict:
        self.ensure_devices(db)
        total = {"accepted": 0, "duplicates": 0, "rejected": 0}
        events = []
        for uid, rows in by_uid.items():
            sl = db.execute(select(Streetlight).where(Streetlight.uid == uid)).scalar_one()
            res = ingest_readings(db, sl, rows, "virtual_twin")
            for k in total:
                total[k] += res[k]
            flags = {x["sequence_no"]: x.get("quality_flag", "valid") for x in res["results"]}
            events += [reading_event(uid, r, flags.get(r["sequence_no"], "valid")) for r in res["accepted_readings"]]
        db.commit()
        for e in events:
            self.hub.publish("reading", e, "virtual_twin")
        return total

    def step_once(self, db: Session, n_ticks: int = 1) -> dict:
        return self._persist(db, self._advance(n_ticks))

    def _work(self, n_ticks: int) -> None:
        by_uid = self._advance(n_ticks)               # physics advances exactly once; only the DB write is retried
        for attempt in range(4):
            try:
                with self.session_factory() as db:
                    self._persist(db, by_uid)          # ingestion is idempotent, so a retry cannot duplicate rows
                return
            except OperationalError:
                if attempt == 3:
                    raise
                time.sleep(0.25 * (attempt + 1))

    async def _loop(self) -> None:
        while self.running:
            await asyncio.sleep(1.0)
            self._budget += self.speed
            n = int(self._budget // TICK_SIM_SEC)
            if n:
                self._budget -= n * TICK_SIM_SEC
                try:
                    await asyncio.to_thread(self._work, min(n, 30))
                    self.last_error = None
                except Exception as exc:                # never let one bad tick kill the simulator task silently
                    self.last_error = f"{type(exc).__name__}: {exc}"
                    self.error_count += 1
                    log.exception("simulator tick failed")

    def start(self, speed: int | None = None) -> None:
        if speed is not None:
            self.set_speed(speed)
        if not self.running:
            self.running = True
            self._task = asyncio.get_running_loop().create_task(self._loop())

    def set_speed(self, speed: int) -> None:
        SimFleet.sim_seconds_per_wall_second(speed)       # validates 1/60/360
        self.speed = speed

    async def stop(self) -> None:
        self.running = False
        if self._task:
            await self._task
            self._task = None

    def status(self) -> dict:
        f = self.fleet
        return {"running": self.running, "speed": self.speed, "ticks": self.ticks, "data_source": "virtual_twin", "last_error": self.last_error, "error_count": self.error_count,
                "sim_time": datetime.fromtimestamp(f.t, tz=timezone.utc).isoformat() if f else None,
                "injected_faults": [{"uid": p.p.uid, "fault_type": x.fault_type, "severity": x.severity}
                                    for p in (f.poles if f else []) for x in p.faults],
                "note": "Injected faults are simulator ground truth, not detections."}
