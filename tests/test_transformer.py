import pytest
from datetime import datetime
from services.common.models import RawBatchPayload
from services.worker.transformer import FlightTransformer

def test_flight_transformation():
    airports = {
        "KJFK": {
            "icao": "KJFK",
            "latitude": 40.6413,
            "longitude": -73.7781,
            "primary_runway_heading": 44
        }
    }

    payload = RawBatchPayload(
        batch_id="test_batch_001",
        source="test",
        timestamp=datetime.utcnow(),
        airports=airports,
        flights=[
            {
                "icao24": "a101bc",
                "callsign": "AAL100",
                "origin_country": "United States",
                "latitude": 40.6500,
                "longitude": -73.7800,
                "baro_altitude": 1000.0,
                "velocity": 70.0,
                "true_track": 44.0,
                "vertical_rate": -3.5,
                "squawk": "1200"
            }
        ],
        metar=[
            {
                "station": "KJFK",
                "wind_speed_kts": 25.0,
                "wind_dir_degrees": 310.0,
                "visibility_statute_miles": 8.0
            }
        ]
    )

    transformer = FlightTransformer(default_airports=airports)
    results = transformer.transform_batch(payload)

    assert len(results) == 1
    flight = results[0]

    assert flight.icao24 == "a101bc"
    assert flight.callsign == "AAL100"
    assert flight.flight_phase == "DESCENDING"
    assert flight.nearest_airport == "KJFK"
    assert flight.airport_distance_km is not None
    assert flight.airport_distance_km < 10.0
    assert flight.runway_crosswind_kts > 0.0
    assert flight.emergency_flag is False
