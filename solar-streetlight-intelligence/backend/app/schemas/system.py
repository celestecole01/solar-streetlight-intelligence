from pydantic import BaseModel


class HealthOut(BaseModel):
    status: str
    version: str


class SystemStatusOut(BaseModel):
    version: str
    database_ok: bool
    wal_mode: bool
    foreign_keys: bool
    table_count: int
    host: str
    port: int


class CapabilityOut(BaseModel):
    name: str
    available: bool
    detail: str = ""
    optional: bool = True


class CapabilitiesOut(BaseModel):
    capabilities: list[CapabilityOut]
