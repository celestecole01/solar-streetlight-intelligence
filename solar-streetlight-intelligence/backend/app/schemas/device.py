from datetime import datetime
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class ReadingIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    boot_id: str = Field(min_length=1, max_length=64)
    sequence_no: int = Field(ge=0, le=2**31 - 1)
    recorded_at: AwareDatetime
    solar_v: float | None = None
    solar_i: float | None = None
    solar_w: float | None = None
    battery_v: float | None = None
    led_i: float | None = None
    led_w: float | None = None
    led_pwm_pct: float | None = None
    led_state: bool | None = None
    temp_c: float | None = None
    ambient_lux: float | None = None
    rssi_dbm: int | None = Field(default=None, ge=-200, le=50)


class IngestBatch(BaseModel):
    readings: list[ReadingIn] = Field(min_length=1)


class DeviceCreate(BaseModel):
    uid: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    display_name: str = Field(min_length=1, max_length=120)
    zone_name: str = Field(min_length=1, max_length=80)
    panel_rated_w: float = Field(gt=0, le=1000)
    battery_chemistry: str = Field(pattern="^(lead_acid|lifepo4)$")
    battery_nominal_v: float = Field(gt=0, le=60)
    battery_nominal_ah: float = Field(gt=0, le=1000)
    led_rated_w: float = Field(gt=0, le=500)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    criticality_score: float = Field(default=5.0, ge=0, le=10)


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    uid: str
    display_name: str
    zone_name: str
    panel_rated_w: float
    battery_chemistry: str
    status: str
    shadow_version: int
    latitude: float | None = None
    longitude: float | None = None
    created_at: datetime


class DeviceCreated(DeviceOut):
    api_key: str            # shown exactly once


class ShadowPatch(BaseModel):
    desired: dict


class ShadowReport(BaseModel):
    version: int = Field(ge=0)
    reported: dict


class SimStart(BaseModel):
    speed: int = 60


class FaultIn(BaseModel):
    uid: str
    fault_type: str
    severity: float = Field(default=0.5, ge=0, le=1)
    start_in_s: float = Field(default=0, ge=0)
    duration_s: float | None = Field(default=None, gt=0)
