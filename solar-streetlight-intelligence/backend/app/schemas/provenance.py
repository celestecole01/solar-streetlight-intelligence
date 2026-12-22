from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field
from .enums import DataSource, VerificationStatus


class Provenance(BaseModel):
    """Contract attached to every analytical result (spec 2.2)."""
    data_source: DataSource
    acquisition_method: str
    observed_at: datetime
    ingested_at: datetime | None = None
    verification_status: VerificationStatus = VerificationStatus.unavailable
    evidence: dict[str, Any] = Field(default_factory=dict)
    confidence: float | None = Field(default=None, ge=0, le=1)
    limitations: list[str] = Field(default_factory=list)
    calculation_version: str | None = None

    @property
    def is_physical_measurement(self) -> bool:
        return self.data_source == DataSource.live_esp32 and \
            self.verification_status == VerificationStatus.verified
