import pytest
from services.common.hazard_calculator import (
    haversine_distance_km,
    calculate_flight_phase,
    calculate_crosswind_kts,
    calculate_landing_hazard_index,
    is_emergency_squawk
)

def test_haversine_distance():
    # Distance between JFK (40.6413, -73.7781) and London Heathrow (51.4700, -0.4543)
    dist = haversine_distance_km(40.6413, -73.7781, 51.4700, -0.4543)
    assert 5500 < dist < 5600

def test_haversine_zero_distance():
    dist = haversine_distance_km(40.6413, -73.7781, 40.6413, -73.7781)
    assert dist == 0.0

def test_calculate_flight_phase():
    assert calculate_flight_phase(4.5) == "CLIMBING"
    assert calculate_flight_phase(-3.2) == "DESCENDING"
    assert calculate_flight_phase(0.5) == "CRUISING"
    assert calculate_flight_phase(None) == "CRUISING"

def test_crosswind_direct_headwind():
    # Runway 36 (360 deg) and wind from 360 deg -> 0 crosswind
    cw = calculate_crosswind_kts(20.0, 360.0, 360.0)
    assert cw == 0.0

def test_crosswind_pure_perpendicular():
    # Runway 36 (360 deg) and wind from 090 deg (90 deg angle) -> full crosswind
    cw = calculate_crosswind_kts(20.0, 90.0, 360.0)
    assert cw == 20.0

def test_landing_hazard_scoring():
    # Normal operations: low crosswind, clear visibility, level flight
    score, level = calculate_landing_hazard_index(5.0, 10.0, 0.0)
    assert score < 35.0
    assert level == "NORMAL"

    # Severe operations: 35 knot crosswind, 1 statute mile visibility, fast descent
    severe_score, severe_level = calculate_landing_hazard_index(35.0, 1.0, -10.0)
    assert severe_score >= 70.0
    assert severe_level == "SEVERE"

def test_is_emergency_squawk():
    assert is_emergency_squawk("7700") is True
    assert is_emergency_squawk("7600") is True
    assert is_emergency_squawk("7500") is True
    assert is_emergency_squawk("1200") is False
    assert is_emergency_squawk(None) is False
