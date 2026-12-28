#!/usr/bin/env python3
"""
Seed Initial Flight Telemetry Baseline
Usage: python scripts/seed_demo_data.py
Populates initial flights and airport approaches for instant UI display upon container boot.
"""
import os
import sys
from datetime import datetime, timedelta
from sqlalchemy.dialects.postgresql import insert

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from services.common.db import SessionLocal, wait_for_postgres
from services.common.models import FlightTelemetryDB

def seed_data():
    print("🌱 Seeding baseline flight telemetry into PostgreSQL...")
    wait_for_postgres(timeout=30)

    now = datetime.utcnow()
    demo_flights = [
        {
            "icao24": "a101bc",
            "callsign": "AAL100",
            "origin_country": "United States",
            "longitude": -73.7850,
            "latitude": 40.6450,
            "baro_altitude": 1250.0,
            "velocity": 68.0,
            "true_track": 44.0,
            "vertical_rate": -3.5,
            "flight_phase": "DESCENDING",
            "nearest_airport": "KJFK",
            "airport_distance_km": 12.4,
            "runway_crosswind_kts": 14.5,
            "landing_hazard_index": 28.5,
            "squawk": "1200",
            "emergency_flag": False,
            "source": "seed",
            "recorded_at": now
        },
        {
            "icao24": "40078a",
            "callsign": "BAW117",
            "origin_country": "United Kingdom",
            "longitude": -0.4500,
            "latitude": 51.4750,
            "baro_altitude": 2400.0,
            "velocity": 75.0,
            "true_track": 270.0,
            "vertical_rate": -4.2,
            "flight_phase": "DESCENDING",
            "nearest_airport": "EGLL",
            "airport_distance_km": 18.2,
            "runway_crosswind_kts": 26.8,
            "landing_hazard_index": 76.0,
            "squawk": "7700",
            "emergency_flag": True,
            "source": "seed",
            "recorded_at": now
        },
        {
            "icao24": "89643d",
            "callsign": "UAE201",
            "origin_country": "United Arab Emirates",
            "longitude": 55.3700,
            "latitude": 25.2600,
            "baro_altitude": 8500.0,
            "velocity": 210.0,
            "true_track": 120.0,
            "vertical_rate": 0.0,
            "flight_phase": "CRUISING",
            "nearest_airport": "OMDB",
            "airport_distance_km": 45.0,
            "runway_crosswind_kts": 8.0,
            "landing_hazard_index": 12.0,
            "squawk": "2000",
            "emergency_flag": False,
            "source": "seed",
            "recorded_at": now
        },
        {
            "icao24": "3c65c2",
            "callsign": "DLH400",
            "origin_country": "Germany",
            "longitude": 8.5700,
            "latitude": 50.0400,
            "baro_altitude": 3400.0,
            "velocity": 92.0,
            "true_track": 70.0,
            "vertical_rate": 3.8,
            "flight_phase": "CLIMBING",
            "nearest_airport": "EDDF",
            "airport_distance_km": 24.1,
            "runway_crosswind_kts": 18.2,
            "landing_hazard_index": 35.4,
            "squawk": "1000",
            "emergency_flag": False,
            "source": "seed",
            "recorded_at": now
        }
    ]

    session = SessionLocal()
    try:
        for f in demo_flights:
            stmt = insert(FlightTelemetryDB).values(**f).on_conflict_do_update(
                constraint="uq_flight_recorded",
                set_={
                    "callsign": f["callsign"],
                    "baro_altitude": f["baro_altitude"],
                    "velocity": f["velocity"],
                    "vertical_rate": f["vertical_rate"],
                    "landing_hazard_index": f["landing_hazard_index"],
                    "emergency_flag": f["emergency_flag"]
                }
            )
            session.execute(stmt)
        session.commit()
        print("✅ Baseline telemetry records seeded successfully.")
    except Exception as e:
        session.rollback()
        print(f"❌ Seeding error: {str(e)}")
    finally:
        session.close()

if __name__ == "__main__":
    seed_data()
