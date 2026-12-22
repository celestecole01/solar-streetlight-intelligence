from app.schemas.enums import DataSource, FaultType, QualityFlag, VerificationStatus


def test_spec_enum_values():
    assert {e.value for e in DataSource} == {"live_esp32", "virtual_twin", "csv_import", "sample_fixture"}
    assert {e.value for e in VerificationStatus} == {"verified", "user_confirmed", "inferred", "unavailable"}
    assert {e.value for e in QualityFlag} == {"valid", "suspect", "sensor_fault", "stale"}
    assert len(FaultType) == 7
