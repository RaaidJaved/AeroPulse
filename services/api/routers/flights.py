from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import desc, func
from datetime import timedelta
from services.common.db import get_db
from services.common.models import FlightTelemetryDB, BatchAuditDB

router = APIRouter(prefix="/flights", tags=["flights"])

# Return only the latest snapshot per unique aircraft within this window
# of the newest recorded telemetry timestamp.
LATEST_WINDOW_MINUTES = 3

@router.get("/latest")
def get_latest_flights(limit: int = 300, db: Session = Depends(get_db)):
    """Fetch the latest deduplicated snapshot per aircraft."""
    max_ts = db.query(func.max(FlightTelemetryDB.recorded_at)).scalar()
    if max_ts is None:
        return []

    cutoff = max_ts - timedelta(minutes=LATEST_WINDOW_MINUTES)

    # PostgreSQL DISTINCT ON (icao24) gives exactly one newest row per aircraft
    latest_per_aircraft = (
        db.query(FlightTelemetryDB)
        .filter(FlightTelemetryDB.recorded_at >= cutoff)
        .distinct(FlightTelemetryDB.icao24)
        .order_by(FlightTelemetryDB.icao24, desc(FlightTelemetryDB.recorded_at))
        .all()
    )

    latest_per_aircraft.sort(
        key=lambda r: r.recorded_at,
        reverse=True,
    )
    records = latest_per_aircraft[: max(1, min(limit, 1000))]

    return [
        {
            "icao24": r.icao24,
            "callsign": r.callsign,
            "country": r.origin_country,
            "longitude": r.longitude,
            "latitude": r.latitude,
            "altitude": r.baro_altitude,
            "velocity": r.velocity,
            "true_track": r.true_track,
            "vertical_rate": r.vertical_rate,
            "phase": r.flight_phase,
            "nearest_airport": r.nearest_airport,
            "airport_distance_km": r.airport_distance_km,
            "runway_crosswind_kts": r.runway_crosswind_kts,
            "landing_hazard_index": r.landing_hazard_index,
            "squawk": r.squawk,
            "emergency_flag": r.emergency_flag,
            "source": r.source,
            "recorded_at": r.recorded_at.isoformat() if r.recorded_at else None
        }
        for r in records
    ]

@router.get("/stats")
def get_flight_stats(db: Session = Depends(get_db)):
    """Aggregate stats for UI counters."""
    total_flights = db.query(func.count(FlightTelemetryDB.id)).scalar() or 0
    emergencies = db.query(func.count(FlightTelemetryDB.id)).filter(FlightTelemetryDB.emergency_flag == True).scalar() or 0
    climbing = db.query(func.count(FlightTelemetryDB.id)).filter(FlightTelemetryDB.flight_phase == "CLIMBING").scalar() or 0
    descending = db.query(func.count(FlightTelemetryDB.id)).filter(FlightTelemetryDB.flight_phase == "DESCENDING").scalar() or 0
    cruising = db.query(func.count(FlightTelemetryDB.id)).filter(FlightTelemetryDB.flight_phase == "CRUISING").scalar() or 0

    return {
        "total_flights": total_flights,
        "emergencies": emergencies,
        "climbing": climbing,
        "descending": descending,
        "cruising": cruising
    }

@router.get("/airports")
def get_airport_hazards(db: Session = Depends(get_db)):
    """Summary of approach conditions per airport."""
    query = db.query(
        FlightTelemetryDB.nearest_airport,
        func.count(FlightTelemetryDB.id).label("active_approaches"),
        func.max(FlightTelemetryDB.runway_crosswind_kts).label("max_crosswind"),
        func.avg(FlightTelemetryDB.landing_hazard_index).label("avg_hazard_index")
    ).filter(FlightTelemetryDB.nearest_airport.isnot(None))\
     .group_by(FlightTelemetryDB.nearest_airport).all()

    return [
        {
            "airport": row.nearest_airport,
            "active_approaches": row.active_approaches,
            "max_crosswind_kts": round(row.max_crosswind or 0.0, 1),
            "avg_hazard_index": round(row.avg_hazard_index or 0.0, 1)
        }
        for row in query
    ]

@router.get("/batches")
def get_batch_history(limit: int = 15, db: Session = Depends(get_db)):
    """Batch audit ledger for examiner demonstration."""
    batches = db.query(BatchAuditDB).order_by(desc(BatchAuditDB.created_at)).limit(limit).all()
    return [
        {
            "batch_id": b.batch_id,
            "source": b.source,
            "record_count": b.record_count,
            "status": b.status,
            "created_at": b.created_at.isoformat() if b.created_at else None,
            "processed_at": b.processed_at.isoformat() if b.processed_at else None
        }
        for b in batches
    ]
