import pytest
from datetime import datetime
from services.common.models import FlightTelemetryRecord

def test_telemetry_schema_integrity():
    now = datetime.utcnow()
    rec1 = FlightTelemetryRecord(
        icao24="a101bc",
        callsign="AAL100",
        source="test",
        recorded_at=now
    )
    assert rec1.icao24 == "a101bc"
    assert rec1.recorded_at == now

    # Verify model serialization
    dumped = rec1.model_dump()
    assert dumped["icao24"] == "a101bc"
    assert dumped["flight_phase"] == "CRUISING"
